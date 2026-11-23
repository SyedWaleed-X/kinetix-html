"""Tempo spike (V1.1 #3): librosa's beat_track vs a grid fit over tempo-ratio candidates.

The ears called a 168 BPM drum and bass track 112 (3:2) and scored a 93 BPM phonk track's
pulse 0.53, so the lint skipped rhythm on both. BeatScope (studied 2026-11-23) folds tempo
into 80-160 and never tries 3:2, so it would fail the same way; its useful ideas are band
flux and cosine-normalised support. This spike measures, per track: the tempo each method
picks, how long it takes, and the pulse the lint would see (taste.pulse on 60 fps frames).

    uv run python bench/tempo_spike.py [track ...]
"""

import sys
import time
from fractions import Fraction
from pathlib import Path

import librosa
import numpy as np

from kinetix import ears, taste

WORK = Path(__file__).resolve().parents[2] / "kinetix-work"
TRACKS = {  # path -> tempo an editor counted (BPM)
    WORK / "monsters/edit/assets/openverse/audio-fb84076f-09f8-4826-9d2e-ba34ef96808e.mp3": 168.0,
    WORK / "ae_showcase/assets/burn.mp3": 93.0,
    WORK / "demon-slayer/clips/music.mp3": 99.0,
    WORK / "wolf-demo/clips/music.mp3": 0.0,  # 0: no count, regression check only
    Path(__file__).resolve().parents[1] / "examples/montage/clips/music.m4a": 0.0,
}
SR, HOP = ears.SAMPLE_RATE, 256
FPS = 60.0
RATIOS = (1.0, 2.0, 0.5, 1.5, 2 / 3, 4 / 3, 0.75)
LO, HI = 60.0, 200.0


def bands(y: np.ndarray) -> dict[str, np.ndarray]:
    """Log spectral flux per band (BeatScope's split: kick / snare+body / hats)."""
    spec = np.abs(librosa.stft(y, n_fft=2048, hop_length=HOP))
    freqs = librosa.fft_frequencies(sr=SR, n_fft=2048)
    out = {}
    for name, (lo, hi) in {"low": (20, 180), "mid": (180, 4000), "high": (4000, 11025)}.items():
        rows = np.log1p(spec[(freqs >= lo) & (freqs < hi)])
        flux = np.maximum(0.0, np.diff(rows, axis=1, prepend=rows[:, :1])).mean(axis=0)
        out[name] = flux / (np.percentile(flux, 99) + 1e-9)
    out["all"] = out["low"] + out["mid"] + out["high"]
    return out


def grid_support(env: np.ndarray, bpm: float) -> float:
    """How much more onset energy sits on the best-phased beat grid (and its half-beats
    are excluded) than on average: mean(env at grid) / mean(env), max over phase.
    Chance = 1.0 at any tempo, so a denser grid gains nothing by being dense."""
    period = 60.0 / bpm * SR / HOP  # envelope frames per beat
    n = env.size
    best = 0.0
    smooth = np.maximum.reduce([np.roll(env, s) for s in (-1, 0, 1)])  # +-12 ms slack
    mean = smooth.mean() + 1e-9
    for phase in np.arange(0.0, period, 0.5):
        idx = np.rint(np.arange(phase, n - 1, period)).astype(int)
        best = max(best, float(smooth[idx].mean() / mean))
    return best


def fit_tempo(y: np.ndarray, start: float, env: dict[str, np.ndarray]) -> tuple[float, dict]:
    """Candidates = the tracker's tempo x RATIOS within LO..HI; score = grid support on the
    summed envelope and on the mid (snare) band; a log-Gaussian prior around 120 breaks ties
    between a tempo and its double (the double's grid holds every beat of the slower one)."""
    cands = sorted({round(start * r, 2) for r in RATIOS if LO <= start * r <= HI})
    scores = {}
    for bpm in cands:
        s_all, s_mid = grid_support(env["all"], bpm), grid_support(env["mid"], bpm)
        prior = np.exp(-0.5 * (np.log2(bpm / 120.0) / 0.9) ** 2)
        scores[bpm] = (s_all + s_mid) * (0.75 + 0.25 * prior)
    return max(scores, key=scores.__getitem__), scores


def lint_pulse(y: np.ndarray, beats_s: np.ndarray) -> float:
    onsets = librosa.onset.onset_detect(y=y, sr=SR, units="time")
    to = lambda t: [round(v * FPS) for v in t]  # noqa: E731
    return taste.pulse(to(onsets), sorted(set(to(beats_s))), FPS)


def main(paths: list[Path]) -> None:
    for path in paths:
        truth = TRACKS.get(path, 0.0)
        y = ears.decode_mono(path)
        t0 = time.perf_counter()
        tempo, beats = librosa.beat.beat_track(y=y, sr=SR, units="time")
        base = float(np.atleast_1d(tempo)[0])
        t_base = time.perf_counter() - t0
        t0 = time.perf_counter()
        env = bands(y)
        perc = librosa.effects.percussive(y, margin=2.0)
        t_hpss = time.perf_counter() - t0
        t0 = time.perf_counter()
        bpm, scores = fit_tempo(y, base, env)
        _, fit_beats = librosa.beat.beat_track(y=y, sr=SR, units="time", bpm=bpm, tightness=400)
        t_fit = time.perf_counter() - t0
        _, perc_beats = librosa.beat.beat_track(y=perc, sr=SR, units="time", bpm=bpm, tightness=400)
        print(f"\n{path.name[:40]}  {y.size / SR:.0f} s  truth {truth or '?'}")
        print(f"  librosa  {base:6.1f} BPM  {t_base:5.2f} s  pulse {lint_pulse(y, beats):.2f}")
        print(
            f"  grid fit {bpm:6.1f} BPM  {t_fit:5.2f} s (+bands/hpss {t_hpss:.2f} s)"
            f"  pulse {lint_pulse(y, fit_beats):.2f}  on percussive beats "
            f"{lint_pulse(perc, perc_beats):.2f}"
        )
        print("  scores " + "  ".join(f"{b:.1f}:{s:.2f}" for b, s in sorted(scores.items())))
        for name in ("low", "mid", "high"):
            row = {b: grid_support(env[name], b) for b in sorted(scores)}
            print(f"  {name:4} " + "  ".join(f"{b:.1f}:{s:.2f}" for b, s in row.items()))
    _ = Fraction


if __name__ == "__main__":
    main([Path(p) for p in sys.argv[1:]] or [p for p in TRACKS if p.exists()])
