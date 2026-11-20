"""Spike (D1 reframe without faces, ADR-068 Revisit): which signal finds a still subject?

On a clip with no faces, three horizontal subject positions per frame, each drawn as a 9:16
window on sampled frames (bench/media/reframe/<clip>-faceless.png) with its cost:
  motion (blue)  the shipped fallback: centroid of frame differences on the motion thumb
  mass   (green) centroid of pixels far from the frame's border colours (the background)
  depth  (red)   centroid of the nearest 15 % of pixels in the cached depth pass

    uv run python bench/faceless_spike.py bench/media/a9/clips2/wolf.mp4
"""

import sys
import time
from pathlib import Path

import cv2
import numpy as np

from kinetix import api, media, reframe
from kinetix.eyes import gray_frames
from kinetix.proxy import build_proxy

WINDOW = 9 / 16 * 9 / 16
COLOURS = {"motion": (255, 120, 0), "mass": (0, 200, 0), "depth": (0, 0, 255)}


def column_centroid(weights: np.ndarray) -> float | None:
    column = weights.sum(axis=0)
    total = float(column.sum())
    return float((column * np.arange(column.size)).sum() / total / column.size) if total else None


def depth_path(depth_video: Path) -> list[float | None]:
    out = []
    for frame in gray_frames(depth_video):
        f = frame.astype(np.float32)
        out.append(column_centroid((f >= np.percentile(f, 85)).astype(np.float32)))
    return out


def filled(path: list[float | None]) -> np.ndarray:
    last, out = 0.5, []
    for x in path:
        last = x if x is not None else last
        out.append(last)
    return np.asarray(out)


def main() -> None:
    video = Path(sys.argv[1])
    info = media.probe(video)
    thumb = Path(build_proxy(info).thumb)
    paths, cost = {}, {}
    started = time.perf_counter()
    mass, motion = reframe.thumb_centres(thumb)  # one decode: shipped mass + motion
    paths["motion"], paths["mass"] = filled(motion), filled(mass)
    cost["motion"] = cost["mass"] = time.perf_counter() - started
    started = time.perf_counter()
    made = api.depth_pass(str(video))
    paths["depth"] = filled(depth_path(Path(made.path)))
    cost["depth"] = time.perf_counter() - started
    n = min(len(p) for p in paths.values())
    capture = cv2.VideoCapture(str(video))
    tiles = []
    for index in np.linspace(0, n - 1, 8).astype(int):
        capture.set(cv2.CAP_PROP_POS_FRAMES, int(index))
        ok, image = capture.read()
        if not ok:
            continue
        image = cv2.resize(image, (480, 270))
        for name, path in paths.items():
            left = int((min(max(path[index], WINDOW / 2), 1 - WINDOW / 2) - WINDOW / 2) * 480)
            cv2.rectangle(image, (left, 2), (left + int(WINDOW * 480), 267), COLOURS[name], 2)
        cv2.putText(image, str(index), (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 255), 2)
        tiles.append(image)
    out = Path(__file__).parent / "media" / "reframe" / f"{video.stem}-faceless.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), np.vstack([np.hstack(tiles[i : i + 4]) for i in range(0, len(tiles), 4)]))
    for name in paths:
        print(f"{name:7s} {cost[name]:6.2f} s")
    print(out)


if __name__ == "__main__":
    main()
