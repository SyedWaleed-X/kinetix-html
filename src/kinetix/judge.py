"""The taste linter over a delivered export: its rhythm, its type, its flashes and the file
itself, judged by the rules in `taste` from what the MP4 really holds."""

from __future__ import annotations

import json
import math
import time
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


def _type_samples(source: Path, plan: export.Plan) -> list[dict[str, Any]]:
    """Type samples (~4 per second of type on screen): contrast, where the type is and,
    at 2 Hz, how much of any face under it the type covers (faces found on the plate, the
    picture WITHOUT the type, which would hide them). Cached per export segment (its key is
    the hash of its frames' draw commands): only changed segments are measured again. A
    whole 5-minute edit re-measured after a one-segment change took 1.7 s."""
    step = type_step(plan.frames, float(plan.fps))
    per = plan.segment_frames
    wanted: dict[int, list[tuple[int, bool]]] = {}  # segment -> (frame, wants a plate)
    for k, frame in enumerate(range(0, plan.frames, step)):
        wanted.setdefault(frame // per, []).append((frame, k % 2 == 0))  # plates at 2 Hz
    entries = {
        i: cache.entry(
            "lint",
            cache.key_of("type-samples", 5, Path(plan.segments[i]).stem,
                         [(f - i * per, plate) for f, plate in chosen]),
            ".json",
        )
        for i, chosen in wanted.items()
    }  # fmt: skip
    missing = [i for i, entry in entries.items() if not entry.is_file()]
    if missing:
        cache.folder("lint-plates")
        jobs = [job for i in missing for job in wanted[i]]
        plates = f"lint-plates/{cache.key_of('plates', jobs, time.time_ns())}"
        measured = export.measure_type(source, jobs, plates)
        for sample in measured:
            plate = sample.pop("plateFile", "")
            if not plate:
                continue
            image = sheet.read_image(paths.cache_dir() / plate)
            if image is None:
                raise KinetixError(f"lint could not read its own plate image {plate}")
            found = faces.detect(image)
            cells = set(sample["cells"])
            cover = max((_face_cover(f, cells) for f in found), default=0.0)
            sample["face_cover"] = round(cover, 3)
            (paths.cache_dir() / plate).unlink()  # measured: the plate has done its job
        for i in missing:
            mine = [m for m in measured if m["frame"] // per == i]
            with cache.atomic_output(entries[i]) as tmp:
                tmp.write_text(json.dumps(mine), encoding="utf-8")
    samples: list[dict[str, Any]] = []
    for i in sorted(entries):
        samples += json.loads(entries[i].read_text(encoding="utf-8"))
    return samples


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
class _Judged:
    lint: Lint
    seen: exported.Seen
    plan: export.Plan
    samples: list[dict[str, Any]]  # type samples (frames with type on screen)
    beats: list[int]  # the beat grid the rules used ([] when skipped)
    drops: list[int]


def judge(source: Path) -> _Judged:
    """Export (dirty segments only), analyse the export piecewise (only changed segments
    are decoded) and run every taste rule."""
    with session.ensured():
        return _judged(source, export.render(source, source.parent / "out.mp4"))


def _judged(source: Path, done: export.Rendered) -> _Judged:
    plan = done.plan
    # Three independent jobs overlap: the MP4 splice (ffmpeg; nothing here reads the file:
    # it was 1.5 s of a 5-minute edit's one-change review), the picture analysis (ffmpeg +
    # numpy) and the type samples (the browser thread).
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="kinetix-judge") as pool:
        muxing = pool.submit(export.finish, done)
        seeing = pool.submit(exported.observe, plan)
        samples = _type_samples(source, plan)
        seen = seeing.result()
        broken: list[taste.Finding] = []
        flaws: list[artefact.Flaw] = []
        try:
            made = muxing.result()
            exported_to, flaws = made.path, made.flaws
        except artefact.BrokenPicture as exc:
            exported_to, flaws = str(done.out), exc.flaws
        except mp4.BrokenTiming as exc:
            # A mistimed file must never score: it is what review once gave 100 (V11-00).
            exported_to = str(done.out)
            at = exc.frame / float(plan.fps)
            broken = [taste.Finding("broken_timing", at, str(exc), exc.fix)]
        broken += [
            taste.Finding(
                flaw.rule, flaw.frame / float(plan.fps), flaw.message, artefact.FIXES[flaw.rule]
            )
            for flaw in flaws
        ]
    heard = seen.ears
    fps = float(plan.fps)
    beats: list[int] = list(heard.beat_frames) if heard else []
    drops: list[int] = list(heard.drop_frames) if heard else []
    firm: list[int] = list(heard.firm_drop_frames) if heard else []
    soft: list[int] = list(heard.soft_drop_frames) if heard else []
    notes: list[str] = []
    if not plan.audio:
        notes.append("no audio track: beats/energy skipped")
    elif heard is None:
        notes.append(f"audio tier not installed: beats/energy skipped (fix: {ears.AUDIO_FIX})")
    clarity = taste.pulse(list(heard.accent_frames) if heard else [], beats, fps)
    # Beat This! judges music itself: an even pulse (ADR-124). The onset test below is the
    # fallback without it (it called a 93 BPM song "free time" at 0.59: a 100 that never
    # checked sync, found by a cold agent, 2026-12-14).
    if heard is not None and heard.steady is not None:
        clarity = 1.0 if heard.steady else 0.0
    if len(beats) < taste.MIN_BEATS:
        notes.append(
            f"fewer than {taste.MIN_BEATS} beats heard in the export: beat and drop rules skipped"
        )
    elif clarity < taste.PULSE_MIN:
        notes.append(
            "the audio has no steady pulse (Beat This! found no even beat): speech or free "
            "time, so beat and drop rules skipped"
            if heard is not None and heard.steady is not None
            else f"the audio has no steady pulse ({clarity:.2f} of onsets on the beat grid; music "
            f"is >= {taste.PULSE_MIN}): speech or free time, so beat and drop rules skipped; "
            "music? check its beats: `kinetix analyze` on the song"
        )
        beats, drops, firm, soft = [], [], [], []
    library = frozenset(f.family for f in vendor.load_manifest().fonts)
    picture = seen.eyes
    findings = (
        taste.rhythm(picture.cuts, beats, firm, picture.motion, fps, soft)
        + taste.code(source.read_text(encoding="utf-8"), library)
        + taste.strobe([list(row) for row in picture.luma], fps)
        + taste.contrast(samples, fps)
        + taste.type_over_face(samples, fps)
        + taste.tiny_type(samples, fps)
        + broken
    )
    counts: dict[str, int] = {}
    for f in findings:
        counts[f.rule] = counts.get(f.rule, 0) + 1
    worst = sorted(findings, key=lambda f: (-taste.WEIGHTS[f.rule][0], f.time_s or 0.0))
    lint = Lint(
        score=taste.score(findings),
        counts=counts,
        findings=worst[:LINT_CAP],
        cuts=len(picture.cuts),
        beats=len(beats),
        export=exported_to,
        notes=notes,
    )
    return _Judged(lint, seen, plan, samples, beats, drops)
