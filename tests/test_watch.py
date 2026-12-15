"""`watch`: known frames in, known dead / flat / repeated / unplanned seconds out, then a whole film
with its flaws built in, judged from the MP4."""

from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

from kinetix import watch
from kinetix.watch import H, Second, W

FPS = 10.0


def _clip(kinds: str) -> watch.Frames:
    """One second per letter at 10 fps: S still grey, C a small square sliding in a corner, J a hard
    cut mid-second, D a faint 20-level drift."""
    frames = []
    base = 60.0
    for kind in kinds:
        for i in range(int(FPS)):
            f = np.full((H, W), base, np.float32)
            if kind == "C":
                f[2:12, 2 + i * 2 : 12 + i * 2] = 230.0
            if kind == "D":
                f += i * 2.0
            if kind == "J" and i >= 5:
                f[:] = 200.0
            frames.append(f)
        if kind == "J":
            base = 200.0 if base == 60.0 else 60.0
    return np.stack(frames)


def test_activity_sees_a_small_local_change_and_a_cut() -> None:
    still, corner, cut, drift = watch.per_second(_clip("SCJD"), FPS)
    assert still == Second(0, 0, 0)
    assert corner.activity >= watch.HOOK  # 2 % of the frame moved: still alive
    assert cut.events == 1
    assert drift.activity < watch.DEAD  # a faint drift is not a reason to watch


def test_runs_need_neighbours_and_a_least_length() -> None:
    assert watch._runs([0, 2, 3, 4, 8, 9], 3) == [(2, 5)]
    assert watch._runs([0, 2, 3, 4, 8, 9], 2) == [(2, 5), (8, 10)]
    assert watch._runs([], 1) == []


def test_the_plan_is_read_from_its_seconds_table_only() -> None:
    plan = (
        "# Plan\n| beat | cue |\n|---|---|\n| 8-20 | build |\n\n"  # a beats table: not seconds
        "| s | see |\n|---|---|\n| 0 | hook: sparks |\n| 1-3 | three | cuts |\n"
        "| 3.5-5 | hold: title |\nnot a row | 9 |\n"
    )
    assert watch.read_plan(plan) == {
        0: "hook: sparks", 1: "three cuts", 2: "three cuts", 3: "hold: title", 4: "hold: title",
    }  # fmt: skip


def test_a_range_covers_its_last_second_unless_another_row_starts_there() -> None:
    plan = "| s | x |\n|---|---|\n| 0-1 | a |\n| 2-4 | b |\n| 4-6 | c |\n"
    assert watch.read_plan(plan) == {0: "a", 1: "a", 2: "b", 3: "b", 4: "c", 5: "c", 6: "c"}


def test_a_cut_between_shots_of_one_palette_is_an_event_a_pan_is_not() -> None:
    rng = np.random.default_rng(1)
    paper = np.full((H, W), 200.0, np.float32)
    a, b = paper.copy(), paper.copy()
    a[10:40, 10:30] = 20.0  # a dark figure on the left...
    b[5:50, 60:90] = 20.0  # ...cut to a close-up on the right: the mean barely moves
    pan = [np.roll(a, i, axis=1) + rng.normal(0, 1, (H, W)) for i in range(20)]
    got = watch.jumps(np.stack(pan + [b] * 10).astype(np.float32))
    assert got.sum() == 1 and got[19]  # the cut, between frame 19 and 20, and nothing else


def test_a_fast_whip_pan_changes_every_block_but_is_one_move_not_events() -> None:
    texture = np.random.default_rng(2).uniform(0, 255, (H, W * 4)).astype(np.float32)
    frames = np.stack([texture[:, i * 9 : i * 9 + W] for i in range(30)])
    assert watch.jumps(frames).sum() == 0


def test_a_shot_that_comes_back_after_cutting_away_is_a_repeat_unless_planned() -> None:
    rng = np.random.default_rng(3)
    a, b, c = (rng.normal(0, 1, (14, 24)).astype(np.float32) for _ in range(3))
    seq = [a, a, a, b, c, a]  # 5 returns to 0 after cutting away
    assert watch.repeats(seq, {}) == [(5, 0)]
    assert watch.repeats(seq, {5: "callback: the bamboo again, at night"}) == []
    assert watch.repeats([a, a, a, a, a, a], {}) == []  # one long shot is not a repeat
    assert watch.repeats([a, b, c, b], {}) == []  # 3 s apart at least


def test_letterbox_bars_do_not_make_two_shots_look_alike() -> None:
    rng = np.random.default_rng(4)

    def shot(row: np.ndarray, boxed: bool) -> np.ndarray:
        f = np.zeros((H, W), np.float32)
        f[(8 if boxed else 0) : (H - 8 if boxed else H)] = 120 + 12 * row
        return f

    a, b, c = (rng.normal(0, 1, W).astype(np.float32) for _ in range(3))
    seconds = [shot(a, True), shot(b, False), shot(b, False), shot(b, False), shot(c, True)]
    frames: watch.Frames = np.repeat(np.stack(seconds), int(FPS), axis=0).astype(np.float32)
    assert watch.repeats(watch.thumbs(frames, FPS), {}) == []


def _report(lufs: str, peak: str) -> str:
    """ffmpeg's log: a running line first, whose I is not the film's."""
    return (
        "[Parsed_ebur128_0] t: 1 ...  I: -30.0 LUFS ...\n  Integrated loudness:\n"
        f"    I:          {lufs} LUFS\n  True peak:\n    Peak:        {peak} dBFS\n"
    )


@pytest.mark.parametrize(
    ("lufs", "peak", "fix"),
    [
        ("-14.0", "-1.2", ""),
        ("-18.6", "-6.0", "gain by 1.70"),
        ("-9.7", "0.1", "gain by 0.61"),
        ("-13.0", "0.1", "peaks clip"),
        ("-inf", "-inf", "no sound"),
    ],
)
def test_the_mix_comes_with_the_one_change_that_fixes_it(lufs: str, peak: str, fix: str) -> None:
    got = watch.loudness_of(_report(lufs, peak)).fix
    assert got == "" if not fix else fix in got


@pytest.mark.parametrize(("size", "across"), [("320x180", 6), ("180x320", 12)])
def test_a_film_with_known_flaws_is_caught_from_its_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, size: str, across: int
) -> None:
    """2 s of moving bars, 3 s of a still card, 1 s of bars: 2-4 are dead, the plan forgot 5."""
    monkeypatch.setenv("KINETIX_HOME", str(tmp_path))
    film = tmp_path / "film.mp4"
    graph = (
        f"testsrc2=size={size}:rate=30:duration=2[a];color=c=gray:size={size}:rate=30:duration=3[b];"
        f"testsrc2=size={size}:rate=30:duration=1[c];[a][b][c]concat=n=3,format=yuv420p[v]"
    )
    subprocess.run(
        ["ffmpeg", "-v", "error", "-filter_complex", graph, "-map", "[v]", str(film)], check=True
    )
    plan = "| s | see |\n|---|---|\n| 0 | bars |\n| 1 | bars |\n| 2 | card |\n| 3 | hold: card |\n"
    plan += "| 4 | card |\n"
    got = watch.watch(film, plan, "one")
    assert got.hook and got.dead_s == [2, 4]  # 3 was held on purpose
    assert got.flat_s == [] and watch.watch(film, "", "one").flat_s == [(2, 5)]
    assert got.unplanned_s == [5]
    assert got.loudness.lufs is None and "no sound" in got.loudness.fix
    sheet = cv2.imread(got.sheets[0])
    assert sheet is not None and len(got.sheets) == 1
    width, height = (int(n) for n in size.split("x"))
    tile = watch.SHEET_WIDE // across
    rows = -(-6 * 3 // across)
    assert sheet.shape[:2] == (rows * (round(tile * height / width / 2) * 2 + 22), 1560)
