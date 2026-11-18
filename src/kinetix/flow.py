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

import itertools
import json
import time
from collections import deque
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import cv2
import numpy as np

from kinetix import cache, media, proxy
from kinetix.errors import KinetixError
from kinetix.proc import feed

FLOW_VERSION = 2  # part of the cache key: bump when the encoding or the flow method changes
SPAN = 256.0  # |flow| (quadrant px) at code 0 / 254; larger motion clamps
ZERO = 127  # the code for no motion (also what pairs across a cut hold)
# Parallel work: DIS medium ran 61 pairs/s on one Python thread (OpenCV threads inside) and
# 144 on 8; a piece of <= PIECE pairs decodes its own frames, so RAM holds WORKERS pieces.
WORKERS = 8
PIECE = 24
AHEAD = 12


@dataclass(frozen=True, slots=True)
class Flow:
    path: str  # gray MP4, proxy size, four flow quadrants, one frame per pair (k, k + 1)
    start: int  # clip frames: the first range's start, the last range's end
    end: int
    frames: int
    # (start, end, offset): clip frames [start, end) are flow frames offset.. (one range for
    # the `flow` capability: frame j = pair (start + j, start + j + 1)).
    ranges: list[tuple[int, int, int]]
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


Range = tuple[int, int]  # clip frames [start, end)


def pieces(ranges: list[Range], size: int = PIECE) -> list[Range]:
    """Ranges cut into pieces of at most ``size`` pairs: the unit of parallel work."""
    return [(a, min(a + size, end)) for start, end in ranges for a in range(start, end, size)]


def _piece(
    built: proxy.Proxy, piece: Range, cuts: frozenset[int], preset: int
) -> tuple[list[np.ndarray], float]:
    """Packed frames for clip frames [start, end) and the largest flow seen. One thread's
    job: decodes its own frames (plus the one after: the last pair needs it)."""
    start, end = piece
    still = np.full((built.height, built.width), ZERO, np.uint8)  # proxy sizes are even
    lumas = proxy.half_gray(built, start, min(end + 1, built.frames))
    dis = cv2.DISOpticalFlow.create(preset)
    frames: list[np.ndarray] = []
    peak = 0.0
    for j in range(end - start):
        if j + 1 >= len(lumas) or start + j + 1 in cuts:
            # No next frame (clip end) or two unrelated shots: no motion to follow.
            frames.append(still)
            continue
        # flow=None on purpose: DIS treats a passed-in array as the initial guess.
        f01 = dis.calc(lumas[j], lumas[j + 1], None)  # ty: ignore[no-matching-overload] - the stub omits None
        f10 = dis.calc(lumas[j + 1], lumas[j], None)  # ty: ignore[no-matching-overload]
        peak = max(peak, float(np.abs(f01).max()), float(np.abs(f10).max()))
        frames.append(pack(f01, f10))
    return frames, peak


def _packed(
    built: proxy.Proxy,
    ranges: list[Range],
    cuts: frozenset[int],
    stats: dict[str, float],
    preset: int = cv2.DISOPTICAL_FLOW_PRESET_MEDIUM,
) -> Iterator[bytes]:
    """Every range's packed frames, in order. Pieces run WORKERS at a time with AHEAD
    queued, so the encoder drains one while the next ones compute; RAM holds at most
    AHEAD pieces of PIECE frames (~0.9 MB each at 720p)."""
    work = iter(pieces(ranges))
    started, peak, count = time.perf_counter(), 0.0, 0
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        pending: deque[Future[tuple[list[np.ndarray], float]]] = deque()
        while True:
            while len(pending) < AHEAD and (piece := next(work, None)) is not None:
                pending.append(pool.submit(_piece, built, piece, cuts, preset))
            if not pending:
                break
            frames, top = pending.popleft().result()
            peak = max(peak, top)
            count += len(frames)
            yield from (frame.tobytes() for frame in frames)
    stats["processing_fps"] = count / max(time.perf_counter() - started, 1e-6)
    stats["max_motion_px"] = peak


def flow(src: Path, start: int, end: int, cuts: list[int]) -> Flow:
    """Flow video for clip frames [start, end) of ``src``; ``cuts`` from the analysis."""
    return flow_ranges(src, [(start, end)], cuts)


def flow_ranges(src: Path, ranges: list[Range], cuts: list[int], fast: bool = False) -> Flow:
    """ONE flow video for several ranges of a clip, back to back: `ranges` in the result
    says where each starts in it. A draft's slow spans are many short ranges: one call per
    range cost ~0.6 s each in process starts and file overhead (ADR-050). ``fast``: DIS
    FAST instead of MEDIUM, 3-4.5x quicker for 0.2-0.5 dB less (with the consistency fade,
    three truth clips): drafts, whose thousands of pairs sit on the agent's critical path."""
    preset = cv2.DISOPTICAL_FLOW_PRESET_FAST if fast else cv2.DISOPTICAL_FLOW_PRESET_MEDIUM
    info = media.probe(src)
    if info.video is None:
        raise KinetixError(f"{src.name} has no video stream", fix="pass a video file")
    built = proxy.build_proxy(info)
    clipped = [(a, built.frames if b <= 0 else min(b, built.frames)) for a, b in ranges]
    if not clipped or any(not 0 <= a < b for a, b in clipped):
        raise KinetixError(
            f"empty range in {ranges}", fix=f"use 0 <= start < end <= {built.frames}"
        )
    clipped.sort()
    if any(b > c for (_, b), (c, _) in itertools.pairwise(clipped)):
        raise KinetixError(f"overlapping ranges {clipped}", fix="merge them into one range")
    inside = sorted(c for c in cuts if any(a < c <= b for a, b in clipped))
    key = cache.key_of("flow", FLOW_VERSION, info.sha256, built.height, clipped, inside, preset)
    out, meta = cache.entry("flow", key, ".mp4"), cache.entry("flow", key, ".json")
    if out.is_file() and meta.is_file():
        saved = json.loads(meta.read_text(encoding="utf-8"))
        saved["ranges"] = [tuple(r) for r in saved["ranges"]]
        return replace(Flow(**saved, cache_hit=False), cache_hit=True)

    started = time.perf_counter()
    stats: dict[str, float] = {}
    with cache.atomic_output(out) as tmp:
        frames = _packed(built, clipped, frozenset(inside), stats, preset)
        result = feed(proxy.gray_video_command(built, tmp), frames)
        if not result.ok:
            raise KinetixError(f"flow encode failed: {result.error_line}")
    offsets = itertools.accumulate((b - a for a, b in clipped), initial=0)
    made = Flow(
        path=str(out),
        start=clipped[0][0],
        end=clipped[-1][1],
        frames=sum(b - a for a, b in clipped),
        ranges=[(a, b, off) for (a, b), off in zip(clipped, offsets, strict=False)],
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
