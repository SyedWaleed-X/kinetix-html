"""Spike: the motion pass over an all-intra proxy, split into byte-range chunks decoded in
parallel (threads drive ffmpeg processes; numpy/cv2 release the GIL).

    uv run python bench/eyes_parallel_spike.py <proxy.h264> [workers ...]

Each chunk decodes one extra leading frame so the motion value at its first frame is exact;
the joined curve must equal the single-stream curve bit for bit.
"""

import itertools
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

W, H = 160, 90


def chunk_motion(proxy: Path, offsets: list[int], size: int, a: int, b: int) -> list[float]:
    import subprocess

    first = max(0, a - 1)
    with proxy.open("rb") as handle:
        handle.seek(offsets[first])
        data = handle.read((offsets[b] if b < len(offsets) else size) - offsets[first])
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0"]
    cmd += ["-vf", f"scale={W}:{H}:flags=area,format=gray", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, input=data, capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, H, W)
    out = [] if a > 0 else [0.0]
    for i in range(1, len(frames)):
        out.append(float(cv2.absdiff(frames[i], frames[i - 1]).mean()) / 255.0)
    return out


def main() -> None:
    proxy = Path(sys.argv[1])
    offsets = json.loads(proxy.with_suffix(".idx.json").read_text())
    size = proxy.stat().st_size
    n = len(offsets)
    reference = None
    for workers in [int(w) for w in sys.argv[2:]] or [1, 2, 4, 6, 8]:
        chunks = max(workers * 4, 1)  # several chunks per worker: even load, bounded RAM
        bounds = np.linspace(0, n, chunks + 1).astype(int)
        t = time.perf_counter()
        with ThreadPoolExecutor(workers) as pool:
            parts = pool.map(
                lambda ab: chunk_motion(proxy, offsets, size, int(ab[0]), int(ab[1])),
                itertools.pairwise(bounds),
            )
            motion = [m for part in parts for m in part]
        dt = time.perf_counter() - t
        reference = reference or motion
        same = motion == reference
        rate = n / dt
        print(f"{workers} workers: {rate:6.0f} fps ({dt:.1f} s), {len(motion)} values, same={same}")


if __name__ == "__main__":
    main()
