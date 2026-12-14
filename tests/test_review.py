"""A1 review loop: the export analysed piecewise equals the MP4 analysed whole; review picks
the right moments, reports exactly what changed, and stays small; render_frames is the
same picture as render_frame."""

import json
import shutil
from dataclasses import asdict
from pathlib import Path

import cv2
import numpy as np
import pytest

from conftest import CLIP_FRAMES, FPS
from kinetix import api, ears, export, exported, eyes, project, review, sheet, studio
from kinetix.capabilities import to_jsonable

PAGE = """<!doctype html><meta charset="utf-8">
<style>
  #word {{ width: 640px; height: 360px; position: relative; }}
  #t {{ position: absolute; left: 40px; top: 120px; font: 900 96px/1 "Archivo", sans-serif;
    color: #ffffff; }}
</style>
<div id="word"><div id="t">{text}</div></div>
<script src="/kinetix.js"></script>
<script>
  const K = Kinetix;
  const k = K.edit({{ size: [640, 360], fps: {fps}, frames: {frames} }});
  const clip = k.video('clip.mp4');
  k.audio('clip.mp4');
  const word = k.html('#word');
  // Frames 0-29: white type on a #ddd plate (a low_contrast finding at 0 s); then the clip.
  const plate = k.shader(`vec4 pixel(vec2 uv) {{ return vec4(vec3(221.0 / 255.0), 1.0); }}`);
  k.scene('a', 0, {frames}, (s) => {{
    if (s.frame < 30) s.fill(plate); else s.draw(clip, {{ time: s.frame / {fps} }});
    if (s.frame < 30 || (s.frame >= 100 && s.frame < 115)) s.draw(word);
  }});
</script>"""


def make(folder: Path, clip: Path, text: str = "TYPE") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(clip, folder / "clip.mp4")
    page = PAGE.format(fps=FPS, frames=CLIP_FRAMES, text=text)
    (folder / "edit.html").write_text(page, encoding="utf-8")
    return folder


@pytest.fixture(scope="module")
def edit(clip: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make(tmp_path_factory.mktemp("review") / "edit", clip)


@pytest.mark.slow
def test_piecewise_analysis_equals_the_mp4_analysed_whole(edit: Path) -> None:
    source = project.locate(edit)
    done = export.render(source, edit / "out.mp4")
    made = export.finish(done)
    seen = exported.observe(done.plan)
    whole = eyes.observe(Path(made.path), done.plan.fps)
    # Bit-exact, not "close": the segments ARE the MP4's bytes (colour tags included).
    assert asdict(seen.eyes) == asdict(whole)
    assert seen.eyes.cuts == [30, 45, 75], seen.eyes.cuts  # plate -> clip, then its own cuts
    assert seen.ears is not None
    assert asdict(seen.ears) == asdict(ears.listen(Path(made.path), done.plan.fps, made.frames))
    again = exported.observe(done.plan)
    assert again.decoded == 0 and asdict(again.eyes) == asdict(seen.eyes)
    # Tiles straight from the segments are the MP4's frames.
    frames = [0, 44, 45, 120]
    tiles = exported.tiles(done.plan, frames, 320)
    size = (done.plan.width, done.plan.height)
    sought = sheet.seek_tiles(Path(made.path), done.plan.fps, size, frames, 320)
    assert np.abs(tiles.astype(int) - sought.astype(int)).max() <= 2


@pytest.mark.slow
def test_review_looks_where_it_matters_and_reports_what_changed(edit: Path) -> None:
    first = api.review(str(edit))
    assert first.changed_s == [] and any("first review" in n for n in first.notes)
    rows = json.loads(Path(first.type).read_text(encoding="utf-8"))
    state = (edit / "README.md").read_text(encoding="utf-8")
    assert review.STATE_BEGIN in state and f"score {first.score}" in state
    assert isinstance(rows, list) and all({"frame", "box", "contrast"} <= set(r) for r in rows)
    why = {m.frame: m.why for m in first.moments}
    assert why.get(45) == "cut #2" and why.get(75) == "cut #3", why
    flagged = [m for m in first.moments if m.flagged]
    assert flagged and flagged[0].why == "finding: low_contrast" and flagged[0].frame < 30
    assert len(json.dumps(to_jsonable(first))) < 4000
    grid = cv2.imread(first.sheet)
    drawn = cv2.imread(first.map)
    assert grid is not None and drawn is not None
    assert grid.shape[1] == 4 * sheet.fit(4) + 3 * sheet.GAP <= sheet.MAX_WIDTH  # 4 per row
    assert drawn.shape[1] == review.MAP_WIDTH
    # B5: the review is kept next to the edit for the Studio: the same findings on their
    # frames (the flagged tile's frame among them), with words and fixes; fresh until a
    # file of the edit changes.
    kept = studio.last_review(edit / "edit.html")
    assert kept is not None and kept["score"] == first.score and not kept["stale"]
    low = [f for f in kept["findings"] if f["rule"] == "low_contrast"]
    assert flagged[0].frame in [f["frame"] for f in low] and low[0]["fix"]
    # In time order; the whole edit's own findings (no frame: flat_edit, system_font) last.
    frames = [f["frame"] for f in kept["findings"]]
    timed = [f for f in frames if f is not None]
    assert timed == sorted(timed) and frames == timed + [None] * (len(frames) - len(timed))
    assert len(kept["findings"]) == sum(first.counts.values())

    # Change only the word shown on frames 100-114: segment 3 (frames 90-119) re-renders.
    (edit / "edit.html").write_text(
        (edit / "edit.html").read_text(encoding="utf-8").replace(">TYPE<", ">WORD<"), "utf-8"
    )
    stale = studio.last_review(edit / "edit.html")
    assert stale is not None and stale["stale"], "edit.html changed after that review"
    second = api.review(str(edit))
    assert second.changed_s == [(0.0, 1.0), (3.0, 4.0)], second.changed_s  # 0-29 has it too
    third = api.review(str(edit))
    assert third.changed_s == [] and third.seconds < second.seconds

    focused = api.review(str(edit), start=60, end=90)
    assert focused.moments and all(60 <= m.frame < 90 for m in focused.moments)


@pytest.mark.slow
def test_render_frames_is_the_same_picture_as_render_frame(edit: Path) -> None:
    grid = api.render_frames(str(edit), "50,10")
    assert grid.frames == [50, 10]
    image = cv2.imread(grid.path)
    single = cv2.imread(api.render_frames(str(edit), "50").path)
    assert image is not None and single is not None
    tile = image[:120, :320].astype(int)  # tile 0 = frame 50, above its label strip
    small = cv2.resize(single, (320, 180), interpolation=cv2.INTER_AREA)[:120].astype(int)
    assert np.abs(tile - small).mean() < 3


@pytest.mark.slow
def test_an_unchanged_export_keeps_its_file_and_a_missing_one_is_spliced(edit: Path) -> None:
    out = edit / "out.mp4"
    api.export(str(edit))
    stamp = out.stat().st_mtime_ns
    again = api.export(str(edit))
    assert out.stat().st_mtime_ns == stamp and again.segments_rendered == 0
    out.unlink()
    rebuilt = api.export(str(edit))
    assert out.is_file() and rebuilt.frames == CLIP_FRAMES


def test_moments_put_findings_first_and_cap_each_rule() -> None:
    picked = review.pick_moments(
        frames=3000,
        window=(0, 3000),
        findings=[(f, "drop_mid_shot") for f in range(100, 1300, 100)] + [(2500, "strobe")],
        drops=[100, 200, 900],
        cuts=[50, 400, 800, 1600, 2400],
        cut_names=["#1", "#2", "#3", "#4", "#5"],
        type_spans=[(10, 90)],
        cap=12,
    )
    rules = [m.why for m in picked if m.flagged]
    assert rules.count("finding: drop_mid_shot") == review.PER_RULE
    assert "finding: strobe" in rules
    assert len(picked) == 12 and [m.frame for m in picked] == sorted(m.frame for m in picked)
    assert {m.why for m in picked} >= {"cut #1", "type in"}


def test_cuts_are_named_by_the_timeline_index_an_agent_patches() -> None:
    # Timeline cuts at edit frames 0, 60, 150 and one appended out of order (/cuts/3 at 100).
    # The export shows cuts at 61 (= /cuts/1, a frame late), 100 (/cuts/3), 130 (inside
    # /cuts/3's own footage: no timeline cut) and 150 (/cuts/2).
    starts = sorted([(0, 0), (60, 1), (150, 2), (100, 3)])
    assert review.cut_names([61, 100, 130, 150], starts) == ["#1", "#3", "", "#2"]
    assert [review.cut_at(f, starts) for f in (0, 99, 100, 149, 400)] == [0, 1, 3, 3, 2]
    assert review.cut_names([61, 100], []) == ["#1", "#2"], "no timeline: numbered in order"
    assert review.cut_at(10, []) == -1


def test_changed_ranges_merge_neighbours_and_skip_the_first_review() -> None:
    assert review.changed_ranges([], ["a", "b"], 30, 60) == []
    before, after = ["a", "b", "c", "d"], ["a", "x", "y", "d"]
    assert review.changed_ranges(before, after, 30, 100) == [(30, 90)]
    assert review.changed_ranges(before, ["a", "b", "c", "e"], 30, 100) == [(90, 100)]
    assert review.spans([0, 8, 16, 40], 8) == [(0, 16), (40, 40)]


@pytest.mark.slow
def test_a_persons_note_is_the_first_thing_review_shows(clip: Path, tmp_path: Path) -> None:
    folder = make(tmp_path / "notes", clip)
    asked = {"frame": 60, "cut": -1, "text": "brighter here", "region": [0.5, 0.5, 0.25, 0.25],
             "done": False, "reply": ""}  # fmt: skip
    old = {"frame": 90, "text": "already done", "done": True}
    (folder / "directives.json").write_text(json.dumps({"notes": [asked, old]}), "utf-8")
    first = api.review(str(folder))
    assert [(d.i, d.frame, d.region) for d in first.directives] == [(0, 60, (0.5, 0.5, 0.25, 0.25))]
    k = next(n for n, m in enumerate(first.moments) if m.why.startswith("note #0: brighter"))
    assert first.moments[k].frame == 60
    # The agent does it and says so; the next review no longer asks.
    done = [{"op": "replace", "path": "/notes/0/done", "value": True},
            {"op": "replace", "path": "/notes/0/reply", "value": "lifted the plate"}]  # fmt: skip
    api.patch(str(folder), json.dumps(done), file="directives.json")
    second = api.review(str(folder))
    assert second.directives == [] and not any(m.why.startswith("note") for m in second.moments)


def test_a_note_box_is_drawn_where_the_person_put_it() -> None:
    tile = np.full((1, 200, 400, 3), 128, np.uint8)
    box = {0: [(0.5, 0.25, 0.25, 0.5)]}
    path = sheet.build("box-test", [0], ["0"], lambda _w: tile, widest=400, regions=box)
    grid = cv2.imread(str(path))
    assert grid is not None
    amber = np.array(sheet.NOTE_BGR)
    assert (grid[50, 205:295] == amber).all(), "top edge at y = 0.25 x 200"
    assert (grid[60:140, 200] == amber).all(), "left edge at x = 0.5 x 400"
    assert (grid[100, 250] == 128).all(), "inside stays the picture"


def test_notes_come_first_and_notes_on_one_frame_share_a_tile() -> None:
    asked = [review.Directive(0, 400, 6, "bigger title", None),
             review.Directive(1, 400, 6, "bigger title", (0.1, 0.6, 0.6, 0.2)),
             review.Directive(2, 900, 9, "slower", None)]  # fmt: skip
    picked = review.pick_moments(
        frames=1200, window=(0, 1200), findings=[(401, "strobe")], drops=[], cuts=[],
        cut_names=[], type_spans=[], directives=asked, cap=3,
    )  # fmt: skip
    notes = [(m.frame, m.why) for m in picked if m.why.startswith("note")]
    assert notes == [(400, "note #0 #1: bigger title"), (900, "note #2: slower")]
    assert all(m.frame != 401 for m in picked), "a finding a frame from a note adds no tile"


def test_the_living_plan_is_checked_against_the_code_it_explains(tmp_path: Path) -> None:
    import os

    (tmp_path / "edit.html").write_text("<p>", encoding="utf-8")
    assert review.plan_note(tmp_path).startswith("no EDIT_PLAN.md")
    plan = tmp_path / review.PLAN_FILE
    plan.write_text("# arc", encoding="utf-8")
    old = plan.stat().st_mtime - 60
    os.utime(plan, (old, old))
    assert "older than edit.html" in review.plan_note(tmp_path)
    plan.write_text("# arc, updated with the fix", encoding="utf-8")
    assert review.plan_note(tmp_path) == ""


def test_type_boxes_bound_the_cells_the_type_covers() -> None:
    """V11-08b item 13: numbers instead of sheet-gazing. Known answer: cells (3..6, 9..10) of
    the 32 x 18 grid are the box x 3/32, y 9/18, w 4/32, h 2/18."""
    cells = [y * 32 + x for y in (9, 10) for x in range(3, 7)]
    sample = {"frame": 30, "coverage": 0.01, "text": 0.9, "plate": 0.1, "ratio": 6.67,
              "cells": cells, "face_cover": 0.25}  # fmt: skip
    (row,) = api.type_boxes([sample], 60.0)
    assert row["box"] == [0.094, 0.5, 0.125, 0.111] and row["s"] == 0.5
    assert row["contrast"] == 6.67 and row["face_cover"] == 0.25
    assert api.type_boxes([{**sample, "cells": []}], 60.0)[0]["box"] is None


def test_the_state_block_is_rewritten_in_place_and_the_rest_kept(tmp_path: Path) -> None:
    """V11-08b item 12: README.md holds the edit's state for a fresh agent. Known answer: two
    checkpoints leave one block (the second's lines) and every line the person wrote."""
    from kinetix import project

    (tmp_path / "edit.html").write_text("<html></html>", encoding="utf-8")
    readme = tmp_path / "README.md"
    readme.write_text("# My edit\nkeep this line\n", encoding="utf-8")
    before = project.fingerprint(tmp_path / "edit.html")
    review.checkpoint(tmp_path, ["- score 80"])
    readme.write_text(readme.read_text(encoding="utf-8") + "and this one\n", encoding="utf-8")
    review.checkpoint(tmp_path, ["- score 95", "- next: none"])
    text = readme.read_text(encoding="utf-8")
    assert text.count(review.STATE_BEGIN) == 1 and "score 80" not in text
    assert "- score 95\n- next: none" in text
    assert "keep this line" in text and "and this one" in text and "\r" not in text
    assert project.fingerprint(tmp_path / "edit.html") == before, "notes are not inputs"


def test_credits_for_files_the_edit_never_uses_are_named(tmp_path: Path) -> None:
    from kinetix import review as review_pass

    (tmp_path / "CREDITS.txt").write_text(
        'assets/wikimedia/image-1.jpg: "A" by X, Wikimedia Commons, CC0 1.0, https://a\n'
        'assets/wikimedia/image-2.jpg: "B" by Y, Wikimedia Commons, CC0 1.0, https://b\n'
        'assets/openverse/audio-3.mp3: "C" by Z, Openverse, CC0 1.0, https://c\n',
        encoding="utf-8",
    )
    (tmp_path / "edit.html").write_text("k.video('assets/wikimedia/image-1.jpg')", encoding="utf-8")
    (tmp_path / "timeline.json").write_text('{"music": "audio-3.mp3"}', encoding="utf-8")
    assert review_pass.unused_credits(tmp_path) == ["assets/wikimedia/image-2.jpg"]
    assert review_pass.unused_credits(tmp_path / "nowhere") == []
