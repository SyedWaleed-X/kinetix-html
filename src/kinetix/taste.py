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
from typing import Any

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
    # The floor (PLAYBOOK Card 10): a music edit with no space at all, or with nothing built
    # from its own passes, is a template edit however clean its cuts.
    "flat_edit": (12, 12),
    "no_signature": (10, 10),
    # Safety, not taste: one strobe costs as much as the worst taste rule.
    "strobe": (30, 30),
    "low_contrast": (6, 18),
    "type_over_face": (8, 16),
    "tiny_type": (6, 12),
    # Not taste: a file whose frames are off their grid plays wrong everywhere. Scores 0.
    "broken_timing": (100, 100),
    # Nor are these: the delivered file does not hold the picture or the sound (artefact.py).
    "black_frames": (100, 100),
    "frozen_frames": (50, 100),
    "dead_audio": (50, 50),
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
# Read on the stronger half of the onsets over beats held to a grid-fitted tempo (ADR-086):
# speech 0.65 (was 0.79-0.82 on all onsets with librosa's free beats), a 168 BPM DnB export
# 0.82, the 99 BPM draft music 0.88, the montage 1.0. A loose phonk track (808 slides,
# triplet hats) still reads 0.56-0.72: its rhythm rules stay off until a drum stem lands.
PULSE_MIN = 0.75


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


FREE_GAP = 2.5  # a gap this many usual beats long is free time, not one or two missed beats


def rhythm(
    cuts: list[int],
    beats: list[int],
    drops: list[int],
    motion: list[float],
    fps: float,
    soft_drops: list[int] | None = None,
) -> list[Finding]:
    """Cuts vs the beat grid and drops, shot-length runs, frozen picture. Frames are indices.
    ``drops`` must be hit; a cut on any of ``soft_drops`` (default: ``drops``) is on the
    grid (ears.DROP_MARGIN: borderline drops flip between a song and its re-encode)."""
    found: list[Finding] = []
    tol = beat_tolerance(fps)
    if len(beats) >= MIN_BEATS:
        # Half-beats count as on the grid: eighth-note cuts are a real rhythm, not a miss.
        # Drops do too: they are energy onsets, often between tracked beats, and the drop
        # rule below asks for a cut there (the first version flagged the director's own
        # drop cuts as off-beat).
        halves = [(a + b) // 2 for a, b in pairwise(beats)]
        # A slow beat (<= 100 BPM) is often the tracker hearing half-time (Beat This! read a 150
        # BPM half-time cue as 75): its quarters are the real eighths, a real rhythm too.
        slow = (
            len(beats) > 2
            and sorted(b - a for a, b in pairwise(beats))[len(beats) // 2 - 1] >= 0.6 * fps
        )
        quarters = (
            [(a + h) // 2 for a, h in zip(beats, halves, strict=False)]
            + [(h + b) // 2 for h, b in zip(halves, beats[1:], strict=False)]
            if slow
            else []
        )
        grid = sorted({*beats, *halves, *quarters, *drops, *(soft_drops or [])})
        # Free time (a held chorus, a spoken bridge): the tracker hears no beat for longer than
        # a missed one, so nothing there is off it (a 1905 quartet's rubato choruses, 2026-12-15).
        usual = sorted(b - a for a, b in pairwise(beats))[(len(beats) - 1) // 2]
        free = [(a + tol, b - tol) for a, b in pairwise(beats) if b - a > FREE_GAP * usual]
        for cut in cuts:
            if any(a < cut < b for a, b in free):
                continue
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


# WCAG 2.3.1 general flash: a flash is a pair of opposing changes in relative luminance of
# >= 0.10 where the darker state is below 0.80; more than 3 flashes (6 transitions) in any
# one second fails. Counted per region the size of WCAG's 25 % of the field (quarters) and
# for the whole frame.
FLASH_DELTA = 0.10
FLASH_DARK = 0.80
FLASHES_PER_S = 3
REGIONS = ("frame", "top-left", "top-right", "bottom-left", "bottom-right")


def transitions(light: list[float]) -> list[int]:
    """Frames where luminance has swung >= FLASH_DELTA against its last extreme (hysteresis,
    so slow drifts and noise never count), with the darker side below FLASH_DARK."""
    found: list[int] = []
    if not light:
        return found
    high = low = light[0]  # extremes since the last transition
    trend = 0  # +1 rising, -1 falling, 0 unknown
    for i, value in enumerate(light):
        high, low = max(high, value), min(low, value)
        if trend >= 0 and high - value >= FLASH_DELTA and value < FLASH_DARK:
            found.append(i)
            trend, high, low = -1, value, value
        elif trend <= 0 and value - low >= FLASH_DELTA and low < FLASH_DARK:
            found.append(i)
            trend, high, low = 1, value, value
    return found


def _flash_spans(marks: list[int], window: int) -> list[tuple[int, int]]:
    """[start, end] frames where more than FLASHES_PER_S flashes fall within one window,
    extended while the flashing continues."""
    spans: list[tuple[int, int]] = []
    for i in range(len(marks) - 2 * FLASHES_PER_S):
        first, last = marks[i], marks[i + 2 * FLASHES_PER_S]
        if last - first >= window:
            continue
        if spans and first <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], last))
        else:
            spans.append((first, last))
    return spans


def strobe(luma: list[list[float]], fps: float) -> list[Finding]:
    """One finding per stretch with more than 3 flashes in a second, naming every region
    (whole frame, quarters) that flashes in it: a flashing quarter also moves the frame."""
    window = max(1, round(fps))
    spans = sorted(
        (a, b, name)
        for region, name in enumerate(REGIONS)
        for a, b in _flash_spans(transitions([row[region] for row in luma]), window)
    )
    merged: list[tuple[int, int, list[str]]] = []
    for a, b, name in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b), [*merged[-1][2], name])
        else:
            merged.append((a, b, [name]))
    return [
        Finding(
            "strobe",
            round(a / fps, 3),
            f"more than {FLASHES_PER_S} flashes a second for {(b - a) / fps:.1f} s "
            f"({', '.join(dict.fromkeys(names))}): a seizure risk (WCAG 2.3.1)",
            "space flashes >= 1/3 s apart, cut their luminance swing below 10 %, "
            "or shrink them under a quarter of the frame",
        )
        for a, b, names in merged
    ]


# Type contrast: WCAG large-text AA. Titles and captions are large text; below 3:1 they
# melt into the plate.
MIN_CONTRAST = 3.0
MIN_COVERAGE = 0.002  # share of sampled pixels that must be type for a frame to count
MIN_LOW_S = 0.5  # how long type must stay low-contrast to be a finding


def contrast(samples: list[dict[str, float]], fps: float) -> list[Finding]:
    """One finding per stretch of sampled frames whose type sits below MIN_CONTRAST.
    A sample: {frame, coverage, text, plate, ratio} (luminances 0..1)."""
    found: list[Finding] = []
    bad = [s for s in samples if s["coverage"] >= MIN_COVERAGE and s["ratio"] < MIN_CONTRAST]
    stretch: list[dict[str, float]] = []
    step = min((b["frame"] - a["frame"] for a, b in pairwise(samples)), default=1)
    for sample in [*bad, None]:
        if sample is not None and (not stretch or sample["frame"] - stretch[-1]["frame"] <= step):
            stretch.append(sample)
            continue
        # Half a second at least: a title fading in passes through low contrast on its way.
        if stretch and stretch[-1]["frame"] - stretch[0]["frame"] + step >= MIN_LOW_S * fps:
            worst = min(stretch, key=lambda s: s["ratio"])
            lighter = worst["text"] > worst["plate"]
            found.append(
                Finding(
                    "low_contrast",
                    round(stretch[0]["frame"] / fps, 3),
                    f"type at {worst['ratio']:.1f}:1 against the picture under it for "
                    f"{(stretch[-1]['frame'] - stretch[0]['frame']) / fps + step / fps:.1f} s "
                    f"(text {worst['text']:.2f} vs plate {worst['plate']:.2f}; large type "
                    f"needs {MIN_CONTRAST:.0f}:1)",
                    (
                        "darken the plate under the type (a graded falloff, not a box)"
                        if lighter
                        else "lighten the plate under the type"
                    )
                    + " or change the ink; dark ink on bright plates, light ink on dark",
                )
            )
        stretch = [sample] if sample is not None else []
    return found


# The smallest line of type (its rows, top of the tallest glyph to the bottom of the lowest)
# as a share of the frame's SHORT side, measured in the page (kinetix.js measure). A phone held
# upright shows that side across ~7 cm: 24/1080 of it is ~1.5 mm, the smallest cap height that
# reads at arm's length (9 pt print). The cold ad's tagline (24 px mono caps: ~17 px) is under.
TINY_CAP = 24 / 1080


def tiny_type(samples: list[dict[str, Any]], fps: float) -> list[Finding]:
    """One finding per stretch (>= MIN_LOW_S) where the smallest type on screen is under
    TINY_CAP: a tagline or label nobody can read on a phone."""
    found: list[Finding] = []
    small = [s for s in samples if 0 < s.get("glyph", 0) < TINY_CAP]
    step = min((b["frame"] - a["frame"] for a, b in pairwise(samples)), default=1)
    stretch: list[dict[str, Any]] = []
    for sample in [*small, None]:
        if sample is not None and (not stretch or sample["frame"] - stretch[-1]["frame"] <= step):
            stretch.append(sample)
            continue
        if stretch and stretch[-1]["frame"] - stretch[0]["frame"] + step >= MIN_LOW_S * fps:
            least = min(s["glyph"] for s in stretch)
            found.append(
                Finding(
                    "tiny_type",
                    round(stretch[0]["frame"] / fps, 3),
                    f"a line of type {least * 1080:.0f} px tall (per 1080 of the short side) for "
                    f"{(stretch[-1]['frame'] - stretch[0]['frame'] + step) / fps:.1f} s: "
                    "unreadable on a phone",
                    f"lines >= {TINY_CAP * 1080:.0f} px tall on a 1080 short side "
                    "(caps-only fonts ~34 px+), or cut the line: a label nobody reads is noise",
                )
            )
        stretch = [sample] if sample is not None else []
    return found


# Type covering this share of a face (grid cells) hides it; held MIN_LOW_S it is a finding.
FACE_COVER = 0.15


def type_over_face(samples: list[dict[str, Any]], fps: float) -> list[Finding]:
    """Stretches where type sits on a face. Samples carrying `face_cover` (2 Hz) count."""
    checked = [s for s in samples if "face_cover" in s]
    found: list[Finding] = []
    stretch: list[dict[str, Any]] = []
    gap = min((b["frame"] - a["frame"] for a, b in pairwise(checked)), default=1)
    for sample in [*checked, None]:
        hit = sample is not None and sample["face_cover"] >= FACE_COVER
        if hit and (not stretch or sample["frame"] - stretch[-1]["frame"] <= gap):
            stretch.append(sample)
            continue
        # Two samples at least: one 2 Hz sample alone is a word sliding past a face.
        held = stretch[-1]["frame"] - stretch[0]["frame"] + gap if stretch else 0
        if len(stretch) >= 2 and held >= MIN_LOW_S * fps:
            worst = max(s["face_cover"] for s in stretch)
            found.append(
                Finding(
                    "type_over_face",
                    round(stretch[0]["frame"] / fps, 3),
                    f"type covers {worst:.0%} of a face for "
                    f"{(stretch[-1]['frame'] - stretch[0]['frame'] + gap) / fps:.1f} s",
                    "move the type off the face (`faces` says where faces are), or set it behind "
                    "the subject with a rotoscope matte",
                )
            )
        stretch = [sample] if hit else []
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


# Space: a camera that moves through the shot, a layer in depth, a world.
_SPACE = re.compile(
    r"\bs\.camera\(|\bk\.(?:move|world|transition|cube|flip|orbit|ring)\(|\bw\.reel\(|[{,]\s*(?:z|rx|ry)\s*:"
)
# Signatures built from the edit's own passes (depth, mattes) or its own pixels.
_SIGNATURE = re.compile(
    r"\bw\.(?:footage|reel|dust|shatter|writeOn|letters)\(|k\.transition\([^)]*['\"](?:depth|hold|mosh)['\"]"
    r"|['\"](?:depth|hold|mosh)['\"]\s*,\s*\{\s*(?:depth|matte|flow)|\bmatte\s*:|\bkx_depth\w*\("
)
_FOOTAGE = re.compile(r"\bk\.video\(|\bw\.(?:video|footage|reel|dust|shatter)\(")
_COMMENT = re.compile(r"/\*.*?\*/|(?<![:'\"])//[^\n]*", re.S)


def dimension(source: str) -> list[Finding]:
    """The floor every music edit meets unasked (EDIT_PLAYBOOK Card 10): space, and at least one
    signature moment built from its own depth/matte passes. Comments do not count."""
    code = _COMMENT.sub("", source)
    found: list[Finding] = []
    # Made from nothing, the camera may live in the edit's own canvas or SVG code (a cold ink
    # fight moved its camera in a 2D canvas and was flagged, then added moves just to pass,
    # 2026-12-14): there the meter's measured motion per second judges it, not this regex.
    if _FOOTAGE.search(code) and not _SPACE.search(code):
        found.append(
            Finding(
                "flat_edit",
                None,
                "no space anywhere: no camera move, no layer in depth, no world (a flat slideshow)",
                "k.move(name, p) per shot into s.camera; kinetix depth on your best shots and "
                "w.footage for real 3D; light in depth (PLAYBOOK Card 10, SKILL §6.10-11)",
            )
        )
    # Made from nothing (no footage at all): every picture is built in code, so there is no
    # stock move to fall back on and no pass to build from; space alone is the floor there
    # (a cold agent's ink stickman short was flagged, 2026-12-14).
    if _FOOTAGE.search(code) and not _SIGNATURE.search(code):
        found.append(
            Finding(
                "no_signature",
                None,
                "no moment built from this edit's own passes: only stock moves a template has",
                "one per section from depth/mattes: the 'depth' blade transition, w.dust, "
                "w.footage, w.shatter, w.writeOn, type behind a roto matte (example: examples/ash)",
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
