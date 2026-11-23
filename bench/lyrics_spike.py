"""Lyrics spike: word-timed lyrics out of loud edit music (phonk, bass-boosted, rap).

Stages, each timed (load vs. per-song inference) with peak VRAM:
  sep      BS-RoFormer vocals (viperx ep_317, SDR 12.97), fp16, 8 s chunks, 2x overlap, crossfade
           (SEP_AMP=fp16|fp32, SEP_OVERLAP=2|1.142857)
  whisper  faster-whisper large-v3-turbo with Silero VAD + batched (the kinetix.ears path), and
           without VAD (sequential): whisper_{mix,voc}[_novad]
  qwen     Qwen3-ASR-1.7B + Qwen3-ForcedAligner-0.6B (transformers native) on the whole file
  wseg     whisper batched on the vocal-stem segments (clip_timestamps)
  qseg     the winner: vocal-stem segments (<= 12 s) -> batched Qwen3-ASR -> batched aligner;
           QFIX=1 adds qfix_mix (segments from the mix's own energy, no separation)
ASR stages run on the full mix ("mix") and/or the separated vocals ("voc").

    LYRICS_MODELS=<dir with ckpt/yaml and *-hf dirs> PYTHONPATH=<site with bs_roformer==0.3.10,
    rotary-embedding-torch, beartype> uv run python bench/lyrics_spike.py OUT_DIR a.mp3 b.mp3 ...
      [--stages sep,whisper,qwen,wseg,qseg]
Writes OUT_DIR/<song>.<method>.json ({text, words:[{w,s,e}], seconds}) and OUT_DIR/timings.json.
Results (2026-11-23, RTX 3060): see the spike report; qseg_voc won (burn 81 s: sep 19 s + 1.75 s).
"""

import gc
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import soundfile as sf
import torch

if TYPE_CHECKING:
    from faster_whisper import BatchedInferencePipeline, WhisperModel
    from transformers import (
        Qwen3ASRForConditionalGeneration,
        Qwen3ASRForTokenClassification,
        Qwen3ASRProcessor,
    )

MODELS = Path(os.environ.get("LYRICS_MODELS", "models"))
SR_SEP = 44100
SR_ASR = 16000


def decode(src: Path, rate: int, channels: int) -> np.ndarray:
    """ffmpeg decode to float32, shape (channels, n)."""
    raw = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-vn",
            "-ac",
            str(channels),
            "-ar",
            str(rate),
            "-f",
            "f32le",
            "-",
        ],
        check=True,
        capture_output=True,
    ).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, channels).T.copy()


def vram_reset() -> None:
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()


def vram_peak_gb() -> float:
    torch.cuda.synchronize()
    return round(torch.cuda.max_memory_allocated() / 2**30, 2)


def free() -> None:
    gc.collect()
    torch.cuda.empty_cache()


# ---------------------------------------------------------------- separation (BS-RoFormer)


def load_bs_roformer(
    ckpt: Path, config: Path, device: str = "cuda"
) -> tuple[torch.nn.Module, dict]:
    import yaml
    from bs_roformer import BSRoformer, attend

    def sdpa(_self: object, q: torch.Tensor, k: torch.Tensor, v: torch.Tensor) -> torch.Tensor:
        # torch.backends.cuda.sdp_kernel (used by bs-roformer 0.3.10) is gone in torch 2.11
        return torch.nn.functional.scaled_dot_product_attention(q, k, v)

    attend.Attend.flash_attn = sdpa  # ty: ignore[invalid-assignment]
    # the yaml tags its band list !!python/tuple: teach the safe loader just that one tag
    yaml.SafeLoader.add_constructor(
        "tag:yaml.org,2002:python/tuple",
        lambda loader, node: tuple(loader.construct_sequence(node)),
    )
    cfg = yaml.safe_load(config.read_text())
    kwargs = {
        k: v for k, v in cfg["model"].items() if k != "linear_transformer_depth"
    }  # 0 = unused
    model = BSRoformer(**kwargs)
    state = torch.load(ckpt, map_location="cpu", weights_only=True)
    model.load_state_dict(state, strict=True)  # raises on any missing/unexpected key
    return model.to(device).eval(), cfg


@torch.inference_mode()
def separate_vocals(
    model: torch.nn.Module,
    mix: np.ndarray,
    *,
    chunk: int = 352800,
    overlap: float = 2.0,
    batch: int = 4,
    amp: torch.dtype | None = torch.float16,
) -> np.ndarray:
    """mix: float32 (2, n) at 44.1 kHz -> vocals float32 (2, n). Chunks of `chunk` samples (8 s),
    hop chunk/overlap, linear fades (chunk/10) at the overlap edges, weighted overlap-add."""
    device = next(model.parameters()).device
    n = mix.shape[1]
    hop = int(
        chunk / overlap
    )  # overlap 2 = every sample seen twice (ZFTurbo default); 8/7 = 1 s overlap
    border = chunk - hop
    x = torch.from_numpy(mix).to(device)
    if n > 2 * border:
        x = torch.nn.functional.pad(x[None], (border, border), mode="reflect")[0]
    else:
        x = torch.nn.functional.pad(x, (border, border))
    fade = chunk // 10
    win = torch.ones(chunk, device=device)
    win[:fade] = torch.linspace(0, 1, fade, device=device)
    win[-fade:] = torch.linspace(1, 0, fade, device=device)
    total = x.shape[1]
    starts = list(range(0, max(total - border, 1), hop))
    out = torch.zeros_like(x)
    weight = torch.zeros(total, device=device)
    for i in range(0, len(starts), batch):
        group = starts[i : i + batch]
        parts = []
        for s in group:
            part = x[:, s : s + chunk]
            if part.shape[1] < chunk:
                part = torch.nn.functional.pad(part, (0, chunk - part.shape[1]))
            parts.append(part)
        with torch.autocast("cuda", dtype=amp, enabled=amp is not None):
            y = model(torch.stack(parts)).float()  # (b, 2, chunk)
        for s, yi in zip(group, y, strict=True):
            length = min(chunk, total - s)
            w = win[:length].clone()
            if s == 0:
                w[:fade] = 1
            if s + chunk >= total:
                w[-min(fade, length) :] = 1
            out[:, s : s + length] += yi[:, :length] * w
            weight[s : s + length] += w
    out = out / weight.clamp_min(1e-8)
    return out[:, border : border + n].cpu().numpy()


# ---------------------------------------------------------------- ASR: faster-whisper


def load_whisper(name: str = "large-v3-turbo") -> tuple["WhisperModel", "BatchedInferencePipeline"]:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from kinetix import vendor

    missing = vendor.load_runtime("cuda12_cublas")
    if missing:
        raise RuntimeError(missing)
    import faster_whisper

    model = faster_whisper.WhisperModel(name, device="cuda", compute_type="float16")
    return model, faster_whisper.BatchedInferencePipeline(model=model)


def whisper_words(
    model: "WhisperModel",
    runner: "BatchedInferencePipeline",
    audio16k: np.ndarray,
    vad: bool = True,
) -> tuple[list[dict], str]:
    """vad=True: the kinetix.ears path (Silero VAD + batched). vad=False: plain sequential decode
    (the batched pipeline refuses to run > 30 s without VAD or clip_timestamps)."""
    if vad:
        segments, info = runner.transcribe(
            audio16k, word_timestamps=True, vad_filter=True, batch_size=8
        )
    else:
        segments, info = model.transcribe(audio16k, word_timestamps=True, vad_filter=False)
    words = [
        {"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)}
        for seg in segments
        for w in seg.words or []
    ]
    return words, info.language


# ---------------------------------------------------------------- ASR: Qwen3-ASR + ForcedAligner


def load_qwen_asr(
    path: str, device: str = "cuda"
) -> tuple["Qwen3ASRProcessor", "Qwen3ASRForConditionalGeneration"]:
    from transformers import AutoProcessor, Qwen3ASRForConditionalGeneration

    processor = AutoProcessor.from_pretrained(path)
    model = Qwen3ASRForConditionalGeneration.from_pretrained(path, dtype=torch.bfloat16).to(
        device
    )  # device_map needs accelerate
    return processor, model.eval()


def load_qwen_aligner(
    path: str, device: str = "cuda"
) -> tuple["Qwen3ASRProcessor", "Qwen3ASRForTokenClassification"]:
    from transformers import AutoProcessor, Qwen3ASRForTokenClassification

    processor = AutoProcessor.from_pretrained(path)
    model = Qwen3ASRForTokenClassification.from_pretrained(path, dtype=torch.bfloat16).to(
        device
    )  # device_map needs accelerate
    return processor, model.eval()


@torch.inference_mode()
def qwen_transcribe(
    processor: "Qwen3ASRProcessor",
    model: "Qwen3ASRForConditionalGeneration",
    audio16k: np.ndarray,
    language: str | None = None,
    max_new_tokens: int = 2048,
) -> tuple[str, str | None]:
    """audio16k: float32 mono 16 kHz. Returns (transcript, detected language name or None)."""
    inputs = processor.apply_transcription_request(audio=audio16k, language=language)
    inputs = inputs.to(model.device, model.dtype)  # ty: ignore[missing-union-attribute]
    out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False)  # ty: ignore[invalid-argument-type]
    parsed = processor.decode(out[:, inputs["input_ids"].shape[1] :], return_format="parsed")[0]
    return parsed["transcription"].strip(), parsed["language"] or language


ALIGN_MAX_S = 300.0  # ForcedAligner limit per call


@torch.inference_mode()
def qwen_align(
    processor: "Qwen3ASRProcessor",
    model: "Qwen3ASRForTokenClassification",
    audio16k: np.ndarray,
    transcript: str,
    language: str = "English",
) -> list[dict]:
    """Word times for `transcript` within audio16k (<= 5 min). Returns [{w, s, e}] in seconds."""
    if not transcript.strip():
        return []
    if len(audio16k) / SR_ASR > ALIGN_MAX_S:
        raise ValueError("split audio into <= 5 min windows first")
    inputs, word_lists = processor.prepare_forced_aligner_inputs(
        audio=audio16k, transcript=transcript, language=language
    )
    inputs = inputs.to(model.device, model.dtype)
    logits = model(**inputs).logits
    stamps = processor.decode_forced_alignment(
        logits=logits,
        input_ids=inputs["input_ids"],
        word_lists=word_lists,
        timestamp_token_id=model.config.timestamp_token_id,
    )[0]
    return [{"w": t["text"], "s": t["start_time"], "e": t["end_time"]} for t in stamps]


def vocal_segments(
    voc16k: np.ndarray,
    *,
    frame_s: float = 0.05,
    rel_db: float = 30.0,
    floor_db: float = -50.0,
    gap_s: float = 0.6,
    min_s: float = 0.25,
    pad_s: float = 0.15,
    max_s: float = 12.0,
) -> list[tuple[float, float]]:
    """Where the separated vocal stem sings: frame RMS above max(p95 - rel_db, floor_db), gaps
    < gap_s merged, runs < min_s dropped, padded, and split at the quietest frame so no segment
    exceeds max_s. Why: the ForcedAligner mis-times words (LIS outliers -> 0.0 s) when a window
    starts on non-vocal audio; a window starting at the singing aligns cleanly (burn: measured)."""
    hop = int(frame_s * SR_ASR)
    n = len(voc16k) // hop
    rms = np.sqrt((voc16k[: n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12)
    db = 20 * np.log10(rms)
    active = db > max(np.percentile(db, 95) - rel_db, floor_db)
    runs, i = [], 0
    while i < n:
        if active[i]:
            j = i
            while j < n and active[j]:
                j += 1
            runs.append([i, j])
            i = j
        else:
            i += 1
    merged: list[list[int]] = []
    for a, b in runs:
        if merged and (a - merged[-1][1]) * frame_s < gap_s:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    pad = int(pad_s / frame_s)
    out: list[tuple[float, float]] = []
    for a, b in merged:
        if (b - a) * frame_s < min_s:
            continue
        a, b = max(0, a - pad), min(n, b + pad)
        while (b - a) * frame_s > max_s:  # cut in the quietest 0.3 s of the window's last half
            lo, hi = a + int(max_s / 2 / frame_s), a + int(max_s / frame_s)
            smooth = np.convolve(
                db[lo:hi], np.ones(6) / 6, mode="same"
            )  # a breath, not a consonant gap
            cut = lo + int(np.argmin(smooth))
            out.append((a * frame_s, cut * frame_s))
            a = cut
        out.append((a * frame_s, b * frame_s))
    return out


@torch.inference_mode()
def qwen_transcribe_segments(
    processor: "Qwen3ASRProcessor",
    model: "Qwen3ASRForConditionalGeneration",
    audio16k: np.ndarray,
    segments: list[tuple[float, float]],
    language: str | None = None,
    batch: int = 16,
) -> list[tuple[str, str | None]]:
    """Batched Qwen3-ASR over song segments (seconds). Returns [(text, language name)] per segment.
    Decoding is CPU-bound here (~2000 kernel launches/token, 40-95 ms/token measured, GPU busy
    18 ms), so a batch of 16 short segments costs about what one does. max_new_tokens follows
    the longest clip (<= 8 tokens/s of singing + language tag) so a repetition loop cannot run
    to 512 tokens (montage: 41 s for 2 words before this cap)."""
    clips = [audio16k[int(a * SR_ASR) : int(b * SR_ASR)] for a, b in segments]
    out_texts: list[tuple[str, str | None]] = []
    for i in range(0, len(clips), batch):
        group = clips[i : i + batch]
        inputs = processor.apply_transcription_request(audio=group, language=language)
        inputs = inputs.to(model.device, model.dtype)  # ty: ignore[missing-union-attribute]
        cap = int(8 * max(len(c) for c in group) / SR_ASR) + 16
        out = model.generate(**inputs, max_new_tokens=cap, do_sample=False)  # ty: ignore[invalid-argument-type]
        for p in processor.decode(out[:, inputs["input_ids"].shape[1] :], return_format="parsed"):
            out_texts.append((p["transcription"].strip(), p["language"] or language))
    return out_texts


@torch.inference_mode()
def qwen_align_segments(
    processor: "Qwen3ASRProcessor",
    model: "Qwen3ASRForTokenClassification",
    audio16k: np.ndarray,
    segments: list[tuple[float, float]],
    texts: list[tuple[str, str | None]],
    batch: int = 16,
) -> list[dict]:
    """Batched ForcedAligner per segment; word times offset back to the song. [{w, s, e}] sorted."""
    words: list[dict] = []
    todo = [k for k, (x, _) in enumerate(texts) if processor.split_words_for_alignment(x)]
    for i in range(0, len(todo), batch):
        ks = todo[i : i + batch]
        inputs, word_lists = processor.prepare_forced_aligner_inputs(
            audio=[
                audio16k[int(segments[k][0] * SR_ASR) : int(segments[k][1] * SR_ASR)] for k in ks
            ],
            transcript=[texts[k][0] for k in ks],
            language=[texts[k][1] or "English" for k in ks],
        )
        inputs = inputs.to(model.device, model.dtype)
        logits = model(**inputs).logits
        stamps = processor.decode_forced_alignment(
            logits=logits,
            input_ids=inputs["input_ids"],
            word_lists=word_lists,
            timestamp_token_id=model.config.timestamp_token_id,
        )
        for k, st in zip(ks, stamps, strict=True):
            off = segments[k][0]
            words += [
                {
                    "w": x["text"],
                    "s": round(off + x["start_time"], 3),
                    "e": round(off + x["end_time"], 3),
                }
                for x in st
            ]
    words.sort(key=lambda w: w["s"])
    return words


# ---------------------------------------------------------------- driver


def main() -> None:
    args = sys.argv[1:]
    stages = ["sep", "whisper", "qwen"]
    if "--stages" in args:
        i = args.index("--stages")
        stages = args[i + 1].split(",")
        del args[i : i + 2]
    out = Path(args[0])
    out.mkdir(parents=True, exist_ok=True)
    songs = [Path(a) for a in args[1:]]
    stems = [s.stem for s in songs]

    def key(song: Path) -> str:  # two songs are both "music": prefix the project folder
        return song.stem if stems.count(song.stem) == 1 else f"{song.parts[-3]}_{song.stem}"

    tpath = out / "timings.json"
    timings = json.loads(tpath.read_text()) if tpath.exists() else {}
    dur = {key(s): decode(s, SR_ASR, 1).shape[1] / SR_ASR for s in songs}
    timings["durations"] = dur

    def save(song: Path, method: str, words: list[dict], seconds: float, **extra: object) -> None:
        text = " ".join(w["w"] for w in words)
        doc = {
            "song": song.name,
            "method": method,
            "seconds": round(seconds, 2),
            "n_words": len(words),
            "text": text,
            "words": words,
            **extra,
        }
        (out / f"{key(song)}.{method}.json").write_text(json.dumps(doc, indent=1))
        print(f"  {method:12s} {seconds:7.2f}s {len(words):4d} words | {text[:160]}", flush=True)
        timings.setdefault(key(song), {})[method] = round(seconds, 2)

    def voc_path(song: Path) -> Path:
        return out / f"{key(song)}.vocals.wav"

    if "sep" in stages:
        free()
        vram_reset()
        t = time.perf_counter()
        model, _cfg = load_bs_roformer(
            MODELS / "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
            MODELS / "model_bs_roformer_ep_317_sdr_12.9755.yaml",
        )
        timings["sep_load_s"] = round(time.perf_counter() - t, 2)
        print("sep load", timings["sep_load_s"], flush=True)
        amp = {"fp16": torch.float16, "bf16": torch.bfloat16, "fp32": None}[
            os.environ.get("SEP_AMP", "fp16")
        ]
        for k, song in enumerate(songs + songs[:1]):  # first song again = warm number
            mix = decode(song, SR_SEP, 2)
            vram_reset()
            t = time.perf_counter()
            voc = separate_vocals(
                model, mix, amp=amp, overlap=float(os.environ.get("SEP_OVERLAP", "2"))
            )
            torch.cuda.synchronize()
            s = time.perf_counter() - t
            tag = "sep_warm" if k == len(songs) else "sep"
            timings.setdefault(key(song), {})[tag] = round(s, 2)
            timings.setdefault(key(song), {})[tag + "_vram_gb"] = vram_peak_gb()
            if k < len(songs):
                sf.write(voc_path(song), voc.T, SR_SEP, subtype="FLOAT")
                rms_mix = float(np.sqrt((mix**2).mean()))
                rms_voc = float(np.sqrt((voc**2).mean()))
                timings[key(song)]["voc_rms_ratio"] = round(rms_voc / max(rms_mix, 1e-9), 3)
            print(
                f"sep {song.name} {s:.2f}s ({s / dur[key(song)] * 60:.2f} s/min) "
                f"peak {vram_peak_gb()} GB",
                flush=True,
            )
        del model
        free()
        tpath.write_text(json.dumps(timings, indent=1))

    if "whisper" in stages:
        free()
        vram_reset()
        t = time.perf_counter()
        wmodel, runner = load_whisper()
        timings["whisper_load_s"] = round(time.perf_counter() - t, 2)
        print("whisper load", timings["whisper_load_s"], flush=True)
        for song in songs:
            print(song.name, flush=True)
            for src, method, vad in [
                (song, "whisper_mix", True),
                (voc_path(song), "whisper_voc", True),
                (song, "whisper_mix_novad", False),
                (voc_path(song), "whisper_voc_novad", False),
            ]:
                if not src.exists():
                    continue
                audio = decode(src, SR_ASR, 1)[0]
                t = time.perf_counter()
                words, lang = whisper_words(wmodel, runner, audio, vad=vad)
                save(song, method, words, time.perf_counter() - t, language=lang)
        audio = decode(songs[0], SR_ASR, 1)[0]
        t = time.perf_counter()
        whisper_words(wmodel, runner, audio)
        timings.setdefault(key(songs[0]), {})["whisper_mix_warm"] = round(
            time.perf_counter() - t, 2
        )
        timings["whisper_vram_gb"] = vram_peak_gb()
        del runner, wmodel
        free()
        tpath.write_text(json.dumps(timings, indent=1))

    if "qwen" in stages:
        free()
        vram_reset()
        t = time.perf_counter()
        proc, model = load_qwen_asr(str(MODELS / "Qwen3-ASR-1.7B-hf"))
        timings["qwen_asr_load_s"] = round(time.perf_counter() - t, 2)
        print("qwen asr load", timings["qwen_asr_load_s"], flush=True)
        texts = {}
        for k, song in enumerate(songs + songs[:1]):
            for src, method in [(song, "qwen_mix"), (voc_path(song), "qwen_voc")]:
                if not src.exists():
                    continue
                audio = decode(src, SR_ASR, 1)[0]
                t = time.perf_counter()
                text, lang = qwen_transcribe(proc, model, audio)
                s = time.perf_counter() - t
                if k == len(songs):
                    timings.setdefault(key(song), {})[method + "_asr_warm"] = round(s, 2)
                    continue
                texts[(song, method)] = (text, lang, s, src)
                print(f"  {key(song)} {method} asr {s:.2f}s [{lang}] {text[:200]}", flush=True)
        timings["qwen_asr_vram_gb"] = vram_peak_gb()
        del model
        free()
        vram_reset()
        t = time.perf_counter()
        aproc, amodel = load_qwen_aligner(str(MODELS / "Qwen3-ForcedAligner-0.6B-hf"))
        timings["qwen_align_load_s"] = round(time.perf_counter() - t, 2)
        for (song, method), (text, lang, s_asr, src) in texts.items():
            audio = decode(src, SR_ASR, 1)[0]
            align_lang = lang if lang and lang not in ("None", "") else "English"
            t = time.perf_counter()
            try:
                words = qwen_align(aproc, amodel, audio, text, language=align_lang)
            except ValueError as exc:  # language the aligner does not support
                print("  align failed:", exc, flush=True)
                words = [{"w": w, "s": None, "e": None} for w in text.split()]
            s_al = time.perf_counter() - t
            timings.setdefault(key(song), {})[method + "_asr"] = round(s_asr, 2)
            timings[key(song)][method + "_align"] = round(s_al, 2)
            save(song, method, words, s_asr + s_al, language=lang, raw_text=text)
        timings["qwen_align_vram_gb"] = vram_peak_gb()
        del amodel
        free()
        tpath.write_text(json.dumps(timings, indent=1))

    if "wseg" in stages:  # whisper (batched) on the vocal-stem segments instead of Silero VAD
        wmodel, runner = load_whisper()
        for song in songs:
            if not voc_path(song).exists():
                continue
            voc = decode(voc_path(song), SR_ASR, 1)[0]
            clips = [{"start": a, "end": b} for a, b in vocal_segments(voc)]
            for audio, method in [(voc, "wseg_voc"), (decode(song, SR_ASR, 1)[0], "wseg_mix")]:
                t = time.perf_counter()
                if clips:
                    segments, _info = runner.transcribe(
                        audio, word_timestamps=True, clip_timestamps=clips, batch_size=8
                    )
                    words = [
                        {"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)}
                        for seg in segments
                        for w in seg.words or []
                    ]
                else:
                    words = []
                save(song, method, words, time.perf_counter() - t)
        del runner, wmodel
        free()
        tpath.write_text(json.dumps(timings, indent=1))

    if (
        "qseg" in stages
    ):  # segments from the vocal stem; ASR+align on the stem ("voc") or the mix ("mix")
        segs, audio = {}, {}
        for song in songs:
            if voc_path(song).exists():
                voc = decode(voc_path(song), SR_ASR, 1)[0]
                t = time.perf_counter()
                segs[key(song)] = vocal_segments(voc)
                timings.setdefault(key(song), {})["segment_s"] = round(time.perf_counter() - t, 3)
                audio[(key(song), "qseg_voc")] = voc
                mix = decode(song, SR_ASR, 1)[0]
                audio[(key(song), "qseg_mix")] = mix
                if os.environ.get("QFIX"):  # no separation: segments from the mix's own energy
                    audio[(key(song), "qfix_mix")] = mix
                    segs[(key(song), "qfix_mix")] = vocal_segments(mix)
                print(
                    f"  {key(song)} {len(segs[key(song)])} vocal segments, "
                    f"{sum(b - a for a, b in segs[key(song)]):.1f} s",
                    flush=True,
                )
        free()
        vram_reset()
        proc, model = load_qwen_asr(str(MODELS / "Qwen3-ASR-1.7B-hf"))
        texts = {}
        for (k, method), a in [*audio.items(), (next(iter(audio)), audio[next(iter(audio))])]:
            t = time.perf_counter()
            res = qwen_transcribe_segments(proc, model, a, segs.get((k, method), segs[k]))
            s = time.perf_counter() - t
            if (k, method) in texts:  # the repeat of the first item = warm number
                timings[k][method + "_asr_warm"] = round(s, 2)
                continue
            texts[(k, method)] = (res, s)
        timings["qseg_asr_vram_gb"] = vram_peak_gb()
        del model
        free()
        vram_reset()
        aproc, amodel = load_qwen_aligner(str(MODELS / "Qwen3-ForcedAligner-0.6B-hf"))
        for (k, method), (res, s_asr) in texts.items():
            t = time.perf_counter()
            sg = segs.get((k, method), segs[k])
            words = qwen_align_segments(aproc, amodel, audio[(k, method)], sg, res)
            s_al = time.perf_counter() - t
            song = next(x for x in songs if key(x) == k)
            timings[k][method + "_asr"] = round(s_asr, 2)
            timings[k][method + "_align"] = round(s_al, 2)
            save(
                song,
                method,
                words,
                s_asr + s_al,
                segments=sg,
                raw_text=" | ".join(x for x, _ in res),
            )
        timings["qseg_align_vram_gb"] = vram_peak_gb()
        del amodel
        free()

    tpath.write_text(json.dumps(timings, indent=1))
    print(json.dumps(timings, indent=1))


if __name__ == "__main__":
    main()
