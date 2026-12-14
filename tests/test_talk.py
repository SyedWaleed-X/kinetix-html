"""Talk made tight (ADR-126): fillers and stutters dropped, pauses cut, each cut in the quietest
10 ms near the word edge, words re-timed to the edit; and end to end on real speech with known
pauses (Kokoro lines 1 s apart: the cut edit must lose ~that air and keep every word)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from kinetix import talk


def test_fillers_and_a_stutters_first_copy_go() -> None:
    words = [("So", 0.0, 0.2), ("um,", 0.3, 0.5), ("I", 0.6, 0.7), ("I", 0.8, 0.9),
             ("think", 1.0, 1.3), ("Uh.", 1.4, 1.5), ("I", 3.0, 3.1)]  # fmt: skip
    kept, dropped = talk.kept_words(words)
    assert [w[0] for w in kept] == ["So", "I", "think", "I"] and dropped == 3
    # a repeat after a real pause is not a stutter
    assert talk.kept_words([("no", 0, 0.2), ("no", 1.0, 1.2)])[1] == 0


def test_runs_join_close_words_pad_and_clamp() -> None:
    words = [("a", 1.0, 1.2), ("b", 1.4, 1.6), ("c", 3.0, 3.3), ("d", 3.35, 3.5)]
    assert talk.runs(words, max_gap=0.3, pad=0.1, lo=0.95, hi=3.55) == [(0.95, 1.7), (2.9, 3.55)]
    # padding that would overlap merges the ranges rather than playing audio twice
    assert talk.runs(words[:3], max_gap=0.1, pad=0.8, lo=0, hi=9) == [(0.2, 3.3 + 0.8)]


def test_snap_moves_an_edge_into_the_silence_never_past_its_end() -> None:
    rms = np.ones(400)
    rms[95:98] = 0.0  # silence at 0.95-0.97 s: the cut takes the quiet step nearest the edge
    rms[205] = 0.0  # and at 2.05 s
    assert talk.snap([(1.0, 2.0)], rms, pad=0.08) == [(0.97, 2.05)]
    assert talk.snap([(1.0, 1.5)], np.ones(400), pad=0.08) == [(1.0, 1.5)]  # flat: edges stay


def test_segments_lay_ranges_end_to_end_and_map_times() -> None:
    segs = talk.segments([(2.0, 3.0), (5.0, 5.5)])
    assert segs == [talk.Segment(0.0, 2.0, 3.0), talk.Segment(1.0, 5.0, 5.5)]
    assert talk.to_edit(segs, 5.25) == 1.25 and talk.to_edit(segs, 4.0) is None
    # a word whose start whisper put 30 ms before the snapped cut is still that word, clamped
    assert talk.word_in_edit(segs, 4.97, 5.3) == (1.0, 1.3)
    assert talk.word_in_edit(segs, 5.6, 5.9) is None  # after the last segment: gone


def test_rms_curve_steps_ten_milliseconds() -> None:
    samples = np.r_[np.zeros(1000), np.ones(1000)].astype(np.float32)
    curve = talk.rms_curve(samples, 100_000)  # 1000 samples per 10 ms
    assert curve.tolist() == [0.0, 1.0]


@pytest.mark.slow
@pytest.mark.skipif(
    importlib.util.find_spec("kokoro") is None
    or importlib.util.find_spec("faster_whisper") is None,
    reason="uv sync --extra voice --extra audio",
)
def test_real_speech_loses_its_pauses_and_keeps_its_words(tmp_path: Path) -> None:
    from kinetix import api

    spoken = api.voice(
        "Every second matters.\nCut the silence.\nKeep the breath.",
        str(tmp_path / "vo.wav"),
        gap=1.0,
    )
    got = api.talk(spoken.path, str(tmp_path / "tight.json"), max_gap=0.3)
    plan = json.loads(Path(got.path).read_text())
    words = [w["text"].strip(".,").lower() for p in plan["captions"] for w in p["words"]]
    assert words == ["every", "second", "matters", "cut", "the", "silence", "keep", "the", "breath"]
    assert got.segments == 3
    # three ~1 s pauses (two between lines + the tail) collapse to their pads
    assert spoken.length_s - got.edit_s > 1.6
    starts = [w["start_s"] for p in plan["captions"] for w in p["words"]]
    assert starts == sorted(starts) and starts[-1] < got.edit_s


def test_a_pause_whisper_hid_inside_a_word_is_cut_from_the_audio() -> None:
    rms = np.ones(600)  # 6 s of speech...
    rms[200:320] = 0.0  # ...with 1.2 s of silence at 2.0-3.2 s that whisper's words cover
    got = talk.silences([(0.5, 5.5)], rms, max_gap=0.3, pad=0.08)
    assert got == [(0.5, 2.1), (3.1, 5.5)]  # the 50 ms smoothing narrows the pause by 20 ms a side
    assert talk.silences([(0.5, 5.5)], np.ones(600), 0.3, 0.08) == [(0.5, 5.5)]  # none: kept
    short = np.ones(600)
    short[200:220] = 0.0  # 0.2 s: a breath, under max_gap: kept
    assert talk.silences([(0.5, 5.5)], short, 0.3, 0.08) == [(0.5, 5.5)]
    # the floor is the window's: digital silence elsewhere in the file must not hide its pauses
    noisy = np.full(3000, 1.0)
    noisy[:2000] = 1e-6  # a silent minute before the talk
    noisy[2500 : 2500 + 600] = 1.0
    noisy[2700:2740] = 0.1  # a 0.4 s pause 20 dB under the talk, over a room-noise floor
    assert len(talk.silences([(25.0, 29.9)], noisy, 0.3, 0.08)) == 2
    # the word spanning the cut keeps its start's segment
    segs = talk.segments([(0.5, 2.1), (3.1, 5.5)])
    assert talk.word_in_edit(segs, 1.9, 3.0) == (1.4, 1.6)
    # a word whisper put wholly inside the cut pause is where the sound resumes
    assert talk.word_in_edit(segs, 2.3, 2.6) == (1.6, 1.9)
