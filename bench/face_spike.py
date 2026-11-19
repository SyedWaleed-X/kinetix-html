"""Spike: faces (YuNet) on our footage. Boxes drawn on a sheet to judge by eye; speed measured.

Run: uv run python bench/face_spike.py <clip> [<clip> ...]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np

from kinetix import api
from kinetix import faces as faces_pass

GREEN = (0, 255, 0)


def main(clips: list[str]) -> None:
    tiles = []
    for src in clips:
        info = api.probe(src)
        n = info.video.frames if info.video else 0
        for frame in (round(n * f) for f in (0.1, 0.35, 0.6, 0.85)):
            image = cv2.imread(api.inspect_frames(src, str(frame)).path)
            if image is None:
                raise SystemExit(f"cannot read frame {frame} of {src}")
            h, w = image.shape[:2]
            started = time.perf_counter()
            found = faces_pass.detect(image)
            ms = (time.perf_counter() - started) * 1000
            for f in found:
                x, y = int(f.x * w), int(f.y * h)
                cv2.rectangle(image, (x, y), (x + int(f.w * w), y + int(f.h * h)), GREEN, 3)
                cv2.putText(image, f"{f.score:.2f}", (x, y - 6), 0, 0.8, GREEN, 2)
            print(f"{Path(src).name} {w}x{h} frame {frame}: {len(found)} faces in {ms:.1f} ms")
            tiles.append(cv2.resize(image, (480, round(480 * h / w))))
    height = max(t.shape[0] for t in tiles)
    pad = cv2.BORDER_CONSTANT
    padded = [cv2.copyMakeBorder(t, 0, height - t.shape[0], 0, 0, pad) for t in tiles]
    rows = [np.hstack(padded[i : i + 4]) for i in range(0, len(padded), 4)]
    width = max(r.shape[1] for r in rows)
    rows = [cv2.copyMakeBorder(r, 0, 0, 0, width - r.shape[1], pad) for r in rows]
    out = Path(".kinetix-cache") / "face_spike.png"
    cv2.imwrite(str(out), np.vstack(rows))
    print(out.resolve())


if __name__ == "__main__":
    main(sys.argv[1:])
