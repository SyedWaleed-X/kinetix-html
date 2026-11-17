"""Director: the draft's pacing rules hold as numbers, and clips in -> an exportable edit."""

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
        for a, b in used.get(cut.clip, []):
            assert cut.src_s >= b - 1e-6 or cut.src_s + cut.length_s <= a + 1e-6, "reused range"
        used.setdefault(cut.clip, []).append((cut.src_s, cut.src_s + cut.length_s))
    assert abs(sum(c.length_s for c in plan.cuts) - MUSIC.duration_s) < 1e-3
    assert plan.big_drop_s == 10.0, "the second drop is where colour and the title land"


@pytest.mark.slow
def test_draft_turns_a_folder_of_clips_into_an_exportable_edit(clip: Path, tmp_path: Path) -> None:
    folder = tmp_path / "trip" / "clips"
    folder.mkdir(parents=True)
    shutil.copyfile(clip, folder / "a.mp4")
    made = api.draft(str(folder), title="Test Draft")
    assert Path(made.path).is_file() and made.cuts >= 2
    assert Path(made.path).parent.name == "clips-draft"
    page = Path(made.path).read_text(encoding="utf-8")
    assert "<span>T</span><span>E</span><span>S</span><span>T</span>" in page, "title letters"
    result = api.export(str(Path(made.path).parent), bitrate_mbps=2.0)
    assert abs(result.frames - made.duration_s * 60) <= 1
    # The linter judges the exported picture and sound, not the plan: a draft cut on the beat
    # grid must read as on the beat after rendering (whips and punches included).
    judged = api.lint_edit(str(Path(made.path).parent))
    assert judged.beats >= taste.MIN_BEATS and judged.cuts >= made.cuts - 2, judged
    assert "off_beat_cut" not in judged.counts and "system_font" not in judged.counts, judged
    with pytest.raises(KinetixError, match="already exists"):
        api.draft(str(folder))
