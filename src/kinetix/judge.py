"""The taste linter over a delivered export: its rhythm, its type, its flashes and the file
itself, judged by the rules in `taste` from what the MP4 really holds."""

from __future__ import annotations

import math
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kinetix import (
    artefact,
    cache,
    ears,
    export,
    exported,
    faces,
    mp4,
    paths,
    session,
    sheet,
    taste,
    vendor,
)
from kinetix.errors import KinetixError

LINT_CAP = 40  # findings listed; `counts` always covers all of them


@dataclass(frozen=True, slots=True)
class Lint:
    score: int  # 0-100: 100 minus capped penalties per rule (taste.WEIGHTS)
    counts: dict[str, int]  # findings per rule, all of them
    findings: list[taste.Finding]  # worst rules first, at most LINT_CAP
    cuts: int  # cuts seen in the exported picture
    beats: int  # beats the rhythm rules used (0: skipped: no steady pulse, see notes)
    export: str  # the MP4 that was judged
    notes: list[str]


TYPE_SAMPLES = 240  # type-contrast frames measured per lint, spread over the edit


def type_step(frames: int, fps: float) -> int:
    """Frames between type samples: ~4 a second, at most TYPE_SAMPLES over the edit."""
    return max(round(fps / 4), math.ceil(frames / TYPE_SAMPLES))


TYPE_GRID = (32, 18)  # runtime measureType's GRID_X x GRID_Y


def _face_cover(face: faces.Face, cells: set[int]) -> float:
    """Share of a face's grid cells that type covers."""
    gx, gy = TYPE_GRID
    xs = range(int(face.x * gx), min(gx, math.ceil((face.x + face.w) * gx)))
    ys = range(int(face.y * gy), min(gy, math.ceil((face.y + face.h) * gy)))
    under = [y * gx + x for y in ys for x in xs]
    return sum(cell in cells for cell in under) / len(under) if under else 0.0


def _face_covered(sample: dict[str, Any], plate: Path) -> float:
    """The largest share of a face that a sample's type covers. Faces are found on the plate,
    the picture WITHOUT the type, which would hide them."""
    image = sheet.read_image(plate)
    if image is None:
        raise KinetixError(f"lint could not read its own plate image {plate.name}")
    cells = set(sample["cells"])
    return round(max((_face_cover(f, cells) for f in faces.detect(image)), default=0.0), 3)


def _type_samples(source: Path, plan: export.Plan) -> list[dict[str, Any]]:
    """Type samples (~4 per second of type on screen): contrast, where the type is and, at
    2 Hz, how much of any face under it the type covers. Cached per export segment (its key is
    the hash of its frames' draw commands): only changed segments are measured again. A whole
    5-minute edit re-measured after a one-segment change took 1.7 s."""
    per = plan.segment_frames
    wanted: dict[int, list[tuple[int, bool]]] = {}  # segment -> (frame, wants a plate)
    for k, frame in enumerate(range(0, plan.frames, type_step(plan.frames, float(plan.fps)))):
        wanted.setdefault(frame // per, []).append((frame, k % 2 == 0))  # plates at 2 Hz
    entries: dict[int, Path] = {}
    for i, chosen in wanted.items():
        local = [(f - i * per, plate) for f, plate in chosen]
        key = cache.key_of("type-samples", 5, Path(plan.segments[i]).stem, local)
        entries[i] = cache.entry("lint", key, ".json")
    missing = [i for i, entry in entries.items() if not entry.is_file()]
    if missing:
        cache.folder("lint-plates")
        jobs = [job for i in missing for job in wanted[i]]
        plates = f"lint-plates/{cache.key_of('plates', jobs, time.time_ns())}"
        measured: dict[int, list[dict[str, Any]]] = {i: [] for i in missing}
        for sample in export.measure_type(source, jobs, plates):
            if name := sample.pop("plateFile", ""):
                plate = paths.cache_dir() / name
                sample["face_cover"] = _face_covered(sample, plate)
                plate.unlink()  # measured: the plate has done its job
            measured[sample["frame"] // per].append(sample)
        for i, samples in measured.items():
            cache.write_json(entries[i], samples)
    return [sample for i in sorted(entries) for sample in cache.read_json(entries[i])]


def type_boxes(samples: list[dict[str, Any]], fps: float) -> list[dict[str, Any]]:
    """The lint's type samples as rows an agent can read. The box bounds the TYPE_GRID cells
    the type covers (a cell is type when a tenth of its samples are)."""
    gx, gy = TYPE_GRID
    rows: list[dict[str, Any]] = []
    for s in samples:
        cells = s.get("cells") or []
        xs, ys = [c % gx for c in cells], [c // gx for c in cells]
        box = (
            [round(min(xs) / gx, 3), round(min(ys) / gy, 3),
             round((max(xs) + 1 - min(xs)) / gx, 3), round((max(ys) + 1 - min(ys)) / gy, 3)]
            if cells else None
        )  # fmt: skip
        row = {"frame": s["frame"], "s": round(s["frame"] / fps, 3), "box": box,
               "coverage": round(s["coverage"], 4), "contrast": round(s["ratio"], 2),
               "ink": round(s["text"], 3), "plate": round(s["plate"], 3),
               "cap_px_1080": round(s.get("glyph", 0) * 1080)}  # fmt: skip
        if "face_cover" in s:
            row["face_cover"] = s["face_cover"]
        rows.append(row)
    return rows


@dataclass(frozen=True, slots=True)
class Judged:
    lint: Lint
    seen: exported.Seen
    plan: export.Plan
    samples: list[dict[str, Any]]  # type samples (frames with type on screen)
    beats: list[int]  # the beat grid the rules used ([] when skipped)
    drops: list[int]


def _delivered(done: export.Rendered) -> tuple[str, list[taste.Finding]]:
    """The MP4 spliced and checked: its path, and what is wrong with the file itself. A broken
    file is judged, not raised: review has to say what it is."""
    fps = float(done.plan.fps)
    path, flaws = str(done.out), []
    try:
        made = export.finish(done)
        path, flaws = made.path, made.flaws
    except artefact.BrokenPicture as exc:
        flaws = exc.flaws
    except mp4.BrokenTiming as exc:
        return path, [taste.Finding("broken_timing", exc.frame / fps, str(exc), exc.fix)]
    return path, [
        taste.Finding(flaw.rule, flaw.frame / fps, flaw.message, artefact.FIXES[flaw.rule])
        for flaw in flaws
    ]


def _rhythm_notes(heard: ears.Ears | None, plan: export.Plan) -> tuple[list[str], bool]:
    """Why the beat rules judge less than usual, and whether the sound has an even pulse."""
    fps, notes = float(plan.fps), []
    if not plan.audio:
        notes.append("no audio track: beats/energy skipped")
    elif heard is None:
        notes.append(f"audio tier not installed: beats/energy skipped (fix: {ears.AUDIO_FIX})")
    if heard is None or len(heard.beat_frames) < taste.MIN_BEATS:
        few = f"fewer than {taste.MIN_BEATS} beats heard in the export: beat and drop rules skipped"
        return [*notes, few], True
    skipped = "speech or free time, so beat and drop rules skipped"
    if heard.steady is not None:  # Beat This! judges music itself
        found = "the audio has no steady pulse (Beat This! found no even beat)"
        return ([], True) if heard.steady else ([f"{found}: {skipped}"], False)
    # Without it the onsets decide: how many of them land on the beat grid.
    clarity = taste.pulse(heard.accent_frames, heard.beat_frames, fps)
    if clarity >= taste.PULSE_MIN:
        return [], True
    found = f"{clarity:.2f} of onsets on the beat grid; music is >= {taste.PULSE_MIN}"
    check = "music? check its beats: `kinetix analyze` on the song"
    return [f"the audio has no steady pulse ({found}): {skipped}; {check}"], False


def judge(source: Path) -> Judged:
    """Export (dirty segments only), analyse the export piecewise (only changed segments
    are decoded) and run every taste rule."""
    with session.ensured():
        done = export.render(source, source.parent / "out.mp4")
        plan, fps = done.plan, float(done.plan.fps)
        # Three independent jobs overlap: the MP4 splice (ffmpeg; nothing here reads the file:
        # it was 1.5 s of a 5-minute edit's one-change review), the picture analysis (ffmpeg +
        # numpy) and the type samples (the browser thread).
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="kinetix-judge") as pool:
            muxing = pool.submit(_delivered, done)
            seeing = pool.submit(exported.observe, plan)
            samples = _type_samples(source, plan)
            seen = seeing.result()
            path, broken = muxing.result()
    picture, heard = seen.eyes, seen.ears
    notes, steady = _rhythm_notes(heard, plan)
    grid = heard if steady else None
    beats, drops = (grid.beat_frames, grid.drop_frames) if grid else ([], [])
    firm, soft = (grid.firm_drop_frames, grid.soft_drop_frames) if grid else ([], [])
    library = frozenset(f.family for f in vendor.load_manifest().fonts)
    findings = (
        taste.rhythm(picture.cuts, beats, firm, picture.motion, fps, soft)
        + taste.code(source.read_text(encoding="utf-8"), library)
        + taste.strobe([list(row) for row in picture.luma], fps)
        + taste.contrast(samples, fps)
        + taste.type_over_face(samples, fps)
        + taste.tiny_type(samples, fps)
        + broken
    )
    worst = sorted(findings, key=lambda f: (-taste.WEIGHTS[f.rule][0], f.time_s or 0.0))
    lint = Lint(
        score=taste.score(findings),
        counts=dict(Counter(f.rule for f in findings)),
        findings=worst[:LINT_CAP],
        cuts=len(picture.cuts),
        beats=len(beats),
        export=path,
        notes=notes,
    )
    return Judged(lint, seen, plan, samples, beats, drops)
