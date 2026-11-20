"""C2 spike: is each synthesised effect < 100 ms to make, and shaped as its name says?

Run: `uv run python bench/sfx_spike.py`. For every kind at its default length: synthesis
time (median of 3), and the envelope (RMS per tenth: where the energy sits) and spectral
centroid of the first and last third (does a riser climb, a sub fall). JSON out.
"""

from __future__ import annotations

import json
import statistics
import time

import numpy as np

from kinetix import sfx


def centroid(x: np.ndarray) -> float:
    spectrum = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    freqs = np.fft.rfftfreq(len(x), 1 / sfx.RATE)
    return float((spectrum * freqs).sum() / max(spectrum.sum(), 1e-12))


def main() -> None:
    rows = {}
    for kind, seconds in sfx.DEFAULT_SECONDS.items():
        spec = sfx.parse(f"sfx:{kind}?seconds={seconds}&seed=1")
        times = []
        for _ in range(3):
            t0 = time.perf_counter()
            audio = sfx.synth(spec)
            times.append((time.perf_counter() - t0) * 1e3)
        mono = audio.mean(axis=0)
        tenths = np.array_split(mono, 10)
        third = len(mono) // 3
        rows[kind] = {
            "ms": round(statistics.median(times), 1),
            "rms_by_tenth": [round(float(np.sqrt((p**2).mean())), 3) for p in tenths],
            "centroid_first_last_hz": [
                round(centroid(part)) for part in (mono[:third], mono[-third:])
            ],
            "left_right_first_tenth": [
                round(float(np.abs(side[: len(side) // 10]).mean()), 3) for side in audio
            ],
        }
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
