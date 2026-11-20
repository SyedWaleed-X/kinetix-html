"""Ears: what happens in the sound. Tempo, beats, onsets, per-frame energy, drops, words.

Everything is reported on the video's frame grid (integer frames), because that is the
unit the timeline cuts in. Needs the optional `audio` tier; callers check `available()`.
"""

from __future__ import annotations

import gc
import importlib
import importlib.util
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from kinetix import vendor
from kinetix.errors import KinetixError
from kinetix.media import FFMPEG_FIX
from kinetix.peaks import spaced_top
from kinetix.proc import require, run_bytes

AUDIO_FIX = "uv sync --extra audio"
SAMPLE_RATE = 22050  # librosa's native analysis rate; beat tracking gains nothing above it
# faster-whisper takes a bare sample array and assumes 16 kHz. Fed 22050 Hz samples, every
# word time came out 1.378x late (a 12.4 s clip had words ending at 15.9 s).
WHISPER_RATE = 16000
DROP_WINDOW_S = 0.5  # energy is compared across windows this long either side of a frame
DROP_MIN_RISE = 0.2  # of full-scale energy; smaller rises are phrasing, not a drop
# Hysteresis around DROP_MIN_RISE, for judging an edit against its own export: a song whose
# rises all sit near the threshold (one measured: 18 candidates at 0.204-0.236) flipped
# drops in and out between the source music and the export's re-encoded audio, which differ
# by <= 0.002 (measured). Firm drops (>= MIN + MARGIN) must be hit; a cut on any soft drop
# (>= MIN - MARGIN, past the count cap too) is on the grid. Margin = 5x that noise.
DROP_MARGIN = 0.01
ENERGY_TOP = 99  # percentile of frame RMS that maps to 1.0 (see frame_energy)
DROP_SPACING_S = 1.0
# Drops are found on this fixed grid, then mapped to the caller's. Energy is normalised to
# its peak, and a finer grid has sharper peaks: the same song analysed per 10 ms window or
# per 42 ms video frame would otherwise disagree about its drops.
DROP_GRID = Fraction(20)
MAX_DROPS = 16
# Tried in order. CTranslate2 needs CUDA 12 cuBLAS, which torch (cu130 here) does not
# provide: on Windows it comes from the pinned runtime `cuda12_cublas` (ADR-045). A GPU
# failure is an expected, reported fallback rather than an error.
WHISPER_DEVICES: tuple[tuple[str, str], ...] = (("cuda", "float16"), ("cpu", "int8"))
WHISPER_BATCH = 8  # 16 measured no faster

Samples = npt.NDArray[np.float32]


@dataclass(frozen=True, slots=True)
class Ears:
    tempo_bpm: float
    beat_frames: list[int]
    onset_frames: list[int]
    drop_frames: list[int]  # frames where energy jumps: where the big hits belong
    firm_drop_frames: list[int]  # drop_frames clearly above the threshold (see DROP_MARGIN)
    soft_drop_frames: list[int]  # anything that may be a drop, uncapped up to 4x MAX_DROPS
    energy: list[float]  # per video frame, RMS normalised to 0..1


@dataclass(frozen=True, slots=True)
class Word:
    start_frame: int
    end_frame: int
    text: str


@dataclass(frozen=True, slots=True)
class Transcript:
    words: list[Word]
    language: str
    device: str
    note: str  # why a device fallback happened; empty when the first choice worked


def available() -> bool:
    return importlib.util.find_spec("librosa") is not None


def decode_mono(src: Path, rate: int = SAMPLE_RATE) -> Samples:
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1"]
    raw = run_bytes([*cmd, "-ar", str(rate), "-f", "f32le", "-"])
    return np.frombuffer(raw, dtype=np.float32)


def frame_energy(samples: Samples, fps: Fraction, frames: int) -> npt.NDArray[np.float64]:
    """RMS per video frame, normalised to 0..1 by its ENERGY_TOP percentile (clipped).

    Samples-per-frame is not an integer (22050 / 23.976), so frame edges are computed
    exactly and each frame's sum comes from one prefix-sum subtraction: O(n), no drift.
    """
    prefix = np.concatenate(([0.0], np.cumsum(samples.astype(np.float64) ** 2)))
    edges = np.minimum(np.rint(np.arange(frames + 1) * SAMPLE_RATE / float(fps)), samples.size)
    edges = edges.astype(np.int64)
    counts = np.maximum(edges[1:] - edges[:-1], 1)
    rms = np.sqrt((prefix[edges[1:]] - prefix[edges[:-1]]) / counts)
    # Not by the single loudest frame: one short loud hit (a sound effect on the big drop)
    # then rescaled the whole song and every other drop's rise fell under DROP_MIN_RISE
    # (C2: 11 firm drops heard -> 2 with an impact + sub on one drop). By the 99th
    # percentile the music alone, the export without effects and the export with them gave
    # the same 16 drops (bench note in ADR-064).
    top = float(np.percentile(rms, ENERGY_TOP)) if rms.size else 0.0
    return np.minimum(rms / top, 1.0) if top > 0 else rms


def find_drops(
    energy: npt.NDArray[np.float64],
    fps: Fraction,
    min_rise: float = DROP_MIN_RISE,
    limit: int = MAX_DROPS,
) -> list[tuple[int, float]]:
    """(frame, rise) where average energy after is much higher than before: the 'drop'.
    The ``limit`` strongest, at least DROP_SPACING_S apart, sorted by frame."""
    window = max(1, round(fps * DROP_WINDOW_S))
    if energy.size < 2 * window + 1:
        return []
    prefix = np.concatenate(([0.0], np.cumsum(energy)))
    centre = np.arange(window, energy.size - window)
    after = (prefix[centre + window] - prefix[centre]) / window
    before = (prefix[centre] - prefix[centre - window]) / window
    rise = after - before
    candidates = [int(centre[i]) for i in np.flatnonzero(rise > min_rise)]
    spacing = max(1, round(fps * DROP_SPACING_S))
    chosen = spaced_top(candidates, lambda f: float(rise[f - window]), spacing=spacing, limit=limit)
    return [(f, float(rise[f - window])) for f in chosen]


def _to_frames(times_s: npt.ArrayLike, fps: Fraction, frames: int) -> list[int]:
    indices = np.rint(np.asarray(times_s, dtype=np.float64) * float(fps)).astype(np.int64)
    return sorted({int(i) for i in indices if 0 <= i < frames})


def listen(src: Path, fps: Fraction, frames: int) -> Ears:
    """Beat/onset/energy analysis of ``src`` on the video frame grid."""
    if not available():
        raise KinetixError("audio tier is not installed", fix=AUDIO_FIX)
    librosa: Any = importlib.import_module("librosa")
    samples = decode_mono(src)
    if samples.size == 0:
        raise KinetixError(f"{src.name}: audio stream decoded to zero samples")
    tempo, beats = librosa.beat.beat_track(y=samples, sr=SAMPLE_RATE, units="time")
    onsets = librosa.onset.onset_detect(y=samples, sr=SAMPLE_RATE, units="time")
    energy = frame_energy(samples, fps, frames)
    coarse = frame_energy(samples, DROP_GRID, max(1, round(samples.size / SAMPLE_RATE * DROP_GRID)))

    def on_grid(found: list[tuple[int, float]]) -> list[int]:
        return sorted({min(round(d / DROP_GRID * fps), frames - 1) for d, _ in found})

    drops = find_drops(coarse, DROP_GRID)
    firm = [(d, r) for d, r in drops if r >= DROP_MIN_RISE + DROP_MARGIN]
    soft = find_drops(coarse, DROP_GRID, DROP_MIN_RISE - DROP_MARGIN, 4 * MAX_DROPS)
    return Ears(
        tempo_bpm=round(float(np.atleast_1d(tempo)[0]), 2),
        beat_frames=_to_frames(beats, fps, frames),
        onset_frames=_to_frames(onsets, fps, frames),
        drop_frames=on_grid(drops),
        firm_drop_frames=on_grid(firm),
        soft_drop_frames=on_grid(soft),
        energy=[round(float(value), 4) for value in energy],
    )


def whisper_off_gpu() -> str:
    """Why whisper would run on the CPU here ("" = it runs on CUDA). CUDA needs a device
    and, on Windows, the pinned CUDA 12 cuBLAS (ADR-045). Cheap: no model is loaded."""
    if importlib.util.find_spec("ctranslate2") is None:
        return "the audio tier is not installed"
    import ctranslate2

    if ctranslate2.get_cuda_device_count() == 0:
        return "no CUDA device seen"
    return vendor.load_runtime("cuda12_cublas")


# Inside whisper_loaded(): device -> (model, runner), kept between transcriptions.
_KEPT: dict[str, tuple[Any, Any]] = {}
_KEEPING: list[bool] = []


@contextmanager
def whisper_loaded() -> Generator[None]:
    """Keep the whisper model loaded for every transcription inside the block, and free it
    on exit (one CUDA model at a time still holds outside it). A draft transcribes each
    clip that has sound: loading the model per clip cost ~2.5 s each (measured)."""
    _KEEPING.append(True)
    try:
        yield
    finally:
        _KEEPING.pop()
        if not _KEEPING:
            _KEPT.clear()
            gc.collect()


def transcribe(src: Path, fps: Fraction, *, model_name: str = "small") -> Transcript:
    """Word-level transcript on the frame grid. The model is unloaded before returning,
    unless inside whisper_loaded()."""
    if importlib.util.find_spec("faster_whisper") is None:
        raise KinetixError("audio tier is not installed", fix=AUDIO_FIX)
    whisper: Any = importlib.import_module("faster_whisper")
    samples = decode_mono(src, WHISPER_RATE)
    failures: list[str] = []
    for device, compute_type in WHISPER_DEVICES:
        missing = vendor.load_runtime("cuda12_cublas") if device == "cuda" else ""
        if missing:
            failures.append(f"{device}: {missing}")
            continue
        try:
            if device in _KEPT:
                model, runner = _KEPT[device]
            else:
                model = whisper.WhisperModel(model_name, device=device, compute_type=compute_type)
                # On CUDA, batch the VAD chunks: 10 min of speech 141 -> 6.7 s, same words (the
                # sequential run misheard more), word starts p95 94 vs 65 ms (ADR-045).
                runner = (
                    whisper.BatchedInferencePipeline(model=model) if device == "cuda" else model
                )
                if _KEEPING:
                    _KEPT[device] = (model, runner)
            extra = {"batch_size": WHISPER_BATCH} if device == "cuda" else {}
            segments, info = runner.transcribe(
                samples, word_timestamps=True, vad_filter=True, **extra
            )
            words = [
                Word(round(word.start * fps), round(word.end * fps), str(word.word).strip())
                for segment in segments  # a lazy generator: decoding happens in this loop
                for word in segment.words or []
            ]
        except (RuntimeError, ValueError, OSError) as exc:
            failures.append(f"{device}: {str(exc).splitlines()[0][:120]}")
            continue
        del model, runner
        if not _KEEPING:
            gc.collect()
        return Transcript(words, str(info.language), device, "; ".join(failures))
    raise KinetixError(f"whisper failed on every device: {'; '.join(failures)}", fix=AUDIO_FIX)
