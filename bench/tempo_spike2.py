"""Tempo spike v2: pick the tempo whose beat grid best matches the onsets (F-measure),
per 8 s window so a drifting tempo still fits; pulse weighted by onset strength.
uv run python bench/tempo_spike2.py"""

import sys
import time
from pathlib import Path

import librosa
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from tempo_spike import RATIOS, SR, TRACKS, lint_pulse

from kinetix import ears

TRACKS = {**TRACKS, Path(__file__).resolve().parents[1] / "examples/captions/clips/talk.mp4": -1.0}
TOL = 0.035
WIN, STEP = 8.0, 4.0


def onsets(y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    env = librosa.onset.onset_strength(y=y, sr=SR)
    frames = librosa.onset.onset_detect(onset_envelope=env, sr=SR)
    return librosa.frames_to_time(frames, sr=SR), env[frames]


def window_f(t: np.ndarray, w: np.ndarray, period: float) -> float:
    """Best F over phase between a grid of `period` and onsets t (weights w) in one window."""
    if t.size < 4:
        return 0.0
    phases = np.arange(0.0, period, 0.005)
    d = (t[None, :] - phases[:, None]) % period
    near = np.minimum(d, period - d) < TOL  # phases x onsets
    recall = (near * w).sum(axis=1) / w.sum()
    lo, hi = t[0], t[-1]
    best = 0.0
    for k in np.argsort(-recall)[:6]:  # precision only for the best-recall phases
        grid = np.arange(lo + ((phases[k] - lo) % period), hi + 1e-9, period)
        if grid.size == 0:
            continue
        j = np.clip(np.searchsorted(t, grid), 1, t.size - 1)
        gap = np.minimum(np.abs(t[j] - grid), np.abs(t[j - 1] - grid))
        precision = float((gap < TOL).mean())
        r = float(recall[k])
        if precision + r:
            best = max(best, 2 * precision * r / (precision + r))
    return best


def fit(t: np.ndarray, w: np.ndarray, base: float) -> tuple[float, dict[float, float]]:
    cands = sorted({round(base * r, 2) for r in RATIOS if 60 <= base * r <= 200})
    end = t[-1] if t.size else 0.0
    starts = np.arange(0.0, max(end - WIN, 0.0) + 1e-9, STEP)
    scores = {}
    for bpm in cands:
        fs = []
        for s in starts:
            m = (t >= s) & (t < s + WIN)
            fs.append(window_f(t[m], w[m], 60.0 / bpm))
        scores[bpm] = float(np.median(fs)) if fs else 0.0
    return max(scores, key=scores.__getitem__), scores


def weighted_pulse(t: np.ndarray, w: np.ndarray, beats: np.ndarray) -> float:
    """Share of onset STRENGTH on beats + half-beats (taste.pulse counts onsets equally)."""
    if beats.size < 8:
        return 0.0
    grid = np.sort(np.concatenate([beats, (beats[1:] + beats[:-1]) / 2]))
    m = (t >= beats[0] - TOL) & (t <= beats[-1] + TOL)
    t, w = t[m], w[m]
    j = np.clip(np.searchsorted(grid, t), 1, grid.size - 1)
    gap = np.minimum(np.abs(grid[j] - t), np.abs(grid[j - 1] - t))
    return float((w * (gap < TOL)).sum() / max(w.sum(), 1e-9))


for path in [p for p in TRACKS if p.exists()]:
    y = ears.decode_mono(path)
    tempo, beats = librosa.beat.beat_track(y=y, sr=SR, units="time")
    base = float(np.atleast_1d(tempo)[0])
    t0 = time.perf_counter()
    t, w = onsets(y)
    bpm, scores = fit(t, w, base)
    _, fb = librosa.beat.beat_track(y=y, sr=SR, units="time", bpm=bpm, tightness=400)
    took = time.perf_counter() - t0
    print(f"\n{path.name[:30]} truth {TRACKS[path]} librosa {base:.1f} -> {bpm:.1f} ({took:.2f} s)")
    print("  F " + "  ".join(f"{b:.1f}:{s:.3f}" for b, s in sorted(scores.items())))
    print(
        f"  pulse (lint, counts): librosa {lint_pulse(y, beats):.2f}  fit {lint_pulse(y, fb):.2f}"
        f"   weighted: librosa {weighted_pulse(t, w, beats):.2f}"
        f"  fit {weighted_pulse(t, w, fb):.2f}"
    )
