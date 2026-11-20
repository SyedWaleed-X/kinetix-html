"""Spike (D1): does cutting into a track mid-waveform click, and does a 10 ms fade fix it?

A 0.5-amplitude 440 Hz sine is cut in at a phase where it is far from zero (from=0.0123 s)
and cut out the same way (length 0.75 s). The sine's own steepest step between samples is
2*pi*440/48000*0.5 = 0.029; a cut that jumps further is a click. Reports the largest step
within 3 ms of the in and out points of the mix, before and after the current code.

    uv run python bench/click_spike.py
"""

import tempfile
import wave
from pathlib import Path

import numpy as np

from kinetix import export
from kinetix.proc import require, run_bytes

RATE = 48000
SLOPE = 2 * np.pi * 440 / RATE * 0.5


def sine(path: Path, seconds: float = 3.0) -> None:
    t = np.arange(round(seconds * RATE)) / RATE
    pcm = (0.5 * np.sin(2 * np.pi * 440 * t) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(pcm.tobytes())


def steps(m4a: Path) -> tuple[float, float, float]:
    ffmpeg = require("ffmpeg", fix="install ffmpeg")
    raw = run_bytes(
        [ffmpeg, "-v", "error", "-i", str(m4a), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]
    )
    x = np.frombuffer(raw, np.float32).astype(np.float64)
    d = np.abs(np.diff(x))
    edge = lambda t: float(d[int((t - 0.003) * RATE) : int((t + 0.003) * RATE)].max())  # noqa: E731
    return edge(0.5), edge(1.25), float(d[int(0.7 * RATE) : int(1.1 * RATE)].max())


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        sine(folder / "tone.wav")
        edit = folder / "edit.html"
        edit.write_text("<!doctype html>", encoding="utf-8")
        track = {"src": "tone.wav", "at": 30, "gain": 1, "from": 0.0123, "length": 45}
        mix = export._audio_track(edit, [track], {"fps": [60, 1], "frames": 120})
        cut_in, cut_out, inside = steps(mix)
        print(f"sine's own max step {SLOPE:.4f}; mix inside {inside:.4f}")
        print(
            f"step at the cut in {cut_in:.4f} ({cut_in / SLOPE:.1f}x),",
            f"out {cut_out:.4f} ({cut_out / SLOPE:.1f}x)",
        )


if __name__ == "__main__":
    main()
