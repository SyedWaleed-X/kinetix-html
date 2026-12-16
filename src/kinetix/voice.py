"""Voice-over synthesised offline (ADR-126): Kokoro-82M (Apache-2.0 weights, ~0.2 s per 7 s of
speech warm on an RTX 3060, ~1 GB VRAM), for edits that need a narrator and have none: an
explainer, an ad, a promo. The model predicts every phoneme's duration, so each word's start and
end come out of synthesis itself (no ASR guess): captions sit on the syllable by construction.

A script is lines: each line is one breath, spoken whole, with `gap` seconds of silence after
it (a blank line adds another gap). A line that begins "@7.2 " has its first word at 7.2 s
instead, so one script carries a whole film's narration on its pictures. Each line's audio is
trimmed to its speech plus a short breath, so `lines` gives the edit exact cut points. Output:
48 kHz stereo WAV (a mono first
track would make the whole export mono, SKILL 6.12) and frame-free word times in seconds.
Cached by (script, voice, speed, gap): a second call is free.
"""

from __future__ import annotations

import gc
import json
import math
import re
import time
import wave
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from itertools import zip_longest
from pathlib import Path

import numpy as np

from kinetix import cache, captions
from kinetix.errors import KinetixError

TAKE_VERSION = 1  # bump when a line's own audio changes (model, resampling)
VOICE_VERSION = 4  # part of the cache key: bump when synthesis or trimming changes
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
PLACED = re.compile(r"@(\d+(?:\.\d+)?)\s+(.+)")  # "@7.2 Now, squeeze the Earth."


type Timed = list[tuple[str, float, float]]  # (word, start s, end s)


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


def placed(row: str) -> tuple[float | None, str]:
    """(the second its first word is wanted at, the words); None: it follows the line before."""
    found = PLACED.fullmatch(row)
    return (float(found[1]), found[2]) if found else (None, row)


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
    spoken: list[tuple[np.ndarray, Timed] | None],
    gap: float,
    starts: Sequence[float | None] = (),
) -> tuple[np.ndarray, Timed, list[tuple[float, float]]]:
    """Lay the lines out at RATE: each trimmed to [first word - LEAD, last word + TAIL] of its own
    audio, `gap` s after the one before (a None line is one more gap), or with its first word at
    ``starts[i]`` s. Returns the mono signal, every word in WAV seconds, and each spoken line's
    (start, end). Pure: the known-answer test feeds it synthetic lines."""
    clips: list[tuple[int, np.ndarray]] = []  # (first sample, audio)
    words: Timed = []
    spans: list[tuple[float, float]] = []
    step = round(gap * RATE)
    end, pause = 0, 0  # the last line's end and the silence owed after it, in samples
    late: list[str] = []  # every line that cannot start in time, so one retry fixes them all
    for line, wanted in zip_longest(spoken, starts):
        if line is None:
            pause += step
            continue
        audio, timed = line
        if not timed:
            raise KinetixError("voice: a line produced no words", fix=FIX)
        first, last = timed[0][1], timed[-1][2]
        lo = max(0, math.floor((first - LEAD_S) * RATE))
        hi = min(audio.size, math.ceil((last + TAIL_S) * RATE))
        begin = end + pause
        if wanted is not None:
            begin = max(0, round((wanted - first) * RATE) + lo)
            if begin < end:
                until = f"{end / RATE:.2f} s"
                free = math.ceil((end / RATE + LEAD_S) * 10) / 10
                late.append(f"the line before @{wanted:g} speaks until {until}: @{free:g} is free")
                begin = end
        offset = (begin - lo) / RATE  # WAV seconds = line seconds + offset
        words += [(t, round(a + offset, 3), round(b + offset, 3)) for t, a, b in timed]
        spans.append((round(first + offset, 3), round(last + offset, 3)))
        clips.append((begin, audio[lo:hi]))
        end, pause = begin + hi - lo, step
    if late:
        raise KinetixError("voice: " + "; ".join(late), fix="move those lines or shorten them")
    mono = np.zeros(end + pause)
    for begin, clip in clips:
        mono[begin : begin + clip.size] = clip
    return mono, words, spans


def _write_wav(path: Path, mono: np.ndarray) -> None:
    peak = float(np.max(np.abs(mono))) or 1.0
    pcm = np.clip(mono * (PEAK / peak), -1.0, 1.0)
    frames = (np.repeat(pcm[:, None], 2, axis=1) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(frames.tobytes())


def _take(row: str, voice: str, speed: float) -> Path:
    """Where one line's audio and words are kept: a changed line must not re-speak the others."""
    return cache.entry("voice", cache.key_of("line", TAKE_VERSION, REPO, voice, speed, row), ".npz")


def _record(rows: list[str], voice: str, speed: float) -> None:
    """Speak each row through Kokoro into its `_take`: 48 kHz audio and its words in row seconds."""
    import logging
    import os
    import warnings

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_VERBOSITY", "error")
    warnings.filterwarnings("ignore", module=r"torch|huggingface_hub|kokoro")
    for noisy in ("huggingface_hub", "torch.distributed"):
        logging.getLogger(noisy).setLevel(logging.ERROR)
    import torch
    from kokoro import KPipeline

    device = "cuda" if torch.cuda.is_available() else "cpu"
    pipeline = KPipeline(lang_code=voice[0], repo_id=REPO, device=device)
    try:
        for row in rows:
            chunks: list[np.ndarray] = []
            tokens: Timed = []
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
            joined = _resample(np.concatenate(chunks)).astype(np.float32)
            words = json.dumps(attach_punctuation(tokens))
            with cache.atomic_output(_take(row, voice, speed)) as tmp, tmp.open("wb") as file:
                np.savez(file, audio=joined, words=np.array(words))
    finally:
        del pipeline
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def _spoken(
    rows: list[str | None], voice: str, speed: float
) -> list[tuple[np.ndarray, Timed] | None]:
    """Every row's audio and words (None: a pause); the model loads only for lines never spoken."""
    said = list(dict.fromkeys(row for row in rows if row))
    if new := [row for row in said if not _take(row, voice, speed).is_file()]:
        _record(new, voice, speed)

    def take(row: str) -> tuple[np.ndarray, Timed]:
        with np.load(_take(row, voice, speed)) as kept:
            words = [(t, a, b) for t, a, b in json.loads(str(kept["words"]))]
            return kept["audio"].astype(np.float64), words

    return [take(row) if row else None for row in rows]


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
            spoken = _spoken([row and placed(row)[1] for row in rows], voice, speed)
        except ImportError as exc:
            raise KinetixError(f"voice: Kokoro is not installed ({exc.name})",
                               fix="uv sync --extra voice") from exc  # fmt: skip
        marked = [placed(row) if row else (None, "") for row in rows]
        mono, words, spans = assemble(spoken, gap, [start for start, _ in marked])
        texts = [said for _, said in marked if said]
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


@dataclass(frozen=True, slots=True)
class Voice:
    path: str  # the WAV (48 kHz stereo): k.audio('vo.wav', { at })
    captions: str  # its words in captions.json form (seconds from the WAV's start)
    length_s: float
    lines: list[Line]  # each script line's first-word start / last-word end, WAV s
    notes: list[str]
    seconds: float


def voice(
    text: str, out: str, voice: str = "af_heart", speed: float = 1.0, gap: float = 0.3,
    max_chars: int = 32,
) -> Voice:  # fmt: skip
    """See `api.voice`."""
    started = time.perf_counter()
    spoken = speak(text, voice=voice, speed=speed, gap=gap)
    found = captions.phrases_of(spoken.words, max_chars)
    target = Path(out)
    if target.suffix.lower() != ".wav":
        raise KinetixError(
            f"voice: out must be a .wav path, not {out!r}", fix="out='my-edit/vo.wav'"
        )
    path = cache.copied(str(spoken.wav), out)
    side = target.with_suffix(".captions.json")
    with cache.atomic_output(side) as tmp:
        tmp.write_text(json.dumps([asdict(p) for p in found], separators=(",", ":")), "utf-8")
    speaking = sum(line.end_s - line.start_s for line in spoken.lines)  # placed lines leave gaps
    count = len(spoken.words)
    pace = f"{count / max(speaking, 1e-6):.1f} words/s; 2.5-3.2 reads best"
    notes = [f"{count} words in {speaking:.1f} s of speech ({pace})"]
    return Voice(
        path=path,
        captions=str(side.resolve()),
        length_s=spoken.length_s,
        lines=spoken.lines,
        notes=notes,
        seconds=round(time.perf_counter() - started, 3),
    )
