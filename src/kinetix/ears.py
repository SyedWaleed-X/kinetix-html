"""Ears: what happens in the sound. Tempo, beats, onsets, per-frame energy, drops, words.

Everything is reported on the video's frame grid (integer frames), because that is the
unit the timeline cuts in. Needs the optional `audio` tier; callers check `available()`.
"""

from __future__ import annotations

import gc
import importlib
import importlib.util
import sys
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from fractions import Fraction
from importlib.metadata import version
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from kinetix import cache, vendor
from kinetix.errors import KinetixError
from kinetix.media import ffmpeg
from kinetix.peaks import spaced_top
from kinetix.proc import run_bytes, try_lock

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
    # The stronger half of the onsets (kicks, snares, hits): what the lint's pulse reads.
    # Measured (ADR-086): speech 0.65, a 168 BPM DnB export 0.82 on these; on all onsets
    # 0.64 vs 0.78, too close to call.
    accent_frames: list[int]
    drop_frames: list[int]  # frames where energy jumps: where the big hits belong
    firm_drop_frames: list[int]  # drop_frames clearly above the threshold (see DROP_MARGIN)
    soft_drop_frames: list[int]  # anything that may be a drop, uncapped up to 4x MAX_DROPS
    energy: list[float]  # per video frame, RMS normalised to 0..1
    # Beat This! (ADR-124): where the beats came from, its downbeats, and whether it heard an
    # even pulse (music) at all. "librosa" when beat_this is not installed (the old grid).
    downbeat_frames: list[int] = field(default_factory=list)
    beat_source: str = "librosa"
    steady: bool | None = None  # None: not judged by Beat This! (fall back to taste.pulse)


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


# Beat This! (MIT, final0 weights, no madmom DBN) is the beat truth (ADR-118, ADR-124). Its
# drops: a downbeat where the sub band (20-120 Hz) over the next 0.5 s is this many times the
# 2 s before it, at this share of the clip's loudest sub. Measured on two exports: the true
# drops at ratio 5.0 and 4.0 (level 0.78, 0.76); the next downbeat 2.3 (0.62); librosa's
# energy drops were 0.8 s and 0.7 s early on both.
SUB_BAND_HZ = (20.0, 120.0)
SUB_RISE_FIRM, SUB_RISE_SOFT, SUB_LEVEL = 3.0, 2.0, 0.3
# An even pulse: the median beat interval deviates from itself by at most this share (music
# measured 0.0-0.09; a TTS voice gets no beats at all).
STEADY_MAD = 0.15
_BEAT_THIS: list[Any] = []  # the loaded tracker, once per process (load 0.5-4.5 s, infer < 1 s)


def beat_this_available() -> bool:
    return importlib.util.find_spec("beat_this") is not None


def _track(samples: Samples) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
    """Beat This! beats and downbeats (seconds) of mono samples at SAMPLE_RATE."""
    if not _BEAT_THIS:
        torch: Any = importlib.import_module("torch")
        inference: Any = importlib.import_module("beat_this.inference")
        device = "cuda" if torch.cuda.is_available() else "cpu"
        _BEAT_THIS.append(inference.Audio2Beats(checkpoint_path="final0", device=device, dbn=False))
    beats, downs = _BEAT_THIS[0](samples, SAMPLE_RATE)
    return np.asarray(beats, dtype=np.float64), np.asarray(downs, dtype=np.float64)


def sub_drops(
    samples: Samples, downbeats: npt.NDArray[np.float64]
) -> tuple[list[float], list[float]]:
    """(firm, soft) drop times: downbeats where the sub band enters (see SUB_RISE_*)."""
    librosa = _librosa()
    hop = 220
    spec = np.abs(librosa.stft(samples, n_fft=2048, hop_length=hop))
    freqs = librosa.fft_frequencies(sr=SAMPLE_RATE, n_fft=2048)
    sub = spec[(freqs >= SUB_BAND_HZ[0]) & (freqs <= SUB_BAND_HZ[1])].sum(axis=0)
    if sub.size == 0 or float(sub.max()) <= 0.0:
        return [], []
    rate = SAMPLE_RATE / hop

    def mean(a: float, b: float) -> float:
        i, j = int(max(a, 0.0) * rate), int(b * rate)
        return float(sub[i:j].mean()) if j > i else 0.0

    firm: list[float] = []
    soft: list[float] = []
    for d in (float(x) for x in downbeats):
        if d < 0.6:  # no "before" to rise from
            continue
        after, before = mean(d, d + 0.5), mean(d - 2.0, d - 0.1)
        level, rise = after / float(sub.max()), after / (before + 1e-9)
        # A drop STAYS: the 2 s after it hold at least half the rise. A lone kick on a sparse
        # bar's downbeat rose 3x for 0.5 s every bar (a lo-fi cue had five "drops").
        held = mean(d, d + 2.0) / (before + 1e-9)
        if level < SUB_LEVEL or held < 0.5 * rise:
            continue
        for found, need in ((firm, SUB_RISE_FIRM), (soft, SUB_RISE_SOFT)):
            if rise >= need and (not found or d - found[-1] >= DROP_SPACING_S):
                found.append(d)
    return firm[:MAX_DROPS], soft[: 4 * MAX_DROPS]


def steady_pulse(beats: npt.NDArray[np.float64]) -> bool:
    """Music: enough beats, evenly spaced (robust to a gap: median absolute deviation)."""
    if len(beats) < 4:
        return False
    ibi = np.diff(beats)
    med = float(np.median(ibi))
    return med > 0 and float(np.median(np.abs(ibi - med))) / med <= STEADY_MAD


# Sections: where the song changes gear. Bars of one section play at about one level; a change of
# SECTION_STEP (share of the song's loud level) between the SECTION_BARS bars before and after a
# downbeat starts a new one.
SECTION_BARS = 2
SECTION_STEP = 0.18


@dataclass(frozen=True, slots=True)
class Section:
    start_s: float  # a downbeat (the first starts at 0)
    end_s: float
    bars: int
    level: float  # mean energy, 0..1 of the song's loudest section: plan the edit's energy on it


def sections(downbeats_s: list[float], energy: list[float], hz: float) -> list[Section]:
    """The song as bars grouped into sections by level (intro, build, drop, break), from its
    downbeats and its energy curve (`hz` values a second). Pure. One section when it never
    changes gear; [] without two downbeats."""
    if len(downbeats_s) < 2 or not energy:
        return []
    curve = np.asarray(energy, dtype=np.float64)
    edges = [*downbeats_s, len(curve) / hz]
    bars = [
        float(curve[round(a * hz) : max(round(a * hz) + 1, round(b * hz))].mean())
        for a, b in pairwise(edges)
        if round(a * hz) < len(curve)
    ]
    loud = float(np.percentile(bars, 90)) or 1.0
    level = np.asarray(bars) / loud
    step = np.zeros(len(level))
    for i in range(1, len(level)):
        before = level[max(0, i - SECTION_BARS) : i].mean()
        step[i] = abs(level[i : i + SECTION_BARS].mean() - before)
    starts = [0]
    for i in range(1, len(level)):
        # a peak of the step curve: the downbeat where the change is sharpest, not its neighbours
        near = step[max(1, i - SECTION_BARS + 1) : i + SECTION_BARS]
        if step[i] >= SECTION_STEP and step[i] == near.max() and i - starts[-1] >= SECTION_BARS:
            starts.append(i)
    means = [float(level[a:b].mean()) for a, b in pairwise([*starts, len(level)])]
    top = max(means) or 1.0
    return [
        Section(
            start_s=0.0 if a == 0 else round(edges[a], 3),
            end_s=round(edges[min(b, len(edges) - 1)], 3),
            bars=b - a,
            level=round(mean / top, 2),
        )
        for (a, b), mean in zip(pairwise([*starts, len(level)]), means, strict=True)
    ]


def available() -> bool:
    return importlib.util.find_spec("librosa") is not None


def decode_mono(src: Path, rate: int = SAMPLE_RATE) -> Samples:
    cmd = ffmpeg("-i", str(src), "-vn", "-ac", "1")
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


# Tempo by grid fit (ADR-086). librosa's tracker called a 168 BPM drum and bass track 112
# (3:2) and the lint skipped its rhythm. Candidates are the tracker's tempo times these
# ratios; each is scored by how well a beat grid of that period matches the onsets
# (F-measure of grid points vs onsets, best phase, per window so drifting live tempo still
# fits; median over windows). Measured (bench/tempo_spike2.py): 168.5 F 0.635 vs 112.3
# 0.497. BeatScope folds tempo into 80-160 and never tries 3:2, so it fails the same way.
TEMPO_RATIOS = (1.0, 2.0, 0.5, 1.5, 2 / 3, 4 / 3, 0.75)
TEMPO_RANGE = (60.0, 200.0)  # BPM; drum and bass runs to ~175
GRID_TOL_S = 0.035  # an onset this close to a grid point is on it (taste.pulse uses 35 ms)
GRID_WINDOW_S, GRID_STEP_S = 8.0, 4.0
# Double or half the tempo is a counting choice, not an error: hats on the 8ths make the
# double grid score as well (99 BPM: 0.638 vs 0.626; a 93 BPM phonk track: 0.526 vs 0.427
# from its 186 BPM hat layer). The tracker's octave stays unless another wins by this much
# (drum and bass: 168.5 F 0.635 vs 84.3 0.430 = +48 %).
OCTAVE_MARGIN = 1.25
# Leaving the tracker's tempo for another ratio (3:2, 4:3) takes a clear win: the
# ae_showcase export (music + sfx + a splice) scored 4:3 at 0.375 vs the right 92 BPM at
# 0.357 (+5 %); the drum and bass fix is +28 %.
SWITCH_MARGIN = 1.15
PHASE_STEP_S = 0.005


def _grid_f(
    times: npt.NDArray[np.float64], weights: npt.NDArray[np.float64], period: float
) -> float:
    """Best F-measure over phase between a beat grid of ``period`` s and onsets in one window:
    recall = onset strength on the grid, precision = grid points with an onset."""
    if times.size < 4:
        return 0.0
    phases = np.arange(0.0, period, PHASE_STEP_S)
    offset = (times[None, :] - phases[:, None]) % period
    near = np.minimum(offset, period - offset) < GRID_TOL_S  # phases x onsets
    recall = (near * weights).sum(axis=1) / weights.sum()
    first, last = float(times[0]), float(times[-1])
    best = 0.0
    for k in np.argsort(-recall)[:6]:  # precision needs a search: only the likeliest phases
        grid = np.arange(first + (phases[k] - first) % period, last + 1e-9, period)
        if grid.size == 0:
            continue
        j = np.clip(np.searchsorted(times, grid), 1, times.size - 1)
        gap = np.minimum(np.abs(times[j] - grid), np.abs(times[j - 1] - grid))
        precision, r = float((gap < GRID_TOL_S).mean()), float(recall[k])
        if precision + r > 0:
            best = max(best, 2 * precision * r / (precision + r))
    return best


def grid_tempo(
    times: npt.NDArray[np.float64], weights: npt.NDArray[np.float64], start_bpm: float
) -> tuple[float, dict[float, float]]:
    """(tempo BPM, F per candidate) for onsets at ``times`` s with strengths ``weights``,
    starting from a tracker's ``start_bpm``. See TEMPO_RATIOS and OCTAVE_MARGIN."""
    lo, hi = TEMPO_RANGE
    candidates = sorted(
        {round(start_bpm * r, 2) for r in TEMPO_RATIOS if lo <= start_bpm * r <= hi}
    )
    if not candidates or times.size < 8:
        return start_bpm, {}
    starts = np.arange(0.0, max(float(times[-1]) - GRID_WINDOW_S, 0.0) + 1e-9, GRID_STEP_S)
    windows = [(times >= s) & (times < s + GRID_WINDOW_S) for s in starts]
    scores = {
        bpm: float(np.median([_grid_f(times[m], weights[m], 60.0 / bpm) for m in windows]))
        for bpm in candidates
    }
    best = max(scores, key=scores.__getitem__)
    tracker = min(scores, key=lambda b: abs(b - start_bpm))

    def family(of: float) -> list[float]:  # of's octaves: x2, /2
        return [b for b in scores if abs(np.log2(b / of) - round(np.log2(b / of))) < 0.02]

    if best not in family(tracker):
        if scores[best] >= SWITCH_MARGIN * scores[tracker]:
            return best, scores  # a 3:2-type fix: the tracker's octave says nothing here
        best = max(family(tracker), key=scores.__getitem__)
    # The tracker's own count stays unless its double or half clears it by OCTAVE_MARGIN.
    return (best if scores[best] >= OCTAVE_MARGIN * scores[tracker] else tracker), scores


def _to_frames(times_s: npt.ArrayLike, fps: Fraction, frames: int) -> list[int]:
    indices = np.rint(np.asarray(times_s, dtype=np.float64) * float(fps)).astype(np.int64)
    return sorted({int(i) for i in indices if 0 <= i < frames})


def _tracked(librosa: Any, samples: Samples) -> tuple[Any, Any, float, Any]:  # noqa: ANN401
    """librosa's onsets (s), how strong each is, the tempo, and the beats on it (s)."""
    strength = librosa.onset.onset_strength(y=samples, sr=SAMPLE_RATE)
    peaks = librosa.onset.onset_detect(onset_envelope=strength, sr=SAMPLE_RATE)
    onsets = librosa.frames_to_time(peaks, sr=SAMPLE_RATE)
    # The tracker's own envelope is the median across bands (what beat_track(y=) builds):
    # tracking on the mean one moved a 93 BPM track to 96.9.
    pulse = librosa.onset.onset_strength(y=samples, sr=SAMPLE_RATE, aggregate=np.median)
    tracked, _ = librosa.beat.beat_track(onset_envelope=pulse, sr=SAMPLE_RATE)
    weights = strength[peaks].astype(np.float64)
    tempo, _ = grid_tempo(onsets, weights, float(np.atleast_1d(tracked)[0]))
    # Beats on the chosen tempo, held tight to it (librosa's default tightness 100 let the
    # grid wander after fills: pulse 0.89 -> 0.98 on the 99 BPM track, 0.34 -> 0.82 on DnB).
    _, beats = librosa.beat.beat_track(
        onset_envelope=pulse, sr=SAMPLE_RATE, bpm=tempo, tightness=400, units="time"
    )
    return onsets, weights, tempo, beats


def _librosa() -> Any:  # noqa: ANN401 (a module)
    """librosa, its numba functions compiled once for this install, by one process.

    numba saves what it compiles for the next process, and two processes saving at once leave a
    file that crashes Python on every later run: four first uses in parallel broke a fresh
    install 3 times of 3 (2026-12-18), and an agent's first calls are parallel. So the first
    process to come compiles everything `_tracked` needs while the others wait."""
    versions = [version(name) for name in ("librosa", "numba", "numpy")]
    home = cache.folder("numba") / cache.key_of("numba", sys.prefix, versions)
    numba: Any = importlib.import_module("numba")
    numba.config.CACHE_DIR = str(home)  # read as librosa is first imported
    librosa: Any = importlib.import_module("librosa")
    ready = home / "ready"
    if not ready.is_file():
        home.mkdir(exist_ok=True)
        with (home / "lock").open("a+b") as held:
            while not try_lock(held.fileno()):
                time.sleep(0.05)
            if not ready.is_file():
                clicks = np.zeros(8 * SAMPLE_RATE, np.float32)
                clicks[:: SAMPLE_RATE // 2] = 1.0
                _tracked(librosa, clicks)
                ready.touch()
    return librosa


def listen(src: Path, fps: Fraction, frames: int) -> Ears:
    """Beat/onset/energy analysis of ``src`` on the video frame grid."""
    if not available():
        raise KinetixError("audio tier is not installed", fix=AUDIO_FIX)
    samples = decode_mono(src)
    if samples.size == 0:
        raise KinetixError(f"{src.name}: audio stream decoded to zero samples")
    onsets, weights, tempo, beats = _tracked(_librosa(), samples)
    energy = frame_energy(samples, fps, frames)
    coarse = frame_energy(samples, DROP_GRID, max(1, round(samples.size / SAMPLE_RATE * DROP_GRID)))

    def on_grid(found: list[tuple[int, float]]) -> list[int]:
        return sorted({min(round(d / DROP_GRID * fps), frames - 1) for d, _ in found})

    drops = find_drops(coarse, DROP_GRID)
    firm = [(d, r) for d, r in drops if r >= DROP_MIN_RISE + DROP_MARGIN]
    soft = find_drops(coarse, DROP_GRID, DROP_MIN_RISE - DROP_MARGIN, 4 * MAX_DROPS)
    heard = Ears(
        tempo_bpm=round(float(np.atleast_1d(tempo)[0]), 2),
        beat_frames=_to_frames(beats, fps, frames),
        onset_frames=_to_frames(onsets, fps, frames),
        accent_frames=_to_frames(
            onsets[weights >= np.median(weights)] if weights.size else [], fps, frames
        ),
        drop_frames=on_grid(drops),
        firm_drop_frames=on_grid(firm),
        soft_drop_frames=on_grid(soft),
        energy=[round(float(value), 4) for value in energy],
    )
    if not beat_this_available():
        return heard
    bt, db = _track(samples)
    if not steady_pulse(bt):
        # Beat This! is trained on recorded music: on a bare click track it finds 0-3 beats
        # (measured: the suite's fixtures), on speech none. Then librosa's grid stands and
        # review falls back to its onset test, exactly as before ADR-124.
        return heard
    period = float(np.median(np.diff(bt))) if len(bt) > 2 else 0.0
    firm_s, soft_s = sub_drops(samples, db)
    # Drops: the sub-band entries; the energy ones stay acceptable cut points (soft).
    soft_all = sorted({*_to_frames(soft_s, fps, frames), *on_grid(soft)})
    return replace(
        heard,
        tempo_bpm=round(60.0 / period, 2) if period > 0 else heard.tempo_bpm,
        beat_frames=_to_frames(bt, fps, frames),
        downbeat_frames=_to_frames(db, fps, frames),
        drop_frames=_to_frames(firm_s, fps, frames),
        firm_drop_frames=_to_frames(firm_s, fps, frames),
        soft_drop_frames=soft_all,
        beat_source="beat_this",
        steady=True,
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
