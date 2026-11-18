"""Director: the draft's pacing rules hold as numbers, and clips in -> an exportable edit."""

import json
import shutil
from fractions import Fraction
from itertools import pairwise
from pathlib import Path

import pytest

from kinetix import api, director, taste
from kinetix.errors import KinetixError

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
    made = api.draft(str(folder), title="Test Draft")
    assert Path(made.path).is_file() and made.cuts >= 2
    assert Path(made.path).parent.name == "clips-draft"
    data = json.loads((Path(made.path).parent / "timeline.json").read_text(encoding="utf-8"))
    assert data["title"] == "TEST DRAFT" and len(data["cuts"]) == made.cuts, "data, not code"
    result = api.export(str(Path(made.path).parent), bitrate_mbps=2.0)
    assert abs(result.frames - made.duration_s * 60) <= 1
    # The linter judges the exported picture and sound, not the plan: a draft cut on the beat
    # grid must read as on the beat after rendering (whips and punches included).
    judged = api.lint_edit(str(Path(made.path).parent))
    assert judged.beats >= taste.MIN_BEATS and judged.cuts >= made.cuts - 2, judged
    assert judged.score == 100, judged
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
