"""Beat This! (CPJKU, ISMIR 2024, MIT) vs our grid fit (ADR-086) on the hard tracks.

    uv run --with beat-this --with einops --with soxr --with rotary-embedding-torch \
        python bench/beat_this_spike.py
Per track: tempo (median beat interval), downbeats, time (cold = incl. model load), and the
lint's pulse on beats from each (accent onsets, taste.pulse)."""

import time
from fractions import Fraction
from pathlib import Path

import numpy as np
import soxr
from beat_this.inference import Audio2Beats  # ty: ignore[import-not-found, unused-ignore-comment]

from kinetix import ears, taste

WORK = Path(__file__).resolve().parents[2] / "kinetix-work"
TRACKS = {
    WORK / "monsters/edit/assets/openverse/audio-fb84076f-09f8-4826-9d2e-ba34ef96808e.mp3": 168,
    WORK / "ae_showcase/assets/burn.mp3": 93,
    WORK / "ae_showcase/out.mp4": 93,
    WORK / "demon-slayer/clips/music.mp3": 99,
    Path(__file__).resolve().parents[1] / "examples/montage/clips/music.m4a": 0,
    Path(__file__).resolve().parents[1] / "examples/captions/clips/talk.mp4": -1,
}
FPS = 60

t0 = time.perf_counter()
CKPT = Path.home() / ".cache/torch/hub/checkpoints/beat_this-final0.ckpt"  # fetched by beat_this
model = Audio2Beats(checkpoint_path=str(CKPT), device="cuda", dbn=False)
print(f"model load {time.perf_counter() - t0:.2f} s")
for path, truth in TRACKS.items():
    y = ears.decode_mono(path)  # 22050 Hz mono
    frames = int(y.size / ears.SAMPLE_RATE * FPS)
    ours = ears.listen(path, Fraction(FPS), frames)
    t0 = time.perf_counter()
    sig = soxr.resample(y, ears.SAMPLE_RATE, 22050)
    beats, downs = model(sig, 22050)
    took = time.perf_counter() - t0
    bpm = 60 / float(np.median(np.diff(beats))) if len(beats) > 2 else 0.0
    bf = sorted({round(b * FPS) for b in beats})
    print(
        f"{path.name[:26]:26} truth {truth:4}  ours {ours.tempo_bpm:6.1f} pulse "
        f"{taste.pulse(ours.accent_frames, ours.beat_frames, FPS):.2f} | beat_this {bpm:6.1f} "
        f"pulse {taste.pulse(ours.accent_frames, bf, FPS):.2f} beats {len(beats)} "
        f"downbeats {len(downs)} ({took:.2f} s)"
    )
