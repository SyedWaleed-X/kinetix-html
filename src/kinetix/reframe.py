"""Reframing (D1): where the subject is across a clip, and the crop each shot keeps.

A 9:16 window in 16:9 footage is 0.316 of its width: it shows one person, so it must keep
one person. Per clip, once, cached by content: faces (YuNet) REFRAME_HZ times a second
from one 640x360 decode, FOLLOWED (the face nearest the last one, a switch only after
~1 s without it: "largest face" flipped between two dancers), motion saliency (the centroid
of frame differences on the 160x90 motion thumb) where no face is seen, the last position
where neither is. Per shot, an editor's crop: still while the subject stays in the
window's middle band, else one eased pan: shots are cut anyway, and a window that eases
after the subject frame by frame lags it and drifts inside the shot (bench/reframe_spike.py).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from kinetix import cache, faces
from kinetix.errors import KinetixError
from kinetix.eyes import gray_frames
from kinetix.media import FFMPEG_FIX, MediaInfo
from kinetix.proc import require, stream_stdout

REFRAME_VERSION = 2  # part of the cache key: 2 = a candidate face is sized against the subject
REFRAME_HZ = 4
DECODE = (640, 360)  # YuNet finds faces down to ~10 px at this size in ~5 ms
FACE_SCORE = 0.8
BIG_FACE = 0.4  # faces at least this fraction of the largest one's area can be the subject
NOISE = 12  # thumb levels: below this a frame difference is sensor noise or compression
MIN_MOTION = 400  # summed thumb differences: less is a still frame, no saliency
BAND = 0.30  # of the window's width, either side of its centre: the subject may wander


def follow(samples: Sequence[Sequence[tuple[float, float]]], window: float) -> list[float | None]:
    """Per sample, the followed subject's centre x (None: no face). ``samples`` holds each
    sample's faces as (centre x, area), largest first. A face can be the subject when it is
    at least BIG_FACE of the larger of this sample's largest face and the subject's own
    size (a small face in the background must not take over the moment the subject turns
    away). The nearest such face is kept; one further than a window away replaces the
    subject only after REFRAME_HZ samples (~1 s) without it, which also forgets its size."""
    current: float | None = None
    size = 0.0
    lost = 0
    out: list[float | None] = []
    for found in samples:
        if lost >= REFRAME_HZ:
            size = 0.0
        floor = BIG_FACE * max(found[0][1] if found else 0.0, size)
        big = [(x, area) for x, area in found if area >= floor]
        if not big:
            lost += 1
            out.append(None)
            continue
        x, area = big[0] if current is None else min(big, key=lambda f: abs(f[0] - current))
        if current is None or abs(x - current) < window or lost >= REFRAME_HZ:
            current, size, lost = x, area, 0
        else:
            lost += 1
        out.append(current)
    return out


def _face_samples(source: Path, step: int) -> list[list[tuple[float, float]]]:
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    w, h = DECODE
    # select keeps every step-th source frame by its number; passthrough keeps them unique.
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(source)]
    cmd += ["-vf", f"select='not(mod(n\\,{step}))',scale={w}:{h}", "-fps_mode", "passthrough"]
    cmd += ["-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    samples = []
    with stream_stdout(cmd) as out:
        while len(buffer := out.read(w * h * 3)) == w * h * 3:
            image = np.frombuffer(buffer, np.uint8).reshape(h, w, 3)
            seen = [f for f in faces.detect(image) if f.score >= FACE_SCORE]
            samples.append([(f.x + f.w / 2, f.w * f.h) for f in seen])
    return samples


def motion_centres(thumb: Path) -> list[float | None]:
    """Per frame, the horizontal centroid (0..1) of what changed since the last frame."""
    centres: list[float | None] = [None]
    previous: np.ndarray | None = None
    for frame in gray_frames(thumb):
        current = frame.astype(np.float32)
        if previous is not None:
            diff = np.abs(current - previous)
            diff[diff < NOISE] = 0
            column = diff.sum(axis=0)
            total = float(column.sum())
            if total > MIN_MOTION:
                centres.append(float((column * np.arange(column.size)).sum() / total / column.size))
            else:
                centres.append(None)
        previous = current
    return centres


def subject_path(info: MediaInfo, thumb: Path, window: float) -> list[float]:
    """The subject's centre x (0..1 of the frame) on every frame of the clip, cached."""
    if info.video is None:
        raise KinetixError(f"{Path(info.path).name} has no video to reframe")
    key = cache.key_of("reframe", REFRAME_VERSION, info.sha256, round(window, 4))
    entry = cache.entry("reframe", key, ".json")
    if entry.is_file():
        return json.loads(entry.read_text(encoding="utf-8"))
    step = max(1, round(float(info.video.fps) / REFRAME_HZ))
    motion = motion_centres(thumb)
    followed = follow(_face_samples(Path(info.path), step), window)
    path: list[float] = []
    last = 0.5
    for frame, moved in enumerate(motion):
        face = followed[frame // step] if frame // step < len(followed) else None
        # A face holds until the next sample; motion only where no face was seen.
        x = face if face is not None else moved
        last = x if x is not None else last
        path.append(round(last, 4))
    with cache.atomic_output(entry) as tmp:
        tmp.write_text(json.dumps(path), encoding="utf-8")
    return path


def shot_crop(xs: Sequence[float], window: float, frames: int) -> list[list[float | str]]:
    """The crop of one shot as k.key stops [[frame in the shot, centre x], ...]: still at
    the subject's median while it stays within BAND of the window, else one eased pan from
    where it is in the first quarter to where it is in the last. Centres keep the window
    inside the frame."""
    half = window / 2

    def inside(x: float) -> float:
        return round(min(max(x, half), 1 - half), 4)

    values = np.asarray(xs, dtype=np.float64)
    if values.size == 0 or window >= 1:
        return [[0, 0.5]]
    if values.max() - values.min() <= 2 * BAND * window:
        return [[0, inside(float(np.median(values)))]]
    quarter = max(1, values.size // 4)
    start, end = float(np.median(values[:quarter])), float(np.median(values[-quarter:]))
    return [[0, inside(start)], [max(1, frames - 1), inside(end), "inOutCubic"]]
