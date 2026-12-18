"""Director: the draft's pacing rules hold as numbers, and clips in -> an exportable edit."""

import json
import shutil
from dataclasses import replace
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np
import pytest
from playwright.sync_api import Page

from conftest import in_page
from kinetix import api, director, draft, session, taste
from kinetix import export as export_pass
from kinetix.errors import KinetixError
from kinetix.proc import run

BEAT = 0.5  # 120 BPM
MUSIC = director.Music(
    name="music.m4a",
    duration_s=16.0,
    beats_s=tuple(i * BEAT for i in range(32)),
    drops_s=(4.0, 10.0),
)


def test_cuts_land_on_beats_and_every_drop_is_a_cut() -> None:
    starts = [t for t, _ in director.cut_times(MUSIC, MUSIC.duration_s)]
    assert starts[0] == 0.0
    for drop in MUSIC.drops_s:
        assert any(abs(t - drop) < 1e-9 for t in starts), f"no cut on the drop at {drop}"
    for t in starts:
        assert abs(t / BEAT - round(t / BEAT)) < 1e-6, f"cut at {t} is off the beat grid"


def test_shot_lengths_vary_and_sections_follow_the_drops() -> None:
    cut = director.cut_times(MUSIC, MUSIC.duration_s)
    lengths = [round(b - a, 6) for (a, _), (b, _) in pairwise(cut)]
    for i in range(len(lengths) - 3):
        assert len(set(lengths[i : i + 4])) > 1, f"four equal shots in a row: {lengths}"
    sections = dict(cut)
    assert all(s == "build" for t, s in sections.items() if t < 4.0)
    assert sections[4.0] == "run" and sections[10.0] == "run", "a drop starts a run"
    breath = [t for t, s in sections.items() if s == "breath"]
    assert breath and all(10.0 - 2.0 <= t < 10.0 for t in breath), "breath only just before"


def _clip(name: str, level: float, impacts: tuple[int, ...] = ()) -> director.Footage:
    frames = 30 * 20  # 20 s at 30 fps
    motion = tuple(level + (0.02 if i % 7 == 0 else 0.0) for i in range(frames))
    return director.Footage(name, Fraction(30), frames, ((0, frames),), impacts, motion)


def test_footage_matches_the_section_and_drops_hit_on_impacts() -> None:
    # Two clips that each fill their own 0..1 motion scale; the "busy" one has impacts.
    calm = _clip("calm.mp4", 0.05)
    busy = _clip("busy.mp4", 0.05, impacts=(95, 302, 451))
    plan = director.plan([calm, busy], MUSIC)
    drops = [c for c in plan.cuts if c.on_drop]
    assert len(drops) == 2
    for cut in drops:
        assert cut.clip == "busy.mp4", "a drop cut starts on a real impact when one exists"
        frame = round(cut.src_s * 30)
        assert any(0 <= i - frame <= 3 for i in busy.impacts)
    used: dict[str, list[tuple[float, float]]] = {}
    for cut in plan.cuts:
        # A ramped shot uses the source its speed curve plays, not its edit length.
        source = director.consumed_s(cut.speed, round(cut.length_s * director.EDIT_FPS))
        for a, b in used.get(cut.clip, []):
            assert cut.src_s >= b - 0.02 or cut.src_s + source <= a + 0.02, "reused range"
        used.setdefault(cut.clip, []).append((cut.src_s, cut.src_s + source))
    assert abs(sum(c.length_s for c in plan.cuts) - MUSIC.duration_s) < 1e-3
    assert plan.big_drop_s == 10.0, "the second drop is where colour and the title land"


def test_speed_curves_hang_on_the_cut_and_the_planner_counts_what_plays() -> None:
    build = director.speed_stops("build", 120)
    assert director.consumed_s(build, 120) == pytest.approx(2.0), "real time: 2 s of 2 s"
    run = director.speed_stops("run", 60)
    assert director.key(0, run) < 0.5 < 2.0 < director.key(59, run), "hang, then out fast"
    # Midpoint sum of 0.3 + 1.9 u^3 over the shot: ~0.78 s of source for 1 s of edit.
    assert 0.7 < director.consumed_s(run, 60) < 0.85
    drop = director.speed_stops("drop", 72)
    assert drop[1] == (director.HANG_FRAMES, 0.25, "linear"), "a drop hangs a fixed moment"
    tiny = director.speed_stops("drop", 2)
    assert [s[0] for s in tiny] == sorted({s[0] for s in tiny}), "stops stay ordered"


def _panning(name: str, dx: float) -> director.Footage:
    base = _clip(name, 0.05)
    flow = tuple((i, dx, 0.0) for i in range(0, base.frames, 4))
    return director.Footage(base.name, base.fps, base.frames, base.shots, (), base.motion, flow)


def test_whips_only_where_the_footage_moves_and_follow_its_direction() -> None:
    still = director.plan([_clip("a.mp4", 0.05), _clip("b.mp4", 0.05)], MUSIC)
    assert all(c.whip_deg is None for c in still.cuts), "no flow: hard cuts, no decoration"
    panning = director.plan([_panning("left.mp4", -0.011), _panning("l2.mp4", -0.011)], MUSIC)
    whips = [c for c in panning.cuts if c.whip_deg is not None]
    assert whips and all(c.whip_deg == 180.0 for c in whips), "content moving left: 180"
    assert all(c.section == "run" and not c.on_drop for c in whips), "drops stay hard cuts"


def test_a_tall_clip_shown_whole_is_cut_to_never_whipped() -> None:
    # A whip covers the frame, so whipping into or out of a shot shown whole over its fill
    # flipped the sides between the whip's picture and the fill (lint: strobing). The tall
    # clip's shots are marked `fit`, and neither they nor the shot after them whip.
    clips = [_panning(n, -0.011) for n in ("l1.mp4", "l2.mp4", "l3.mp4")]
    plan = director.plan(clips, MUSIC)
    fills = frozenset({"l2.mp4"})
    cuts = director.timeline_doc(plan, {}, "music.m4a", director.Dressing(fills=fills))["cuts"]
    kept = 0
    for i, (cut, planned) in enumerate(zip(cuts, plan.cuts, strict=True)):
        touches = "l2.mp4" in {cut["clip"], cuts[i - 1]["clip"] if i else ""}
        assert (cut.get("fit") == "blur") == (cut["clip"] == "l2.mp4")
        assert cut["whip"] == (None if touches else planned.whip_deg), (i, cut)
        kept += not touches and planned.whip_deg is not None
    assert kept, "whips between wide shots stay"


def test_the_title_goes_where_the_faces_are_not() -> None:
    from kinetix.faces import Face

    low_face = Face(x=0.4, y=0.72, w=0.1, h=0.16, score=0.9)  # filling the lower band
    high_face = Face(x=0.4, y=0.12, w=0.1, h=0.16, score=0.9)  # filling the upper band
    assert director.title_band([]) == "low", "no faces: the lower third"
    assert director.title_band([low_face]) == "high"
    assert director.title_band([high_face]) == "low"
    assert director.title_band([low_face, high_face]) == "low", "a tie stays low"


def test_title_looks_are_the_shots_under_the_title() -> None:
    plan = director.plan([_clip("a.mp4", 0.05), _clip("b.mp4", 0.05)], MUSIC)
    start, end = director.title_window(plan)
    looks = director.title_looks(plan)
    under = [c for c in plan.cuts if c.at_s < end and c.at_s + c.length_s > start]
    assert len(looks) == 2 * len(under) and {clip for clip, _ in looks} <= {c.clip for c in under}
    for clip, at_s in looks:
        plays = [
            (c.src_s, c.src_s + director.consumed_s(c.speed, round(c.length_s * 60)))
            for c in under
            if c.clip == clip
        ]
        assert any(a - 1e-3 <= at_s <= b + 1e-3 for a, b in plays), (clip, at_s, plays)


@pytest.mark.slow
def test_draft_turns_a_folder_of_clips_into_an_exportable_edit(clip: Path, tmp_path: Path) -> None:
    folder = tmp_path / "trip" / "clips"
    folder.mkdir(parents=True)
    shutil.copyfile(clip, folder / "a.mp4")
    # As in the MCP server: the draft queues its first render on the browser thread and
    # returns (ADR-060); tests and `watch` work ahead only when asked.
    active = session.ACTIVE
    assert active is not None, "the suite runs in one warm session"
    active.ahead = True
    try:
        made = api.draft(str(folder), title="Test Draft")
    finally:
        active.ahead = False
    assert Path(made.path).is_file() and made.cuts >= 2
    assert Path(made.path).parent.name == "clips-draft"
    data = json.loads((Path(made.path).parent / "timeline.json").read_text(encoding="utf-8"))
    assert data["title"] == "TEST DRAFT" and len(data["cuts"]) == made.cuts, "data, not code"
    # The first export queues behind that render and finds every segment made.
    result = api.export(str(Path(made.path).parent))
    assert abs(result.frames - made.duration_s * 60) <= 1
    assert result.segments_rendered == 0 < result.segments, result
    # The linter judges the exported picture and sound, not the plan: a draft cut on the beat
    # grid must read as on the beat after rendering (whips and punches included).
    judged = api.review(str(Path(made.path).parent))
    assert judged.beats >= taste.MIN_BEATS and judged.cuts >= made.cuts - 2, judged
    assert judged.score == 100, judged
    # The drop punch's strength shows only around drops: patching it re-renders those
    # segments, not the whole edit (it used to be in every frame's draw commands, A9).
    folder_of = str(Path(made.path).parent)
    hit = data["cuts"][1]["at"]
    api.patch(folder_of, json.dumps([{"op": "add", "path": "/drops/-", "value": hit}]))
    api.export(folder_of)
    api.patch(folder_of, json.dumps([{"op": "replace", "path": "/look/punch", "value": 0.05}]))
    again = api.export(folder_of)
    assert 0 < again.segments_rendered <= 2 < again.segments, (hit, again)
    # Effect stacks (B4): a [selector] reaches every cut's stack. An effect that is off adds
    # no draw command, so the frames are the ones exported above: nothing re-renders
    # (ADR-056's rule; switching one on and off again lands back on these same keys).
    invert = {"fx": "kx_invert", "on": True}

    def patch(path: str, value: object, op: str = "replace") -> None:
        api.patch(folder_of, json.dumps([{"op": op, "path": path, "value": value}]))

    patch("/cuts/[all]/fx", [{**invert, "on": False}], op="add")
    assert api.export(folder_of).segments_rendered == 0
    # Each effect is a pass over the one before: inverting twice is the plain picture again,
    # once is its negative (before the finish grade, so not an exact 255 - x).
    middle = round(made.duration_s * 30)

    def frame() -> np.ndarray:
        png, _ = export_pass.render_frame(Path(made.path), middle)
        return np.asarray(cv2.imread(str(png)), dtype=np.int16)

    plain = frame()
    patch("/cuts/[all]/fx", [invert, invert])
    assert np.abs(frame() - plain).max() <= 1
    patch("/cuts/[all]/fx/1/on", False)
    assert np.abs(frame() - plain).mean() > 60
    patch("/cuts/0/fx/0/fx", "kx_invret")
    with pytest.raises(KinetixError, match=r"/cuts/0/fx/0: no effect .kx_invret.; one of kx_zoom"):
        frame()
    # Type behind the subject (C1): a cut's matte redraws its subject over the type. Known
    # answers with synthetic mattes: all white hides the title wholly (the frame then equals
    # the same frame with no title), all black changes nothing, and only the segments where
    # type is up re-render.
    patch("/cuts/[all]/fx", [])
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    for name in ("white", "black"):
        solid = f"color=c={name}:s=320x180:r=30:d=6"
        cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i", solid, "-c:v", "libx264"]
        out = Path(folder_of) / f"{name}.mp4"
        assert run([*cmd, "-pix_fmt", "yuv420p", "-y", str(out)], timeout=60.0).ok
    titled = round(data["big"] * 60) + 2 + 40  # the title is up (letters in) here

    def at_title() -> np.ndarray:
        png, _ = export_pass.render_frame(Path(made.path), titled)
        return np.asarray(cv2.imread(str(png)), dtype=np.int16)

    with_title = at_title()
    plain = api.export(folder_of)
    patch("/cuts/[all]/matte", {"src": "white.mp4", "start": 0}, op="add")
    hidden = at_title()
    behind = api.export(folder_of)
    title_frames = (titled - 40, min(made.duration_s * 60, titled - 40 + round(3.2 * 60)))
    spans = {f // 60 for f in range(int(title_frames[0]), int(title_frames[1]))}
    assert behind.segments_rendered == len(spans) < plain.segments, (behind, spans)
    patch("/title", " ")  # a title that draws nothing: the falloff under it stays
    no_title = at_title()
    assert np.abs(hidden - no_title).max() <= 3, "the subject covers the whole title"
    assert np.abs(with_title - no_title).max() > 100, "the title was there to hide"
    patch("/title", data["title"])
    patch("/cuts/[all]/matte/src", "black.mp4")
    assert np.abs(at_title() - with_title).max() <= 1, "an empty matte changes nothing"
    # The falloff under the title is a knee, not a gain: on a uniform clip, the bottom band
    # (fully under the falloff) against the top band (untouched, same vignette) keeps a
    # dark grey at its level (a x0.3 gain made 20 into 6 and erased a black wolf's face)
    # and still takes white down as far as before (the type's contrast is unchanged).
    patch("/cuts/[all]/matte", None, op="remove")
    dark = "color=0x141414:s=320x180:r=30:d=6"
    cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i", dark, "-c:v", "libx264"]
    assert run([*cmd, "-pix_fmt", "yuv420p", "-y", str(Path(folder_of) / "dark.mp4")]).ok
    for name in ("dark.mp4", "white.mp4"):
        patch(f"/clips/{name}", [name, 30, 1], op="add")

    def bottom_over_top(name: str) -> float:
        patch("/cuts/[all]/clip", name)
        image = at_title()[:, 20:140].mean(axis=2)  # left of the title's letters
        return float(image[-60:-20].mean() / image[20:60].mean())

    assert bottom_over_top("dark.mp4") > 0.85
    assert bottom_over_top("white.mp4") < 0.4
    patch("/title", "")  # no title: nothing falls off
    assert bottom_over_top("white.mp4") > 0.85
    patch("/title", data["title"])
    # Depth (D2): /cuts/i/depth focuses and fogs a shot by distance. Known answers on a clip
    # white on its left half and black on its right, with solid depth videos: all near
    # (white) is in focus and before the fog, so nothing changes; all far (black) with fog 1
    # is the haze whatever the footage (the same frame of a black clip matches it); focus on
    # near with all far blurs the hard edge in the middle across many pixels.
    halves = "color=white:s=320x360:r=30:d=6[l];color=black:s=320x360:r=30:d=6[r];[l][r]hstack"
    cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i", halves, "-c:v", "libx264"]
    assert run([*cmd, "-pix_fmt", "yuv420p", "-y", str(Path(folder_of) / "halves.mp4")]).ok
    patch("/clips/halves.mp4", ["halves.mp4", 30, 1], op="add")
    patch("/clips/black.mp4", ["black.mp4", 30, 1], op="add")
    patch("/cuts/[all]/clip", "halves.mp4")
    patch("/cuts/[all]/src", 0.5)

    def edge_width(image: np.ndarray) -> int:
        row = image[300:700].mean(axis=(0, 2))  # above the floor under low type
        return int(((row > 40) & (row < 200)).sum())  # columns between black and white

    sharp = frame()
    sharp_edge = edge_width(sharp)
    patch("/cuts/[all]/depth", {"src": "white.mp4", "fog": 1, "blur": 12, "focus": 1}, op="add")
    assert np.abs(frame() - sharp).max() <= 1, "near and in focus: unchanged"
    patch("/cuts/[all]/depth/src", "black.mp4")
    fogged = frame()
    patch("/cuts/[all]/clip", "black.mp4")
    assert np.abs(frame() - fogged).max() <= 2, "all far, fog 1: the footage is gone"
    assert np.abs(sharp - fogged).max() > 100, "there was footage to hide"
    patch("/cuts/[all]/clip", "halves.mp4")
    patch("/cuts/[all]/depth/fog", 0)
    soft_edge = edge_width(frame())
    assert soft_edge >= sharp_edge + 8, (soft_edge, sharp_edge)
    # Fog is in the scene, the lens blurs it: a depth map's near region reaching past the
    # dark subject (here 0.55 of the width against the picture's 0.5, as Video Depth
    # Anything's soft edges do) must not leave a hard step where the fog begins: the out of
    # focus subject spills over the fogged background (the D2 wolf's ring was that step).
    near = "color=white:s=176x360:r=30:d=6[l];color=black:s=144x360:r=30:d=6[r];[l][r]hstack"
    cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i", near, "-c:v", "libx264"]
    assert run([*cmd, "-pix_fmt", "yuv420p", "-y", str(Path(folder_of) / "near55.mp4")]).ok
    fog = {"src": "near55.mp4", "focus": 0, "range": 0.05, "blur": 12, "fog": 1,
           "haze": [1, 1, 1]}  # fmt: skip
    patch("/cuts/[all]/depth", fog)
    row = frame()[300:700].mean(axis=(0, 2))
    edge = round(0.55 * row.size)
    steps = np.abs(np.diff(row[edge - 24 : edge + 24]))
    assert row[edge - 30] < 150, "the overreach is the unfogged dark subject"
    # Fogging after the blur jumped ~225 levels in one pixel there; the spill now falls off
    # across the blur (steepest ~49 a pixel, the disc's tail).
    assert steps.max() < 100, steps.max()
    patch("/cuts/[all]/depth", {"src": "black.mp4", "fog": 0, "blur": 12, "focus": 1})
    patch("/cuts/0/depth/fogg", 1, op="add")
    with pytest.raises(KinetixError, match=r"/cuts/0/depth: no fogg; it takes src, start"):
        frame()
    patch("/cuts/[all]/depth", None, op="remove")
    # A tall clip in a wide edit (fit "blur"): shown whole over a blur of itself. Known
    # answer: a 9:16 clip black in its top and bottom tenths, white between. Cover fit
    # keeps its middle third (no black at the top or bottom of the frame's centre); shown
    # whole, both bars are there, and the fill beside it is the blurred white, not black.
    tall = "color=white:s=180x320:r=30:d=6,drawbox=y=0:h=32:c=black:t=fill"
    tall += ",drawbox=y=288:h=32:c=black:t=fill"
    cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i", tall, "-c:v", "libx264"]
    assert run([*cmd, "-pix_fmt", "yuv420p", "-y", str(Path(folder_of) / "tall.mp4")]).ok
    patch("/clips/tall.mp4", ["tall.mp4", 30, 1], op="add")
    patch("/cuts/[all]/clip", "tall.mp4")

    def bars() -> tuple[float, float, float, float]:
        image = frame().mean(axis=2)
        h, w = image.shape
        column = image[:, w // 2 - 20 : w // 2 + 20]
        top, bottom = float(column[10:40].mean()), float(column[-40:-10].mean())
        middle, side = float(column[h // 3].mean()), float(image[h // 3 : h // 2, 40:200].mean())
        return top, middle, bottom, side

    # Same frame both ways (the title's falloff darkens the bottom in both: compare them).
    top, centre, bottom, _ = bars()  # not `middle`: that is the frame this test renders
    assert top > 150 and centre > 150, "cover: the white middle fills the frame"
    patch("/cuts/[all]/fit", "blur", op="add")
    whole = bars()
    assert whole[0] < 0.3 * top and whole[2] < 0.5 * bottom, (whole, top, bottom)
    assert whole[1] > 150 and whole[3] > 40, whole  # the white middle; a light fill, not bars
    patch("/cuts/[all]/fit", None, op="remove")
    patch("/cuts/[all]/clip", "halves.mp4")
    # Vertical (D1): a reframed shot slides its footage so the crop's x sits mid-frame.
    # Known answer: the halves clip; a crop at 0.25 fills the whole 1080x1920 frame with
    # white (edges included: no black bars from a slid canvas-sized quad), at 0.75 black.
    patch("/title", "")
    patch("/size", [1080, 1920], op="add")
    patch("/cuts/[all]/fx", [])

    def framed(x: float) -> tuple[float, float]:
        patch("/cuts/[all]/crop", [[0, x]], op="add")
        image = frame()
        assert image.shape[:2] == (1920, 1080)
        middle_band = image[200:1000]  # above the floor that darkens under low type
        return float(middle_band[:, 0:40].mean()), float(middle_band[:, -40:].mean())

    assert min(framed(0.25)) > 150, "white edge to edge"
    assert max(framed(0.75)) < 60, "black edge to edge"
    with pytest.raises(KinetixError, match="already exists"):
        api.draft(str(folder))


def test_a_drop_between_beats_does_not_drag_later_cuts_off_the_grid() -> None:
    # A drop at 4.25 s sits between the beats at 4.0 and 4.5. The cut after it used to land
    # one period later (4.75) and every cut after that inherited the quarter-beat offset.
    music = director.Music("music.m4a", 16.0, MUSIC.beats_s, (4.25, 10.0))
    for t, _ in director.cut_times(music, music.duration_s):
        on_drop = any(abs(t - d) < 1e-9 for d in music.drops_s)
        assert on_drop or abs(t / BEAT - round(t / BEAT)) < 1e-6, f"cut at {t} is off the grid"


def _cut(src_s: float, length_s: float, speed: float, clip: str = "a.mp4") -> director.Cut:
    return director.Cut(0.0, length_s, clip, src_s, "run", False, ((0, speed, "linear"),))


def test_slow_spans_are_the_source_frames_that_play_below_half_speed() -> None:
    fps = {"a.mp4": Fraction(30), "b.mp4": Fraction(30)}
    # 1 s at 0.25x reads 0.25 s from 2.0 s: frames 60..67.5, plus the pair's next frame.
    slow = director.Plan(1.0, (_cut(2.0, 1.0, 0.25),), (), 0.0)
    assert director.slow_spans(slow, fps) == [("a.mp4", 60, 69)]
    real = director.Plan(1.0, (_cut(2.0, 1.0, 1.0),), (), 0.0)
    assert director.slow_spans(real, fps) == [], "real time needs no flow"
    # Two slow reads of one clip 0.2 s apart share a pass; another clip gets its own.
    near = (_cut(2.0, 1.0, 0.25), _cut(2.45, 1.0, 0.25), _cut(1.0, 1.0, 0.3, "b.mp4"))
    spans = director.slow_spans(director.Plan(3.0, near, (), 0.0), fps)
    assert spans == [("a.mp4", 60, 82), ("b.mp4", 30, 40)], spans


def test_a_match_cut_continues_the_move_at_its_on_screen_speed() -> None:
    # Both clips pan right; "slow.mp4" at half the speed, so continuing a 1x move from
    # "fast.mp4" needs 2x playback (and from a 2.2x run end, 4.4x: out of range, no match).
    fast, slow = _panning("fast.mp4", 0.006), _panning("slow.mp4", 0.003)
    plan = director.plan([fast, slow], MUSIC)
    matched = [(a, b) for a, b in pairwise(plan.cuts) if b.match is not None]
    assert matched, "a move into the same move on another clip should be taken"
    for before, after in matched:
        assert after.clip != before.clip and after.whip_deg is None
        ratio = 2.0 if before.clip == "fast.mp4" else 0.5
        expected = before.speed[-1][1] * ratio
        assert after.speed == ((0, pytest.approx(expected, rel=0.05), "linear"),), (before, after)
        assert director.MATCH_SPEEDS[0] <= expected <= director.MATCH_SPEEDS[1]
    gap = [b.at_s - a.at_s for (_, a), (_, b) in pairwise(matched)]
    assert all(g >= director.MATCH_EVERY_S for g in gap), "one or two a minute, not every cut"


def test_a_voice_run_is_whole_phrases_inside_one_shot_ending_a_sentence() -> None:
    said = [
        (0.0, 1.2, "Nobody tells you this."),
        (1.6, 2.4, "The first edit"),
        (2.5, 4.0, "is never the edit."),
        (4.6, 6.0, "You cut it,"),
        (6.1, 9.9, "you watch it and cut it again"),
    ]
    whole = [(0.0, 60.0)]
    # The first run reaching 2.5 s that ends a sentence: lead-in 0.15 s before the word
    # (clamped at 0), through "is never the edit." at 4.0 s.
    assert director.voice_run(said, whole) == (0.0, 4.0)
    # A shot cut at 3.0 s splits that run: the next run must start after it and fit.
    assert director.voice_run(said, [(0.0, 3.0), (3.0, 60.0)]) == (4.45, 5.45)
    assert director.voice_run(said[:2], whole) is None, "under 2.5 s: nothing to say yet"


def test_the_voice_window_starts_on_a_cut_ends_on_a_beat_and_clears_drops() -> None:
    starts = [(t, "build" if t < 8 else "run") for t in (0.0, 2.0, 4.0, 6.0, 8.0, 10.0)]
    grid = [i * BEAT for i in range(32)]
    # A drop at 8.0: the window must end 0.25 s before it and start 1 s after any drop.
    assert director.voice_window(starts, grid, [(8.0, 8.0)], 16.0, 2.6) == (0.0, 3.0)
    # A drop at 2.0 rules out the shots at 0 and 2; then 4.0 is free (1 s after it).
    assert director.voice_window(starts, grid, [(2.0, 2.0), (8.0, 8.0)], 16.0, 2.6) == (4.0, 7.0)
    # A drop at 3.5 is too close before 4.0, and 6.0 would run into the drop at 8: the
    # calm sections are full, so the first clear run shot (10.0) takes it.
    drops = [(2.0, 2.0), (3.5, 3.5), (8.0, 8.0)]
    assert director.voice_window(starts, grid, drops, 16.0, 2.6) == (10.0, 13.0)


def test_a_voice_moment_is_one_real_time_shot_and_its_frames_stay_its_own() -> None:
    clips = [_clip("talk.mp4", 0.05), _clip("b.mp4", 0.05), _clip("c.mp4", 0.05)]
    voice = director.Voice("talk.mp4", 2.0, 3.2)
    plan = director.plan(clips, MUSIC, voice=voice)
    spoken = [c for c in plan.cuts if c.voice]
    assert len(spoken) == 1 and plan.voice is not None
    cut = spoken[0]
    t0, t1 = plan.voice
    assert cut.at_s == t0 and abs(cut.length_s - (t1 - t0)) < 1e-3 and t1 - t0 >= 3.2
    assert cut.clip == "talk.mp4" and cut.src_s == 2.0 and cut.speed == ((0, 1.0, "linear"),)
    assert not any(t0 < c.at_s < t1 for c in plan.cuts), "the voice shot is never cut"
    assert abs(t1 / BEAT - round(t1 / BEAT)) < 1e-6, "it ends on the beat"
    assert all(abs(d - t0) >= director.VOICE_CLEAR_S or d > t1 for d in MUSIC.drops_s)
    # No other shot shows the frames the voice plays (2.0 .. 2.0 + its length).
    for c in plan.cuts:
        if c.clip == "talk.mp4" and not c.voice:
            assert c.src_s >= 2.0 + (t1 - t0) or c.src_s + c.length_s * 3 <= 2.0, c


@pytest.mark.slow
def test_a_talking_clip_gets_a_voice_moment_with_the_music_ducked(
    clip: Path, talk: Path, tmp_path: Path
) -> None:
    folder = tmp_path / "talk" / "clips"
    folder.mkdir(parents=True)
    shutil.copyfile(clip, folder / "a.mp4")
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    # 22.5 s of the click track as music: a 3 s line is a moment in it, not the whole edit.
    music = [ffmpeg, "-v", "error", "-stream_loop", "4", "-i", str(clip), "-vn", "-c:a", "copy"]
    assert run([*music, "-y", str(folder / "music.m4a")], timeout=60.0).ok
    shutil.copyfile(talk, folder / "talk.mp4")
    made = api.draft(str(folder), title="Talk")
    edit = Path(made.path).parent
    voice = json.loads((edit / "timeline.json").read_text(encoding="utf-8"))["voice"]
    assert voice is not None and voice["clip"] == "talk.mp4", made.notes
    said = json.loads((edit / "captions.json").read_text(encoding="utf-8"))
    assert said[0]["text"] == "Cut it.", said
    a, b = round(voice["at"] * 60), round(voice["end"] * 60)
    mid = round((a + b) / 2)

    def look(page: Page) -> tuple[list[dict], str]:
        tracks = page.evaluate("() => window.__kinetix.plan(60).audio")
        page.evaluate("f => window.__kinetix.seekFrame(f)", mid)
        return tracks, page.evaluate("() => document.getElementById('cap').textContent")

    tracks, caption = in_page(edit, look)
    music_track, talk_track = tracks
    # The music follows the words: down at the shot, up again after the last word.
    words = [(w["start_s"], w["end_s"]) for p in said for w in p["words"]]
    curve = director.duck_curve((voice["at"], voice["end"]), voice["src"], words)
    assert music_track["gain"] == voice["gain"] == curve, music_track
    assert [a, 0.25] in curve and curve[-1][0] <= b + 12, curve
    assert talk_track["at"] == a and talk_track["from"] == voice["src"], talk_track
    assert talk_track["length"] == b - a, talk_track
    assert "cut" in caption.lower(), caption  # the words are on screen mid-moment


def test_the_palette_look_leans_into_the_footages_own_colours() -> None:
    gray = director.palette_look((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    assert gray == {"lift": [0.0, 0.0, 0.0], "gain": [1.0, 1.0, 1.0]}, "gray stays neutral"
    strong = director.palette_look((-0.3, 0.0, 0.6), (0.4, 0.1, -0.3))
    lift, gain = strong["lift"], strong["gain"]
    assert lift[2] > 0 > lift[0], "blue shadows lift toward blue"
    assert gain[0] > 1 > gain[2], "orange highlights gain toward orange"
    assert abs(sum(v * v for v in lift) ** 0.5 - director.PALETTE_LIFT) < 1e-3, "capped"
    faint = director.palette_look((0.0, 0.0, director.PALETTE_FULL / 3), (0.0, 0.0, 0.0))
    assert abs(faint["lift"][2] - director.PALETTE_LIFT / 3) < 1e-3, "faint hue, faint grade"


@pytest.mark.slow
def test_palette_reads_the_shadow_and_highlight_hues_of_real_frames(tmp_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    # Left half dark blue, right half bright orange: shadows are blue, highlights orange.
    scene = (
        "color=c=0x14204a:s=320x180:r=30:d=2,drawbox=x=160:y=0:w=160:h=180:color=0xf0a050:t=fill"
    )
    clip = tmp_path / "duo.mp4"
    cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i", scene, "-c:v", "libx264"]
    assert run([*cmd, "-pix_fmt", "yuv420p", "-y", str(clip)], timeout=60.0).ok
    shadow, highlight = draft.palette([clip])
    assert shadow[2] > 0.3 > shadow[0], shadow
    assert highlight[0] > 0.1 > highlight[2], highlight
    assert draft.palette([clip]) == (shadow, highlight), "cached: the same tones, no decode"


def test_a_cubic_bezier_ease_is_the_css_curve() -> None:
    # Known answers. Control points on the diagonal: y(t) = x(t), so the ease is u itself.
    on_diagonal = director.ease_of("cubic-bezier(0.2, 0.2, 0.7, 0.7)")
    # x1 = 1/3, x2 = 2/3 makes x(t) = t, so y is the Bernstein cubic of u in closed form.
    linear_x = director.ease_of("cubic-bezier(0.3333333333333333, 0.9, 0.6666666666666666, -0.4)")
    # A steep one (x1 = x2 = 1) where Newton meets a flat slope near u = 0 and falls back.
    steep = director.ease_of("cubic-bezier(1, 0, 1, 1)")
    for k in range(1, 100):
        u = k / 100
        assert on_diagonal(u) == pytest.approx(u, abs=1e-11), u
        cubic = 3 * (1 - u) ** 2 * u * 0.9 + 3 * (1 - u) * u**2 * -0.4 + u**3
        assert linear_x(u) == pytest.approx(cubic, abs=1e-11), u
        t = 1 - (1 - u) ** (1 / 3)  # x(t) = 1 - (1 - t)^3 for x1 = x2 = 1
        assert steep(u) == pytest.approx(3 * (1 - t) * t**2 + t**3, abs=1e-9), u
    css_ease = director.ease_of("cubic-bezier(0.25, 0.1, 0.25, 1)")  # CSS `ease`
    assert css_ease(0.5) == pytest.approx(0.8024033877, abs=1e-9)
    assert director.ease_of("cubic-bezier( .25 ,.1, .25,1 )") is not director.EASES["linear"]
    # x outside 0..1, a malformed string or an unknown name is linear (the page throws on it).
    for name in ("cubic-bezier(1.2, 0, 0.5, 1)", "cubic-bezier(0, 0, 1)", "bounce", "toString"):
        assert director.ease_of(name) is director.EASES["linear"], name
    stops = ((0, 0.5, "linear"), (60, 2.0, "cubic-bezier(0.2, 0.2, 0.7, 0.7)"))
    assert director.consumed_s(stops, 60) == pytest.approx(
        sum(0.5 + 1.5 * (i + 0.5) / 60 for i in range(60)) / 60, abs=1e-12
    ), "a diagonal bezier integrates like linear"


def test_each_drop_hits_as_hard_as_the_music_and_the_phrasing_say() -> None:
    # 100 Hz energy: 0.2, up to 0.8 at 2 s, down to 0.5 at 6 s, up to 0.8 at 8 s.
    energy = [0.2] * 200 + [0.8] * 400 + [0.5] * 200 + [0.8] * 200
    assert director.drop_rises(energy, 100.0, (2.0, 8.0, 9.0)) == (0.6, 0.3, 0.0)
    hits = director.drop_hits((2.0, 8.0, 9.5, 14.0), (0.6, 0.3, 0.6, 0.1), big_s=8.0)
    # The big drop lands fully; a follow-up within 3 s lands at 0.55 of its strength; a
    # weak rise never goes below the floor (it is still a cut on new footage).
    assert hits == {2.0: 1.0, 8.0: 1.0, 9.5: 0.55, 14.0: director.HIT_FLOOR}
    music = replace(MUSIC, rises=(0.3, 0.6))  # drops at 4.0 and 10.0; big = the second
    footage = [director.Footage("a.mp4", Fraction(30), 900, ((0, 900),), (), (0.5,) * 900)]
    plan = director.plan(footage, music)
    assert {c.at_s: c.hit for c in plan.cuts if c.on_drop} == {4.0: 0.5, 10.0: 1.0}
    assert all(c.hit == 0 for c in plan.cuts if not c.on_drop)
    gains = {e.at: e.gain for e in director.sound_effects(plan, BEAT) if "impact" in e.src}
    assert gains == {
        4.0: director.SFX_GAINS["impact"] * 0.5,
        10.0: director.SFX_GAINS["impact_big"],
    }
    cuts = director.timeline_doc(plan, {}, "music.m4a", director.Dressing())["cuts"]
    assert [c.get("hit") for c in cuts if c["drop"]] == [0.5, 1.0]
    assert all("hit" not in c for c in cuts if not c["drop"])


def test_the_music_ducks_under_the_words_and_holds_through_short_pauses() -> None:
    at, end = 10.0, 20.0  # edit seconds; the shot shows clip second 5.0 at 10.0
    # One word right at the shot, one 2.9 s later: room for the music to come up between.
    apart = director.duck_curve((at, end), 5.0, [(5.1, 6.0), (8.9, 10.0)])
    assert apart == [[588.0, 1.0], [600.0, 0.25], [678.0, 0.25], [708.0, 1.0],  # 11.0 + 0.3
                     [822.0, 1.0], [834.0, 0.25], [918.0, 0.25], [948.0, 1.0]]  # fmt: skip
    # 0.9 s apart: too short to rise and come back, so it stays down (no pumping).
    held = director.duck_curve((at, end), 5.0, [(5.1, 6.0), (6.9, 7.5)])
    assert held == [[588.0, 1.0], [600.0, 0.25], [768.0, 0.25], [798.0, 1.0]]
    # No words heard: the whole shot, as drafts did before.
    assert director.duck_curve((at, 14.0), 0.0, []) == [[588.0, 1.0], [600.0, 0.25],
                                                        [840.0, 0.25], [870.0, 1.0]]  # fmt: skip


def test_a_slower_pace_cuts_fewer_longer_shots_on_the_same_beats() -> None:
    music = director.Music("m.m4a", 60.0, tuple(i * 0.5 for i in range(120)), (16.0, 40.0))
    takes = {s: director.cut_times(music, 60.0, s) for _, _, s in draft.TAKES}
    counts = [len(takes[s]) for _, _, s in draft.TAKES]
    assert counts[0] > counts[1] > counts[2], counts
    for starts in takes.values():
        # Every cut on the beat grid (0.5 s), and both drops are cuts at every pace.
        assert all(abs(t * 2 - round(t * 2)) < 1e-9 for t, _ in starts)
        assert {16.0, 40.0} <= {t for t, _ in starts}
    medians = [float(np.median(np.diff([t for t, _ in takes[s]]))) for _, _, s in draft.TAKES]
    assert medians[0] < medians[1] < medians[2], medians


@pytest.mark.slow
def test_takes_are_three_full_drafts_and_one_sheet_to_choose_from(
    clip: Path, tmp_path: Path
) -> None:
    folder = tmp_path / "clips"
    folder.mkdir()
    shutil.copyfile(clip, folder / "a.mp4")
    made = api.draft(str(folder), takes=3)
    base = tmp_path / "clips-takes"
    assert Path(made.path) == (base / "B" / "edit.html").resolve()  # on the beat: the default
    assert [line.split(":")[0] for line in made.takes] == [
        "A tight",
        "B on the beat",
        "C long takes",
    ]
    cuts = [len(json.loads((base / t / "timeline.json").read_text())["cuts"]) for t in "ABC"]
    assert cuts[0] >= cuts[1] >= cuts[2] and cuts[0] > cuts[2], cuts
    sheet = cv2.imread(made.compare)
    assert sheet is not None and Path(made.compare) == (base / "compare.png").resolve()
    # Three rows of one strip + one row of frames each (tiles 16:9 at the grid's width).
    tile_h = 20 + sheet.shape[1] / draft.COMPARE_MOMENTS * 9 / 16  # under its 20 px label
    assert sheet.shape[0] == pytest.approx(3 * (draft.RHYTHM_STRIP_PX + tile_h + 8), abs=12)
    with pytest.raises(KinetixError, match="takes=4") as error:
        api.draft(str(folder), takes=4)
    assert error.value.fix == "takes is 1..3"


@pytest.mark.slow
def test_a_real_time_shot_later_in_the_edit_plays_its_own_source_frames(
    clip: Path, tmp_path: Path
) -> None:
    # Real-time shots (speed exactly 1) drew with `start`, which the runtime counts from the
    # scene's first frame; the draft's picture scene spans the whole edit, so every real-time
    # shot after the first showed the clip's LAST frame (a black frame on a clip that fades
    # out: found on Demon Slayer footage). Two identical real-time shots at 0 s and 2 s must
    # show the same picture 6 frames in (source frame 3, shot one of the clip); the old code
    # showed source frame 63 (another test pattern) in the second.
    folder = tmp_path / "rt" / "clips"
    folder.mkdir(parents=True)
    shutil.copyfile(clip, folder / "a.mp4")
    made = api.draft(str(folder))
    edit = str(Path(made.path).parent)
    shot = {
        "clip": "a.mp4",
        "src": 0.0,
        "section": "build",
        "drop": False,
        "speed": [[0, 1.0, "linear"]],
        "whip": None,
        "match": None,
        "move": "push",  # the same camera on both (the default alternates moves by shot)
    }
    ops = [
        {"op": "replace", "path": "/frames", "value": 240},
        {"op": "replace", "path": "/cuts", "value": [{**shot, "at": 0.0}, {**shot, "at": 2.0}]},
        {"op": "replace", "path": "/drops", "value": []},
        {"op": "replace", "path": "/big", "value": 0},
        {"op": "replace", "path": "/title", "value": ""},
        {"op": "replace", "path": "/voice", "value": None},
        {"op": "replace", "path": "/sfx", "value": []},
        {"op": "replace", "path": "/look/grain", "value": 0},
    ]
    api.patch(edit, json.dumps(ops))

    def frame(f: int) -> np.ndarray:
        png, _ = export_pass.render_frame(Path(made.path), f)
        return np.asarray(cv2.imread(str(png)), dtype=np.int16)

    first, second = frame(6), frame(126)
    assert np.abs(first - second).mean() < 1.0, np.abs(first - second).mean()
