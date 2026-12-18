"""Talk made tight (ADR-126, ADR-128): fillers and stutters dropped, pauses cut, no cut ever inside
a word however wrong the transcript is, words re-timed to the edit; and end to end on real speech
with known pauses (Kokoro lines 1 s apart: the cut edit loses that air and no word)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from kinetix import media, talk
from kinetix.errors import KinetixError


def test_fillers_and_a_stutters_first_copy_go() -> None:
    words = [("So", 0.0, 0.2), ("um,", 0.3, 0.5), ("I", 0.6, 0.7), ("I", 0.8, 0.9),
             ("think", 1.0, 1.3), ("Uh.", 1.4, 1.5), ("I", 3.0, 3.1)]  # fmt: skip
    kept, cut = talk.kept_words(words)
    assert [w[0] for w in kept] == ["So", "I", "think", "I"]
    assert [w[:2] for w in cut] == [("um,", 0.3), ("I", 0.6), ("Uh.", 1.4)]
    # a repeat after a real pause is not a stutter
    assert talk.kept_words([("no", 0, 0.2), ("no", 1.0, 1.2)])[1] == []


def _recording(seconds: float, sounds: list[tuple[float, float]], rate: int = 22_050) -> np.ndarray:
    """Room noise at -50 dB with speech-loud sound at the given times."""
    rng = np.random.default_rng(1)
    level = np.full(int(seconds * rate), 0.003)
    for a, b in sounds:
        level[round(a * rate) : round(b * rate)] = 0.1
    return (level * rng.standard_normal(len(level))).astype(np.float32)


def test_the_loudness_clock_does_not_drift() -> None:
    """10 ms of 22,050 Hz is 220.5 samples: stepping 220 put a sound at 180 s 0.4 s early."""
    curve = talk.rms_curve(_recording(200, [(180.0, 180.5)]), 22_050)
    loud = np.flatnonzero(curve > 0.05)
    assert loud[0] * talk.HOP_S == pytest.approx(180.0, abs=0.011)
    assert loud[-1] * talk.HOP_S == pytest.approx(180.49, abs=0.011)


def test_no_cut_lands_in_a_word_however_wrong_its_times_are() -> None:
    """Four minutes of words with known edges, their transcript times up to 0.3 s off."""
    rng = np.random.default_rng(7)
    words, t = [], 1.0
    while t < 238:
        length = float(rng.uniform(0.12, 0.5))
        words.append((t, t + length))
        t += length + float(rng.choice([0.04, 0.12, 0.6, 1.2]))
    rms = talk.rms_curve(_recording(240, words), 22_050)
    said = []
    for i, (a, b) in enumerate(words):
        off = rng.uniform(-0.3, 0.3, 2)
        said.append((f"w{i}", a + off[0], max(a + off[0] + 0.05, b + off[1])))
    segs, _, _ = talk.tighten(said, rms, [(0.5, 60.2), (100, 239)], 0.3, 0.08, Fraction(60))
    edges = [t for s in segs for t in (s.src, s.end)]
    inside = [t for t in edges for a, b in words if a + 0.01 < t < b - 0.01]
    assert len(segs) > 50 and inside == []
    asked = [w for w in words if 0.5 < w[0] < 60 or 100 < w[0] < 238]
    lost = [
        w for w in asked if not any(s.src <= w[0] + 0.01 and w[1] - 0.01 <= s.end for s in segs)
    ]
    assert lost == []


def test_a_window_typed_mid_word_grows_to_keep_the_word_whole() -> None:
    rms = talk.rms_curve(_recording(10, [(2.0, 2.6), (2.7, 3.4), (5.0, 5.5)]), 22_050)
    said = [("one", 2.0, 2.6), ("two", 2.7, 3.4), ("three", 5.0, 5.5)]
    segs, moved, _ = talk.tighten(said, rms, [(2.2, 3.2)], 0.3, 0.08, Fraction(100))
    assert [w[0] for w in moved] == ["one", "two"] and len(segs) == 1
    assert segs[0].src < 2.01 and segs[0].end > 3.39


def test_a_filler_goes_whole_or_stays() -> None:
    sounds = [(1.0, 1.5), (1.6, 1.9), (2.0, 2.5), (2.5, 2.8), (2.8, 3.3)]
    rms = talk.rms_curve(_recording(5, sounds), 22_050)
    said = [
        ("so", 1.0, 1.5),
        ("um", 1.55, 1.95),
        ("we", 2.0, 2.5),
        ("uh", 2.5, 2.8),
        ("go", 2.8, 3.3),
    ]
    segs, _, cut = talk.tighten(said, rms, [(0.5, 4.0)], 0.3, 0.08, Fraction(1000))
    # "um" stands between two silences and goes; "uh" runs into both neighbours and stays
    assert cut == 1 and len(segs) == 2
    assert 1.5 <= segs[0].end <= 1.6 and 1.9 <= segs[1].src <= 2.0 and segs[1].end > 3.29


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
    got = api.talk(spoken.path, str(tmp_path / "tight.wav"), max_gap=0.3)
    plan = json.loads(Path(got.plan).read_text())
    assert media.probe(Path(got.path)).duration_s == pytest.approx(got.edit_s, abs=0.02)
    words = [w["text"].strip(".,").lower() for p in plan["captions"] for w in p["words"]]
    assert words == ["every", "second", "matters", "cut", "the", "silence", "keep", "the", "breath"]
    assert got.segments == 3
    # three ~1 s pauses (two between lines + the tail) collapse to their pads
    assert spoken.length_s - got.edit_s > 1.6
    starts = [w["start_s"] for p in plan["captions"] for w in p["words"]]
    assert starts == sorted(starts) and starts[-1] < got.edit_s


def test_a_pause_whisper_hid_inside_a_word_is_cut_from_the_audio() -> None:
    quiet = np.zeros(600, bool)  # 6 s of speech...
    quiet[200:320] = True  # ...with 1.2 s of silence at 2.0-3.2 s that whisper's words cover
    got = [x for r in talk.speech(quiet, 0.5, 5.5, 0.3, 0.08) for x in r]
    assert got == pytest.approx([0.5, 2.08, 3.12, 5.5])
    quiet[220:] = False  # 0.2 s: a breath, under max_gap: kept
    assert talk.speech(quiet, 0.5, 5.5, 0.3, 0.08) == [(0.5, 5.5)]
    # the floor is the window's: digital silence elsewhere in the file must not hide its pauses
    noisy = np.full(3000, 1.0)
    noisy[:2000] = 1e-6  # a silent stretch before the talk
    noisy[2700:2760] = 0.1  # a 0.6 s pause 20 dB under the talk, over a room-noise floor
    assert np.flatnonzero(talk.quiet_steps(noisy, 25.0, 29.9)[2000:]).tolist() == [*range(700, 760)]
    # the word spanning the cut keeps its start's segment
    segs = talk.segments([(0.5, 2.1), (3.1, 5.5)])
    assert talk.word_in_edit(segs, 1.9, 3.0) == (1.4, 1.6)
    # a word whisper put wholly inside the cut pause is where the sound resumes
    assert talk.word_in_edit(segs, 2.3, 2.6) == (1.6, 1.9)


def test_windows_are_read_in_playing_order_and_a_bad_one_is_named() -> None:
    assert talk.read_windows("40-52.5; 12 - 18", 45.0) == [(40.0, 45.0), (12.0, 18.0)]
    assert talk.read_windows("", 45.0) == [(0.0, 45.0)]
    with pytest.raises(KinetixError, match="'18-12' is not a window"):
        talk.read_windows("1-2; 18-12", 45.0)


def test_a_later_moment_can_open_the_clip_and_its_words_follow_it() -> None:
    words = [("early", 1.0, 1.4), ("um", 1.5, 1.6), ("line", 1.71, 2.0), ("hook", 8.0, 8.5)]
    rms = talk.rms_curve(_recording(10, [w[1:] for w in words]), 22_050)
    segs, moved, dropped = talk.tighten(
        words, rms, [(7.0, 9.0), (0.5, 3.0)], 0.3, 0.1, Fraction(100)
    )
    # the hook first, then the early line with its "um" (1.5-1.6 s) cut out of the sound
    assert [x for s in segs for x in (s.src, s.end)] == pytest.approx(
        [7.9, 8.6, 0.9, 1.49, 1.61, 2.1], abs=0.021
    )
    assert [w for w, _, _ in moved] == ["hook", "early", "line"] and dropped == 1
    assert moved[0][1] == pytest.approx(0.1, abs=0.02)
    assert moved[1][1] == pytest.approx(0.8, abs=0.02)
    with pytest.raises(KinetixError, match="no words between 4 and 6 s"):
        talk.tighten(words, rms, [(4.0, 6.0)], 0.3, 0.1, Fraction(10))


def test_the_cut_clip_shows_and_sounds_each_moment_where_the_plan_says(tmp_path: Path) -> None:
    """The source is dark then bright, silent then a tone: the second half plays first."""
    src, out = tmp_path / "s.mp4", tmp_path / "t.mp4"
    graph = (
        "color=black:size=64x36:rate=30:duration=2[a];color=white:size=64x36:rate=30:duration=2[b];"
        "[a][b]concat=n=2[v];sine=f=440:d=4,volume='if(lt(t,2),0,1)':eval=frame[s]"
    )
    cmd = ["ffmpeg", "-v", "error", "-filter_complex", graph, "-map", "[v]", "-map", "[s]"]
    subprocess.run([*cmd, "-pix_fmt", "yuv420p", str(src)], check=True)
    segs = talk.segments([(2.51, 3.49), (0.5, 1.2)], Fraction(30))
    talk.bake(src, segs, out, picture=True)
    raw = ["ffmpeg", "-v", "error", "-i", str(out), "-f"]
    frames = subprocess.run(
        [*raw, "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True
    ).stdout
    light = np.frombuffer(frames, np.uint8).reshape(-1, 36 * 64).mean(axis=1) > 128
    cut = round(segs[1].at * 30)
    assert light[:cut].all() and not light[cut:].any()
    assert len(light) == round((segs[1].at + segs[1].end - segs[1].src) * 30)
    sound = subprocess.run([*raw, "f32le", "-ac", "1", "-"], capture_output=True, check=True).stdout
    level = np.abs(np.frombuffer(sound, np.float32))
    edge = round(segs[1].at * 48000)
    assert level[2000 : edge - 2000].max() > 0.05 and level[edge + 4000 :].max() < 0.01
