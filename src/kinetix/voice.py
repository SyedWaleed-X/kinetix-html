"""Voice-over synthesised offline (ADR-126): Kokoro-82M (Apache-2.0 weights, ~0.2 s per 7 s of
speech warm on an RTX 3060, ~1 GB VRAM), for edits that need a narrator and have none: an
explainer, an ad, a promo. The model predicts every phoneme's duration, so each word's start and
end come out of synthesis itself (no ASR guess): captions sit on the syllable by construction.

A script is lines: each line is one breath, spoken whole, with `gap` seconds of silence after
it (a blank line adds another gap). Each line's audio is trimmed to its speech plus a short
breath, so `lines` gives the edit exact cut points. Output: 48 kHz stereo WAV (a mono first
track would make the whole export mono, SKILL 6.12) and frame-free word times in seconds.
Cached by (script, voice, speed, gap): a second call is free.
"""

from __future__ import annotations

import gc
import json
import math
import re
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from kinetix import cache
from kinetix.errors import KinetixError

VOICE_VERSION = 2  # part of the cache key: bump when synthesis or trimming changes
RATE = 48_000
MODEL_RATE = 24_000
REPO = "hexgrad/Kokoro-82M"
LEAD_S, TAIL_S = 0.05, 0.14  # kept around each line's speech: a breath in, the decay out
PEAK = 0.79  # -2 dBFS, like sfx/music: under the mix's limiter
# name -> what it sounds like (Kokoro's best-graded voices; the agent picks by character)
VOICES = {
    "af_heart": "warm American woman, intimate (the best overall)",
    "af_bella": "bright American woman, energetic: ads, promos",
    "am_michael": "calm American man, trustworthy: explainers",
    "am_fenrir": "deep American man, weighty: trailers, hype",
    "bm_george": "British man, documentary narrator",
    "bf_emma": "British woman, crisp and composed",
}
FIX = "voices: " + ", ".join(VOICES) + "; speed 0.7-1.4; one spoken line per text line"
PUNCT = re.compile(r"^[^\w$£€%]+$")


@dataclass(frozen=True, slots=True)
class Line:
    text: str
    start_s: float  # where the line's first word starts in the WAV
    end_s: float  # where its last word ends


@dataclass(frozen=True, slots=True)
class Spoken:
    wav: Path
    words: list[tuple[str, float, float]]  # (text with its punctuation, start s, end s)
    lines: list[Line]
    length_s: float


def script_lines(text: str) -> list[str | None]:
    """The script as spoken lines; None is a blank line (an extra pause). Never empty. A text
    that is the path of an existing .txt file is that file's script."""
    if text.strip().lower().endswith(".txt") and "\n" not in text and Path(text.strip()).is_file():
        text = Path(text.strip()).read_text(encoding="utf-8")
    rows = [row.strip() for row in text.replace("\r\n", "\n").split("\n")]
    while rows and not rows[0]:
        rows.pop(0)
    while rows and not rows[-1]:
        rows.pop()
    if not rows:
        raise KinetixError("voice: the script is empty", fix="text='First line.\\nSecond line.'")
    return [row or None for row in rows]


def attach_punctuation(tokens: list[tuple[str, float, float]]) -> list[tuple[str, float, float]]:
    """Kokoro times punctuation as its own token: glue it onto the word before it, so a word
    reads "hole." the way whisper's captions do, and a caption never shows a lone comma."""
    words: list[tuple[str, float, float]] = []
    for text, a, b in tokens:
        if PUNCT.match(text) and words:
            last = words[-1]
            words[-1] = (last[0] + text, last[1], last[2])
        elif not PUNCT.match(text):
            words.append((text, a, b))
    return words


def _resample(mono: np.ndarray) -> np.ndarray:
    """24 kHz -> 48 kHz, exactly 2x, by polyphase filtering (no aliasing, no drift)."""
    from scipy.signal import resample_poly

    return resample_poly(mono.astype(np.float64), RATE // MODEL_RATE, 1)


def assemble(
    spoken: list[tuple[np.ndarray, list[tuple[str, float, float]]] | None], gap: float
) -> tuple[np.ndarray, list[tuple[str, float, float]], list[tuple[float, float]]]:
    """Lay the lines end to end at RATE: each line trimmed to [first word - LEAD, last word +
    TAIL] of its own audio, then `gap` s of silence (a None line is one more gap). Returns the
    mono signal, every word in WAV seconds, and each spoken line's (start, end) in WAV seconds.
    Pure: the known-answer test feeds it synthetic lines."""
    parts: list[np.ndarray] = []
    words: list[tuple[str, float, float]] = []
    spans: list[tuple[float, float]] = []
    at = 0  # samples written so far
    for line in spoken:
        if line is None:
            parts.append(np.zeros(round(gap * RATE)))
            at += parts[-1].size
            continue
        audio, timed = line
        if not timed:
            raise KinetixError("voice: a line produced no words", fix=FIX)
        first, last = timed[0][1], timed[-1][2]
        lo = max(0, math.floor((first - LEAD_S) * RATE))
        hi = min(audio.size, math.ceil((last + TAIL_S) * RATE))
        offset = at / RATE - lo / RATE  # WAV seconds = line seconds + offset
        words += [(t, round(a + offset, 3), round(b + offset, 3)) for t, a, b in timed]
        spans.append((round(first + offset, 3), round(last + offset, 3)))
        parts.append(audio[lo:hi])
        at += hi - lo
        parts.append(np.zeros(round(gap * RATE)))
        at += parts[-1].size
    return np.concatenate(parts), words, spans


def _write_wav(path: Path, mono: np.ndarray) -> None:
    peak = float(np.max(np.abs(mono))) or 1.0
    pcm = np.clip(mono * (PEAK / peak), -1.0, 1.0)
    frames = (np.repeat(pcm[:, None], 2, axis=1) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(frames.tobytes())


Timed = list[tuple[str, float, float]]


def _synthesize(
    rows: list[str | None], voice: str, speed: float
) -> list[tuple[np.ndarray, Timed] | None]:
    """Each spoken row through Kokoro: (24 kHz audio, its words in row seconds) or None."""
    import logging
    import os
    import warnings

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    warnings.filterwarnings("ignore", module=r"torch|huggingface_hub|kokoro")
    logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
    import torch
    from kokoro import KPipeline

    device = "cuda" if torch.cuda.is_available() else "cpu"
    pipeline = KPipeline(lang_code=voice[0], repo_id=REPO, device=device)
    try:
        spoken = []
        for row in rows:
            if row is None:
                spoken.append(None)
                continue
            chunks: list[np.ndarray] = []
            tokens: list[tuple[str, float, float]] = []
            offset = 0.0
            # split_pattern=None: a row is one breath; Kokoro still splits past ~510 phonemes
            for result in pipeline(row, voice=voice, speed=speed, split_pattern=None):
                if result.audio is None:  # Kokoro yields None for a chunk it could not phonemise
                    raise KinetixError(f"voice: Kokoro could not speak part of {row!r}", fix=FIX)
                audio = result.audio.cpu().numpy()
                for token in result.tokens or []:
                    if token.start_ts is not None and token.end_ts is not None:
                        a, b = offset + token.start_ts, offset + token.end_ts
                        tokens.append((token.text, a, b))
                offset += audio.size / MODEL_RATE
                chunks.append(audio)
            if not chunks:
                raise KinetixError(f"voice: Kokoro spoke nothing for {row!r}", fix=FIX)
            joined = _resample(np.concatenate(chunks))
            spoken.append((joined, attach_punctuation(tokens)))
        return spoken
    finally:
        del pipeline
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def speak(text: str, voice: str = "af_heart", speed: float = 1.0, gap: float = 0.3) -> Spoken:
    """The script spoken: a cached 48 kHz stereo WAV plus its words and lines in seconds."""
    if voice not in VOICES:
        raise KinetixError(f"voice: unknown voice {voice!r}", fix=FIX)
    if not 0.5 <= speed <= 2.0 or not 0.0 <= gap <= 3.0:
        raise KinetixError("voice: speed 0.5-2.0, gap 0-3 s", fix=FIX)
    rows = script_lines(text)
    key = cache.key_of("voice", VOICE_VERSION, REPO, voice, speed, gap, rows)
    wav = cache.entry("voice", key, ".wav")
    meta = cache.entry("voice", key, ".json")
    if not (wav.is_file() and meta.is_file()):
        try:
            spoken = _synthesize(rows, voice, speed)
        except ImportError as exc:
            raise KinetixError(f"voice: Kokoro is not installed ({exc.name})",
                               fix="uv sync --extra voice") from exc  # fmt: skip
        mono, words, spans = assemble(spoken, gap)
        texts = [row for row in rows if row is not None]
        record = {
            "words": words,
            "lines": [[t, a, b] for t, (a, b) in zip(texts, spans, strict=True)],
            "length_s": round(mono.size / RATE, 3),
        }
        with cache.atomic_output(wav) as tmp:
            _write_wav(tmp, mono)
        with cache.atomic_output(meta) as tmp:
            tmp.write_text(json.dumps(record), "utf-8")
    record = json.loads(meta.read_text("utf-8"))
    return Spoken(
        wav=wav,
        words=[(t, a, b) for t, a, b in record["words"]],
        lines=[Line(t, a, b) for t, a, b in record["lines"]],
        length_s=record["length_s"],
    )
