"""Eyes: what happens in the picture. Cuts, per-frame motion, per-shot optical flow, impacts.

One streaming pass over the proxy's motion thumb (160x90 gray, written while the proxy is
built). Everything here is a statistic, so 160x90 is plenty: ~8000 fps.
"""

from __future__ import annotations

import bisect
import itertools
import math
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np
import numpy.typing as npt

from kinetix.media import FFMPEG_FIX
from kinetix.peaks import spaced_top
from kinetix.proc import require, stream_stdout
from kinetix.proxy import THUMB

GRID_W, GRID_H = THUMB
FLOW_SAMPLES_PER_S = 8  # optical flow is the costly part; 8 Hz resolves a shot's direction
# A cut must clear an absolute floor AND stand out from its neighbourhood. The neighbourhood
# statistic is a high quantile, not the median, on purpose: anime is drawn "on twos/threes"
# (held frames, then a new drawing), so more than half of all frame diffs are ~0 and a median
# would flag every new drawing in an action shot as a cut. Against the 85th percentile a new
# drawing looks like its neighbours; only a real cut is an outlier.
CUT_FLOOR = 0.06
CUT_RATIO = 3.0
CUT_NEIGHBOUR_QUANTILE = 0.85
CUT_RADIUS = 8  # frames either side that form the neighbourhood
MIN_SHOT_FRAMES = 3  # a 1-frame flash is two "cuts" 1 frame apart; keep only the first
MAX_IMPACTS = 32
IMPACT_SPACING_S = 0.25

Gray = npt.NDArray[np.uint8]


@dataclass(frozen=True, slots=True)
class Shot:
    start: int  # first frame (inclusive)
    end: int  # last frame + 1
    motion: float  # mean frame-to-frame change, 0..1, cut spike excluded
    peak_frame: int  # most violent frame inside the shot
    flow_mag: float  # mean camera/subject travel, in frame-widths per frame
    flow_dir_deg: float  # direction of that travel: 0 = right, 90 = down (image coords)


@dataclass(frozen=True, slots=True)
class Eyes:
    frames: int
    motion: list[float]  # per frame, 0..1; motion[0] is 0 by definition
    cuts: list[int]  # frame index where each new shot begins (never 0)
    shots: list[Shot]
    impacts: list[int]  # strongest non-cut motion peaks: where a hit lands visually
    # (frame, dx, dy) optical flow samples at ~8 Hz, frame-widths per frame, cut frames
    # dropped. A shot's mean cancels out (a dancer moving left then right reads ~0); the
    # direction of a WINDOW (a whip out of the shot actually used) needs the samples.
    flow: list[tuple[int, float, float]]
    # Per frame: relative luminance (linear, 0..1) of the whole frame and its four quarters
    # (top-left, top-right, bottom-left, bottom-right). A quarter is WCAG's "25 % of the
    # field": the flash-safety check counts flashes in each.
    luma: list[tuple[float, float, float, float, float]]


def gray_frames(video: Path) -> Iterator[Gray]:
    """Decode ``video`` as a stream of GRID_W x GRID_H grayscale frames."""
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    scale = f"scale={GRID_W}:{GRID_H}:flags=area,format=gray"
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(video), "-vf", scale]
    size = GRID_W * GRID_H
    with stream_stdout([*cmd, "-f", "rawvideo", "-"]) as out:
        while len(buffer := out.read(size)) == size:
            yield np.frombuffer(buffer, dtype=np.uint8).reshape(GRID_H, GRID_W)


def find_cuts(motion: npt.NDArray[np.float64]) -> list[int]:
    """Frames whose change is an outlier against their neighbourhood (see CUT_* above)."""
    if motion.size < 2:
        return []
    padded = np.pad(motion, CUT_RADIUS, mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, 2 * CUT_RADIUS + 1)
    neighbourhood = np.quantile(windows, CUT_NEIGHBOUR_QUANTILE, axis=1)
    is_cut = (motion > CUT_FLOOR) & (motion > CUT_RATIO * np.maximum(neighbourhood, 1e-4))
    cuts: list[int] = []
    for frame in np.flatnonzero(is_cut).tolist():
        if frame >= MIN_SHOT_FRAMES and (not cuts or frame - cuts[-1] >= MIN_SHOT_FRAMES):
            cuts.append(frame)
    return cuts


def find_impacts(motion: npt.NDArray[np.float64], cuts: list[int], fps: Fraction) -> list[int]:
    """Top motion peaks that are not cuts, spaced apart so one hit is reported once."""
    cut_set = set(cuts)
    peaks = [
        i
        for i in range(1, motion.size - 1)
        if i not in cut_set and motion[i] > motion[i - 1] and motion[i] >= motion[i + 1]
    ]
    spacing = max(1, round(fps * IMPACT_SPACING_S))
    return spaced_top(peaks, lambda i: float(motion[i]), spacing=spacing, limit=MAX_IMPACTS)


def _shots(
    motion: npt.NDArray[np.float64], cuts: list[int], flow: list[tuple[int, float, float]]
) -> list[Shot]:
    flow_frames = [sample[0] for sample in flow]  # ascending: lets each shot bisect its slice
    bounds = [0, *cuts, int(motion.size)]
    shots: list[Shot] = []
    for start, end in itertools.pairwise(bounds):
        # Skip the shot's first frame: its diff is the cut itself, not motion in the shot.
        inner = motion[start + 1 : end]
        lo, hi = bisect.bisect_right(flow_frames, start), bisect.bisect_left(flow_frames, end)
        dx = sum(s[1] for s in flow[lo:hi]) / max(hi - lo, 1)
        dy = sum(s[2] for s in flow[lo:hi]) / max(hi - lo, 1)
        shots.append(
            Shot(
                start=start,
                end=end,
                motion=round(float(inner.mean()), 4) if inner.size else 0.0,
                peak_frame=start + 1 + int(inner.argmax()) if inner.size else start,
                flow_mag=round(math.hypot(dx, dy), 5),
                flow_dir_deg=round(math.degrees(math.atan2(dy, dx)) % 360, 1),
            )
        )
    return shots


_LINEAR = (np.arange(256, dtype=np.float64) / 255.0) ** 2.2  # display gamma -> light
Luma = tuple[float, float, float, float, float]


def luma_of(frame: Gray) -> Luma:
    """Relative luminance of the whole frame and its quarters (see `Eyes.luma`)."""
    light = _LINEAR[frame]
    half_w, half_h = GRID_W // 2, GRID_H // 2
    top, bottom = light[:half_h], light[half_h:]
    return (
        round(float(light.mean()), 4),
        round(float(top[:, :half_w].mean()), 4),
        round(float(top[:, half_w:].mean()), 4),
        round(float(bottom[:, :half_w].mean()), 4),
        round(float(bottom[:, half_w:].mean()), 4),
    )


def motion_of(previous: Gray, frame: Gray) -> float:
    return float(cv2.absdiff(frame, previous).mean()) / 255.0


def new_flow() -> cv2.DISOpticalFlow:
    return cv2.DISOpticalFlow.create(cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST)


def flow_of(dis: cv2.DISOpticalFlow, previous: Gray, frame: Gray) -> tuple[float, float]:
    """Mean optical flow between two thumbs, in frame-widths per frame (both axes by width,
    so the vector keeps its true direction)."""
    # flow=None on purpose: DIS treats a passed-in array as the *initial* flow, and a stale
    # field from before a cut would bias the result. The stub omits None.
    field = dis.calc(previous, frame, None)  # ty: ignore[no-matching-overload]
    return float(field[..., 0].mean()) / GRID_W, float(field[..., 1].mean()) / GRID_W


def flow_every(fps: Fraction) -> int:
    """Flow is sampled on frames whose index is a multiple of this (~FLOW_SAMPLES_PER_S)."""
    return max(1, round(fps / FLOW_SAMPLES_PER_S))


def summarize(
    motion_values: list[float],
    flow: list[tuple[int, float, float]],
    luma: list[Luma],
    fps: Fraction,
) -> Eyes:
    """Per-frame measurements -> cuts, shots, impacts. ``flow`` holds the samples taken on
    `flow_every` frames; samples on cut frames are dropped here."""
    motion = np.asarray(motion_values, dtype=np.float64)
    cuts = find_cuts(motion)
    # A cut frame's flow is garbage (two unrelated images), so it must not skew a shot.
    cut_set = set(cuts)
    flow = [sample for sample in flow if sample[0] not in cut_set]
    return Eyes(
        frames=int(motion.size),
        motion=[round(value, 4) for value in motion_values],
        cuts=cuts,
        shots=_shots(motion, cuts, flow),
        impacts=find_impacts(motion, cuts, fps),
        flow=[(f, round(dx, 5), round(dy, 5)) for f, dx, dy in flow],
        luma=luma,
    )


def observe(video: Path, fps: Fraction) -> Eyes:
    """Single pass over ``video``: motion curve, cuts, per-shot flow, impact frames."""
    every = flow_every(fps)
    dis = new_flow()
    motion_values: list[float] = []
    flow: list[tuple[int, float, float]] = []  # (frame, dx, dy) in frame-widths per frame
    luma: list[Luma] = []
    previous: Gray | None = None
    for index, frame in enumerate(gray_frames(video)):
        luma.append(luma_of(frame))
        if previous is None:
            motion_values.append(0.0)
        else:
            motion_values.append(motion_of(previous, frame))
            if index % every == 0:
                flow.append((index, *flow_of(dis, previous, frame)))
        previous = frame
    return summarize(motion_values, flow, luma, fps)
