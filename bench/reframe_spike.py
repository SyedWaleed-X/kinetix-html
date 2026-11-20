"""Spike + look (D1 reframe, ADR-068): where a 9:16 window sits in 16:9 footage.

Per clip: `reframe.subject_path` (faces followed, motion where none) and its cost, then
two ways to turn it into a crop: per-frame smoothing (a window that eases toward the
subject whenever it leaves the middle band) and the shipped per-shot crop
(`reframe.shot_crop` over SHOT_S shots). Prints how far each window travels and writes a
sheet per clip to bench/media/reframe/: sampled frames with the subject path (thin) and the
per-shot crop (thick).

    uv run python bench/reframe_spike.py bench/media/a9/clips2
"""

import sys
import time
from pathlib import Path

import cv2
import numpy as np

from kinetix import cache, media, reframe
from kinetix.proxy import build_proxy

WINDOW = 9 / 16 * 9 / 16  # a 9:16 window's width as a fraction of a 16:9 frame (0.316)
SHOT_S = 1.5  # draft shots are ~0.5-2 s


def smoothed(raw: np.ndarray) -> np.ndarray:
    """The rejected rule: ease toward the subject whenever it leaves the middle band."""
    out, centre = np.empty_like(raw), raw[0]
    for i, x in enumerate(raw):
        if abs(x - centre) > reframe.BAND * WINDOW:
            centre += (x - centre) * 0.12
        out[i] = min(max(centre, WINDOW / 2), 1 - WINDOW / 2)
    return out


def per_shot(raw: np.ndarray, fps: float) -> np.ndarray:
    out = np.empty_like(raw)
    n = max(1, round(SHOT_S * fps))
    for a in range(0, len(raw), n):
        part = raw[a : a + n]
        stops = reframe.shot_crop(list(part), WINDOW, len(part))
        out[a : a + n] = [float(np.interp(i, [s[0] for s in stops], [s[1] for s in stops]))
                          for i in range(len(part))]  # fmt: skip
    return out


def sheet(video: Path, raw: np.ndarray, final: np.ndarray, out: Path) -> None:
    capture = cv2.VideoCapture(str(video))
    tiles = []
    for index in np.linspace(0, len(raw) - 1, 8).astype(int):
        capture.set(cv2.CAP_PROP_POS_FRAMES, int(index))
        ok, image = capture.read()
        if not ok:
            continue
        image = cv2.resize(image, (480, 270))
        for x, width in ((raw[index], 1), (final[index], 3)):
            left = int((x - WINDOW / 2) * 480)
            cv2.rectangle(image, (left, 0), (left + int(WINDOW * 480), 269), (0, 200, 255), width)
        cv2.putText(image, str(index), (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        tiles.append(image)
    cv2.imwrite(str(out), np.vstack([np.hstack(tiles[i : i + 4]) for i in range(0, len(tiles), 4)]))


def main() -> None:
    out = Path(__file__).parent / "media" / "reframe"
    out.mkdir(parents=True, exist_ok=True)
    for video in sorted(Path(sys.argv[1]).glob("*.mp4")):
        info = media.probe(video)
        if info.video is None:
            continue
        thumb = Path(build_proxy(info).thumb)
        key = cache.key_of("reframe", reframe.REFRAME_VERSION, info.sha256, round(WINDOW, 4))
        cache.entry("reframe", key, ".json").unlink(missing_ok=True)  # time it cold
        started = time.perf_counter()
        raw = np.asarray(reframe.subject_path(info, thumb, WINDOW))
        took = time.perf_counter() - started
        fps = info.video.fps_num / info.video.fps_den
        shots, smooth = per_shot(raw, fps), smoothed(raw)
        sheet(video, raw, shots, out / f"{video.stem}.png")
        print(
            f"{video.name:22s} {len(raw):4d} frames  path {took:.2f} s  travel: smoothed "
            f"{np.abs(np.diff(smooth)).sum():.2f}, per shot {np.abs(np.diff(shots)).sum():.2f}"
        )


if __name__ == "__main__":
    main()
