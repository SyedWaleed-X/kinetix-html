"""Reframing (D1): where the subject is across a clip, and the crop each shot keeps.

A 9:16 window in 16:9 footage is 0.316 of its width: it shows one person, so it must keep
one person. Per clip, once, cached by content: faces (YuNet) REFRAME_HZ times a second
from one 640x360 decode, FOLLOWED (the face nearest the last one, a switch only after
~1 s without it: "largest face" flipped between two dancers); where no face is seen, the
subject's MASS (the centroid of what stands apart from the frame's border colours) when it
covers enough of the frame, else motion (the centroid of frame differences), both on the
160x90 motion thumb; the last position where none speaks. Mass before motion: on wolf.mp4's
close-up motion and depth both framed the moving gloved hand, mass the still wolf
(bench/faceless_spike.py; depth also cost 14.5 s against 0.07 s).
Per shot, an editor's crop: still while the subject stays in the
window's middle band, else one eased pan: shots are cut anyway, and a window that eases
after the subject frame by frame lags it and drifts inside the shot (bench/reframe_spike.py).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import cv2
import numpy as np

from kinetix import cache, director, faces, media, timeline
from kinetix import proxy as proxies
from kinetix.errors import KinetixError
from kinetix.eyes import gray_frames
from kinetix.media import FFMPEG_FIX, MediaInfo
from kinetix.proc import require, stream_stdout
from kinetix.timeline import Json

REFRAME_VERSION = 6  # cache key: 2 = faces sized to the subject, 3 = mass, 6 = light only
REFRAME_HZ = 4
DECODE = (640, 360)  # YuNet finds faces down to ~10 px at this size in ~5 ms
FACE_SCORE = 0.8
BIG_FACE = 0.4  # faces at least this fraction of the largest one's area can be the subject
NOISE = 12  # thumb levels: below this a frame difference is sensor noise or compression
MIN_MOTION = 400  # summed thumb differences: less is a still frame, no saliency
# Mass: the background is the border's dominant colour, when one PLAIN_BIN-level band holds
# PLAIN of the border pixels (snow, sky, a wall); a pixel more than APART levels from it
# belongs to the subject, and MIN_MASS of the frame must. A busy border has no such band and
# abstains. Median + spread failed: with the wolf's black body touching one edge, the
# spread (~100 levels) set the bar so high that nothing stood apart.
PLAIN_BIN = 16
PLAIN = 0.3  # A9: busy borders peak at 0.26, wolf.mp4's snow 0.30-0.43
# Only a LIGHT plain background (snow, sky, a wall, a studio): when the border's dominant
# colour is dark, a dark subject filling the edges looks exactly like it, and the snow
# around it became the "subject" (long20's close-up). Dark-background shots use motion.
LIGHT = 96.0
APART = 40.0
MIN_MASS = 0.03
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


def _centroid(weights: np.ndarray) -> float:
    column = weights.sum(axis=0)
    return float((column * np.arange(column.size)).sum() / column.sum() / column.size)


BAR = 28.0  # a letterbox or pillarbox bar: a flat edge row/column darker than this (video
# black is ~16 in limited range, a little more after compression)


def _picture(frame: np.ndarray) -> tuple[np.ndarray, int]:
    """The frame without flat black bars (they stand apart from any light background but
    are not a subject), and how many columns were cut from the left."""
    dark = (frame.max(axis=0) < BAR) & (frame.std(axis=0) < 2)
    left = int(np.argmin(dark)) if not dark.all() else 0
    right = frame.shape[1] - int(np.argmin(dark[::-1])) if not dark.all() else frame.shape[1]
    rows = (frame.max(axis=1) < BAR) & (frame.std(axis=1) < 2)
    top = int(np.argmin(rows)) if not rows.all() else 0
    bottom = frame.shape[0] - int(np.argmin(rows[::-1])) if not rows.all() else frame.shape[0]
    return frame[top:bottom, left:right], left


def mass_centre(frame: np.ndarray) -> float | None:
    """Where the mass standing apart from a plain background is THICKEST (the peak of its
    distance transform), as x 0..1 of the frame; None when the border has no dominant
    colour or less than MIN_MASS stands apart. Thickest, not a centroid: in wolf.mp4's
    close-up the wolf and the gloved hand are both dark on snow (their joint centroid
    framed the gap), and where the sword joins them into one region its centroid framed
    the glove; a body is thicker than an arm or a blade."""
    full = frame.shape[1]
    frame, left = _picture(frame)
    if frame.shape[1] < full // 4:
        return None
    border = np.concatenate([frame[0], frame[-1], frame[:, 0], frame[:, -1]])
    bands = np.bincount((border // PLAIN_BIN).astype(np.int64), minlength=256 // PLAIN_BIN)
    band = int(bands.argmax())
    if bands[band] < PLAIN * border.size:
        return None
    background = float(np.median(border[(border // PLAIN_BIN) == band]))
    if background < LIGHT:
        return None
    apart = (np.abs(frame - background) > APART).astype(np.uint8)
    if float(apart.mean()) < MIN_MASS:
        return None
    # Outside the picture counts as background: a sleeve filling a corner is not thick just
    # because it runs off the frame (long20's close-up framed the arm until this padding).
    padded = cv2.copyMakeBorder(apart, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    depth = cv2.distanceTransform(padded, cv2.DIST_L2, 3)[1:-1, 1:-1]
    _, column = divmod(int(depth.argmax()), depth.shape[1])
    return float((left + column + 0.5) / full)


def thumb_centres(thumb: Path) -> tuple[list[float | None], list[float | None]]:
    """Per frame of the motion thumb, (mass centre, motion centre): one decode for both.
    Motion is the centroid of what changed since the previous frame (None when still)."""
    mass: list[float | None] = []
    motion: list[float | None] = [None]
    previous: np.ndarray | None = None
    for frame in gray_frames(thumb):
        current = frame.astype(np.float32)
        mass.append(mass_centre(current))
        if previous is not None:
            diff = np.abs(current - previous)
            diff[diff < NOISE] = 0
            motion.append(_centroid(diff) if float(diff.sum()) > MIN_MOTION else None)
        previous = current
    return mass, motion


def subject_path(info: MediaInfo, thumb: Path, window: float) -> list[float]:
    """The subject's centre x (0..1 of the frame) on every frame of the clip, cached."""
    if info.video is None:
        raise KinetixError(f"{Path(info.path).name} has no video to reframe")
    key = cache.key_of("reframe", REFRAME_VERSION, info.sha256, round(window, 4))
    entry = cache.entry("reframe", key, ".json")
    if entry.is_file():
        return json.loads(entry.read_text(encoding="utf-8"))
    step = max(1, round(float(info.video.fps) / REFRAME_HZ))
    mass, motion = thumb_centres(thumb)
    followed = follow(_face_samples(Path(info.path), step), window)
    path: list[float] = []
    last = 0.5
    for frame, moved in enumerate(motion):
        face = followed[frame // step] if frame // step < len(followed) else None
        # A face holds until the next sample; then the subject's mass; motion last.
        x = face if face is not None else mass[frame] if mass[frame] is not None else moved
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
    start = inside(float(np.median(values[:quarter])))
    end = inside(float(np.median(values[-quarter:])))
    if start == end:  # it wandered and came back (or both ends clamp): a pan to nowhere
        return [[0, start]]
    return [[0, start], [max(1, frames - 1), end, "inOutCubic"]]


Crop = list[list[float | str]]


def clip_crop(
    clip: Path,
    src_s: float,
    speed: tuple[tuple[int, float, str], ...],
    length_s: float,
    size: tuple[int, int],
    paths: dict[Path, list[float]],
) -> Crop | None:
    """A shot's crop stops (shot_crop) over exactly the source frames it plays (its
    speed curve integrated as k.ramp does); None when the clip is not wider than the edit.
    ``paths`` memoises each clip's subject path across shots."""
    info = media.probe(clip)
    video = info.video
    if video is None:
        return None
    window = (size[0] / size[1]) / (video.width / video.height)
    if window >= 1:  # a clip as tall as the edit or taller: nothing to choose
        return None
    if clip not in paths:
        thumb = Path(proxies.build_proxy(info).thumb)
        paths[clip] = subject_path(info, thumb, window)
    frames = max(1, round(length_s * director.EDIT_FPS))
    fps = video.fps_num / video.fps_den
    first = round(src_s * fps)
    last = max(first + 1, round((src_s + director.consumed_s(speed, frames)) * fps))
    return shot_crop(paths[clip][first:last], window, frames)


CutShot = tuple[str, float, tuple[tuple[int, float, str], ...], float]


def _shots(doc: Json) -> dict[int, CutShot]:
    """A vertical draft's cuts as index -> (clip, src, speed stops, length in seconds): what
    decides the source frames a shot plays, so a change to any of them moves its crop. A cut
    without them (written by hand) is left out: it has no crop to keep."""
    cuts = doc.get("cuts") if isinstance(doc, dict) else None
    frames = doc.get("frames") if isinstance(doc, dict) else None
    if not isinstance(cuts, list) or not isinstance(frames, int | float):
        return {}
    timed = [(float(c["at"]), i) for i, c in enumerate(cuts)
             if isinstance(c, dict) and isinstance(c.get("at"), int | float)]  # fmt: skip
    timed.sort()
    ends = [at for at, _ in timed[1:]] + [frames / director.EDIT_FPS]
    shots: dict[int, CutShot] = {}
    for (at, i), end in zip(timed, ends, strict=True):
        cut = cuts[i]
        speed = cut.get("speed")
        if not (isinstance(cut.get("clip"), str) and isinstance(cut.get("src"), int | float)):
            continue
        if not (isinstance(speed, list) and speed and all(
                isinstance(s, list) and len(s) >= 2 for s in speed)):  # fmt: skip
            continue
        stops = tuple((int(s[0]), float(s[1]), str(s[2]) if len(s) > 2 else "linear")
                      for s in speed)  # fmt: skip
        shots[i] = (cut["clip"], float(cut["src"]), stops, end - at)
    return shots


def recrop_ops(edit_dir: Path, doc: Json, ops: list[dict[str, Json]]) -> list[dict[str, Json]]:
    """Ops that keep a vertical draft's crops on their subjects: a cut whose clip, in-point,
    speed or length the ops change gets its crop recomputed (D2: moving the wolf onto the
    big drop kept the bunny's crop, and the agent had to guess the wolf's x), unless the
    same ops set that crop themselves. Not a vertical draft: no ops."""
    size = doc.get("size") if isinstance(doc, dict) else None
    if not (isinstance(size, list) and len(size) == 2 and size[1] > size[0]):
        return []
    after = timeline.apply(doc, ops)
    old, new = _shots(doc), _shots(after)
    named = {str(op.get("path")) for op in ops}
    clips = after.get("clips") or {}
    paths: dict[Path, list[float]] = {}
    recrop: list[dict[str, Json]] = []
    for i, shot in new.items():
        where = f"/cuts/{i}/crop"
        if old.get(i) == shot or any(p == where or p.startswith(where + "/") for p in named):
            continue
        entry = clips.get(shot[0])
        if not isinstance(entry, list) or not entry:
            continue  # an unknown clip: the page names it when it loads
        crop = clip_crop(edit_dir / str(entry[0]), shot[1], shot[2], shot[3],
                          (int(size[0]), int(size[1])), paths)  # fmt: skip
        had = "crop" in after["cuts"][i]
        if crop is not None:
            recrop.append({"op": "replace" if had else "add", "path": where, "value": crop})
        elif had:
            recrop.append({"op": "remove", "path": where})
    return recrop
