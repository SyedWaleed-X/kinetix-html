"""Lyrics (ADR-092): word-timed lyrics out of loud edit music (phonk, bass-boosted, fast rap).

Measured pipeline (bench/lyrics_spike.py, RTX 3060): BS-RoFormer vocals (viperx ep_317, fp16,
8 s chunks, 2x overlap) -> where the vocal stem sings (segments <= 12 s) -> Qwen3-ASR-1.7B,
batched -> Qwen3-ForcedAligner-0.6B, batched -> word times in song seconds. On "Let the world
burn" (81 s): 129 words over 1.05-78.3 s where whisper on the mix heard "Thank you." and whisper
on the vocals stopped at 45.6 s; on a bass-boosted rap with known words, -6 dB under the beat:
WER 0.12, line starts 23 ms median; 0 words on instrumentals. Separation is ~90 % of the time
(13-14 s per minute of audio), so the stem is cached by the song's content and reused.

One CUDA model is resident at a time (AGENTS.md: 12 GB budget): separation 3.3 GB, ASR 5.2 GB,
aligner 2.5 GB, each freed before the next loads.
"""

from __future__ import annotations

import gc
import importlib.util
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from kinetix import cache, media, paths
from kinetix.errors import KinetixError
from kinetix.media import FFMPEG_FIX
from kinetix.proc import require, run_bytes

LYRICS_FIX = "uv sync --extra lyrics"
VERSION = 1  # bump when the words this module returns change
SR_SEP, SR_ASR = 44100, 16000
CHUNK = 352800  # 8 s at 44.1 kHz: the checkpoint's training chunk
OVERLAP = 2.0  # every sample separated twice: 1 s overlap halved the time but let one
# false phrase through on an instrumental (DnB, 110.7 s); 2x gave 0 words on all three.
SEP_BATCH = 4  # 8 measured no faster and 5.8 GB
SEGMENT_MAX_S = 12.0  # the aligner mis-times a window that starts long before the singing
ASR_BATCH = 16  # decoding is CPU-bound (~2000 kernel launches/token): 16 cost about one
CHECKPOINT = "lyrics/model_bs_roformer_ep_317_sdr_12.9755.ckpt"  # vendor.toml models.bs_roformer
ASR = ("lyrics/Qwen3-ASR-1.7B-hf", "Qwen/Qwen3-ASR-1.7B-hf")  # (local under models/, HF id)
ALIGNER = ("lyrics/Qwen3-ForcedAligner-0.6B-hf", "Qwen/Qwen3-ForcedAligner-0.6B-hf")
# viperx BS-RoFormer ep_317 (ZFTurbo/Music-Source-Separation-Training configs, MIT), held
# here so loading needs no yaml (its band list is a !!python/tuple the safe loader refuses).
BANDS = (2,) * 24 + (4,) * 12 + (12,) * 8 + (24,) * 8 + (48,) * 8 + (128, 129)
BS_CONFIG: dict[str, Any] = {
    "dim": 512, "depth": 12, "stereo": True, "num_stems": 1, "time_transformer_depth": 1,
    "freq_transformer_depth": 1, "freqs_per_bands": BANDS, "dim_head": 64, "heads": 8,
    "attn_dropout": 0.1, "ff_dropout": 0.1, "flash_attn": True, "dim_freqs_in": 1025,
    "stft_n_fft": 2048, "stft_hop_length": 441, "stft_win_length": 2048,
    "stft_normalized": False, "mask_estimator_depth": 2,
    "multi_stft_resolution_loss_weight": 1.0,
    "multi_stft_resolutions_window_sizes": (4096, 2048, 1024, 512, 256),
    "multi_stft_hop_size": 147, "multi_stft_normalized": False,
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Heard:
    words: list[tuple[float, float, str]]  # (start s, end s, word) in the song's seconds
    language: str
    vocals: str  # the cached vocal stem (WAV, 44.1 kHz stereo): reusable, exportable
    seconds: dict[str, float]  # per stage: separate / transcribe / align (0 = cached)


def available() -> bool:
    return all(importlib.util.find_spec(m) for m in ("bs_roformer", "transformers", "torch"))


def _decode(src: Path, rate: int, channels: int) -> np.ndarray:
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(src), "-vn"]
    raw = run_bytes(
        [*cmd, "-ac", str(channels), "-ar", str(rate), "-f", "f32le", "-"], timeout=600.0
    )
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, channels).T.copy()


def _free() -> None:
    import torch

    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def _weights(local: str, hub: str) -> str:
    """A model folder under models/ (placed or converted there), else its Hugging Face id
    (downloaded once into the HF cache: ASR 4.1 GB, aligner 1.8 GB)."""
    path = paths.models_dir() / local
    return str(path) if (path / "config.json").is_file() else hub


def separate(src: Path) -> tuple[Path, float]:
    """The vocal stem of `src` (cached by content) and the seconds it took (0 = cached)."""
    info = media.probe(src)
    out = cache.entry("stems", cache.key_of("vocals", VERSION, info.sha256), ".vocals.wav")
    if out.is_file():
        return out, 0.0
    if not available():
        raise KinetixError("the lyrics tier is not installed", fix=LYRICS_FIX)
    ckpt = paths.models_dir() / CHECKPOINT
    if not ckpt.is_file():
        raise KinetixError(
            f"no separation weights at {ckpt}", fix="uv run kinetix models --download"
        )
    import soundfile as sf
    import torch
    from bs_roformer import BSRoformer, attend

    def sdpa(_self: object, q: torch.Tensor, k: torch.Tensor, v: torch.Tensor) -> torch.Tensor:
        # bs-roformer 0.3.10 calls torch.backends.cuda.sdp_kernel, which torch 2.11 removed.
        return torch.nn.functional.scaled_dot_product_attention(q, k, v)

    attend.Attend.flash_attn = sdpa  # ty: ignore[invalid-assignment]
    started = time.perf_counter()
    model = BSRoformer(**BS_CONFIG)
    model.load_state_dict(torch.load(ckpt, map_location="cpu", weights_only=True), strict=True)
    model = model.to("cuda").eval()
    try:
        vocals = _overlap_add(model, _decode(src, SR_SEP, 2))
    finally:
        del model
        _free()
    with cache.atomic_output(out) as tmp:
        sf.write(str(tmp), vocals.T, SR_SEP, subtype="PCM_16", format="WAV")
    return out, time.perf_counter() - started


def _overlap_add(model: Any, mix: np.ndarray) -> np.ndarray:  # noqa: ANN401 (a torch module)
    """mix (2, n) float32 at 44.1 kHz -> vocals (2, n): CHUNK windows every CHUNK/OVERLAP,
    linear fades on the overlaps, weighted overlap-add, fp16 autocast (identical to fp32 at
    68 dB SDR and 13x faster; bf16 fails in view_as_complex)."""
    import torch

    n, hop = mix.shape[1], int(CHUNK / OVERLAP)
    border = CHUNK - hop
    with torch.inference_mode():
        x = torch.from_numpy(mix).to("cuda")
        mode = "reflect" if n > 2 * border else "constant"
        x = torch.nn.functional.pad(x[None], (border, border), mode=mode)[0]
        fade = CHUNK // 10
        win = torch.ones(CHUNK, device="cuda")
        win[:fade] = torch.linspace(0, 1, fade, device="cuda")
        win[-fade:] = torch.linspace(1, 0, fade, device="cuda")
        total = x.shape[1]
        starts = list(range(0, max(total - border, 1), hop))
        out = torch.zeros_like(x)
        weight = torch.zeros(total, device="cuda")
        for i in range(0, len(starts), SEP_BATCH):
            group = starts[i : i + SEP_BATCH]
            parts = [
                torch.nn.functional.pad(x[:, s : s + CHUNK], (0, max(0, s + CHUNK - total)))
                for s in group
            ]
            with torch.autocast("cuda", dtype=torch.float16):
                y = model(torch.stack(parts)).float()
            for s, yi in zip(group, y, strict=True):
                length = min(CHUNK, total - s)
                w = win[:length].clone()
                if s == 0:
                    w[:fade] = 1
                if s + CHUNK >= total:
                    w[-min(fade, length) :] = 1
                out[:, s : s + length] += yi[:, :length] * w
                weight[s : s + length] += w
        return (out / weight.clamp_min(1e-8))[:, border : border + n].cpu().numpy()


def segments(voc16k: np.ndarray, frame_s: float = 0.05) -> list[tuple[float, float]]:
    """Where the vocal stem sings: frame RMS above max(p95 - 30 dB, -50 dB), gaps < 0.6 s
    merged, runs < 0.25 s dropped, 0.15 s padding, split at the quietest 0.3 s so none passes
    SEGMENT_MAX_S. A window that starts on silence made the aligner pin words to 0.0 s."""
    hop = int(frame_s * SR_ASR)
    n = len(voc16k) // hop
    if n == 0:
        return []
    db = 20 * np.log10(np.sqrt((voc16k[: n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12))
    active = db > max(float(np.percentile(db, 95)) - 30.0, -50.0)
    edges = np.flatnonzero(np.diff(np.concatenate(([0], active.astype(np.int8), [0]))))
    merged: list[list[int]] = []
    for a, b in zip(edges[::2], edges[1::2], strict=True):
        if merged and (a - merged[-1][1]) * frame_s < 0.6:
            merged[-1][1] = int(b)
        else:
            merged.append([int(a), int(b)])
    pad, out = int(0.15 / frame_s), []
    for a, b in merged:
        if (b - a) * frame_s < 0.25:
            continue
        a, b = max(0, a - pad), min(n, b + pad)
        while (b - a) * frame_s > SEGMENT_MAX_S:  # a breath in the window's last half
            lo, hi = a + int(SEGMENT_MAX_S / 2 / frame_s), a + int(SEGMENT_MAX_S / frame_s)
            cut = lo + int(np.argmin(np.convolve(db[lo:hi], np.ones(6) / 6, mode="same")))
            out.append((a * frame_s, cut * frame_s))
            a = cut
        out.append((a * frame_s, b * frame_s))
    return out


def tidy(stamps: list[tuple[float, float, str]], first: bool) -> list[tuple[float, float, str]]:
    """One segment's aligned words, repaired: the aligner pins a segment's first word to the
    segment start when singing begins later ("Before" at 1.05 s, sung at ~3.4 s): clamp it to
    0.8 s before its end. Zero-length words (43 of 129 on burn) end where the next begins.
    A segment whose >= 3 words all share one instant is a phrase the model made up: dropped."""
    if len(stamps) >= 3 and max(s for s, _, _ in stamps) - min(s for s, _, _ in stamps) < 0.05:
        return []
    starts = [float(a) for a, _, _ in stamps]
    ends = [float(b) for _, b, _ in stamps]
    if first and starts:
        starts[0] = max(starts[0], ends[0] - 0.8)
    for k in range(len(starts)):
        if ends[k] <= starts[k]:
            nxt = starts[k + 1] if k + 1 < len(starts) else starts[k] + 0.3
            ends[k] = max(starts[k] + 0.05, min(nxt, starts[k] + 0.6))
    return [
        (round(a, 3), round(b, 3), str(w[2])) for a, b, w in zip(starts, ends, stamps, strict=True)
    ]


def _load(kind: str, where: tuple[str, str]) -> tuple[Any, Any]:
    import torch
    import transformers

    transformers.logging.disable_progress_bar()  # a server log, not a terminal
    name = _weights(*where)
    cls = getattr(transformers, kind)
    processor = transformers.AutoProcessor.from_pretrained(name)
    # .to("cuda"), not device_map: that needs accelerate, which this project does not ship.
    return processor, cls.from_pretrained(name, dtype=torch.bfloat16).to("cuda").eval()


def transcribe(src: Path) -> Heard:
    """Word-timed lyrics of `src` (cached by content). First run: separation ~14 s per
    minute + model loads ~15 s; then the words come from the cache."""
    info = media.probe(src)
    memo = cache.entry("analysis", cache.key_of("lyrics", VERSION, info.sha256), ".lyrics.json")
    vocals, sep_s = separate(src)
    if memo.is_file():
        body = json.loads(memo.read_text(encoding="utf-8"))
        words = [(float(a), float(b), str(w)) for a, b, w in body["words"]]
        return Heard(
            words,
            body["language"],
            str(vocals),
            {"separate": sep_s, "transcribe": 0.0, "align": 0.0},
        )
    import torch

    voc = _decode(vocals, SR_ASR, 1)[0]
    spans = segments(voc)
    clips = [voc[int(a * SR_ASR) : int(b * SR_ASR)] for a, b in spans]
    started = time.perf_counter()
    texts: list[tuple[str, str]] = []
    if clips:
        processor, model = _load("Qwen3ASRForConditionalGeneration", ASR)
        try:
            with torch.inference_mode():
                for i in range(0, len(clips), ASR_BATCH):
                    group = clips[i : i + ASR_BATCH]
                    inputs = processor.apply_transcription_request(audio=group, language=None)
                    inputs = inputs.to(model.device, model.dtype)
                    # <= 8 tokens per second of singing: a repetition loop cannot run to 512
                    # tokens (41 s for 2 words before this cap).
                    cap = int(8 * max(len(c) for c in group) / SR_ASR) + 16
                    ids = model.generate(**inputs, max_new_tokens=cap, do_sample=False)
                    for p in processor.decode(
                        ids[:, inputs["input_ids"].shape[1] :], return_format="parsed"
                    ):
                        texts.append((p["transcription"].strip(), p["language"] or "English"))
        finally:
            del model
            _free()
    asr_s = time.perf_counter() - started
    started = time.perf_counter()
    words: list[tuple[float, float, str]] = []
    todo = [k for k, (t, _) in enumerate(texts) if t]
    if todo:
        processor, model = _load("Qwen3ASRForTokenClassification", ALIGNER)
        try:
            with torch.inference_mode():
                for i in range(0, len(todo), ASR_BATCH):
                    ks = [
                        k
                        for k in todo[i : i + ASR_BATCH]
                        if processor.split_words_for_alignment(texts[k][0])
                    ]
                    if not ks:
                        continue
                    inputs, lists = processor.prepare_forced_aligner_inputs(
                        audio=[clips[k] for k in ks], transcript=[texts[k][0] for k in ks],
                        language=[texts[k][1] for k in ks],
                    )  # fmt: skip
                    inputs = inputs.to(model.device, model.dtype)
                    stamps = processor.decode_forced_alignment(
                        logits=model(**inputs).logits,
                        input_ids=inputs["input_ids"],
                        word_lists=lists,
                        timestamp_token_id=model.config.timestamp_token_id,
                    )
                    for k, st in zip(ks, stamps, strict=True):
                        off = spans[k][0]
                        aligned = [
                            (off + x["start_time"], off + x["end_time"], x["text"]) for x in st
                        ]
                        words += tidy(aligned, first=True)
        finally:
            del model
            _free()
    words.sort()
    language = max((lang for _, lang in texts), key=[lang for _, lang in texts].count, default="")
    with cache.atomic_output(memo) as tmp:
        tmp.write_text(json.dumps({"words": words, "language": language}), encoding="utf-8")
    return Heard(
        words,
        language,
        str(vocals),
        {"separate": sep_s, "transcribe": asr_s, "align": time.perf_counter() - started},
    )
