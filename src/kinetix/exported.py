"""What the viewer gets, analysed piecewise: an export's eyes and ears from its parts.

An export is a byte concatenation of content-addressed 1 s segments plus a cached audio
mix (ADR-017), so its analysis can be cached the same way. Picture statistics are kept per
segment (motion, flow and luminance of every frame, plus the first and last thumb so the
frame pair across a boundary can be measured); a one-change re-export then decodes only its
dirty segments. Measured on a 5-minute edit: analysing the new MP4 from scratch (proxy,
thumb, eyes, ears) took 23 s after a 3-segment change.

The result equals `eyes.observe` / `ears.listen` on the exported MP4 (tested): segments
decode to the same frames standalone as inside the file (each opens with an IDR), and the
mix is the very AAC stream the MP4 carries.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np

from kinetix import cache, ears, eyes, sheet
from kinetix.errors import KinetixError
from kinetix.export import Plan
from kinetix.media import FFMPEG_FIX
from kinetix.proc import require, run_bytes

STATS_VERSION = 3  # bump when what a segment's stats hold or mean changes
WATCH_W, WATCH_H = 96, 54  # `watch` judges the film at this size: a spark in a corner survives it
EARS_VERSION = 5  # bump when ears.listen's output changes


def _tags(full_range: bool) -> str:
    """Segments carry no colour tags (the mux adds them, export._splice). Decoded untagged,
    gray differed from the MP4's by up to 13 levels and saturated red by 9 (BT.601 assumed),
    and Chrome 158's full-range segments read as limited crushed every dark level. Tagged as
    the MP4 is, both are identical (tested)."""
    rng = "pc" if full_range else "tv"
    return f"setparams=range={rng}:color_primaries=bt709:color_trc=bt709:colorspace=bt709"


BATCH = 32  # segments per ffmpeg call: bounds the bytes held in memory (~50 MB at 1080p)


@dataclass(frozen=True, slots=True)
class Seen:
    eyes: eyes.Eyes
    ears: ears.Ears | None  # None: a silent edit or no audio tier
    decoded: int  # segments whose frames had to be decoded (0: all cached)


def _frame_counts(plan: Plan) -> list[int]:
    n = len(plan.segments)
    return [plan.segment_frames] * (n - 1) + [plan.frames - plan.segment_frames * (n - 1)]


def _stats_path(segment: str) -> Path:
    # A segment's file name is already the content key of its frames.
    return cache.entry("segment-eyes", f"{Path(segment).stem}-v{STATS_VERSION}", ".npz")


def _film_path(segment: str) -> Path:
    return _stats_path(segment).with_suffix(".npy")


def _measure(frames: np.ndarray) -> dict[str, np.ndarray]:
    """Stats of one segment's thumbs; entry 0 of motion/flow is filled in at assembly."""
    dis = eyes.new_flow()
    motion = np.full(len(frames), np.nan)
    flow = np.full((len(frames), 2), np.nan)
    for i in range(1, len(frames)):
        motion[i] = eyes.motion_of(frames[i - 1], frames[i])
        flow[i] = eyes.flow_of(dis, frames[i - 1], frames[i])  # 0.13 ms: every frame is free
    luma = np.array([eyes.luma_of(f) for f in frames])
    return {"motion": motion, "flow": flow, "luma": luma, "first": frames[0], "last": frames[-1]}


# Loaded stats by segment path, for long-running processes: a 5-minute review re-read 300
# files per call. Bounded: ~30 KB each (two thumbs), so ~70 MB at the cap (40 minutes).
_LOADED: dict[str, dict[str, np.ndarray]] = {}
_LOADED_CAP = 2400


def _load(segment: str) -> dict[str, np.ndarray]:
    found = _LOADED.get(segment)
    if found is None:
        with np.load(_stats_path(segment)) as data:
            found = {k: data[k] for k in data.files}
        if len(_LOADED) >= _LOADED_CAP:
            _LOADED.pop(next(iter(_LOADED)))
        _LOADED[segment] = found
    # Copies: assembly writes the boundary entries into motion and flow.
    return {k: v.copy() if k in ("motion", "flow") else v for k, v in found.items()}


def _decode(segments: list[str], counts: list[int], full_range: bool) -> list[np.ndarray]:
    """Thumbs of several segments in ONE ffmpeg call: segments concatenate byte for byte."""
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    w, h = eyes.GRID_W, eyes.GRID_H
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0"]
    shrink = f"{_tags(full_range)},scale={w}:{h}:flags=area,format=gray"
    cmd += ["-vf", shrink, "-f", "rawvideo", "pipe:1"]
    raw = run_bytes(cmd, stdin=b"".join(Path(s).read_bytes() for s in segments), timeout=600.0)
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, h, w)
    if len(frames) != sum(counts):
        raise KinetixError(
            f"decoded {len(frames)} of {sum(counts)} frames from the export's segments",
            fix="delete .kinetix-cache/segments and export again",
        )
    bounds = np.cumsum([0, *counts])
    return [frames[a:b] for a, b in pairwise(bounds)]


def _segment_stats(plan: Plan) -> tuple[list[dict[str, np.ndarray]], int]:
    counts = _frame_counts(plan)
    missing = [i for i, s in enumerate(plan.segments) if not _stats_path(s).is_file()]
    cache.folder("segment-eyes")
    for at in range(0, len(missing), BATCH):
        chosen = missing[at : at + BATCH]
        decoded = _decode(
            [plan.segments[i] for i in chosen], [counts[i] for i in chosen], plan.full_range
        )
        for i, thumbs in zip(chosen, decoded, strict=True):
            # The stats last: their presence is what says this segment is done.
            small = [
                cv2.resize(t, (WATCH_W, WATCH_H), interpolation=cv2.INTER_AREA) for t in thumbs
            ]
            with cache.atomic_output(_film_path(plan.segments[i])) as tmp:
                np.save(tmp, np.stack(small))
            with cache.atomic_output(_stats_path(plan.segments[i])) as tmp, tmp.open("wb") as f:
                np.savez(f, **_measure(thumbs))  # ty: ignore[invalid-argument-type]
    return [_load(segment) for segment in plan.segments], len(missing)


def _observe(plan: Plan) -> tuple[eyes.Eyes, int]:
    stats, decoded = _segment_stats(plan)
    every = eyes.flow_every(plan.fps)
    dis = eyes.new_flow()
    motion: list[float] = []
    flow: list[tuple[int, float, float]] = []
    luma: list[eyes.Luma] = []
    previous: np.ndarray | None = None
    for part in stats:
        base = len(motion)
        seg_motion, seg_flow = part["motion"], part["flow"]
        if previous is None:
            seg_motion[0] = 0.0
        else:
            seg_motion[0] = eyes.motion_of(previous, part["first"])
            if base % every == 0:
                seg_flow[0] = eyes.flow_of(dis, previous, part["first"])
        motion.extend(seg_motion.tolist())
        start = (-base) % every  # first index in this segment on the global flow grid
        if previous is None and start == 0:
            start = every  # frame 0 has no predecessor, so no flow (as in eyes.observe)
        for i in range(start, len(seg_flow), every):
            flow.append((base + i, float(seg_flow[i, 0]), float(seg_flow[i, 1])))
        luma.extend(tuple(float(v) for v in row) for row in part["luma"])  # ty: ignore[invalid-argument-type]
        previous = part["last"]
    return eyes.summarize(motion, flow, luma, plan.fps), decoded


def _listen(plan: Plan) -> ears.Ears | None:
    if not plan.audio or not ears.available():
        return None
    # The mix's file name is the content key of everything that determines it.
    key = cache.key_of("export-ears", EARS_VERSION, Path(plan.audio).stem, plan.frames, plan.fps)
    out = cache.entry("analysis", key, ".ears.json")
    if out.is_file():
        return ears.Ears(**json.loads(out.read_text(encoding="utf-8")))
    heard = ears.listen(Path(plan.audio), plan.fps, plan.frames)
    with cache.atomic_output(out) as tmp:
        tmp.write_text(json.dumps(asdict(heard)), encoding="utf-8")
    return heard


def observe(plan: Plan) -> Seen:
    """Eyes and ears of an export, from its segments and mix (cached piecewise)."""
    seen, decoded = _observe(plan)
    return Seen(eyes=seen, ears=_listen(plan), decoded=decoded)


def film(plan: Plan) -> np.ndarray:
    """Every frame of the export as WATCH_W x WATCH_H grey (uint8), once `observe` has run."""
    return np.concatenate([np.load(_film_path(segment)) for segment in plan.segments])


def _tile_path(segment: str, offset: int, width: int) -> Path:
    return cache.entry("tiles", f"{Path(segment).stem}-{offset}-{width}-v2", ".png")


def _segment_tiles(
    segment: str, offsets: list[int], size: tuple[int, int], full_range: bool
) -> None:
    """Decode ``offsets`` of one segment (one ffmpeg) and cache each as a PNG tile."""
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    w, h = size
    pick = "+".join(rf"eq(n\,{o})" for o in offsets)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", segment]
    chosen = f"{_tags(full_range)},select='{pick}',scale={w}:{h}:flags=area"
    cmd += ["-vf", chosen, "-fps_mode", "passthrough"]
    raw = run_bytes([*cmd, "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"], timeout=120.0)
    if len(raw) != w * h * 3 * len(offsets):
        raise KinetixError(f"could not decode frames {offsets} of segment {Path(segment).name}")
    images = np.frombuffer(raw, np.uint8).reshape(len(offsets), h, w, 3)
    for offset, image in zip(sorted(offsets), images, strict=True):
        ok, encoded = cv2.imencode(".png", image)
        if not ok:
            raise KinetixError("could not encode a review tile")
        with cache.atomic_output(_tile_path(segment, offset, w)) as tmp:
            tmp.write_bytes(encoded.tobytes())


def tiles(plan: Plan, frames: list[int], width: int) -> np.ndarray:
    """Frames of the export, scaled to ``width``, straight from its segments: each tile is
    cached by (segment, offset), so frames in unchanged segments are never decoded again.
    (n, h, w, 3) BGR. Colours as the tagged MP4 shows them (BT.709 limited, as decoded)."""
    height = round(width * plan.height / plan.width / 2) * 2
    per = plan.segment_frames
    wanted: dict[str, set[int]] = {}
    for f in frames:
        segment = plan.segments[f // per]
        if not _tile_path(segment, f % per, width).is_file():
            wanted.setdefault(segment, set()).add(f % per)
    if wanted:
        cache.folder("tiles")
        with ThreadPoolExecutor(max_workers=8) as pool:
            jobs = [
                pool.submit(_segment_tiles, s, sorted(o), (width, height), plan.full_range)
                for s, o in wanted.items()
            ]
            for job in jobs:
                job.result()
    out = np.empty((len(frames), height, width, 3), np.uint8)
    for i, f in enumerate(frames):
        image = sheet.read_image(_tile_path(plan.segments[f // per], f % per, width))
        if image is None:
            raise KinetixError(f"review tile for frame {f} is unreadable", fix="run it again")
        out[i] = image
    return out
