"""The meter's EVERY SECOND pass (PLAYBOOK Card 11): known frames in, known dead / flat / hook /
unplanned verdicts out. The thresholds were calibrated on real exports (edit_meter docstring)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

_SPEC = importlib.util.spec_from_file_location(
    "edit_meter", Path(__file__).parent.parent / "bench" / "edit_meter.py"
)
assert _SPEC and _SPEC.loader
meter = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(meter)

FPS = 10.0
H, W = 54, 96


def _clip(kinds: str) -> np.ndarray:
    """One second per letter at 10 fps: 'S' still grey, 'C' a corner square sliding (a local
    change a global mean misses), 'J' a hard cut mid-second, 'D' a faint 20-level drift."""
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
    rows = meter.per_second(_clip("SCJD"), FPS)
    assert [r["s"] for r in rows] == [0, 1, 2, 3]
    still, corner, cut, drift = rows
    assert still["activity"] == 0 and still["events"] == 0
    assert corner["activity"] >= meter.HOOK  # 2 % of the frame moved: still alive
    assert cut["events"] == 1
    assert drift["activity"] < meter.DEAD  # a faint drift is not a reason to watch


def test_dead_runs_flat_runs_and_the_hook() -> None:
    rows = [
        {"s": s, "activity": a, "events": e}
        for s, (a, e) in enumerate(
            [(30, 0), (200, 0), (10, 0), (5, 0), (60, 0), (65, 0), (55, 0), (100, 1)]
        )
    ]
    got = meter.judge_seconds(rows, None)
    assert got["hook"] is False
    assert got["dead_s"] == [0, 2, 3]
    assert got["dead_runs"] == [[2, 4]]  # 0 alone is one dead second, not a run
    assert got["flat_runs"] == [[2, 7]]
    assert "unplanned_s" not in got
    rows[0]["events"] = 1
    assert meter.judge_seconds(rows, None)["hook"] is True


def test_a_named_hold_excuses_its_seconds_and_unplanned_ones_are_listed() -> None:
    rows = [{"s": s, "activity": 5, "events": 0} for s in range(4)]
    got = meter.judge_seconds(rows, {0: "hook", 1: "hold: the title breathes", 2: "hold"})
    assert got["dead_s"] == [0, 3] and got["dead_runs"] == []
    assert got["unplanned_s"] == [3]


def test_intent_reads_the_plan_table_and_json(tmp_path: Path) -> None:
    plan = tmp_path / "EDIT_PLAN.md"
    plan.write_text(
        "# Plan\n| beat | cue |\n|---|---|\n| 8-20 | build |\n\n"  # a beats table: not seconds
        "| s | intent |\n|---|---|\n| 0 | hook: sparks |\n| 1-3 | build: three cuts |\n"
        "| 3.5-5 | hold: title |\nnot a row | 9 |\n",
        encoding="utf-8",
    )
    got = meter.read_intent(str(plan))
    assert got == {0: "hook: sparks", 1: "build: three cuts", 2: "build: three cuts",
                   3: "hold: title", 4: "hold: title"}  # fmt: skip
    js = tmp_path / "intent.json"
    js.write_text('[{"s": 0, "intent": "hook"}, {"s": 2, "intent": "drop"}]', encoding="utf-8")
    assert meter.read_intent(str(js)) == {0: "hook", 2: "drop"}


@pytest.mark.parametrize("bad", [0, 1])
def test_watch_sheet_labels_every_second(tmp_path: Path, bad: int) -> None:
    import cv2

    video = tmp_path / "v.mp4"
    import subprocess

    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=30:duration=3",
         "-pix_fmt", "yuv420p", str(video)],
        check=True,
    )  # fmt: skip
    rows = [{"s": s, "activity": 100, "events": 0} for s in range(3)]
    paths = meter.watch_sheet(
        str(video), str(tmp_path / "w.png"), rows, {0: "hook"} if bad else None
    )
    img = cv2.imread(paths[0])
    assert img is not None
    assert img.shape[1] == 8 * 240 and img.shape[0] == 2 * (136 + 22)  # 12 frames: 2 rows
    tall = tmp_path / "tall.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=180x320:rate=30:duration=1",
         "-pix_fmt", "yuv420p", str(tall)],
        check=True,
    )  # fmt: skip
    vertical = cv2.imread(meter.watch_sheet(str(tall), str(tmp_path / "t.png"), rows, None)[0])
    assert vertical is not None and vertical.shape[1] == 8 * 136 and vertical.shape[0] == 240 + 22


def test_a_cut_between_shots_of_one_palette_is_an_event_a_pan_is_not() -> None:
    rng = np.random.default_rng(1)
    paper = np.full((H, W), 200.0, np.float32)
    a, b = paper.copy(), paper.copy()
    a[10:40, 10:30] = 20.0  # a dark figure on the left...
    b[5:50, 60:90] = 20.0  # ...cut to a close-up on the right: the mean barely moves
    pan = [np.roll(a, i, axis=1) + rng.normal(0, 1, (H, W)) for i in range(20)]
    frames = np.stack(pan + [b] * 10).astype(np.float32)
    got = meter.jumps(frames)
    assert got.sum() == 1 and got[19]  # the cut, between frame 19 and 20, and nothing else


def test_a_fast_whip_pan_changes_every_block_but_is_one_move_not_events() -> None:
    rng = np.random.default_rng(2)
    texture = rng.uniform(0, 255, (H, W * 4)).astype(np.float32)
    frames = np.stack([texture[:, i * 9 : i * 9 + W] for i in range(30)])
    assert meter.jumps(frames).sum() == 0


def test_loudness_reads_ebur128_and_judges_the_mix() -> None:
    report = (
        "[Parsed_ebur128_0] t: 1 ...  I: -30.0 LUFS ...\n  Integrated loudness:\n"
        "    I:          -9.7 LUFS\n    Threshold: -19.8 LUFS\n\n  Loudness range:\n"
        "    LRA:         6.0 LU\n\n  True peak:\n    Peak:        0.1 dBFS\n"
    )
    loud = meter.loudness_of(report)
    assert loud == {"lufs": -9.7, "lra": 6.0, "true_peak_db": 0.1}
    assert meter.judge_loudness(loud) == ["mix_too_loud", "true_peak_over_-1dB"]
    assert meter.judge_loudness({"lufs": -14.0, "lra": 5, "true_peak_db": -1.2}) == []
    assert meter.judge_loudness({"lufs": -25.0, "lra": 5, "true_peak_db": -9}) == ["mix_too_quiet"]
    assert meter.judge_loudness({"lufs": None, "lra": None, "true_peak_db": None}) == ["no_sound"]


def test_a_shot_that_comes_back_after_cutting_away_is_a_repeat_unless_planned() -> None:
    rng = np.random.default_rng(3)
    a, b, c = (rng.normal(0, 1, (14, 24)) for _ in range(3))
    seq = [a, a, a, b, c, a]  # 5 returns to 0 after cutting away
    assert meter.repeats(seq, None) == [[5, 0]]
    assert meter.repeats(seq, {5: "callback: the bamboo again, at night"}) == []
    assert meter.repeats([a, a, a, a, a, a], None) == []  # one long shot is not a repeat
    assert meter.repeats([a, b, c, b], None) == []  # 3 s apart at least


def test_a_quiet_or_loud_mix_comes_with_the_gain_that_fixes_it() -> None:
    fix = meter.loudness_fix({"lufs": -18.6, "lra": 5, "true_peak_db": -6})
    assert "1.70" in fix and "+4.6 dB" in fix
    assert meter.loudness_fix({"lufs": -10.0, "lra": 5, "true_peak_db": -1}).find("-4.0 dB") > 0
    assert meter.loudness_fix({"lufs": -14.0, "lra": 5, "true_peak_db": -1}) == ""


def test_a_music_cue_is_judged_on_its_own_exact_grid() -> None:
    frames = np.zeros((300, H, W), np.float32)
    planned = [1.875, 3.75, 4.3]  # 128 BPM: beats 4 and 8; 4.3 s is off it
    got = meter.sync("no-file-is-read.mp4", frames, 60.0, planned, bpm=128.0)
    assert (got["bpm"], got["cuts_judged"], got["on_beat_within_1f"]) == (128.0, 3, 2)
    assert got["off_cuts_s"] == [4.3]


def test_letterbox_bars_do_not_make_two_shots_look_alike() -> None:
    rng = np.random.default_rng(4)

    def shot(seed_row: np.ndarray, boxed: bool) -> np.ndarray:
        f = np.zeros((H, W), np.float32)
        f[(8 if boxed else 0) : (H - 8 if boxed else H)] = 120 + 12 * seed_row[:, None].T
        return f

    a, b, c = (rng.normal(0, 1, W).astype(np.float32) for _ in range(3))
    seconds = [shot(a, True), shot(b, False), shot(b, False), shot(b, False), shot(c, True)]
    frames = np.repeat(np.stack(seconds), int(FPS), axis=0)
    assert meter.repeats(meter.thumbs(frames, FPS), None) == []


def test_a_range_covers_its_last_second_unless_another_row_starts_there(tmp_path: Path) -> None:
    plan = tmp_path / "p.md"
    plan.write_text(
        "| s | x |\n|---|---|\n| 0-1 | a |\n| 2-4 | b |\n| 4-6 | c |\n", encoding="utf-8"
    )
    assert meter.read_intent(str(plan)) == {0: "a", 1: "a", 2: "b", 3: "b", 4: "c", 5: "c", 6: "c"}
