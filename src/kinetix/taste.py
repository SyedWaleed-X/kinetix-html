"""Taste rules an editor would flag, as pure functions over numbers and source text.

Rhythm rules read what the viewer actually gets (cuts, beats and motion analysed from the
exported video), so they hold however the edit was written. Code rules read edit.html for
the habits SKILL.md bans. Every finding names a time and a fix an agent can act on.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass
from itertools import pairwise

# Penalty per finding and the most one rule can cost: a 40-cut edit that is all off-beat is
# bad, but not 120 points bad, and one rule must not hide every other.
WEIGHTS: dict[str, tuple[int, int]] = {
    "drop_mid_shot": (8, 24),
    "off_beat_cut": (3, 24),
    "equal_run": (5, 15),
    "frozen": (4, 12),
    "system_font": (10, 10),
    "one_ease": (5, 5),
    "opacity_only": (3, 12),
}

# Families that read as "default UI", never as a design choice (SKILL.md taste bans).
SYSTEM_FONTS = frozenset(
    name.casefold()
    for name in (
        "Arial", "Arial Black", "Helvetica", "Helvetica Neue", "Impact", "Times New Roman", "Times",
        "Comic Sans MS", "Verdana", "Tahoma", "Segoe UI", "Calibri", "Georgia",
        "Trebuchet MS", "Courier New", "Roboto", "system-ui", "-apple-system",
    )
)  # fmt: skip


MIN_BEATS = 3  # two intervals already fix a grid; short clips lose edge beats to the tracker


@dataclass(frozen=True, slots=True)
class Finding:
    rule: str
    time_s: float | None  # where in the edit; None = the whole edit's code
    message: str
    fix: str


def beat_tolerance(fps: float) -> int:
    """Frames a cut may sit off the grid: beat trackers wobble ~20-30 ms, so 40 ms or 1 frame."""
    return max(1, round(0.04 * fps))


def _near(sorted_frames: list[int], frame: int, tolerance: int) -> bool:
    i = bisect_left(sorted_frames, frame - tolerance)
    return i < len(sorted_frames) and sorted_frames[i] <= frame + tolerance


# Share of audio onsets that land on the beat grid (beats + half-beats) for the beat rules
# to apply. A beat tracker always returns a regular grid, even over speech, and phrases
# after a pause read as "drops": the captions example scored 73 on 5 false dead drops.
# Measured on our exports: music 0.97, speech 0.79-0.82 (one track, one TTS voice: thin).
PULSE_MIN = 0.9


def pulse(onsets: list[int], beats: list[int], fps: float) -> float:
    """How strongly the audio follows its beat grid: the fraction of onsets on it, 0..1."""
    if len(beats) < MIN_BEATS:
        return 0.0
    tol = max(1, round(0.035 * fps))
    grid = sorted({*beats, *((a + b) // 2 for a, b in pairwise(beats))})
    inside = [o for o in onsets if beats[0] - tol <= o <= beats[-1] + tol]
    if not inside:
        return 0.0
    return sum(_near(grid, o, tol) for o in inside) / len(inside)


def visual_hit(motion: list[float], frame: int, tolerance: int, fps: float) -> bool:
    """A punch, flash, slam or whip on ``frame``: picture change near it at least 3x the
    median of the second around it. Measured on the examples: a title slam that moves a
    tenth of the frame is 3.2x, flashes and punches 50-150x, an untouched drop 1.4x.
    """
    lo, hi = max(0, frame - round(fps)), min(len(motion), frame + round(fps))
    # Hits peak a frame or three after the drop's onset (measured: +3 frames at 60 fps on
    # the wolf flash); within ~50 ms picture and sound still read as one event.
    reach = max(tolerance, round(0.05 * fps))
    near = motion[max(0, frame - reach) : frame + reach + 1]
    if not near or hi <= lo:
        return False
    around = sorted(motion[lo:hi])[(hi - lo) // 2]
    return max(near) >= max(3 * around, 0.005)  # floor: encoder noise is ~0.001-0.002


def rhythm(
    cuts: list[int],
    beats: list[int],
    drops: list[int],
    motion: list[float],
    fps: float,
) -> list[Finding]:
    """Cuts vs the beat grid and drops, shot-length runs, frozen picture. Frames are indices."""
    found: list[Finding] = []
    tol = beat_tolerance(fps)
    if len(beats) >= MIN_BEATS:
        # Half-beats count as on the grid: eighth-note cuts are a real rhythm, not a miss.
        # Drops do too: they are energy onsets, often between tracked beats, and the drop
        # rule below asks for a cut there (the first version flagged the director's own
        # drop cuts as off-beat).
        grid = sorted({*beats, *((a + b) // 2 for a, b in pairwise(beats)), *drops})
        for cut in cuts:
            if beats[0] - tol <= cut <= beats[-1] + tol and not _near(grid, cut, tol):
                nearest = min(grid, key=lambda g: abs(g - cut))
                found.append(
                    Finding(
                        "off_beat_cut",
                        round(cut / fps, 3),
                        f"cut {abs(nearest - cut)} frames off the beat grid",
                        f"move the cut to frame {nearest} ({nearest / fps:.3f} s)",
                    )
                )
        for drop in drops:
            if not _near(cuts, drop, tol) and not visual_hit(motion, drop, tol, fps):
                found.append(
                    Finding(
                        "drop_mid_shot",
                        round(drop / fps, 3),
                        "nothing happens on the drop: no cut, no visual hit",
                        f"cut (or hit: punch, flash, colour) on frame {drop}",
                    )
                )
    starts = [0, *cuts]
    lengths = [b - a for a, b in pairwise(starts)]
    run = 1
    for i in range(1, len(lengths) + 1):
        if i < len(lengths) and abs(lengths[i] - lengths[i - 1]) <= 1:
            run += 1
            continue
        if run >= 4:
            first = i - run
            found.append(
                Finding(
                    "equal_run",
                    round(starts[first] / fps, 3),
                    f"{run} shots in a row of {lengths[first] / fps:.2f} s: a metronome",
                    "vary the lengths (e.g. 2-1-1-4 beats), keep the long one for a reveal",
                )
            )
        run = 1
    # A held picture (motion ~0) longer than 1.5 s reads as a freeze unless it is a title.
    still, hold = 0, round(1.5 * fps)
    for i, m in enumerate([*motion, 1.0]):
        if m < 0.002:
            still += 1
            continue
        if still >= hold:
            found.append(
                Finding(
                    "frozen",
                    round((i - still) / fps, 3),
                    f"{still / fps:.1f} s with no motion at all",
                    "drift it (slow push, parallax, grain) or cut it shorter",
                )
            )
        still = 0
    return found


_FAMILY = re.compile(r"font(?:-family)?\s*:\s*([^;{}]+)", re.IGNORECASE)
_FACE = re.compile(r"@font-face\s*{[^}]*font-family\s*:\s*['\"]?([^;'\"}]+)", re.IGNORECASE)
_EASE = re.compile(r"ease\s*:\s*['\"]([\w.()-]+)['\"]")
_ENTRANCE = re.compile(r"\.from\(\s*[^,]+,\s*{([^{}]*)}")
_TWEEN_KEYS = re.compile(r"(\w+)\s*:")
_TIMING_KEYS = frozenset(
    {
        *("duration", "ease", "delay", "stagger", "each", "from", "amount", "repeat", "yoyo"),
        *("onComplete", "onStart", "immediateRender"),
    }
)


def code(source: str, library: frozenset[str]) -> list[Finding]:
    """Habits SKILL.md bans, read from edit.html: default fonts, one easing, fade-only entrances."""
    found: list[Finding] = []
    own = {m.group(1).strip().casefold() for m in _FACE.finditer(source)}
    known = {name.casefold() for name in library} | own
    system: set[str] = set()
    for match in _FAMILY.finditer(source):
        for raw in match.group(1).split(","):
            name = raw.strip().strip("'\"").casefold()
            if name in SYSTEM_FONTS and name not in known:
                system.add(raw.strip().strip("'\""))
    if system:
        found.append(
            Finding(
                "system_font",
                None,
                f"default UI type on screen: {', '.join(sorted(system))}",
                "use a library family (new_edit lists them) or your own @font-face file",
            )
        )
    eases = [m.group(1) for m in _EASE.finditer(source)]
    if len(eases) >= 5 and len(set(eases)) == 1:
        found.append(
            Finding(
                "one_ease",
                None,
                f"all {len(eases)} tweens use '{eases[0]}': every move feels the same",
                "snap in (expo.out), settle (back.out), drift (sine.inOut): ease by intent",
            )
        )
    for match in _ENTRANCE.finditer(source):
        keys = {k for k in _TWEEN_KEYS.findall(match.group(1)) if k not in _TIMING_KEYS}
        if keys and keys <= {"opacity", "autoAlpha"}:
            line = source.count("\n", 0, match.start()) + 1
            found.append(
                Finding(
                    "opacity_only",
                    None,
                    f"edit.html line {line}: an entrance that only fades",
                    "give it travel or scale (y, scale, clipPath, letter stagger) with the fade",
                )
            )
    return found


def score(findings: list[Finding]) -> int:
    """100 minus capped penalties per rule."""
    cost: dict[str, int] = {}
    for f in findings:
        each, cap = WEIGHTS[f.rule]
        cost[f.rule] = min(cap, cost.get(f.rule, 0) + each)
    return max(0, 100 - sum(cost.values()))
