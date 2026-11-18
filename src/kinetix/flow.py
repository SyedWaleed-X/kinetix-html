"""Flow: dense optical flow between neighbouring frames, so slow motion can WARP frames into
the in-betweens instead of cross-fading them (a cross-fade is a double exposure: ghosts).

    proxy frames -> luma at half size -> DIS (medium) forward + backward per frame pair
    -> square-root companded to 8 bits -> one gray all-intra MP4, four quadrants per frame

Frame j of the output holds the pair (start + j, start + j + 1):
    top-left  F01.x | top-right  F01.y      F01 = flow from frame k to k + 1
    bot-left  F10.x | bot-right  F10.y      F10 = flow from frame k + 1 to k
in pixels of a quadrant (half the proxy size), so the runtime turns them into uv offsets
with the flow video's own size and the warp is independent of the size the edit renders at.

Measured (bench/flow_spike.py, real 50 fps footage, every other frame dropped and rebuilt):
park_joy (fast pan, runners) blend 19.0 dB / SSIM 0.45 -> flow warp 24.6 dB / 0.84.
DIS medium at half size costs ~29 ms per pair on the CPU (fast: 9 ms, -0.7 dB; full size
is 4x the cost for less than the medium/fast gap). Companding: v = sign(f) sqrt(|f| / 256),
254 codes: steps of 0.016 px near rest, ~4 px at 256 px (where motion blur hides it); it
scored within 0.02 dB of float flow, where linear +-128 px lost 0.6 dB.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import cv2
import numpy as np

from kinetix import cache, media, proxy
from kinetix.errors import KinetixError
from kinetix.proc import feed

FLOW_VERSION = 1  # part of the cache key: bump when the encoding or the flow method changes
SPAN = 256.0  # |flow| (quadrant px) at code 0 / 254; larger motion clamps
ZERO = 127  # the code for no motion (also what pairs across a cut hold)
LUMA = np.array([0.299, 0.587, 0.114], np.float32)


@dataclass(frozen=True, slots=True)
class Flow:
    path: str  # gray MP4, proxy size, four flow quadrants. Frame j = pair (start+j, start+j+1).
    start: int  # clip frames, [start, end)
    end: int
    frames: int
    width: int
    height: int
    fps_num: int
    fps_den: int
    cuts: int  # pairs across a shot cut hold zero flow: the warp falls back to a blend there
    max_motion_px: float  # largest flow seen, quadrant px (half the proxy); > SPAN is clamped
    seconds: float
    processing_fps: float
    cache_hit: bool


def encode(f: np.ndarray) -> np.ndarray:
    """Flow (any shape, quadrant px) -> uint8 codes 0..254, sqrt companded around ZERO."""
    v = np.sign(f) * np.sqrt(np.minimum(np.abs(f) / SPAN, 1.0))
    return np.round(v * ZERO + ZERO).astype(np.uint8)


def decode(codes: np.ndarray) -> np.ndarray:
    """The inverse of ``encode`` (float32 quadrant px); the runtime's GLSL does the same."""
    v = (codes.astype(np.float32) - ZERO) / ZERO
    return np.sign(v) * v * v * SPAN


def _half_luma(rgb: np.ndarray) -> np.ndarray:
    h, w = rgb.shape[:2]
    y = (rgb.astype(np.float32) @ LUMA).astype(np.uint8)
    return cv2.resize(y, (w // 2, h // 2), interpolation=cv2.INTER_AREA)


def pack(f01: np.ndarray, f10: np.ndarray) -> np.ndarray:
    """Two (h, w, 2) flows -> one (2h, 2w) uint8 frame in the quadrant layout above."""
    top = np.concatenate([encode(f01[..., 0]), encode(f01[..., 1])], 1)
    bottom = np.concatenate([encode(f10[..., 0]), encode(f10[..., 1])], 1)
    return np.concatenate([top, bottom], 0)


def unpack(frame: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``pack`` reversed: (F01, F10), each (h, w, 2) float32 quadrant px."""
    h, w = frame.shape[0] // 2, frame.shape[1] // 2
    q = decode(frame)
    return np.stack([q[:h, :w], q[:h, w:]], -1), np.stack([q[h:, :w], q[h:, w:]], -1)


def _pairs(built: proxy.Proxy, start: int, end: int) -> Iterator[np.ndarray]:
    """Half-size luma of frames start..end (inclusive: the last pair needs its next frame)."""
    for block in proxy.rgb_blocks(built, start, min(end + 1, built.frames)):
        yield from (_half_luma(rgb) for rgb in block)


def _packed(
    built: proxy.Proxy, start: int, end: int, cuts: set[int], stats: dict[str, float]
) -> Iterator[bytes]:
    dis = cv2.DISOpticalFlow.create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    still = np.full((built.height, built.width), ZERO, np.uint8)  # proxy sizes are even
    lumas = _pairs(built, start, end)
    previous = next(lumas)
    started, peak, count = time.perf_counter(), 0.0, 0
    for k in range(start, end):
        current = next(lumas, None)
        if current is None or k + 1 in cuts:
            # No next frame (clip end) or two unrelated shots: no motion to follow.
            frame = still
        else:
            # flow=None on purpose: DIS treats a passed-in array as the initial guess.
            f01 = dis.calc(previous, current, None)  # ty: ignore[no-matching-overload] - the stub omits None
            f10 = dis.calc(current, previous, None)  # ty: ignore[no-matching-overload]
            peak = max(peak, float(np.abs(f01).max()), float(np.abs(f10).max()))
            frame = pack(f01, f10)
        if current is not None:
            previous = current
        count += 1
        yield frame.tobytes()
    stats["processing_fps"] = count / max(time.perf_counter() - started, 1e-6)
    stats["max_motion_px"] = peak


def flow(src: Path, start: int, end: int, cuts: list[int]) -> Flow:
    """Flow video for clip frames [start, end) of ``src``; ``cuts`` from the analysis."""
    info = media.probe(src)
    if info.video is None:
        raise KinetixError(f"{src.name} has no video stream", fix="pass a video file")
    built = proxy.build_proxy(info)
    end = built.frames if end <= 0 else min(end, built.frames)
    if not 0 <= start < end:
        raise KinetixError(
            f"empty range {start}..{end}", fix=f"use 0 <= start < end <= {built.frames}"
        )
    inside = sorted(c for c in cuts if start < c <= end)
    key = cache.key_of("flow", FLOW_VERSION, info.sha256, built.height, start, end, inside)
    out, meta = cache.entry("flow", key, ".mp4"), cache.entry("flow", key, ".json")
    if out.is_file() and meta.is_file():
        saved = json.loads(meta.read_text(encoding="utf-8"))
        return replace(Flow(**saved, cache_hit=False), cache_hit=True)

    started = time.perf_counter()
    stats: dict[str, float] = {}
    with cache.atomic_output(out) as tmp:
        frames = _packed(built, start, end, set(inside), stats)
        result = feed(proxy.gray_video_command(built, tmp), frames)
        if not result.ok:
            raise KinetixError(f"flow encode failed: {result.error_line}")
    made = Flow(
        path=str(out),
        start=start,
        end=end,
        frames=end - start,
        width=built.width,
        height=built.height,
        fps_num=built.fps_num,
        fps_den=built.fps_den,
        cuts=len(inside),
        max_motion_px=round(stats.get("max_motion_px", 0.0), 1),
        seconds=round(time.perf_counter() - started, 2),
        processing_fps=round(stats.get("processing_fps", 0.0), 1),
        cache_hit=False,
    )
    with cache.atomic_output(meta) as tmp_meta:
        saved = {k: v for k, v in asdict(made).items() if k != "cache_hit"}
        tmp_meta.write_text(json.dumps(saved), encoding="utf-8")
    return made
