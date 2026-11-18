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
import itertools
import json
import math
from dataclasses import dataclass
from fractions import Fraction

import numpy as np

from kinetix.faces import Face, overlap

EDIT_FPS = 60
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
# The runtime's eases (kinetix.js `ease`) that SPEEDS uses, mirrored so the planner integrates
# the same curve the edit plays.
EASES = {
    "linear": lambda t: t,
    "inCubic": lambda t: t**3,
    "inExpo": lambda t: 0.0 if t <= 0 else 2 ** (10 * t - 10),
}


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


def cut_times(music: Music, length: float) -> list[tuple[float, str]]:
    """(start, section) for every shot: cuts on beats, every drop a cut, varied lengths."""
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
        step = next(cycles[section])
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
            return va + (vb - va) * EASES[ease]((f - fa) / (fb - fa))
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


def plan(
    footage: list[Footage], music: Music, seconds: float = 0.0, voice: Voice | None = None
) -> Plan:
    """The draft: cut times from the music, footage for each from the analysis. ``voice``:
    a moment of a clip's own speech, given one real-time shot clear of drops and the title
    (its cuts inside are dropped; the music ducks under it in the edit)."""
    length = min(music.duration_s, seconds) if seconds > 0 else music.duration_s
    starts = cut_times(music, length)
    drops = [d for d in music.drops_s if d < length]
    big = drops[1] if len(drops) > 1 else (drops[0] if drops else 0.0)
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
    palette: dict[str, list[float]] | None = None,
) -> str:
    """The draft's data (timeline.json): everything an editor tweaks, so agents and the
    Studio change it with `patch` ops. ``clips``: name -> (src relative to the edit, fps).
    ``band``: where the title sits (title_band of the faces under it). A cut's length is
    not stored: it runs to the next cut's `at` (the edit sorts cuts by `at`). ``flows``:
    clip -> (its flow video relative to the edit, ranges [start, end, offset]) covering
    slow_spans; the runtime finds the range of each frame itself."""
    data = {
        "frames": math.ceil(plan.duration_s * EDIT_FPS),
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
                "whip": c.whip_deg,
                "match": c.match,
            }
            for c in plan.cuts
        ],
        "drops": list(plan.drops_s),
        "big": plan.big_drop_s,
        "clips": {
            name: [src, fps.numerator, fps.denominator] for name, (src, fps) in clips.items()
        },
        "music": music_src,
        "voice": _voice_json(plan, captions),
        "flows": {
            clip: [src, [list(r) for r in ranges]] for clip, (src, ranges) in (flows or {}).items()
        },
    }
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def _voice_json(plan: Plan, captions: str) -> dict[str, object] | None:
    """The voice moment for the edit: its shot's clip and clip seconds, its edit seconds,
    the caption file (phrases in clip seconds) and the music's gain under it."""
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
    }


EDIT_HTML = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<title>draft</title>
<!--
  First draft from `kinetix draft`: cuts on the music's beats, every drop a cut, a calm
  build, fast runs that hang on each cut and accelerate out (speed ramps), a ramp into each
  drop, a breath before later drops, whips only where the footage really moves, slow
  motion warped along optical flow (flow/), motion blur on punches; monochrome
  until the big drop, where colour floods in and the title lands. Everything below is yours
  to change. The DATA is timeline.json next to this file (cuts: edit seconds, clip, source
  seconds, speed stops, whip direction; drops; title; look values): change it with
  `kinetix patch` ops, compare values with `kinetix variants`, look with `kinetix review`.
  The engine below is plain Kinetix SDK code: change it freely too.
-->
<style>
  #title { width: 1700px; font: 900 132px/1 "Archivo", sans-serif; font-stretch: 112%;
    letter-spacing: -0.01em; color: #f4f0e8; white-space: nowrap;
    /* The layer is captured at this box: letters rise in from 110 px below and leave 70 px
       above, so the box must hold them (unpadded, exiting letters were sliced at its top
       edge into stray bars). Symmetric, so the drawn centre does not move. */
    padding: 130px 0; }
  #title span { display: inline-block; }
  /* The voice moment's captions: words arrive with the voice (never before), the one being
     spoken rises into place, said words step back. Same width in every state. */
  #voice { width: 1920px; height: 1080px; position: relative; }
  #cap { position: absolute; left: 160px; bottom: 140px; width: 1600px;
    font: 760 84px/1.05 "Archivo", sans-serif; letter-spacing: -0.02em; color: #fffaf2;
    opacity: clamp(0, calc(var(--out, 1) / 0.3), 1); }
  #cap .w { display: inline-block; }
  #cap .w[data-state="future"] { opacity: 0; }
  #cap .w[data-state="active"] { translate: 0 calc(pow(1 - var(--p), 3) * 0.28em); }
  #cap .w[data-state="past"] { color: #d8d1c6; }
  #title .gap { width: 0.3em; }
</style>
<div id="title"></div>
<div id="voice"><div id="cap"></div></div>
<script src="/kinetix.js"></script>
<script src="/lib/gsap.min.js"></script>
<script src="/__kinetix/json?src=timeline.json&as=TIMELINE"></script>
<script>
  const DRAFT = window.TIMELINE;
  const LOOK = DRAFT.look;

  const K = Kinetix;
  const FPS = 60;
  const k = K.edit({ size: [1920, 1080], fps: FPS, frames: DRAFT.frames });
  const at = (seconds) => Math.round(seconds * FPS);
  const clips = Object.fromEntries(
    Object.entries(DRAFT.clips).map(([name, [src]]) => [name, k.video(src)]));
  const clipFps = (name) => DRAFT.clips[name][1] / DRAFT.clips[name][2];
  // A voice moment (DRAFT.voice): one clip's own words play over its real-time shot, the
  // music ducks under them (gain stops, 0.2 s ramps) and the words are captioned.
  const VOICE = DRAFT.voice || null;
  const duckFrom = VOICE ? at(VOICE.at) : 0, duckTo = VOICE ? at(VOICE.end) : 0;
  const duck = VOICE ? [[duckFrom - 12, 1], [duckFrom, VOICE.duck], [duckTo, VOICE.duck],
    [duckTo + 12, 1]].filter(([f]) => f >= 0) : 1;
  k.audio(DRAFT.music, { gain: duck });
  if (VOICE) {
    const length = duckTo - duckFrom;
    k.audio(DRAFT.clips[VOICE.clip][0], { at: duckFrom, from: VOICE.src, length });
  }
  const LINES = VOICE && VOICE.captions ? k.data(VOICE.captions) : null;
  const DROPS = DRAFT.drops.map(at);
  // The footage's own palette as a split-tone, scaled by look.tint (0 = neutral grade).
  const tint = LOOK.tint ?? 0;
  const TONE = { lift: (LOOK.lift || [0, 0, 0]).map((v) => v * tint),
    gain: (LOOK.gain || [1, 1, 1]).map((v) => 1 + (v - 1) * tint) };
  // Optical flow for the slow parts (kinetix flow): in-betweens warp instead of ghosting.
  const FLOWS = Object.fromEntries(Object.entries(DRAFT.flows || {})
    .map(([clip, [src, ranges]]) => [clip, [k.video(src), ranges]]));
  const BIG = at(DRAFT.big);

  // Each shot plays its own speed curve (k.ramp): a run hangs on its cut and accelerates
  // out, a drop hangs longer, the shot before a drop ramps up into it. `speed` stops are
  // [frame in the shot, speed, ease]: change them like any keyframes.
  const sorted = [...DRAFT.cuts].sort((a, b) => a.at - b.at);
  const CUTS = sorted.map((c, i) => ({ ...c, start: at(c.at), t: k.ramp(c.speed),
    len: (i + 1 < sorted.length ? sorted[i + 1].at : DRAFT.frames / FPS) - c.at,
    realTime: c.speed.length === 1 && c.speed[0][1] === 1 }));
  const sourceTime = (c, f) => c.src + c.t(f - c.start);
  const shotAt = (f) => { // binary search: the last shot starting at or before f
    let lo = 0, hi = CUTS.length;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (CUTS[mid].start <= f) lo = mid; else hi = mid;
    }
    return lo;
  };

  const footage = k.shader(`
    uniform float sat;    // 0 = monochrome
    uniform vec3 lift; uniform vec3 gain; // the footage's palette split-tone (look.tint)
    uniform float punch;  // zoom punch on drops, 0..1
    uniform float reach;  // how far the punch zooms (look.punch)
    uniform float floor_; // 0..1: the third under the title falls off while it is up
    uniform float top_;   // 1: the title (and the falloff) is in the upper third
    vec4 pixel(vec2 uv) {
      vec4 c = tex(uv);
      if (punch > 0.01) c = mix(c, kx_zoomblur(uv, vec2(0.5, 0.45), punch * reach), punch);
      vec3 graded = kx_grade(c.rgb, lift, vec3(1.0), gain, sat);
      float under = mix(smoothstep(0.55, 0.95, uv.y), smoothstep(0.45, 0.05, uv.y), top_);
      return vec4(graded * (1.0 - 0.7 * floor_ * under), 1.0);
    }`);
  // A whip only where the footage moves: in the outgoing shot's own flow direction.
  const whip = k.shader(`
    uniform float p; uniform float deg; uniform float sat; uniform float floor_;
    uniform vec3 lift; uniform vec3 gain;
    uniform float top_;
    vec4 pixel(vec2 uv) {
      vec3 c = kx_grade(kx_whip(uv, p, deg, 0.45).rgb, lift, vec3(1.0), gain, sat);
      float under = mix(smoothstep(0.55, 0.95, uv.y), smoothstep(0.45, 0.05, uv.y), top_);
      return vec4(c * (1.0 - 0.7 * floor_ * under), 1.0);
    }`);
  const WHIP = 5; // half a whip, in frames: the cut sits in the middle
  // The contrast plan: no colour until the big drop, then a fast flood that settles.
  const saturation = (f) => (BIG > 0
    ? K.key(f, [[0, 0], [BIG, 0], [BIG + 8, 1.3, 'outExpo'], [BIG + 70, 1.05, 'inOutCubic']]) : 1);
  // Type contrast without a box: while the title is up, the lower third under it falls off
  // (lint caught off-white type at 2.3:1 over bright grass in a draft).
  const TOP = DRAFT.titleTop ? 1 : 0;
  const TITLE_IN = BIG + 2, TITLE_OUT = Math.min(DRAFT.frames, BIG + 2 + at(3.2));
  // It follows the title whenever there is one (no drops: the title opens the edit).
  const floorAt = (f) => K.key(f, [[TITLE_IN - 6, 0], [TITLE_IN + 10, 1, 'outCubic'],
    [TITLE_OUT - 20, 1], [TITLE_OUT, 0, 'inOutCubic']]);

  // Captions sit low: while they are up, the floor under them falls off instead.
  const voiceFloor = (f) => (VOICE ? K.key(f, [[duckFrom - 6, 0], [duckFrom + 10, 1, 'outCubic'],
    [duckTo - 10, 1], [duckTo, 0, 'inOutCubic']]) : 0);
  const floorOf = (f) => Math.max(floorAt(f), voiceFloor(f));
  const topOf = (f) => (voiceFloor(f) > 0 ? 0 : TOP);

  k.scene('picture', 0, DRAFT.frames, (s) => {
    const f = s.frame;
    const i = shotAt(f), cut = CUTS[i];
    const local = f - cut.start;
    const [dx, dy] = K.shake(f, 12 * K.pulse(f, DROPS, 14, 2), 3);
    const progress = local / (cut.len * FPS);
    const scale = cut.drop ? K.key(local, [[0, 1.14], [10, 1.03, 'outExpo']])
      : cut.section === 'run' ? 1.03 + 0.05 * progress : 1.0 + 0.04 * progress;
    const sat = saturation(f);
    const next = CUTS[i + 1];
    const whipping = next && next.whip !== null && next.start - f <= WHIP ? [cut, next]
      : cut.whip !== null && i && local < WHIP ? [CUTS[i - 1], cut] : null;
    if (whipping) {
      const [from, to] = whipping;
      const p = (f - to.start + WHIP) / (2 * WHIP);
      const fromFrame = Math.round(clips[from.clip].frameOf(sourceTime(from, f)));
      s.draw(clips[to.clip], {
        time: sourceTime(to, Math.max(f, to.start)), x: 960 + dx, y: 540 + dy, scale,
        shader: whip,
        uniforms: { p, deg: to.whip, sat, floor_: floorOf(f), top_: topOf(f), ...TONE },
        textures: { from: [clips[from.clip], fromFrame] },
      });
      return;
    }
    // Real-time shots show whole source frames (a 30 fps clip in a 60 fps edit repeats each
    // frame); a fractional `time` would blend neighbours: right for a ramp, ghosting at 1x.
    const timing = cut.realTime
      ? { start: Math.round(cut.src * clipFps(cut.clip)) } : { time: sourceTime(cut, f) };
    // motionBlur: punches and shakes move the whole frame; never on a shot's first frame,
    // where the previous pose belongs to another shot.
    s.draw(clips[cut.clip], {
      ...timing, x: 960 + dx, y: 540 + dy, scale, shader: footage, motionBlur: local > 0,
      flow: FLOWS[cut.clip],
      uniforms: { sat, punch: K.pulse(f, DROPS, 20), reach: LOOK.punch, floor_: floorOf(f), ...TONE,
        top_: topOf(f) },
    });
  });

  // Title: letters rise in from the centre two frames after the big drop's ink frames,
  // lower third, then leave upward. GSAP, frame-exact (the runtime owns its clock).
  const title = k.html('#title');
  const letters = [...DRAFT.title].map((ch) => {
    const span = document.createElement('span');
    if (ch === ' ') span.className = 'gap'; else span.textContent = ch;
    return document.querySelector('#title').appendChild(span);
  });
  const landing = (BIG + 2) / FPS;
  gsap.timeline({ delay: landing })
    .from(letters, { y: 110, opacity: 0, filter: 'blur(12px)', duration: 0.7, ease: 'expo.out',
      stagger: { each: 0.035, from: 'center' } })
    .from('#title', { fontStretch: '75%', duration: 1.6, ease: 'power3.out' }, 0)
    .to(letters, { y: -70, opacity: 0, duration: 0.45, ease: 'power2.in',
      stagger: { each: 0.025, from: 'edges' } }, 2.4);
  // Lower third unless faces own it (the draft checked the shots under the title).
  k.scene('title', TITLE_IN, TITLE_OUT, (s) => s.draw(title, { y: TOP ? 220 : 860 }));

  if (VOICE && LINES) {
    const stage = k.html('#voice'), cap = document.getElementById('cap');
    k.scene('voice', duckFrom, duckTo, (s) => {
      K.captionInto(cap, K.caption(VOICE.src + s.frame / FPS, LINES.value));
      s.draw(stage);
    });
  }

  // Finish over everything: ink frames on the big drop, one negative frame on the others,
  // warm halation, contrast, vignette, grain.
  const finish = k.shader(`
    uniform float ink;
    uniform float flash;
    uniform float halation; uniform float contrast; uniform float vignette; uniform float grain;
    vec4 pixel(vec2 uv) {
      vec3 c = tex(uv).rgb;
      c += kx_halation(uv, 0.85, 34.0, vec3(1.0, 0.5, 0.3)) * halation;
      c = kx_contrast(c, contrast);
      c = kx_vignette(c, uv, vignette, 0.7);
      c = kx_ink(c, 0.5, 0.02, ink);
      c = kx_invert(c, flash);
      return vec4(kx_grain(c, grain), 1.0);
    }`);
  k.scene('finish', 0, DRAFT.frames, (s) => {
    const f = s.frame;
    const inked = BIG > 0 && (f === BIG || f === BIG + 1);
    const flash = DROPS.some((d) => d !== BIG && f === d);
    s.post(finish, { ink: inked ? 1 : 0, flash: flash ? 1 : 0, halation: LOOK.halation,
      contrast: LOOK.contrast, vignette: LOOK.vignette, grain: LOOK.grain });
  });
</script>
</html>
"""
