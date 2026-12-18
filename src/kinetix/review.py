"""Review: what to look at in an edit, and one picture of its whole structure.

Pure functions over numbers the export's analysis and lint already produced: which frames
are worth an agent's look (findings first, then drops, cuts, type in/out, then even fill),
which 1 s segments changed since the last review, and a map image of the whole edit
(shots, beats, drops, energy, motion, type, findings, changes) on one time axis.
"""

from __future__ import annotations

import time
from bisect import bisect_left, bisect_right, insort
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np

from kinetix import cache, export, exported, hear, judge, project, sheet, taste, timeline, watch
from kinetix.errors import KinetixError
from kinetix.judge import Lint
from kinetix.timeline import DATA_FILE, NOTES_FILE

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


@dataclass(frozen=True, slots=True)
class Marks:
    """What happens in an edit, by frame: everything the sheet picks from and the map draws."""

    frames: int
    fps: float = 60.0
    cuts: Sequence[int] = ()
    cut_names: Sequence[str] = ()  # labels cuts[i]: "#7", or "" for a cut nothing numbers
    beats: Sequence[int] = ()
    drops: Sequence[int] = ()
    energy: Sequence[float] = ()  # per frame, 0..1
    motion: Sequence[float] = ()
    type_spans: Sequence[tuple[int, int]] = ()
    findings: Sequence[tuple[int, str]] = ()  # (frame, rule)


def pick_moments(
    marks: Marks,
    window: tuple[int, int],
    directives: Sequence[Directive] = (),
    cap: int = MAX_MOMENTS,
) -> list[Moment]:
    """The frames worth looking at in [window), in priority order until ``cap``, then sorted
    by time. A frame already chosen for a stronger reason is not repeated; frames closer
    than a few frames to a chosen one add nothing a viewer could see and are skipped."""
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
        insort(taken, frame)
        chosen.append(Moment(frame, why, flagged))

    def inside(frames: Iterable[int]) -> list[int]:
        return [f for f in frames if lo <= f < hi]

    by_frame: dict[int, list[Directive]] = {}
    for note in directives:  # a person asked: on the sheet before anything a rule found
        by_frame.setdefault(note.frame, []).append(note)
    for at, asked in by_frame.items():  # notes on one frame share its tile
        add(at, f"note {' '.join(f'#{n.i}' for n in asked)}: {asked[0].text[:28]}")
    # At most PER_RULE tiles per rule (spread over its findings): twelve dead drops are one
    # problem to understand, and the sheet should still show the rest of the edit.
    by_rule: dict[str, list[int]] = {}
    for frame, rule in marks.findings:
        by_rule.setdefault(rule, []).append(frame)
    for rule, frames in by_rule.items():
        for frame in _thin(sorted(inside(frames)), PER_RULE):
            add(frame, f"finding: {rule}", True)
    number = {d: i + 1 for i, d in enumerate(marks.drops)}
    for d in _thin(inside(marks.drops), max(0, cap - len(chosen)) // 2 or 1):
        add(d, f"drop D{number[d]}")
    name_of = dict(zip(marks.cuts, marks.cut_names, strict=True))
    for c in _thin(inside(marks.cuts), max(0, cap - len(chosen)) * 2 // 3):
        add(c, f"cut {name_of[c]}".rstrip())
    edges = [(a, "type in") for a, _ in marks.type_spans]
    edges += [(b, "type out") for _, b in marks.type_spans]
    for f, why in sorted(edges)[: max(0, cap - len(chosen))]:
        add(f, why)
    if (spare := cap - len(chosen)) > 0:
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


def _curve(img: np.ndarray, values: Sequence[float], x0: int, y0: int, w: int, h: int,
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


def draw_map(marks: Marks, changed: list[tuple[int, int]], moments: list[Moment]) -> np.ndarray:
    """The whole edit on one time axis, ``MAP_WIDTH`` px wide (BGR image). Rows: shots
    (labelled with their names when wide enough), beats + drops (D1..), audio energy, picture
    motion, type on screen, lint findings (red), segments ``changed`` since the last review;
    the sheet's ``moments`` are ticks on the axis so the two images cross-reference."""
    w = MAP_WIDTH - _LABEL_W - _PAD
    height = sum(h for _, h in _ROWS) + _PAD * (len(_ROWS) + 1) + 26
    img = np.full((height, MAP_WIDTH, 3), _BG, np.uint8)

    def x(f: float) -> int:
        return _LABEL_W + round(f / max(marks.frames, 1) * (w - 1))

    def tick(f: float, top: int, bottom: int, color: tuple[int, int, int], thick: int) -> None:
        cv2.line(img, (x(f), top), (x(f), bottom), color, thick)

    def bar(a: int, b: int, top: int, bottom: int, color: tuple[int, int, int]) -> None:
        cv2.rectangle(img, (x(a), top), (max(x(a) + 1, x(b)), bottom), color, -1)

    tops: dict[str, tuple[int, int]] = {}
    y = _PAD
    for name, h in _ROWS:
        tops[name] = (y, h)
        _text(img, name, 6, y + h // 2 + 4, _DIM)
        y += h + _PAD

    y0, h = tops["shots"]
    for i, (a, b) in enumerate(pairwise([0, *marks.cuts, marks.frames])):
        cv2.rectangle(img, (x(a), y0), (max(x(a), x(b) - 1), y0 + h), _SHOT[i % 2], -1)
        if x(b) - x(a) > 22 and i > 0 and marks.cut_names[i - 1]:
            _text(img, marks.cut_names[i - 1], x(a) + 3, y0 + h - 8, _INK)
    y0, h = tops["beats"]
    for b in marks.beats:
        tick(b, y0 + 6, y0 + h - 6, _BEAT, 1)
    for i, d in enumerate(marks.drops):
        tick(d, y0, y0 + h, _DROP, 2)
        _text(img, f"D{i + 1}", x(d) + 3, y0 + h - 5, _DROP)
    for name, values, color in (
        ("energy", marks.energy, _ENERGY),
        ("motion", marks.motion, _MOTION),
    ):
        y0, h = tops[name]
        _curve(img, values, _LABEL_W, y0, w, h, color)
    y0, h = tops["type"]
    for a, b in marks.type_spans:
        bar(a, b, y0 + 3, y0 + h - 3, _TYPE)
    y0, h = tops["lint"]
    for f, _rule in marks.findings:
        tick(f, y0, y0 + h, _BAD, 2)
    y0, h = tops["changed"]
    for a, b in changed:
        bar(a, b, y0, y0 + h, _CHANGE)
    # Axis: seconds, about every 100 px, on a round step.
    axis = height - 20
    cv2.line(img, (_LABEL_W, axis), (_LABEL_W + w - 1, axis), _DIM, 1)
    seconds = marks.frames / marks.fps
    step = next((s for s in (1, 2, 5, 10, 15, 30, 60, 120, 300) if seconds / s <= w / 100), 600)
    for s in range(0, int(seconds) + 1, step):
        tick(s * marks.fps, axis, axis + 4, _DIM, 1)
        label = f"{s // 60}:{s % 60:02d}" if seconds >= 60 else f"{s}s"
        room = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.4, 1)[0][0]
        _text(img, label, min(x(s * marks.fps) + 2, MAP_WIDTH - room - 2), axis + 15, _DIM)
    for m in moments:
        tick(m.frame, axis - 5, axis, _BAD if m.flagged else _INK, 2)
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
    """A note when the edit has no plan to be judged against, else "". (It once nagged about a
    plan older than the code: agents silenced it with `touch`, so it proved nothing.)"""
    if (folder / PLAN_FILE).is_file():
        return ""
    return f"no {PLAN_FILE}: without its `| s |` table no second can be checked against intent"


STATE_BEGIN = "<!-- kinetix:state (written by review; edit outside these markers) -->"
STATE_END = "<!-- /kinetix:state -->"


def checkpoint(folder: Path, lines: list[str]) -> Path:
    """Write the edit's state into its README.md between the STATE markers, keeping every
    other line as the person or agent wrote it. A fresh agent resumes from this file under
    ~200K context instead of replaying a long session."""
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


REVIEW_FINDINGS = 8  # findings listed in a review; `counts` covers all of them
REVIEW_TILE = 400  # px at most per tile of the review sheet
# The last review of an edit, kept next to it for the Studio (B5): every finding with its
# frame, message and fix, the sheet's moments, and the project's state when it was judged.
LAST_REVIEW = f"{timeline.HIDDEN}/review.json"


@dataclass(frozen=True, slots=True)
class Review:
    score: int  # lint score 0-100 (whole edit)
    counts: dict[str, int]  # findings per rule (whole edit)
    findings: list[taste.Finding]  # in the window, worst first, at most 8
    moments: list[Moment]  # the sheet's tiles, in time order: frame + why
    sheet: str  # PNG: the moments as a labelled grid, findings framed in red
    watched: watch.Watched  # every second of the file as a viewer meets it, and its level
    heard: hear.Heard | None  # what is wrong with the sound, where, and the gain that fixes it
    map: str  # PNG: the whole edit on one axis: shots, beats, drops, energy, motion, type,
    # findings, changed segments; ticks mark the sheet's moments
    changed_s: list[tuple[float, float]]  # [start, end) seconds re-rendered since last review
    directives: list[Directive]  # a person's pending notes from the Studio
    cuts: int  # cuts seen in the exported picture (whole edit)
    beats: int  # beats the rhythm rules used (0 = skipped: no steady pulse, see notes)
    export: str  # the MP4 that was judged
    notes: list[str]
    seconds: float
    # JSON, per sampled frame with type (~4/s): box [x, y, w, h] 0..1, contrast (:1), ink and
    # plate luminance, coverage, face_cover (share of a face under it, 2/s). Numbers, not
    # sheet-gazing: where a title sits and what it hides (V11-08b).
    type: str = ""


DIRECTIVES_LISTED = 12


def _box(value: object) -> tuple[float, float, float, float] | None:
    """A note's region as (x, y, w, h), or None when it has none (or a malformed one)."""
    if (
        isinstance(value, list)
        and len(value) == 4
        and all(isinstance(v, int | float) for v in value)
    ):
        x, y, w, h = (float(v) for v in value)
        return x, y, w, h
    return None


def _point(value: object) -> tuple[float, float] | None:
    """A pin's clicked point, or None for a note without one."""
    if not (isinstance(value, list) and len(value) == 2):
        return None
    x, y = value
    ok = isinstance(x, int | float) and isinstance(y, int | float)
    return (float(x), float(y)) if ok else None


def _directives(source: Path) -> list[Directive]:
    """The notes a person left in the Studio that nobody has marked done yet, oldest first."""
    file = source.parent / NOTES_FILE
    if not file.is_file():
        return []
    doc, _ = timeline.read(file)
    notes = doc.get("notes") if isinstance(doc, dict) else None
    pending = [
        Directive(
            i=i,
            frame=int(n["frame"]),
            cut=int(n.get("cut", -1)),
            text=str(n.get("text", ""))[:300],
            region=_box(n.get("region")),
            when=str(n.get("when", "")),
            kinds=tuple(str(k) for k in n.get("kinds") or ()),
            point=_point(n.get("point")),
            until=int(n["until"]) if isinstance(n.get("until"), int) else None,
            look=str(n["look"]) if n.get("look") else None,
        )
        for i, n in enumerate(notes if isinstance(notes, list) else [])
        if isinstance(n, dict) and not n.get("done") and "frame" in n
    ]
    return pending[:DIRECTIVES_LISTED]


def _timeline_starts(source: Path, fps: float) -> list[tuple[int, int]]:
    """(edit frame, index) of the timeline's cuts (`cuts[i].at` seconds), sorted by frame;
    [] when the edit has no timeline.json with cuts (free-form code)."""
    data = source.parent / DATA_FILE
    if not data.is_file():
        return []
    doc, _ = timeline.read(data)
    cuts = doc.get("cuts") if isinstance(doc, dict) else None
    if not isinstance(cuts, list):
        return []
    return sorted(
        (round(float(c["at"]) * fps), i)
        for i, c in enumerate(cuts)
        if isinstance(c, dict) and "at" in c
    )


def _changed(source: Path, plan: export.Plan) -> tuple[list[tuple[int, int]], bool]:
    """Frame ranges re-rendered since the last review of this edit (then this one is the last),
    and whether there was one."""
    key = cache.key_of("review", str(source.resolve()))
    memo = cache.entry("reviews", key, ".json")
    before = cache.read_json(memo) if memo.is_file() else []
    cache.write_json(memo, plan.segments)
    return changed_ranges(before, plan.segments, plan.segment_frames, plan.frames), bool(before)


def _sheet(plan: export.Plan, moments: list[Moment], asked: list[Directive]) -> Path:
    """The moments as a labelled grid: findings framed in red, what a person boxed outlined."""
    chosen, fps = [m.frame for m in moments], float(plan.fps)
    return sheet.build(
        cache.key_of("export-picture", plan.segments),
        chosen,
        [f"{m.frame}  {m.frame / fps:.2f}s  {m.why.removeprefix('finding: ')}" for m in moments],
        lambda width: exported.tiles(plan, chosen, width),
        columns=4 if plan.width >= plan.height else 6,
        widest=REVIEW_TILE,
        marked=frozenset(i for i, m in enumerate(moments) if m.flagged),
        regions={
            k: [n.region for n in asked if n.region and n.frame == m.frame]
            for k, m in enumerate(moments)
            if m.why.startswith("note ")
        },
    )


def _map(
    plan: export.Plan, marks: Marks, changed: list[tuple[int, int]], moments: list[Moment]
) -> Path:
    """`draw_map`, cached. The segments and the mix decide the curves, the cuts and the beats."""
    chosen = [m.frame for m in moments]
    drawn = (marks.findings, changed, chosen, marks.type_spans, marks.cut_names)
    key = cache.key_of("map", plan.segments, plan.audio, *drawn)
    path = cache.entry("sheets", key, ".png")
    if not path.is_file():
        with cache.atomic_output(path) as tmp:
            sheet.write_image(tmp, draw_map(marks, changed, moments))
    return path


def _type_file(judged: judge.Judged) -> Path:
    boxes = judge.type_boxes(judged.samples, float(judged.plan.fps))
    path = cache.entry("lint", cache.key_of("type-boxes", boxes), ".json")
    if not path.is_file():
        cache.write_json(path, boxes)
    return path


def review(edit: str, start: int = 0, end: int = 0) -> Review:
    """See `api.review`."""
    started = time.perf_counter()
    source = project.locate(Path(edit))
    # The files as judged: a change after this makes the kept review stale (LAST_REVIEW).
    state = project.fingerprint(source, exclude=source.parent / "out.mp4")
    judged = judge.judge(source)
    lint, plan, picture, sound = judged.lint, judged.plan, judged.seen.eyes, judged.seen.ears
    frames, fps = plan.frames, float(plan.fps)
    lo, hi = max(0, start), end if 0 < end <= frames else frames
    if lo >= hi:
        raise KinetixError(f"empty window {start}..{end}", fix=f"use 0 <= start < end <= {frames}")
    starts = _timeline_starts(source, fps)
    typed = [int(sample["frame"]) for sample in judged.samples]
    marks = Marks(
        frames=frames,
        fps=fps,
        cuts=picture.cuts,
        cut_names=cut_names(picture.cuts, starts),
        beats=judged.beats,
        drops=judged.drops,
        energy=sound.energy if sound else (),
        motion=picture.motion,
        type_spans=spans(typed, judge.type_step(frames, fps)),
        findings=[(round(f.time_s * fps), f.rule) for f in lint.findings if f.time_s is not None],
    )
    asked = _directives(source)
    picked = pick_moments(marks, (lo, hi), asked)
    moments = [replace(m, cut=cut_at(m.frame, starts)) for m in picked]
    changed, reviewed_before = _changed(source, plan)
    sheet_path, map_path = _sheet(plan, moments, asked), _map(plan, marks, changed, moments)
    _keep_review(source, state, lint, moments, fps, sheet_path, map_path)

    plan_file = source.parent / PLAN_FILE
    intent = plan_file.read_text(encoding="utf-8") if plan_file.is_file() else ""
    unplanned = plan_note(source.parent)
    first = "first review of this edit: `changed_s` starts with the next one"
    notes = [*lint.notes, "" if reviewed_before else first, unplanned]
    inside = [f for f in lint.findings if f.time_s is None or lo <= f.time_s * fps < hi]
    checkpoint(source.parent, [
        f"- reviewed {time.strftime('%Y-%m-%d %H:%M')}: score {lint.score}, "
        f"{sum(lint.counts.values())} findings {lint.counts}",
        f"- export: {lint.export} ({frames} frames, {lint.cuts} cuts)",
        f"- open notes from the Studio: {len(asked)}",
        f"- next: {inside[0].message} (fix: {inside[0].fix})" if inside else "- next: no findings",
        *([f"- {unplanned}"] if unplanned else []),
    ])  # fmt: skip
    film = Path(lint.export)
    return Review(
        score=lint.score,
        counts=lint.counts,
        findings=inside[:REVIEW_FINDINGS],
        moments=moments,
        sheet=str(sheet_path),
        watched=watch.watch(plan, film, intent),
        heard=_heard(source, plan, film, intent),
        map=str(map_path),
        changed_s=[(round(a / fps, 2), round(b / fps, 2)) for a, b in changed[:20]],
        directives=asked,
        cuts=lint.cuts,
        beats=lint.beats,
        export=lint.export,
        notes=[note for note in notes if note],
        seconds=round(time.perf_counter() - started, 3),
        type=str(_type_file(judged)),
    )


HEAR_MAX_S = 300  # every placed sound is rebuilt in memory: ~0.4 MB a second each


def _heard(source: Path, plan: export.Plan, film: Path, intent: str) -> hear.Heard | None:
    """The export's sound judged against the edit's own k.audio calls; None when it has none."""
    fps = float(plan.fps)
    if not plan.tracks or plan.frames / fps > HEAR_MAX_S:
        return None
    placed = hear.placed_from_tracks(plan.tracks, source.parent, fps)
    frames = exported.film(plan).astype(np.float32), fps
    return hear.hear(film, placed, hear.spoken(placed), intent, frames)


def _keep_review(
    source: Path,
    state: str,
    lint: Lint,
    moments: list[Moment],
    fps: float,
    sheet_path: Path,
    map_path: Path,
) -> None:
    """Write LAST_REVIEW: what the Studio draws as markers. Findings in time order (the code's
    own, with no time, last), each on its frame."""
    timed = sorted(lint.findings, key=lambda f: (f.time_s is None, f.time_s or 0.0))
    kept = {
        "state": state,
        "score": lint.score,
        "counts": lint.counts,
        "findings": [
            {
                "frame": None if f.time_s is None else round(f.time_s * fps),
                "rule": f.rule,
                "message": f.message,
                "fix": f.fix,
            }
            for f in timed
        ],
        "moments": [{"frame": m.frame, "why": m.why, "cut": m.cut} for m in moments],
        "sheet": str(sheet_path),
        "map": str(map_path),
    }
    cache.write_json(source.parent / LAST_REVIEW, kept)
