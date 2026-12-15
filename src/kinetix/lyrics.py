"""Lyrics (ADR-092): word-timed lyrics out of loud edit music (phonk, bass-boosted, fast rap).

Measured pipeline (bench/lyrics_spike.py, RTX 3060): BS-RoFormer vocals (viperx ep_317, fp16,
8 s chunks, 2x overlap) -> where the vocal stem sings (segments <= 12 s) -> Qwen3-ASR-1.7B,
batched -> Qwen3-ForcedAligner-0.6B, batched -> word times in song seconds. On "Let the world
burn" (81 s): 129 words over 1.05-78.3 s where whisper on the mix heard "Thank you." and whisper
on the vocals stopped at 45.6 s; on a bass-boosted rap with known words, -6 dB under the beat:
WER 0.12, line starts 23 ms median; 0 words on instrumentals. Separation is ~90 % of the time
(13-14 s per minute of audio), so the stem is cached by the song's content and reused.

One CUDA model is resident at a time (ENGINE.md: 12 GB budget): separation 3.3 GB, ASR 5.2 GB,
aligner 2.5 GB, each freed before the next loads.
"""

from __future__ import annotations

import difflib
import gc
import hashlib
import importlib.util
import json
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from kinetix import cache, gemini, media, paths
from kinetix.errors import KinetixError
from kinetix.media import FFMPEG_FIX
from kinetix.proc import require, run_bytes

LYRICS_FIX = "uv sync --extra lyrics"
VERSION = 2  # bump when the words this module returns change (2: the hearer is in the key)
SR_SEP, SR_ASR = 44100, 16000
CHUNK = 352800  # 8 s at 44.1 kHz: the checkpoint's training chunk
OVERLAP = 2.0  # every sample separated twice: 1 s overlap halved the time but let one
# false phrase through on an instrumental (DnB, 110.7 s); 2x gave 0 words on all three.
SEP_BATCH = 4  # 8 measured no faster and 5.8 GB
FUSE_AGREE_S = 0.15  # measured: 0.15-0.25 s best (median 3.5 f, p90 11.4 f); 0.4 s lets slips in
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
    heard_by: str = "qwen3-asr"  # who heard the words; a fallback names what it fell back from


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


def _asr(clips: list[np.ndarray]) -> list[tuple[str, str]]:
    """(text, language) per clip from Qwen3-ASR, batched; one model resident."""
    import torch

    texts: list[tuple[str, str]] = []
    if not clips:
        return texts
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
                for parsed in processor.decode(
                    ids[:, inputs["input_ids"].shape[1] :], return_format="parsed"
                ):
                    texts.append((parsed["transcription"].strip(), parsed["language"] or "English"))
    finally:
        del model
        _free()
    return texts


def align(
    clips: list[np.ndarray], spans: list[tuple[float, float]], texts: list[tuple[str, str]]
) -> list[tuple[float, float, str]]:
    """Word times in song seconds: each clip's text forced-aligned on its own audio
    (Qwen3-ForcedAligner, batched), repaired by `tidy`. An empty text aligns to nothing."""
    import torch

    words: list[tuple[float, float, str]] = []
    todo = [k for k, (t, _) in enumerate(texts) if t]
    if not todo:
        return words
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
                    language=[texts[k][1] or None for k in ks],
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
                    aligned = [(off + x["start_time"], off + x["end_time"], x["text"]) for x in st]
                    words += tidy(aligned, first=True)
    finally:
        del model
        _free()
    return sorted(words)


def assign(heard: list[tuple[float, float, str]], spans: list[tuple[float, float]]) -> list[str]:
    """Another hearer's words shared out to our sung spans, as one text per span: each word
    goes to the span holding its start (0.4 s slack: Gemini's own times run up to ~0.3 s off),
    else to the nearest span. Order within a span is the hearer's order."""
    texts: list[list[str]] = [[] for _ in spans]
    if not spans:
        return []
    for start, _, word in heard:
        inside = [k for k, (a, b) in enumerate(spans) if a - 0.4 <= start <= b + 0.4]
        k = (
            inside[0]
            if inside
            else min(
                range(len(spans)),
                key=lambda j: min(abs(start - spans[j][0]), abs(start - spans[j][1])),
            )
        )
        texts[k].append(word)
    return [" ".join(t) for t in texts]


def fuse(
    aligned: list[tuple[float, float, str]],
    heard: list[tuple[float, float, str]],
    agree_s: float = 0.15,
) -> list[tuple[float, float, str]]:
    """Two independent clocks, reconciled per word. Words are paired by an order-preserving
    sequence match (never by nearest time: a chorus repeats its words), then a pair keeps the
    aligner's time when Gemini's own time is within `agree_s` (the aligner is sharper when it
    holds) and takes Gemini's when they disagree (Qwen3-ForcedAligner is speech-only and can
    slip a sung segment by 1-4 s). Words and their order never change; starts stay sorted."""

    def norm(w: str) -> str:
        return w.casefold().strip('.,!?;:"')

    match = difflib.SequenceMatcher(
        None, [norm(w) for *_, w in aligned], [norm(w) for *_, w in heard], autojunk=False
    )
    clock = {i: heard[j][0] for blk in match.get_matching_blocks()
             for i, j in zip(range(blk.a, blk.a + blk.size), range(blk.b, blk.b + blk.size),
                             strict=True)}  # fmt: skip
    out: list[tuple[float, float, str]] = []
    floor = 0.0
    for i, (a, b, w) in enumerate(aligned):
        g = clock.get(i, a)
        start = max(floor, a if abs(g - a) <= agree_s else g)
        out.append((round(start, 3), round(max(b - a + start, start + 0.05), 3), w))
        floor = start
    return out


def _gemini_audio(vocals: Path, sha: str) -> Path:
    """What Gemini hears: our vocal stem as 16 kHz mono 48 kb/s MP3 (cached), ~0.4 MB a minute,
    so a whole song fits one inline request (the API caps a request at 20 MB). Measured on the
    benchmark song: Gemini 3.5 Transcribe got WER 0.25 on the stem and 0.52 on the mix."""
    out = cache.entry("stems", cache.key_of("gemini-in", VERSION, sha), ".16k.mp3")
    if not out.is_file():
        ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
        with cache.atomic_output(out) as tmp:
            run_bytes([ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(vocals),
                       "-ac", "1", "-ar", "16000", "-b:a", "48k", "-f", "mp3", "-y", str(tmp)],
                      timeout=300.0)  # fmt: skip
    return out


def _gemini(vocals: Path, sha: str) -> tuple[gemini.Heard | None, str]:
    """Gemini's words (cached answer first, the network only when a key is set) or None and
    why not. No key and nothing cached: None, "" (the local path, nothing to report)."""
    if not (gemini.key() or gemini.cached(sha)):
        return None, ""
    try:
        audio = Path() if gemini.cached(sha) else _gemini_audio(vocals, sha)
        return gemini.hear(audio, sha), ""
    except gemini.GeminiError as err:
        return None, f" (gemini fell back: {err})"


def transcribe(src: Path) -> Heard:
    """Word-timed lyrics of `src`, cached by content and by who heard it. Gemini hears the
    words when GEMINI_API_KEY is set (ADR-112), else Qwen3-ASR; our aligner times them either
    way. First run: separation ~14 s per minute + model loads ~15 s; then from the cache."""
    info = media.probe(src)
    vocals, sep_s = separate(src)
    started = time.perf_counter()
    got, why = _gemini(vocals, info.sha256)
    heard_by = f"{got.model}/p{gemini.PROMPT_VERSION}" if got else "qwen3-asr"
    memo = cache.entry(
        "analysis", cache.key_of("lyrics", VERSION, info.sha256, heard_by), ".lyrics.json"
    )
    heard_by += why
    if memo.is_file():
        body = json.loads(memo.read_text(encoding="utf-8"))
        words = [(float(a), float(b), str(w)) for a, b, w in body["words"]]
        stages = {"separate": sep_s, "transcribe": 0.0, "align": 0.0}
        return Heard(words, body["language"], str(vocals), stages, heard_by)
    voc = _decode(vocals, SR_ASR, 1)[0]
    spans = segments(voc)
    clips = [voc[int(a * SR_ASR) : int(b * SR_ASR)] for a, b in spans]
    texts = [(t, "") for t in assign(got.words, spans)] if got else _asr(clips)
    asr_s = time.perf_counter() - started
    started = time.perf_counter()
    words = align(clips, spans, texts)
    if got:  # a second, independent clock: catches the aligner's slipped segments
        words = fuse(words, got.words, FUSE_AGREE_S)
    langs = [lang for _, lang in texts if lang]
    language = max(langs, key=langs.count, default="auto")
    with cache.atomic_output(memo) as tmp:
        tmp.write_text(json.dumps({"words": words, "language": language}), encoding="utf-8")
    return Heard(
        words,
        language,
        str(vocals),
        {"separate": sep_s, "transcribe": asr_s, "align": time.perf_counter() - started},
        heard_by,
    )


def _norm(word: str) -> str:
    return re.sub(r"[^\w']", "", word.lower())


def place(
    confirmed: list[str], heard: list[tuple[float, float, str]]
) -> list[tuple[float, float, str]]:
    """Each confirmed word with a rough time: anchored on the heard word it matches (difflib
    over normalised words, so a misheard word between two anchors still lands between them),
    the rest interpolated by position between anchors. Only a placement for sharing the text
    out to the vocal segments: the aligner times each word itself."""
    a, b = [_norm(w) for w in confirmed], [_norm(w[2]) for w in heard]
    times: list[float | None] = [None] * len(confirmed)
    for block in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(block.size):
            times[block.a + k] = heard[block.b + k][0]
    known = [i for i, t in enumerate(times) if t is not None]
    if not known:
        raise KinetixError(
            "the confirmed lyrics share no word with what the song was heard to say",
            fix="check it is this song's text (one line per sung line)",
        )
    anchors = [float(times[k] or 0.0) for k in known]
    # between anchors: linear by position; before the first / after the last: held
    at = np.interp(np.arange(len(confirmed)), known, anchors)
    return [(round(float(t), 3), round(float(t), 3), w) for t, w in zip(at, confirmed, strict=True)]


CTC = ("lyrics/wav2vec2-large-960h-lv60-self", "facebook/wav2vec2-large-960h-lv60-self")
CTC_HOP_S = 0.02  # the model's frame: 320 samples at 16 kHz
CTC_CHUNK_S, CTC_PAD_S = 20, 2


def _letters(word: str) -> str:
    """A word as the CTC model spells it: A-Z and the apostrophe, accents dropped."""
    plain = unicodedata.normalize("NFKD", word.replace("\u2019", "'")).upper()
    return re.sub(r"[^A-Z']", "", plain)


def ctc_align(
    logp: np.ndarray, lines: list[list[str]], vocab: dict[str, int]
) -> list[tuple[int, int] | None]:
    """The whole lyric on the whole song at once: the single best path (Viterbi) of the lines'
    letters through `logp` (frames x symbols, log probabilities). Returns each word's first and
    last frame, None for a word with no letters. Pure.

    A wildcard before, between and after lines absorbs what the lyric does not say (a spoken
    announcement, an ad-lib, a held note); blanks absorb silence. Sharing the text out to
    segments first put 67 of 107 words of a 1905 record nowhere: one wrong split moved all the
    rest (2026-12-15). Against hand-checked times: 39 -> 96 words within 0.15 s, median 1.0 ->
    0.04 s."""
    blank, gap = vocab["<pad>"], vocab["|"]
    wild = -1
    symbols, spans = [wild], []
    for line in lines:
        for word in line:
            letters = [vocab[c] for c in _letters(word)]
            spans.append((len(symbols), len(symbols) + len(letters) - 1) if letters else None)
            symbols += [*letters, gap] if letters else []
        symbols.append(wild)
    want = np.array(symbols)
    voiced = logp[:, [i for c, i in vocab.items() if len(c) == 1]].max(axis=1)
    emit = np.where(
        want[None] == wild,
        np.maximum(voiced, logp[:, blank])[:, None],
        logp[:, np.maximum(want, 0)],
    )
    # States: 2i = the blank before symbol i, 2i + 1 = symbol i. From a state: stay, the next,
    # over a blank (unless the letter repeats), or over an optional symbol (a gap, a wildcard).
    frames, states = len(logp), 2 * len(want) + 1
    is_symbol = np.arange(states) % 2 == 1
    over_blank, over_optional = np.zeros(states, bool), np.zeros(states, bool)
    over_blank[3::2] = want[1:] != want[:-1]
    over_optional[5::2] = ((want == wild) | (want == gap))[1:-1]
    low = -1e9
    best = np.full(states, low)
    best[0], best[1] = logp[0, blank], emit[0, 0]
    if len(want) > 1:
        best[3] = emit[0, 1]  # the song may start on the first word
    back = np.zeros((frames, states), np.int8)
    steps = (0, 1, 2, 4)
    for t in range(1, frames):
        came = np.stack([np.r_[np.full(k, low), best[: states - k]] for k in steps])
        came[2][~(is_symbol & over_blank)] = low
        came[3][~over_optional] = low
        back[t] = came.argmax(axis=0)
        here = np.empty(states)
        here[0::2], here[1::2] = logp[t, blank], emit[t]
        best = came[back[t], np.arange(states)] + here
    # it may end on the last letter or anything after it (all optional)
    end = 2 * max((x[1] for x in spans if x), default=0) + 1
    at = int(end + np.argmax(best[end:]))
    first, last = np.full(len(want), -1), np.full(len(want), -1)
    for t in range(frames - 1, -1, -1):
        if at % 2:
            symbol = at // 2
            first[symbol] = t
            last[symbol] = max(last[symbol], t)
        at -= steps[back[t, at]]
    return [None if x is None else (int(first[x[0]]), int(last[x[1]])) for x in spans]


def _ctc_words(vocals: Path, lines: list[list[str]]) -> list[tuple[float, float, str] | None]:
    """Every word of the lines timed on the vocal stem (wav2vec2 CTC, Apache-2.0, ~5 s for two
    minutes, 1.3 GB fetched once), in song seconds."""
    import torch
    import transformers

    name = _weights(*CTC)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    vocab = transformers.Wav2Vec2CTCTokenizer.from_pretrained(name).get_vocab()
    model = transformers.Wav2Vec2ForCTC.from_pretrained(name).eval().to(device)
    voice = _decode(vocals, SR_ASR, 1)[0]
    chunk, pad, hop = CTC_CHUNK_S * SR_ASR, CTC_PAD_S * SR_ASR, round(CTC_HOP_S * SR_ASR)
    parts = []
    try:
        with torch.inference_mode():
            for start in range(0, len(voice), chunk):
                a = max(0, start - pad)
                piece = voice[a : start + chunk + pad]
                if len(piece) < 400:  # under one frame of the model
                    break
                piece = (piece - piece.mean()) / (piece.std() + 1e-6)
                logits = model(torch.from_numpy(piece)[None].to(device)).logits[0]
                skip, keep = (start - a) // hop, min(chunk, len(voice) - start) // hop
                parts.append(logits.log_softmax(-1).float().cpu().numpy()[skip : skip + keep])
    finally:
        del model
        _free()
    found = ctc_align(np.concatenate(parts), lines, vocab)
    words = [w for line in lines for w in line]
    return [
        None if f is None else (round(f[0] * CTC_HOP_S, 3), round((f[1] + 1) * CTC_HOP_S, 3), w)
        for f, w in zip(found, words, strict=True)
    ]


def transcribe_confirmed(src: Path, lyrics: str) -> tuple[Heard, list[str]]:
    """The user's confirmed lyrics, timed on `src`'s vocal stem: placed on the heard words
    (`place`), shared out to the sung segments, forced-aligned per segment (Qwen3-ForcedAligner).
    Returns the timed words and the confirmed words the aligner could not place (dropped by
    `tidy`: say so, never guess them). Cached by (song, text)."""
    if (
        lyrics.strip().lower().endswith(".txt")
        and "\n" not in lyrics
        and Path(lyrics.strip()).is_file()
    ):
        lyrics = Path(lyrics.strip()).read_text(encoding="utf-8")
    confirmed = lyrics.split()
    if not confirmed:
        raise KinetixError(
            "lyrics is empty", fix="lyrics='first line\\nsecond line' or a .txt path"
        )
    lines = [line.split() for line in lyrics.splitlines() if line.strip()]
    if sum(bool(_letters(w)) for w in confirmed) >= 0.9 * len(confirmed):  # Latin script
        info = media.probe(src)
        digest = hashlib.sha256(json.dumps(lines).encode("utf-8")).hexdigest()[:16]
        key = cache.key_of("lyrics-ctc", 1, info.sha256, digest)
        memo = cache.entry("analysis", key, ".lyrics.json")
        started = time.perf_counter()
        vocals, sep_s = separate(src)
        if memo.is_file():
            timed = [None if w is None else tuple(w) for w in json.loads(memo.read_text("utf-8"))]
        else:
            timed = _ctc_words(vocals, lines)
            with cache.atomic_output(memo) as tmp:
                tmp.write_text(json.dumps(timed), encoding="utf-8")
        took = {"separate": sep_s, "align": time.perf_counter() - started - sep_s}
        words = [(float(w[0]), float(w[1]), str(w[2])) for w in timed if w is not None]
        missing = [w for w, t in zip(confirmed, timed, strict=True) if t is None]
        return Heard(words, "auto", str(vocals), took, "confirmed lyrics + wav2vec2 CTC"), missing
    heard = transcribe(src)
    info = media.probe(src)
    digest = hashlib.sha256(" ".join(confirmed).encode("utf-8")).hexdigest()[:16]
    memo = cache.entry(
        "analysis", cache.key_of("lyrics-confirmed", VERSION, info.sha256, digest), ".lyrics.json"
    )
    if memo.is_file():
        words = [(float(a), float(b), str(w)) for a, b, w in json.loads(memo.read_text("utf-8"))]
    else:
        voc = _decode(Path(heard.vocals), SR_ASR, 1)[0]
        spans = segments(voc)
        clips = [voc[int(a * SR_ASR) : int(b * SR_ASR)] for a, b in spans]
        lang = "" if heard.language == "auto" else heard.language
        texts = [(t, lang) for t in assign(place(confirmed, heard.words), spans)]
        words = align(clips, spans, texts)
        with cache.atomic_output(memo) as tmp:
            tmp.write_text(json.dumps(words), encoding="utf-8")
    timed = [_norm(w) for _, _, w in words]
    missing, j = [], 0
    for w in confirmed:  # in order: what the aligner dropped, word by word
        if j < len(timed) and timed[j] == _norm(w):
            j += 1
        else:
            missing.append(w)
    got = Heard(
        words, heard.language, heard.vocals, heard.seconds, "confirmed lyrics + qwen3-aligner"
    )
    return got, missing
