"""Review: what to look at in an edit, and one picture of its whole structure.

Pure functions over numbers the export's analysis and lint already produced: which frames
are worth an agent's look (findings first, then drops, cuts, type in/out, then even fill),
which 1 s segments changed since the last review, and a map image of the whole edit
(shots, beats, drops, energy, motion, type, findings, changes) on one time axis.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np

PLAN_FILE = "EDIT_PLAN.md"  # the edit's living plan: arc, look, motif, every moment's why
MAX_MOMENTS = 24  # tiles in one sheet: 6 x 4 at 320 px reads at 1600 px wide
MAP_WIDTH = 1600
PER_RULE = 4  # sheet tiles per lint rule; the map shows every finding


@dataclass(frozen=True, slots=True)
class Moment:
    frame: int
    why: str  # "finding: off_beat_cut", "drop D2", "cut #7", "type in", "fill"
    flagged: bool  # a lint finding sits here: the tile gets a red frame
    cut: int = -1  # the timeline.json cut this frame plays in (/cuts/<cut>); -1: no timeline


@dataclass(frozen=True, slots=True)
class Directive:
    """What a person asked for in the Studio (B3): do it, then mark it done with a patch to
    directives.json: /notes/<i>/done = true, and /notes/<i>/reply = what you did."""

    i: int  # /notes/i in directives.json
    frame: int  # edit frame the person was looking at
    cut: int  # /cuts/i in timeline.json at that frame when the note was written
    text: str
    region: tuple[float, float, float, float] | None  # x, y, w, h in 0..1; None = all
    # Pins (ADR-088): the full track ([edit frame, x, y] through the shot) stays in
    # directives.json /notes/i/track; the reply carries what routes and locates the work.
    when: str = ""  # m:ss.ss (or a range m:ss.ss-m:ss.ss)
    kinds: tuple[str, ...] = ()  # sfx / vfx / text / cut / speed / look / other
    point: tuple[float, float] | None = None  # x, y in 0..1 where the person clicked
    until: int | None = None  # a range pin's last edit frame
    look: str | None = None  # JPEG (relative to the edit) of what was pinned, path drawn


def _thin(frames: list[int], keep: int) -> list[int]:
    """``keep`` items spread evenly over ``frames`` (first and last kept)."""
    if keep <= 0:
        return []
    if len(frames) <= keep:
        return frames
    if keep == 1:
        return [frames[len(frames) // 2]]
    return [frames[round(i * (len(frames) - 1) / (keep - 1))] for i in range(keep)]


def spans(frames: list[int], gap: int) -> list[tuple[int, int]]:
    """Sorted sample frames -> [start, end] runs where neighbours are at most ``gap`` apart."""
    runs: list[tuple[int, int]] = []
    for f in sorted(frames):
        if runs and f - runs[-1][1] <= gap:
            runs[-1] = (runs[-1][0], f)
        else:
            runs.append((f, f))
    return runs


def pick_moments(
    *,
    frames: int,
    window: tuple[int, int],
    findings: list[tuple[int, str]],
    drops: list[int],
    cuts: list[int],
    cut_names: list[str],
    type_spans: list[tuple[int, int]],
    directives: Sequence[Directive] = (),
    cap: int = MAX_MOMENTS,
) -> list[Moment]:
    """The frames worth looking at in [window), in priority order until ``cap``, then sorted
    by time. A frame already chosen for a stronger reason is not repeated; frames closer
    than a few frames to a chosen one add nothing a viewer could see and are skipped.
    ``cut_names[i]`` labels ``cuts[i]`` ("#7", or "" for a cut nothing numbers)."""
    lo, hi = window
    near = max(2, (hi - lo) // 400)  # ~0.25 % of the window: adjacent frames look alike
    chosen: list[Moment] = []
    taken: list[int] = []  # sorted

    def add(frame: int, why: str, flagged: bool = False) -> None:
        if len(chosen) >= cap or not lo <= frame < hi:
            return
        i = bisect_left(taken, frame - near)
        if i < len(taken) and taken[i] <= frame + near:
            return
        taken.insert(bisect_left(taken, frame), frame)
        chosen.append(Moment(frame, why, flagged))

    inside = lambda xs: [x for x in xs if lo <= x < hi]  # noqa: E731
    by_frame: dict[int, list[Directive]] = {}
    for note in directives:  # a person asked: on the sheet before anything a rule found
        by_frame.setdefault(note.frame, []).append(note)
    for at, asked in by_frame.items():  # notes on one frame share its tile
        add(at, f"note {' '.join(f'#{n.i}' for n in asked)}: {asked[0].text[:28]}")
    # At most PER_RULE tiles per rule (spread over its findings): twelve dead drops are one
    # problem to understand, and the sheet should still show the rest of the edit.
    by_rule: dict[str, list[int]] = {}
    for frame, rule in findings:
        by_rule.setdefault(rule, []).append(frame)
    for rule, frames_of_rule in by_rule.items():
        for frame in _thin(sorted(inside(frames_of_rule)), PER_RULE):
            add(frame, f"finding: {rule}", True)
    numbered = {d: i + 1 for i, d in enumerate(drops)}
    for d in _thin(inside(drops), max(0, cap - len(chosen)) // 2 or 1):
        add(d, f"drop D{numbered[d]}")
    name_of = dict(zip(cuts, cut_names, strict=True))
    for c in _thin(inside(cuts), max(0, cap - len(chosen)) * 2 // 3):
        add(c, f"cut {name_of[c]}".rstrip())
    edges = [(a, "type in") for a, _ in type_spans] + [(b, "type out") for _, b in type_spans]
    for f, why in sorted(edges)[: max(0, cap - len(chosen))]:
        add(f, why)
    spare = cap - len(chosen)
    if spare > 0:
        for f in _thin(list(range(lo, hi)), spare + 2)[1:-1] or [lo]:
            add(f, "fill")
    return sorted(chosen, key=lambda m: m.frame)


def changed_ranges(
    before: list[str], after: list[str], segment: int, frames: int
) -> list[tuple[int, int]]:
    """Frame ranges [start, end) whose segment key differs between two plans (merged).
    ``before`` empty means no earlier review: nothing is reported as changed."""
    if not before:
        return []
    runs: list[tuple[int, int]] = []
    for i, key in enumerate(after):
        if i < len(before) and before[i] == key:
            continue
        start, end = i * segment, min(frames, (i + 1) * segment)
        if runs and runs[-1][1] == start:
            runs[-1] = (runs[-1][0], end)
        else:
            runs.append((start, end))
    return runs


# --- the map: one image of the whole edit ----------------------------------------------

_BG, _INK, _DIM = (18, 18, 18), (225, 225, 225), (110, 110, 110)
_SHOT = ((70, 62, 52), (98, 86, 70))  # alternating shot fills (BGR)
_BEAT, _DROP, _BAD = (150, 150, 150), (60, 180, 255), (60, 60, 235)
_ENERGY, _MOTION, _TYPE, _CHANGE = (200, 160, 90), (120, 210, 120), (230, 200, 240), (40, 200, 230)
_ROWS = (("shots", 34), ("beats", 22), ("energy", 40), ("motion", 40), ("type", 16),
         ("lint", 22), ("changed", 12))  # fmt: skip
_LABEL_W, _PAD = 70, 6


def _text(img: np.ndarray, text: str, x: int, y: int, color: tuple[int, int, int]) -> None:
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1, cv2.LINE_AA)


def _curve(img: np.ndarray, values: list[float], x0: int, y0: int, w: int, h: int,
           color: tuple[int, int, int]) -> None:  # fmt: skip
    """Per-pixel max of ``values`` (peaks survive downsampling), normalised to the 99th
    percentile so one flash does not flatten the rest."""
    if not values:
        return
    data = np.asarray(values, dtype=np.float64)
    edges = np.linspace(0, len(data), w + 1).astype(int)
    cols = np.array([data[a : max(b, a + 1)].max() for a, b in pairwise(edges)])
    top = float(np.percentile(data, 99)) or 1.0
    ys = (y0 + h - 1 - np.clip(cols / top, 0, 1) * (h - 2)).astype(np.int32)
    points = np.stack([np.arange(w) + x0, ys], axis=1).reshape(-1, 1, 2)
    cv2.polylines(img, [points], False, color, 1, cv2.LINE_AA)


def draw_map(
    *,
    frames: int,
    fps: float,
    cuts: list[int],
    cut_names: list[str],
    beats: list[int],
    drops: list[int],
    energy: list[float],
    motion: list[float],
    type_spans: list[tuple[int, int]],
    findings: list[tuple[int, str]],
    changed: list[tuple[int, int]],
    moments: list[Moment],
) -> np.ndarray:
    """The whole edit on one time axis, ``MAP_WIDTH`` px wide (BGR image). Rows: shots
    (labelled with ``cut_names`` when wide enough), beats + drops (D1..), audio energy,
    picture motion, type on screen, lint findings (red), segments changed since the last
    review; the sheet's moments are marked with ticks on the axis so the two images
    cross-reference."""
    w = MAP_WIDTH - _LABEL_W - _PAD
    height = sum(h for _, h in _ROWS) + _PAD * (len(_ROWS) + 1) + 26
    img = np.full((height, MAP_WIDTH, 3), _BG, np.uint8)

    def x(f: float) -> int:
        return _LABEL_W + round(f / max(frames, 1) * (w - 1))

    tops: dict[str, tuple[int, int]] = {}
    y = _PAD
    for name, h in _ROWS:
        tops[name] = (y, h)
        _text(img, name, 6, y + h // 2 + 4, _DIM)
        y += h + _PAD

    y0, h = tops["shots"]
    starts = [0, *cuts, frames]
    for i, (a, b) in enumerate(pairwise(starts)):
        cv2.rectangle(img, (x(a), y0), (max(x(a), x(b) - 1), y0 + h), _SHOT[i % 2], -1)
        if x(b) - x(a) > 22 and i > 0 and cut_names[i - 1]:
            _text(img, cut_names[i - 1], x(a) + 3, y0 + h - 8, _INK)
    y0, h = tops["beats"]
    for b in beats:
        cv2.line(img, (x(b), y0 + 6), (x(b), y0 + h - 6), _BEAT, 1)
    for i, d in enumerate(drops):
        cv2.line(img, (x(d), y0), (x(d), y0 + h), _DROP, 2)
        _text(img, f"D{i + 1}", x(d) + 3, y0 + h - 5, _DROP)
    for name, values, color in (("energy", energy, _ENERGY), ("motion", motion, _MOTION)):
        y0, h = tops[name]
        _curve(img, values, _LABEL_W, y0, w, h, color)
    y0, h = tops["type"]
    for a, b in type_spans:
        cv2.rectangle(img, (x(a), y0 + 3), (max(x(a) + 1, x(b)), y0 + h - 3), _TYPE, -1)
    y0, h = tops["lint"]
    for f, _rule in findings:
        cv2.line(img, (x(f), y0), (x(f), y0 + h), _BAD, 2)
    y0, h = tops["changed"]
    for a, b in changed:
        cv2.rectangle(img, (x(a), y0), (max(x(a) + 1, x(b)), y0 + h), _CHANGE, -1)
    # Axis: seconds, about every 100 px, on a round step.
    axis = height - 20
    cv2.line(img, (_LABEL_W, axis), (_LABEL_W + w - 1, axis), _DIM, 1)
    seconds = frames / fps
    step = next((s for s in (1, 2, 5, 10, 15, 30, 60, 120, 300) if seconds / s <= w / 100), 600)
    for s in range(0, int(seconds) + 1, step):
        px = x(s * fps)
        cv2.line(img, (px, axis), (px, axis + 4), _DIM, 1)
        label = f"{s // 60}:{s % 60:02d}" if seconds >= 60 else f"{s}s"
        room = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.4, 1)[0][0]
        _text(img, label, min(px + 2, MAP_WIDTH - room - 2), axis + 15, _DIM)
    for m in moments:
        cv2.line(img, (x(m.frame), axis - 5), (x(m.frame), axis), _BAD if m.flagged else _INK, 2)
    return img


def cut_names(cuts: list[int], starts: list[tuple[int, int]], near: int = 2) -> list[str]:
    """Labels for the cuts seen in an export. With the edit's own cuts (timeline.json
    `cuts[i].at` as (edit frame, i), sorted by frame), a seen cut within ``near`` frames of
    one is "#i", the index an agent patches (/cuts/i); a seen cut that matches none (a cut
    inside a shot's own footage) is unnumbered. Without them, cuts are numbered #1.. ."""
    if not starts:
        return [f"#{i + 1}" for i in range(len(cuts))]
    frames = [f for f, _ in starts]
    names: list[str] = []
    for c in cuts:
        i = bisect_left(frames, c - near)
        names.append(f"#{starts[i][1]}" if i < len(frames) and frames[i] <= c + near else "")
    return names


def cut_at(frame: int, starts: list[tuple[int, int]]) -> int:
    """The timeline index of the cut a frame plays in (``starts`` as in cut_names); -1 when
    there are none or the frame is before the first."""
    i = bisect_right([f for f, _ in starts], frame) - 1
    return starts[i][1] if i >= 0 else -1


def plan_note(folder: Path) -> str:
    """A review note when the edit's living plan is missing or older than the code and data
    it explains (EDIT_PLAYBOOK Card 0): intent and pixels must not drift apart. "" = in step."""
    plan = folder / PLAN_FILE
    if not plan.is_file():
        return (f"no {PLAN_FILE}: write the arc, look, motif and each moment's why before "
                "building (WORKFLOW stage 4)")  # fmt: skip
    built = [folder / n for n in ("edit.html", "timeline.json") if (folder / n).is_file()]
    newer = [f.name for f in built if f.stat().st_mtime > plan.stat().st_mtime + 1.0]
    if newer:
        return (f"{PLAN_FILE} is older than {' and '.join(newer)}: update the moments you "
                "changed and why (living plan)")  # fmt: skip
    return ""


STATE_BEGIN = "<!-- kinetix:state (written by review; edit outside these markers) -->"
STATE_END = "<!-- /kinetix:state -->"


def checkpoint(folder: Path, lines: list[str]) -> Path:
    """Write the edit's state into its README.md between the STATE markers, keeping every
    other line as the person or agent wrote it. A fresh agent resumes from this file under
    ~200K context instead of replaying a long session (WORKFLOW rule 5)."""
    readme = folder / "README.md"
    block = "\n".join([STATE_BEGIN, *lines, STATE_END])
    text = readme.read_text(encoding="utf-8") if readme.is_file() else f"# {folder.name}\n"
    if STATE_BEGIN in text and STATE_END in text:
        head, rest = text.split(STATE_BEGIN, 1)
        text = head + block + rest.split(STATE_END, 1)[1]
    else:
        text = text.rstrip("\n") + "\n\n## State\n" + block + "\n"
    readme.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))
    return readme


def unused_credits(folder: Path) -> list[str]:
    """CREDITS.txt lines whose file the edit never names (edit.html, timeline.json, any .json
    beside it): downloads tried and dropped. Shipped as they are, the credits list media the
    video does not contain (cold runs fetched 7-14 files and used 4-9, 2026-12-14)."""
    credits = folder / "CREDITS.txt"
    if not credits.is_file():
        return []
    used = " ".join(
        p.read_text(encoding="utf-8", errors="replace")
        for p in [folder / "edit.html", *folder.glob("*.json")]
        if p.is_file()
    )
    unused = []
    for line in credits.read_text(encoding="utf-8").splitlines():
        rel = line.split(":", 1)[0].strip()
        if rel and rel not in used and Path(rel).name not in used:
            unused.append(rel)
    return unused
