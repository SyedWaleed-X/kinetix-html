"""Spike (D1 "steal this look"): what a reference clip's style measures as, per clip.

For each clip: median shot length (s, from the cached analysis), luma spread (p90 - p10 of
luma, 0..1), mean chroma (|rgb - luma| averaged, 0..1), fine noise (std of the frame minus
its 3x3 blur over flat mid-tones, 0..1), all from 12 frames at full resolution. What it
found: grain does not survive an export (0.12 of grain read 0.0013 -> 0.0023), so
kinetix.style leaves grain out.

    uv run python bench/style_spike.py <clip or export> [...]
"""

import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from kinetix import api, media

FRAMES = 12


def frames_of(src: Path) -> np.ndarray:
    """FRAMES frames at FULL resolution from the source itself: the proxy's downscale and
    re-encode average fine grain away (an export with grain 0.04 read 0.002 on it)."""
    v = media.probe(src).video
    if v is None:
        raise SystemExit(f"{src} has no video")
    picks = sorted({round(i * (v.frames - 1) / (FRAMES - 1)) for i in range(FRAMES)})
    select = "+".join(rf"eq(n\,{n})" for n in picks)
    cmd = ["ffmpeg", "-v", "error", "-i", str(src), "-vf", f"select='{select}'"]
    cmd += ["-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, v.height, v.width, 3).astype(np.float32) / 255


def measure(src: Path) -> dict[str, float]:
    shots = api.analyze(str(src)).shots
    v = media.probe(src).video
    if v is None:
        raise SystemExit(f"{src} has no video")
    fps = v.fps_num / v.fps_den
    lengths = [(s.end - s.start) / fps for s in shots]
    tiles = frames_of(src)
    luma = tiles @ np.array([0.0722, 0.7152, 0.2126], dtype=np.float32)  # BGR weights
    chroma = np.abs(tiles - luma[..., None]).mean()
    noise = []
    for frame in luma:
        smooth = cv2.blur(frame, (3, 3))
        flat = cv2.blur(
            np.abs(cv2.Laplacian(cv2.GaussianBlur(frame, (5, 5), 0), cv2.CV_32F)), (9, 9)
        )
        mid = (frame > 0.25) & (frame < 0.75) & (flat < np.percentile(flat, 30))
        if mid.sum() > 500:
            noise.append(float((frame - smooth)[mid].std()))
    return {
        "shots": len(lengths),
        "median_shot_s": round(float(np.median(lengths)), 2),
        "spread": round(float(np.percentile(luma, 90) - np.percentile(luma, 10)), 3),
        "chroma": round(float(chroma), 4),
        "noise": round(float(np.median(noise)), 4) if noise else -1,
    }


def main() -> None:
    for arg in sys.argv[1:]:
        started = time.perf_counter()
        found = measure(Path(arg))
        print(f"{Path(arg).name:22s} {found}  ({time.perf_counter() - started:.2f} s)")


if __name__ == "__main__":
    main()
