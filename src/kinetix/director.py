"""Director: analysis in, a first-draft edit out. Pure planning + one HTML writer.

The draft is a starting point an agent refines by looking, not a template: the cut list is
plain data at the top of the generated edit.html, the engine below it is ordinary SDK code.

Pacing follows the craft rules in SKILL.md, as numbers:
  - cuts land on beats; every drop is a cut (the hit lands on new footage)
  - a calm build before the first drop, fast runs after drops, a breath (~2 bars) of longer
    shots before each later drop: contrast first, effects second
  - shot lengths come from varied cycles, never more than three equal lengths in a row
  - calm sections get calm footage and runs get motion (motion curve, prefix sums: O(1)
    per candidate window); a cut on a drop starts on a real visual impact when one exists
  - no shot repeats a source range already used; the same clip twice in a row is avoided
  - time is a material (v2): run shots hang in slow motion on their cut and accelerate out,
    drop shots hang longer, the shot before a drop ramps up into it; the planner integrates
    each speed curve exactly as k.ramp does, so the source window it picks is what plays
  - a whip only where the footage moves: between run shots whose outgoing window has real
    optical flow, in that flow's direction (SKILL: BAN transitions as decoration)
"""

from __future__ import annotations

import bisect
import functools
import itertools
import json
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

from kinetix.faces import Face, overlap
from kinetix.timeline import EDIT_FPS

BEATS_PER_BAR = 4
# Shot lengths in beats per section, cycled. Varied on purpose (SKILL: BAN equal lengths).
CYCLES: dict[str, tuple[int, ...]] = {
    "build": (8, 4, 8, 6),
    "run": (4, 2, 2, 4, 1, 1, 2, 3),
    "breath": (6, 8),
}
# How much motion a section wants, on each clip's own 0..1 scale (95th percentile = 1).
WANTED_MOTION = {"build": 0.3, "breath": 0.2, "run": 0.8, "drop": 1.0}
MIN_SHOT_S = 0.25
FALLBACK_PERIOD_S = 0.5  # 120 BPM when the music has no usable beat grid
# Flow (frame-widths per frame) a window needs to motivate a whip. Measured: a synthetic pan
# of 0.013 fw/frame reads 0.0113; a dancer's whole-shot mean 0.0003; this is ~10 % of the
# frame width per second at 24 fps.
WHIP_FLOW = 0.004
# Match cuts (motion carried across a cut): windows of MATCH_WINDOW_S of flow samples inside
# one shot, moving at least MATCH_FLOOR frame-widths per SECOND (per second, so clips at
# different frame rates compare; ~half the whip threshold: visible travel, not drift), in a
# steady direction (|mean vector| / mean |vector| >= MATCH_STEADY: a pan, not jitter).
MATCH_WINDOW_S = 0.5
MATCH_FLOOR = 0.05
MATCH_STEADY = 0.8
MATCH_SPACING_S = 1.0  # strongest moments per clip are at least this far apart
MATCH_PER_CLIP = 120  # bounds the pair matrix: 20 clips x 5 min score in ~0.5 s
MATCH_MIN = 0.5  # cos x speed ratio: within ~45 degrees at 0.7x speed; below reads as a jump
# In drafts: a match cut replaces an ordinary cut when the incoming move agrees within ~30
# degrees (cos 0.85); at most one per MATCH_EVERY_S of edit ("one or two a minute"). The
# incoming shot plays at the speed that keeps the ON-SCREEN motion continuous; a move that
# would need a speed outside MATCH_SPEEDS is not a match.
MATCH_COS = 0.85
MATCH_EVERY_S = 20.0
MATCH_SPEEDS = (0.5, 2.5)
WHIP_HALF_FRAMES = 5  # a whip spans 10 edit frames, the cut in the middle
TITLE_DELAY_S = 2 / EDIT_FPS  # the title lands two frames after the big drop's ink frames
TITLE_S = 3.2
# Where the title can sit (0..1 of the frame height, the band its letters fill): the lower
# third by default, the upper third when faces own the lower one.
TITLE_BANDS = {"low": (0.72, 0.88), "high": (0.12, 0.28)}
# Speed stops per shot, [fraction of the shot, speed, ease arriving there]: the velocity
# grammar of SKILL.md. Averages: run ~0.78x, into-drop ~0.93x. A drop hangs for a fixed
# HANG_FRAMES, not a fraction: 40 % of a 1.2 s shot held the picture still for half a
# second and killed the hit (seen in the first v2 draft).
HANG_FRAMES = 14
SPEEDS: dict[str, tuple[tuple[float, float, str], ...]] = {
    "run": ((0.0, 0.3, "linear"), (1.0, 2.2, "inCubic")),
    "drop": ((0.0, 0.25, "linear"), (1.0, 1.6, "inCubic")),  # + the hang, in speed_stops
    "into_drop": ((0.0, 0.8, "linear"), (0.5, 0.8, "linear"), (1.0, 2.6, "inExpo")),
    "build": ((0.0, 1.0, "linear"),),
    "breath": ((0.0, 0.85, "linear"),),
}
# The runtime's K.key eases (kinetix.js `ease`), so speed math here is what the page plays:
# the Studio splits shots whose stops an agent or a person may have given any of them.
EASES: dict[str, Callable[[float], float]] = {
    "linear": lambda t: t,
    "inQuad": lambda t: t * t,
    "outQuad": lambda t: 1 - (1 - t) ** 2,
    "inOutQuad": lambda t: 2 * t * t if t < 0.5 else 1 - 2 * (1 - t) ** 2,
    "inCubic": lambda t: t**3,
    "outCubic": lambda t: 1 - (1 - t) ** 3,
    "inOutCubic": lambda t: 4 * t**3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2,
    "inQuint": lambda t: t**5,
    "outQuint": lambda t: 1 - (1 - t) ** 5,
    "inOutQuint": lambda t: 16 * t**5 if t < 0.5 else 1 - 16 * (1 - t) ** 5,
    "inExpo": lambda t: 0.0 if t <= 0 else 2 ** (10 * t - 10),
    "outExpo": lambda t: 1.0 if t >= 1 else 1 - 2 ** (-10 * t),
    "inBack": lambda t: 2.70158 * t**3 - 1.70158 * t**2,
    "outBack": lambda t: 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2,
    "outElastic": lambda t: (
        0.0
        if t <= 0
        else 1.0
        if t >= 1
        else 2 ** (-10 * t) * math.sin((t * 10 - 0.75) * 2.0944) + 1
    ),
}

# CSS's cubic-bezier(x1, y1, x2, y2) as an ease name (ADR-060), as kinetix.js parses it: the
# same pattern, so a string one side accepts the other does too.
BEZIER = re.compile(
    r"cubic-bezier\(\s*(-?\d*\.?\d+(?:[eE][-+]?\d+)?)"
    + r"\s*,\s*(-?\d*\.?\d+(?:[eE][-+]?\d+)?)" * 3
    + r"\s*\)"
)


def bezier(x1: float, y1: float, x2: float, y2: float, u: float) -> float:
    """y at x = u on the curve (0,0) (x1,y1) (x2,y2) (1,1): kinetix.js `bezier`, the same
    operations in the same order, so the page and Python get the same doubles. Newton from
    t = u (8 steps), bisection where the slope is too flat for it."""
    cx = 3 * x1
    bx = 3 * (x2 - x1) - cx
    ax = 1 - cx - bx
    cy = 3 * y1
    by = 3 * (y2 - y1) - cy
    ay = 1 - cy - by
    t = u
    for _ in range(8):
        x = ((ax * t + bx) * t + cx) * t - u
        if abs(x) < 1e-12:
            return ((ay * t + by) * t + cy) * t
        d = (3 * ax * t + 2 * bx) * t + cx
        if abs(d) < 1e-6:
            break
        t -= x / d
    lo, hi, t = 0.0, 1.0, u
    for _ in range(60):
        x = ((ax * t + bx) * t + cx) * t
        if abs(x - u) < 1e-12:
            break
        if x < u:
            lo = t
        else:
            hi = t
        t = (lo + hi) / 2
    return ((ay * t + by) * t + cy) * t


@functools.cache
def ease_of(name: str) -> Callable[[float], float]:
    """K.key's ease for a stop: a name in EASES or "cubic-bezier(x1, y1, x2, y2)" with x1
    and x2 in 0..1 (CSS); anything else is linear here (the Studio refuses to
    write one, and the page throws on it)."""
    if name in EASES:
        return EASES[name]
    found = BEZIER.fullmatch(name)
    if found is None:
        return EASES["linear"]
    x1, y1, x2, y2 = (float(v) for v in found.groups())
    if not (0 <= x1 <= 1 and 0 <= x2 <= 1):
        return EASES["linear"]
    return functools.partial(bezier, x1, y1, x2, y2)


@dataclass(frozen=True, slots=True)
class Footage:
    name: str  # path relative to the ingested folder
    fps: Fraction
    frames: int
    shots: tuple[tuple[int, int], ...]  # [start, end) frames
    impacts: tuple[int, ...]
    motion: tuple[float, ...]  # per frame, 0..1
    flow: tuple[tuple[int, float, float], ...] = ()  # (frame, dx, dy) ~8 Hz, frame-widths


@dataclass(frozen=True, slots=True)
class Music:
    name: str  # path relative to the ingested folder: the edit's audio bed
    duration_s: float
    beats_s: tuple[float, ...]
    drops_s: tuple[float, ...]
    rises: tuple[float, ...] = ()  # each drop's energy rise (drop_rises); () = all equal


@dataclass(frozen=True, slots=True)
class Cut:
    at_s: float  # edit time the shot starts
    length_s: float
    clip: str
    src_s: float  # source time shown at at_s
    section: str  # build | run | breath
    on_drop: bool
    speed: tuple[tuple[int, float, str], ...] = ((0, 1.0, "linear"),)  # k.ramp stops, local
    whip_deg: float | None = None  # whip INTO this shot, content travelling this way
    match: float | None = None  # a match cut INTO this shot: direction agreement (cos)
    voice: bool = False  # the clip's own speech plays over this shot (music ducked)
    hit: float = 0.0  # on a drop: how hard it lands, HIT_FLOOR..1 (drop_hits)


# How hard each drop lands. A 60 s draft hit all 16 drops with the same punch, shake,
# negative frame and impact, which reads as monotone (ADR-056). The music's own rise sets
# the hit, but a looped track rises the same at every drop (0.195-0.224 on the A9 music), so
# phrasing matters as much: a drop within FOLLOW_S of the previous one answers it and lands
# lighter. The big drop always lands fully (ADR-066).
FOLLOW_S = 3.0
FOLLOW = 0.55
HIT_FLOOR = 0.3  # a drop is still a cut on new footage: it never vanishes entirely
RISE_WINDOW_S = 0.5  # ears.DROP_WINDOW_S: the rise is measured the way drops are found


def drop_rises(energy: Sequence[float], hz: float, drops_s: Sequence[float]) -> tuple[float, ...]:
    """Each drop's rise: mean energy over RISE_WINDOW_S after it minus the same before it
    (energy 0..1 on a grid of ``hz`` samples per second, as the analysis stores it)."""
    curve = np.asarray(energy, dtype=np.float64)
    window = max(1, round(hz * RISE_WINDOW_S))
    rises = []
    for drop in drops_s:
        i = min(max(round(drop * hz), 1), len(curve) - 1)
        after, before = curve[i : i + window], curve[max(0, i - window) : i]
        rises.append(round(float(after.mean() - before.mean()), 4) if len(after) else 0.0)
    return tuple(rises)


def drop_hits(drops_s: Sequence[float], rises: Sequence[float], big_s: float) -> dict[float, float]:
    """drop time -> hit (HIT_FLOOR..1): its rise against the strongest, lighter when it
    follows the previous drop within FOLLOW_S, 1 on the big drop."""
    top = max((r for r in rises if r > 0), default=0.0)
    hits: dict[float, float] = {}
    for n, drop in enumerate(drops_s):
        strength = rises[n] / top if top and n < len(rises) and rises[n] > 0 else 1.0
        if n and drop - drops_s[n - 1] < FOLLOW_S:
            strength *= FOLLOW
        big = abs(drop - big_s) < 1e-6
        hits[drop] = 1.0 if big else round(max(HIT_FLOOR, min(1.0, strength)), 2)
    return hits


@dataclass(frozen=True, slots=True)
class Voice:
    clip: str  # whose own sound plays
    src_s: float  # clip seconds: the shot (and its sound) starts here
    length_s: float  # how long the words need, reading time included


@dataclass(frozen=True, slots=True)
class Plan:
    duration_s: float
    cuts: tuple[Cut, ...]
    drops_s: tuple[float, ...]
    big_drop_s: float  # colour floods in and the title lands here (0 = no contrast plan)
    voice: tuple[float, float] | None = None  # edit seconds [start, end) of the voice shot


def _grid(music: Music, length: float) -> list[float]:
    beats = sorted(b for b in music.beats_s if 0 <= b < length)
    if len(beats) < 4:
        return [i * FALLBACK_PERIOD_S for i in range(math.ceil(length / FALLBACK_PERIOD_S))]
    period = float(np.median(np.diff(beats)))
    # Extend the grid back to 0 and forward to the end, so every section has beats to cut on.
    before = [beats[0] - period * i for i in range(1, int(beats[0] / period) + 1)][::-1]
    after = [beats[-1] + period * i for i in range(1, int((length - beats[-1]) / period) + 1)]
    return [b for b in (*before, *beats, *after) if 0 <= b < length]


def _section(t: float, drops: list[float], bar_s: float) -> str:
    """build before the first drop; run after a drop; a breath just before the next drop,
    two bars at most and never more than a third of the gap: close drops (a 10 s piece with
    four) keep their runs instead of breathing through them."""
    if not drops or t < drops[0] - 1e-6:
        return "build"
    previous = max(d for d in drops if d <= t + 1e-6)
    following = [d for d in drops if d > t + 1e-6]
    if following:
        breath = min(2 * bar_s, (following[0] - previous) / 3)
        if following[0] - t <= breath:
            return "breath"
    return "run"


def cut_times(music: Music, length: float, pace: float = 1.0) -> list[tuple[float, str]]:
    """(start, section) for every shot: cuts on beats, every drop a cut, varied lengths.
    ``pace`` scales every shot's length in beats (a style reference's pacing, kinetix.style)."""
    grid = _grid(music, length)
    period = float(np.median(np.diff(grid))) if len(grid) > 1 else FALLBACK_PERIOD_S
    drops = [d for d in music.drops_s if MIN_SHOT_S < d < length - MIN_SHOT_S]
    bar_s = BEATS_PER_BAR * period
    cycles = {name: itertools.cycle(cycle) for name, cycle in CYCLES.items()}
    starts: list[tuple[float, str]] = []
    t = 0.0
    while t < length - MIN_SHOT_S:
        section = _section(t, drops, bar_s)
        starts.append((t, section))
        index = bisect.bisect_left(grid, t + 1e-6)
        step = max(1, round(next(cycles[section]) * pace))
        nxt = grid[index + step - 1] if index + step - 1 < len(grid) else length
        upcoming = [d for d in drops if t + 1e-6 < d < nxt]
        if upcoming:
            nxt = upcoming[0]  # the hit lands on new footage
        if nxt - t < MIN_SHOT_S:
            # The next beat after t + MIN_SHOT_S, not t + one period: after a drop between
            # beats, t + period carried the drop's offset into every later cut (lint found a
            # cut 4 frames off the grid in a draft whose drop fell between beats).
            later = bisect.bisect_left(grid, t + MIN_SHOT_S)
            nxt = grid[later] if later < len(grid) else min(length, t + period)
        t = nxt
    # A last sliver is folded into the shot before it: the edit ends on a hold, not a flash.
    if len(starts) > 1 and length - starts[-1][0] < 2 * MIN_SHOT_S:
        starts.pop()
    return starts


VOICE_S = (2.5, 7.0)  # a voice moment: long enough to say something, short enough to cut
VOICE_LEAD_S = 0.15  # the shot (and its sound) opens just before the first word
DUCK = 0.25  # music gain under the voice (-12 dB): present, never competing with words
# A drop needs this long clear before the voice shot: the duck starts 0.2 s early and a drop
# is heard as the energy of the 0.5 s after it. A drop 0.43 s before a voice moment lost its
# rise in the export and lint called its cut off-beat (measured).
VOICE_CLEAR_S = 1.0
# The music under a voice moment follows the words, not the shot (D1): down 0.2 s before the
# shot (as before), held DUCK_HOLD_S past each word, back up over DUCK_RELEASE_S after the
# last. A pause too short for the music to rise and come back stays ducked: a bed that
# swells between every phrase pumps. A9's moment: the music returns 0.4 s sooner than at
# the shot's end, through 1 s of room tone after "is never the edit."
DUCK_ATTACK_S = 0.2
DUCK_HOLD_S = 0.3
DUCK_RELEASE_S = 0.5
DUCK_MIN_UP_S = 0.5  # a pause must leave the music up at least this long


def duck_curve(
    window: tuple[float, float], src_s: float, words: Sequence[tuple[float, float]]
) -> list[list[float]]:
    """The music's gain stops [[edit frame, gain], ...] under a voice moment: ``window`` in
    edit seconds, the voice shot showing clip second ``src_s`` at its start, ``words``
    (start, end) in clip seconds. Without words: ducked over the whole window."""
    at, end = window
    spans = sorted(
        (max(at, at + s - src_s), min(end, at + e - src_s + DUCK_HOLD_S))
        for s, e in words
        if at + e - src_s > at and at + s - src_s < end
    ) or [(at, end)]
    spans[0] = (at, spans[0][1])  # the cut to the talking shot ducks at once
    room = DUCK_RELEASE_S + DUCK_MIN_UP_S + DUCK_ATTACK_S
    merged = [list(spans[0])]
    for a, b in spans[1:]:
        if a - merged[-1][1] < room:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    stops: list[list[float]] = []
    for a, b in merged:
        down = a - DUCK_ATTACK_S if a > at else at - DUCK_ATTACK_S
        stops += [[down, 1.0], [a, DUCK], [b, DUCK], [b + DUCK_RELEASE_S, 1.0]]
    return [[round(t * EDIT_FPS, 2), g] for t, g in stops if t >= 0]


# A voice moment is a moment: at most this share of the edit. A 3.3 s line in a 4.5 s edit
# turned the export into speech, and lint (rightly) found no beat left to judge.
VOICE_SHARE = 1 / 3
SENTENCE_END = (".", "!", "?", "…")


def voice_run(
    phrases: list[tuple[float, float, str]], shots: list[tuple[float, float]]
) -> tuple[float, float] | None:
    """(clip start s, length s) for a voice moment: consecutive whole phrases ((start_s,
    until_s, text), clip seconds) lasting VOICE_S, inside ONE source shot (the clip's own cut
    would land mid-shot, off the beat). The first run that ends a sentence wins; else the
    longest that fits."""
    best: tuple[float, float] | None = None
    for i, (first, _, _) in enumerate(phrases):
        start = max(0.0, first - VOICE_LEAD_S)
        shot = next(((a, b) for a, b in shots if a <= start < b), None)
        if shot is None:
            continue
        for _, until, text in phrases[i:]:
            span = until - start
            if span > VOICE_S[1] or until > shot[1]:
                break
            if span >= VOICE_S[0]:
                if text.rstrip().endswith(SENTENCE_END):
                    return round(start, 3), round(span, 3)
                if best is None or span > best[1]:
                    best = (round(start, 3), round(span, 3))
    return best


def voice_window(
    starts: list[tuple[float, str]],
    grid: list[float],
    avoid: list[tuple[float, float]],
    length: float,
    need_s: float,
) -> tuple[float, float] | None:
    """Edit seconds [t0, t1) for the voice shot: t0 an existing cut, t1 the first beat at
    least ``need_s`` later, nothing in ``avoid`` (drops, the title) inside; calm sections
    (build, breath) first, where words have room."""
    for calm in (True, False):
        for t0, section in starts:
            if calm and section not in ("build", "breath"):
                continue
            later = bisect.bisect_left(grid, t0 + need_s - 1e-6)
            if later >= len(grid) or grid[later] > length - MIN_SHOT_S:
                continue
            t1 = grid[later]
            if not any(a < t1 + 0.25 and t0 - VOICE_CLEAR_S < b for a, b in avoid):
                return t0, t1
    return None


def key(f: float, stops: tuple[tuple[int, float, str], ...]) -> float:
    """K.key: the value at frame f; the ease names how a stop is ARRIVED at."""
    if f <= stops[0][0]:
        return stops[0][1]
    for (fa, va, _), (fb, vb, ease) in itertools.pairwise(stops):
        if f < fb:
            return va + (vb - va) * ease_of(ease)((f - fa) / (fb - fa))
    return stops[-1][1]


def speed_stops(kind: str, frames: int) -> tuple[tuple[int, float, str], ...]:
    """k.ramp stops for a shot of ``frames`` edit frames."""
    span = max(frames - 1, 1)
    stops: list[tuple[int, float, str]] = []
    for fraction, speed, ease in SPEEDS[kind]:
        frame = round(fraction * span)
        if stops and frame <= stops[-1][0]:
            continue  # a very short shot: the stops collapse onto the first
        stops.append((frame, speed, ease))
    if kind == "drop" and len(stops) > 1 and span > 2 * HANG_FRAMES:
        stops.insert(1, (HANG_FRAMES, stops[0][1], "linear"))
    return tuple(stops)


def consumed_s(stops: tuple[tuple[int, float, str], ...], frames: int) -> float:
    """Source seconds a shot uses: the midpoint sum k.ramp computes."""
    return sum(key(i + 0.5, stops) for i in range(frames)) / EDIT_FPS


SLOW = 0.5  # below this speed in-betweens are warped with optical flow (ADR-047)
FLOW_GAP_S = 0.5  # slow spans of one clip closer than this share one flow pass


def slow_spans(plan: Plan, fps: dict[str, Fraction]) -> list[tuple[str, int, int]]:
    """(clip, start, end) source frames the plan reads below SLOW speed, merged per clip:
    the ranges `flow` must cover so slow motion warps instead of ghosting. Integrated the
    way k.ramp does (midpoint per edit frame), so the frames are the ones that play."""
    spans: dict[str, list[tuple[int, int]]] = {}
    for cut in plan.cuts:
        rate, t, lo, hi = float(fps[cut.clip]), cut.src_s, math.inf, -math.inf
        for i in range(max(1, round(cut.length_s * EDIT_FPS))):
            speed = key(i + 0.5, cut.speed)
            if speed < SLOW:
                lo, hi = min(lo, t), max(hi, t + speed / EDIT_FPS)
            t += speed / EDIT_FPS
        if hi > lo:
            # +1: the last in-between needs its next frame's pair. The 1e-9s: a summed time
            # of 2.7000000000000006 s must not cover one more frame than 2.7 s does.
            first, last = math.floor(lo * rate + 1e-9), math.ceil(hi * rate - 1e-9) + 1
            spans.setdefault(cut.clip, []).append((first, last))
    merged: list[tuple[str, int, int]] = []
    for clip, ranges in spans.items():
        gap = FLOW_GAP_S * float(fps[clip])
        ranges.sort()
        a, b = ranges[0]
        for c, d in ranges[1:]:
            if c - b <= gap:
                b = max(b, d)
            else:
                merged.append((clip, a, b))
                a, b = c, d
        merged.append((clip, a, b))
    return merged


def window_flow(clip: Footage, start: int, end: int) -> tuple[float, float]:
    """(direction deg, magnitude) of the content's travel in frames [start, end)."""
    frames = [sample[0] for sample in clip.flow]
    lo, hi = bisect.bisect_left(frames, start), bisect.bisect_left(frames, end)
    if hi <= lo:
        return 0.0, 0.0
    dx = sum(sample[1] for sample in clip.flow[lo:hi]) / (hi - lo)
    dy = sum(sample[2] for sample in clip.flow[lo:hi]) / (hi - lo)
    return round(math.degrees(math.atan2(dy, dx)) % 360, 1), math.hypot(dx, dy)


def _normalised_motion(footage: Footage) -> np.ndarray:
    motion = np.asarray(footage.motion, dtype=np.float64)
    if motion.size == 0:
        return motion
    scale = float(np.percentile(motion, 95)) or 1.0
    return np.clip(motion / scale, 0.0, 1.0)


def _pick(
    footage: list[Footage],
    curves: dict[str, np.ndarray],
    sums: dict[str, np.ndarray],
    used: dict[str, list[tuple[int, int]]],
    length_s: float,
    want: float,
    on_drop: bool,
    previous: str,
) -> tuple[str, int]:
    """Best (clip, source seconds) for a shot of ``length_s``. Scores every window inside
    a single shot of every clip: motion close to what the section wants, an impact on the
    cut for drops, minus overlap with ranges already used and repeating the last clip."""
    best: tuple[float, str, int] = (-math.inf, footage[0].name, 0)
    for clip in footage:
        frames = curves[clip.name].size
        window = max(1, math.ceil(length_s * clip.fps))
        prefix = sums[clip.name]
        # Frames already used, as a prefix sum: the overlap of any window is O(1). Summing
        # over every used range per candidate was O(candidates x cuts): 112 s of a 5-minute
        # draft from one clip (90 M generator steps), now ~1 s.
        counts = np.zeros(frames + window + 1)
        for a, b in used[clip.name]:
            counts[a:b] += 1
        covered = np.concatenate(([0.0], np.cumsum(counts)))
        for s0, s1 in clip.shots or ((0, frames),):
            last = max(s0, min(s1, frames) - window)
            starts = set(range(s0, last + 1, max(1, window // 4)))
            if on_drop:
                starts |= {i - 2 for i in clip.impacts if s0 <= i - 2 <= last}
            for start in starts:
                end = min(start + window, frames)
                mean = (prefix[end] - prefix[start]) / max(end - start, 1)
                score = -abs(mean - want)
                if on_drop and any(start <= i <= start + 3 for i in clip.impacts):
                    score += 0.5
                overlap = covered[end] - covered[start]
                score -= overlap / window
                if clip.name == previous and len(footage) > 1:
                    score -= 0.3
                score -= 0.03 * len(used[clip.name])  # spread the footage around
                if end - start < window:
                    score -= 0.5  # too short: the last frame would hold
                if start + window > s1:
                    # Runs past the source shot: the clip's own cut lands mid-shot, off the
                    # beat (the linter caught one in a ramped draft).
                    score -= 1.0
                if score > best[0]:
                    best = (score, clip.name, start)
    _, name, start = best
    clip = next(c for c in footage if c.name == name)
    used[name].append((start, start + max(1, math.ceil(length_s * clip.fps))))
    return name, start


def _screen_move(clip: Footage, end: int, playback: float) -> tuple[float, float]:
    """The content's move over the last MATCH_WINDOW_S of source before ``end``, as it
    plays ON SCREEN at ``playback`` speed: frame-widths per second."""
    window = max(1, round(MATCH_WINDOW_S * float(clip.fps)))
    frames = [sample[0] for sample in clip.flow]
    lo, hi = bisect.bisect_left(frames, end - window), bisect.bisect_left(frames, end)
    if hi <= lo:
        return 0.0, 0.0
    rate = float(clip.fps) * playback / (hi - lo)
    return (
        sum(s[1] for s in clip.flow[lo:hi]) * rate,
        sum(s[2] for s in clip.flow[lo:hi]) * rate,
    )


def _match_in(
    moves: list[Moment],
    out_v: tuple[float, float],
    frames: int,
    fps: dict[str, Fraction],
    used: dict[str, list[tuple[int, int]]],
    shots: dict[str, tuple[tuple[int, int], ...]],
    previous: tuple[str, int],
) -> tuple[Moment, float, float] | None:
    """The incoming move that best continues ``out_v`` (on-screen, frame-widths per second):
    (moment, cos, playback speed), or None. It comes from another clip, fits inside its own
    shot at that speed and reuses no footage."""
    out_len = math.hypot(*out_v)
    if out_len < MATCH_FLOOR:
        return None  # the outgoing shot ends still: nothing to carry across
    best: tuple[float, Moment, float] | None = None
    for m in moves:
        if m.clip == previous[0]:
            # Another shot of the same clip is usually the same scene: a jump cut, not a
            # match (seen in a draft cut from one long montage file).
            continue
        speed_in = math.hypot(m.vx, m.vy)
        cos = (m.vx * out_v[0] + m.vy * out_v[1]) / (speed_in * out_len)
        if cos < MATCH_COS:
            continue
        playback = out_len / speed_in
        if not MATCH_SPEEDS[0] <= playback <= MATCH_SPEEDS[1]:
            continue  # clamped, the on-screen speeds would differ: not a match
        need = math.ceil(frames * playback / EDIT_FPS * float(fps[m.clip]))
        if m.start + need > shots[m.clip][m.shot][1]:
            continue
        if any(m.start < b and a < m.start + need for a, b in used[m.clip]):
            continue
        if best is None or cos > best[0]:
            best = (cos, m, playback)
    return None if best is None else (best[1], best[0], best[2])


def median_shot_s(music: Music, length: float) -> float:
    """The median shot of a draft cut to ``music`` at the default pace."""
    starts = [t for t, _ in cut_times(music, length)] + [length]
    return float(np.median(np.diff(starts)))


def plan(
    footage: list[Footage],
    music: Music,
    seconds: float = 0.0,
    voice: Voice | None = None,
    pace: float = 1.0,
) -> Plan:
    """The draft: cut times from the music, footage for each from the analysis. ``voice``:
    a moment of a clip's own speech, given one real-time shot clear of drops and the title
    (its cuts inside are dropped; the music ducks under it in the edit)."""
    length = min(music.duration_s, seconds) if seconds > 0 else music.duration_s
    starts = cut_times(music, length, pace)
    drops = [d for d in music.drops_s if d < length]
    big = drops[1] if len(drops) > 1 else (drops[0] if drops else 0.0)
    hits = drop_hits(drops, music.rises, big)  # drops keep music.drops_s order: rises align
    window: tuple[float, float] | None = None
    if voice is not None and voice.length_s <= VOICE_SHARE * length:
        avoid = [(d, d) for d in drops]
        if big:
            avoid.append((big, big + TITLE_DELAY_S + TITLE_S))
        window = voice_window(starts, _grid(music, length), avoid, length, voice.length_s)
    if window is not None:
        t0, t1 = window
        after = next(s for t, s in reversed(starts) if t <= t1)  # the section at t1
        starts = [(t, s) for t, s in starts if t <= t0 or t >= t1]
        if all(abs(t - t1) > 1e-9 for t, _ in starts):
            bisect.insort(starts, (t1, after))
    curves = {c.name: _normalised_motion(c) for c in footage}
    sums = {name: np.concatenate(([0.0], np.cumsum(curve))) for name, curve in curves.items()}
    used: dict[str, list[tuple[int, int]]] = {c.name: [] for c in footage}
    by_name = {c.name: c for c in footage}
    cuts: list[Cut] = []
    previous = ""
    outgoing: tuple[float, float] = (0.0, 0.0)  # flow of the previous shot's window
    moves = [m for clip in footage for m in moments(clip)]
    fps_of = {c.name: c.fps for c in footage}
    shots_of = {c.name: c.shots or ((0, c.frames),) for c in footage}
    last_match = -math.inf
    if window is not None and voice is not None:
        # Reserved before any shot is picked: earlier shots must not show these frames too.
        rate = fps_of[voice.clip]
        first = round(voice.src_s * rate)
        used[voice.clip].append((first, first + math.ceil((window[1] - window[0]) * rate)))
    out_v = (0.0, 0.0)  # the previous shot's last move ON SCREEN, frame-widths per second
    out_shot = ("", -1)
    for i, (at, section) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else length
        on_drop = any(abs(at - d) < 1e-6 for d in drops)
        into_drop = any(abs(end - d) < 1e-6 for d in drops)
        frames = max(1, round((end - at) * EDIT_FPS))
        kind = "drop" if on_drop else "into_drop" if into_drop else section
        stops = speed_stops(kind, frames)
        source_s = consumed_s(stops, frames)
        want = WANTED_MOTION["drop" if on_drop else section]
        if window is not None and voice is not None and abs(at - window[0]) < 1e-9:
            real = ((0, 1.0, "linear"),)
            cuts.append(
                Cut(
                    round(at, 4),
                    round(end - at, 4),
                    voice.clip,
                    voice.src_s,
                    section,
                    False,
                    real,
                    voice=True,
                )
            )
            outgoing, out_v, out_shot = (0.0, 0.0), (0.0, 0.0), (voice.clip, -1)
            previous = voice.clip
            continue
        found = None
        if i and not on_drop and section != "breath" and at - last_match >= MATCH_EVERY_S:
            found = _match_in(moves, out_v, frames, fps_of, used, shots_of, out_shot)
        match = None
        if found is not None:
            moment, match, playback = found
            clip, start = moment.clip, moment.start
            stops = ((0, round(playback, 3), "linear"),)
            source_s = consumed_s(stops, frames)
            used[clip].append((start, start + math.ceil(source_s * fps_of[clip])))
            last_match = at
        else:
            clip, start = _pick(footage, curves, sums, used, source_s, want, on_drop, previous)
        fps = by_name[clip].fps
        whip = None
        if match is None and i and section == "run" and not on_drop and cuts[-1].section == "run":
            direction, magnitude = outgoing
            whip = direction if magnitude >= WHIP_FLOW else None
        cuts.append(
            Cut(
                round(at, 4), round(end - at, 4), clip, round(start / float(fps), 4), section,
                on_drop, stops, whip, round(match, 3) if match is not None else None,
                hit=next((h for d, h in hits.items() if abs(at - d) < 1e-6), 0.0),
            )
        )  # fmt: skip
        end_frame = start + math.ceil(source_s * fps)
        outgoing = window_flow(by_name[clip], start, end_frame)
        out_v = _screen_move(by_name[clip], end_frame, stops[-1][1])
        out_shot = (clip, next(
            (n for n, (a, b) in enumerate(shots_of[clip]) if a <= start < b), -1))  # fmt: skip
        previous = clip
    return Plan(
        round(length, 4), tuple(cuts), tuple(round(d, 4) for d in drops), round(big, 4), window
    )


@dataclass(frozen=True, slots=True)
class Moment:
    clip: str
    shot: int  # index into the clip's shots
    start: int  # clip frames [start, end): cut OUT at `end`, or cut IN at `start`
    end: int
    vx: float  # mean content travel, frame-widths per second (x right, y down)
    vy: float


@dataclass(frozen=True, slots=True)
class Match:
    out_clip: str
    out_s: float  # leave the outgoing clip here (its window ends on the cut)
    in_clip: str
    in_s: float  # enter the incoming clip here (its window starts on the cut)
    out_deg: float  # content travel direction: 0 = right, 90 = down
    in_deg: float
    out_speed: float  # frame-widths per second
    in_speed: float
    score: float  # cos(angle between) x slower / faster: 1 = same direction and speed


def moments(clip: Footage) -> list[Moment]:
    """A clip's strongest steady moves: candidate sides of a match cut. Windows of flow
    samples inside one shot, strongest first, at least MATCH_SPACING_S apart."""
    fps = float(clip.fps)
    every = max(1, round(fps / 8))  # the analysis samples flow at ~8 Hz
    span = max(2, round(MATCH_WINDOW_S * fps / every))  # samples per window
    found: list[tuple[float, Moment]] = []
    for index, (s0, s1) in enumerate(clip.shots or ((0, clip.frames),)):
        lo = bisect.bisect_left(clip.flow, (s0, -math.inf, -math.inf))
        hi = bisect.bisect_left(clip.flow, (s1, -math.inf, -math.inf))
        inside = clip.flow[lo:hi]
        for i in range(len(inside) - span + 1):
            window = inside[i : i + span]
            vx = sum(w[1] for w in window) / span * fps
            vy = sum(w[2] for w in window) / span * fps
            speed = math.hypot(vx, vy)
            mean_len = sum(math.hypot(w[1], w[2]) for w in window) / span * fps
            if speed < MATCH_FLOOR or speed < MATCH_STEADY * mean_len:
                continue
            start, end = window[0][0], min(window[-1][0] + every, s1)
            found.append((speed, Moment(clip.name, index, start, end, vx, vy)))
    found.sort(key=lambda item: -item[0])
    kept: list[Moment] = []
    gap = MATCH_SPACING_S * fps
    for _, m in found:
        if all(abs(m.start - k.start) >= gap for k in kept):
            kept.append(m)
            if len(kept) == MATCH_PER_CLIP:
                break
    return kept


def match_cuts(footage: list[Footage], top: int = 12) -> list[Match]:
    """The best match cuts between the clips: an outgoing move and an incoming move in the
    same direction at a similar speed, so the motion carries across the cut. Pairs inside
    one shot are never offered (that is not a cut). Each pair of clips appears once, in
    its best direction: the mirrored pair (B into A) filled half of every list (measured)."""
    found = [m for clip in footage for m in moments(clip)]
    if len(found) < 2:
        return []
    v = np.array([(m.vx, m.vy) for m in found])
    speed = np.hypot(v[:, 0], v[:, 1])
    cos = (v @ v.T) / np.outer(speed, speed)
    score = cos * np.minimum.outer(speed, speed) / np.maximum.outer(speed, speed)
    names = {clip.name: n for n, clip in enumerate(footage)}
    shot_id = np.array([names[m.clip] * 1_000_000 + m.shot for m in found])
    same_shot = np.equal.outer(shot_id, shot_id)
    score[same_shot | (cos <= 0)] = -1.0
    rate = {clip.name: float(clip.fps) for clip in footage}
    paired: set[frozenset[str]] = set()
    chosen: list[Match] = []
    for flat in np.argsort(-score, axis=None):
        o, i = divmod(int(flat), len(found))
        if score[o, i] < MATCH_MIN or len(chosen) == top:
            break
        a, b = found[o], found[i]
        pair = (
            frozenset((a.clip, b.clip))
            if a.clip != b.clip
            else frozenset((a.clip, f"{min(a.shot, b.shot)}-{max(a.shot, b.shot)}"))
        )
        if pair in paired:
            continue
        paired.add(pair)
        chosen.append(
            Match(
                a.clip, round(a.end / rate[a.clip], 3), b.clip, round(b.start / rate[b.clip], 3),
                round(math.degrees(math.atan2(a.vy, a.vx)) % 360, 1),
                round(math.degrees(math.atan2(b.vy, b.vx)) % 360, 1),
                round(float(speed[o]), 3), round(float(speed[i]), 3), round(float(score[o, i]), 3),
            )
        )  # fmt: skip
    return chosen


def title_window(plan: Plan) -> tuple[float, float]:
    """Edit seconds the title is on screen."""
    start = plan.big_drop_s + TITLE_DELAY_S
    return start, min(plan.duration_s, start + TITLE_S)


def title_looks(plan: Plan) -> list[tuple[str, float]]:
    """(clip, source seconds) to check for faces: the start and middle of every shot the
    title sits over. A handful of frames, however long the edit."""
    start, end = title_window(plan)
    looks: list[tuple[str, float]] = []
    for cut in plan.cuts:
        a, b = max(start, cut.at_s), min(end, cut.at_s + cut.length_s)
        if b <= a:
            continue
        frames = max(1, round(cut.length_s * EDIT_FPS))
        speed = consumed_s(cut.speed, frames) / cut.length_s  # source seconds per edit second
        for t in (a, (a + b) / 2):
            looks.append((cut.clip, round(cut.src_s + (t - cut.at_s) * speed, 3)))
    return looks


def title_band(faces: list[Face]) -> str:
    """The band covering the least face (summed share of each face's height in the band);
    the lower third on a tie: it is where a title is expected."""
    cost = {
        band: sum(overlap(face, top, bottom) for face in faces)
        for band, (top, bottom) in TITLE_BANDS.items()
    }
    return min(TITLE_BANDS, key=lambda band: (cost[band], band != "low"))


# The finish's look as data (patch it, compare values with `variants`): film halation,
# contrast, vignette and grain strengths, and the zoom punch on drops.
LOOK = {"halation": 0.45, "contrast": 0.18, "vignette": 0.32, "grain": 0.04, "punch": 0.15}
# The footage's own palette as a split-tone: lift pushes shadows toward the average hue of
# its darkest quarter, gain pushes highlights toward its brightest quarter's. Chroma is
# rgb / luma - 1 (0 = gray); PALETTE_FULL of it is full strength, so near-gray footage
# gets a near-neutral grade instead of a normalised (amplified) colour cast.
PALETTE_LIFT = 0.05
PALETTE_GAIN = 0.08
PALETTE_FULL = 0.15


def palette_look(
    shadow: tuple[float, float, float], highlight: tuple[float, float, float]
) -> dict[str, list[float]]:
    """``lift`` and ``gain`` (RGB, kx_grade's neutral is 0 / 1) from the chroma of the
    footage's shadows and highlights."""

    def toward(chroma: tuple[float, float, float], amount: float) -> list[float]:
        size = math.sqrt(sum(c * c for c in chroma))
        scale = amount * min(size / PALETTE_FULL, 1.0) / size if size > 1e-6 else 0.0
        return [round(c * scale, 4) for c in chroma]

    return {
        "lift": toward(shadow, PALETTE_LIFT),
        "gain": [round(1 + g, 4) for g in toward(highlight, PALETTE_GAIN)],
    }


def timeline_json(
    plan: Plan,
    clips: dict[str, tuple[str, Fraction]],
    music_src: str,
    title: str,
    band: str = "low",
    flows: dict[str, tuple[str, list[tuple[int, int, int]]]] | None = None,
    captions: str = "",
    palette: dict[str, float | list[float]] | None = None,
    sfx: list[Effect] | None = None,
    words: Sequence[tuple[float, float]] = (),
    size: tuple[int, int] = (1920, 1080),
    crops: dict[int, list[list[float | str]]] | None = None,
    fills: frozenset[str] = frozenset(),
) -> str:
    """The draft's data (timeline.json): everything an editor tweaks, so agents and the
    Studio change it with `patch` ops. ``clips``: name -> (src relative to the edit, fps).
    ``band``: where the title sits (title_band of the faces under it). A cut's length is
    not stored: it runs to the next cut's `at` (the edit sorts cuts by `at`). ``flows``:
    clip -> (its flow video relative to the edit, ranges [start, end, offset]) covering
    slow_spans; the runtime finds the range of each frame itself. ``fills``: clips much
    taller than the edit, shown whole over a blurred fill of themselves (`fit`)."""
    crops = crops or {}
    # No whip into or out of a shot shown whole over its fill: a whip covers the frame, so
    # the sides jumped from the whip's picture to the fill and back several times a second
    # (lint: strobing; ADR-077). Cuts are in time order: i - 1 is the shot before.
    still = {
        i for i, c in enumerate(plan.cuts) if fills & {c.clip, plan.cuts[i - 1].clip if i else ""}
    }
    data = {
        "frames": math.ceil(plan.duration_s * EDIT_FPS),
        "size": list(size),
        "title": title.upper(),
        "titleTop": band == "high",
        # tint scales the palette split-tone (0 = neutral): compare with variants /look/tint.
        "look": dict(LOOK) | {"tint": 1.0, "lift": [0.0] * 3, "gain": [1.0] * 3} | (palette or {}),
        "cuts": [
            {
                "at": c.at_s,
                "clip": c.clip,
                "src": c.src_s,
                "section": c.section,
                "drop": c.on_drop,
                "speed": [list(stop) for stop in c.speed],
                "whip": None if i in still else c.whip_deg,
                "match": c.match,
                # How hard a drop lands (0.3..1): its punch, shake, scale-in and impact.
                **({"hit": c.hit} if c.on_drop else {}),
                # Reframed (9:16): [[frame in the shot, subject x 0..1 of the source], ...].
                **({"crop": crops[i]} if i in crops else {}),
                # Much taller than the edit (9:16 in 16:9): whole, over a blur of itself.
                **({"fit": "blur"} if c.clip in fills else {}),
            }
            for i, c in enumerate(plan.cuts)
        ],
        "drops": list(plan.drops_s),
        "big": plan.big_drop_s,
        "clips": {
            name: [src, fps.numerator, fps.denominator] for name, (src, fps) in clips.items()
        },
        "music": music_src,
        "voice": _voice_json(plan, captions, words),
        "flows": {
            clip: [src, [list(r) for r in ranges]] for clip, (src, ranges) in (flows or {}).items()
        },
        # Synthesised sound effects (C2): src is an sfx: name, at edit seconds, gain a level.
        "sfx": [asdict(e) for e in sfx or []],
    }
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


# Sound effects a draft places (C2, kinetix.sfx), level = the track's gain. Restrained on
# purpose: only the big drop gets the full riser + sub + impact; every other drop's impact
# is SFX_GAINS["impact"] times its hit (drop_hits), so follow-up drops sound lighter too.
SFX_GAINS = {"riser": 0.45, "sub": 0.7, "impact_big": 0.6, "impact": 0.3, "whoosh": 0.3}
RISER_BEATS = 4  # one bar into the big drop
WHOOSH_S = 0.5  # centred on the whip's cut


@dataclass(frozen=True, slots=True)
class Effect:
    src: str  # an sfx: name (kinetix.sfx)
    at: float  # edit seconds it starts
    gain: float  # its level in the mix


def beat_period(music: Music) -> float:
    """Seconds per beat of the music (median beat gap; FALLBACK_PERIOD_S without beats)."""
    beats = sorted(music.beats_s)
    return float(np.median(np.diff(beats))) if len(beats) > 3 else FALLBACK_PERIOD_S


def sound_effects(plan: Plan, period_s: float) -> list[Effect]:
    """The draft's `sfx` list: {src (an sfx: name), at (edit seconds), gain}, in time order.
    A riser of one bar ENDS on the big drop, which also gets a sub drop and a full impact;
    every other drop a lighter impact; every whip a whoosh centred on its cut. Nothing
    inside the voice moment (it is the words' time)."""
    quiet = plan.voice or (math.inf, math.inf)
    placed: list[Effect] = []

    def put(kind: str, seconds: float, at: float, gain: float, seed: int) -> None:
        if at < 0 or at >= plan.duration_s or quiet[0] - seconds < at < quiet[1]:
            return
        name = f"sfx:{kind}?seconds={round(seconds, 3)}&seed={seed}"
        placed.append(Effect(name, round(at, 3), gain))

    big = plan.big_drop_s
    if big > 0:
        rise = min(4.0, max(1.0, RISER_BEATS * period_s))
        put("riser", rise, big - rise, SFX_GAINS["riser"], 0)
        put("sub", 2.5, big, SFX_GAINS["sub"], 0)
        put("impact", 1.2, big, SFX_GAINS["impact_big"], 0)
    hit_at = {c.at_s: c.hit for c in plan.cuts if c.on_drop}
    for k, drop in enumerate(plan.drops_s):
        if abs(drop - big) > 1 / EDIT_FPS:
            hit = hit_at.get(drop, 1.0)
            put("impact", 0.8, drop, round(SFX_GAINS["impact"] * hit, 3), k + 1)
    for k, cut in enumerate(c for c in plan.cuts if c.whip_deg is not None):
        put("whoosh", WHOOSH_S, cut.at_s - WHOOSH_S / 2, SFX_GAINS["whoosh"], k)
    return sorted(placed, key=lambda e: e.at)


def _voice_json(
    plan: Plan, captions: str, words: Sequence[tuple[float, float]]
) -> dict[str, object] | None:
    """The voice moment for the edit: its shot's clip and clip seconds, its edit seconds,
    the caption file (phrases in clip seconds) and the music's gain under it: `duck` the
    level, `gain` its curve along the words (duck_curve)."""
    cut = next((c for c in plan.cuts if c.voice), None)
    if cut is None or plan.voice is None:
        return None
    at, end = plan.voice
    return {
        "clip": cut.clip,
        "src": cut.src_s,
        "at": at,
        "end": end,
        "captions": captions,
        "duck": DUCK,
        "gain": duck_curve((at, end), cut.src_s, words),
    }


# The draft's engine: plain SDK code that renders timeline.json (A9 moved it out of this
# module; it is an edit like any other, so it lives with the runtime's own pages).
DRAFT_HTML = Path(__file__).parent / "runtime" / "draft.html"
