"""Offline voice-over (ADR-126): script parsing, punctuation, line assembly, and real speech
whose word times match the waveform's onsets (Kokoro predicts durations, it does not guess)."""

from __future__ import annotations

import importlib.util
import json
import wave
from pathlib import Path

import numpy as np
import pytest

from kinetix import voice
from kinetix.errors import KinetixError

R = voice.RATE


def test_script_lines_keep_blank_lines_as_pauses_and_trim_the_ends() -> None:
    assert voice.script_lines("\n\nOne.\n\nTwo.\r\nThree.\n\n") == ["One.", None, "Two.", "Three."]
    with pytest.raises(KinetixError):
        voice.script_lines(" \n \n")


def test_punctuation_joins_the_word_before_it() -> None:
    tokens = [("Hello", 0.1, 0.4), (",", 0.4, 0.5), ("world", 0.5, 0.9), ("!", 0.9, 1.0)]
    assert voice.attach_punctuation(tokens) == [("Hello,", 0.1, 0.4), ("world!", 0.5, 0.9)]
    assert voice.attach_punctuation([("$5", 0.0, 0.3)]) == [("$5", 0.0, 0.3)]


def _line(seconds: float, words: list[tuple[str, float, float]]):
    return np.ones(round(seconds * R)), words


def test_assemble_trims_each_line_and_maps_words_to_wav_seconds() -> None:
    # line 1: 2 s of audio, speech 0.5..1.5 s; line 2: 1 s, speech 0.2..0.6 s; gap 0.25 s
    one = _line(2.0, [("a", 0.5, 1.0), ("b", 1.0, 1.5)])
    two = _line(1.0, [("c", 0.2, 0.6)])
    mono, words, spans = voice.assemble([one, None, two], gap=0.25)
    lead, tail = voice.LEAD_S, voice.TAIL_S
    first_len = (1.5 + tail) - (0.5 - lead)
    assert words[0] == ("a", round(lead, 3), round(lead + 0.5, 3))
    assert spans[0] == (round(lead, 3), round(lead + 1.0, 3))
    c_start = first_len + 0.25 + 0.25 + lead  # line, its gap, the blank line's gap, lead
    assert words[2][1] == pytest.approx(c_start, abs=1e-3)
    assert spans[1] == pytest.approx((c_start, c_start + 0.4), abs=1e-3)
    total = first_len + 0.25 + 0.25 + (0.6 + tail) - (0.2 - lead) + 0.25
    assert mono.size == pytest.approx(total * R, abs=3)
    # the trimmed speech is the line's audio (ones), the gaps silence
    assert mono[round((c_start - 0.3) * R)] == 0.0 and mono[round(c_start * R)] == 1.0


def test_assemble_refuses_a_line_with_no_words() -> None:
    with pytest.raises(KinetixError):
        voice.assemble([_line(1.0, [])], gap=0.2)


def test_unknown_voice_and_bad_speed_are_loud() -> None:
    with pytest.raises(KinetixError, match="unknown voice"):
        voice.speak("Hi.", voice="nope")
    with pytest.raises(KinetixError, match="speed"):
        voice.speak("Hi.", speed=5.0)


def _onsets(path: Path, at: list[float]) -> list[float]:
    """For each claimed line start (preceded by silence), where the 10 ms RMS first rises above
    -30 dB of the peak, scanning from 0.25 s before the claim: the waveform's own answer."""
    with wave.open(str(path)) as f:
        x = np.frombuffer(f.readframes(f.getnframes()), "<i2").reshape(-1, 2)[:, 0] / 32767.0
    hop = R // 100
    rms = np.sqrt(np.convolve(x * x, np.ones(hop) / hop, "same"))
    floor = rms.max() * 10 ** (-30 / 20)
    found = []
    for t in at:
        lo = max(0, round((t - 0.25) * R))
        found.append((lo + np.nonzero(rms[lo:] >= floor)[0][0]) / R)
    return found


@pytest.mark.slow
@pytest.mark.skipif(importlib.util.find_spec("kokoro") is None, reason="uv sync --extra voice")
def test_real_speech_word_starts_sit_on_the_waveform_after_pauses(tmp_path: Path) -> None:
    from kinetix import api

    got = api.voice("Stop.\nLook closer, then breathe.", str(tmp_path / "vo.wav"), gap=0.5)
    with wave.open(got.path) as f:
        assert (f.getnchannels(), f.getframerate()) == (2, R)
        assert f.getnframes() / R == pytest.approx(got.length_s, abs=0.01)
    words = [w for p in json.loads(Path(got.captions).read_text()) for w in p["words"]]
    assert [w["text"] for w in words] == ["Stop.", "Look", "closer,", "then", "breathe."]
    # the first word of each line comes after silence: its onset is measurable
    starts = [got.lines[0].start_s, got.lines[1].start_s]
    for claimed, heard in zip(starts, _onsets(Path(got.path), starts), strict=True):
        assert abs(claimed - heard) < 0.06, (claimed, heard)
    assert got.lines[1].start_s - got.lines[0].end_s >= 0.5  # the gap is real


def test_a_txt_path_is_read_as_the_script(tmp_path: Path) -> None:
    script = tmp_path / "vo.txt"
    script.write_text("First breath.\n\nSecond breath.\n", encoding="utf-8")
    assert voice.script_lines(str(script)) == ["First breath.", None, "Second breath."]
    assert voice.script_lines("notes.txt") == ["notes.txt"]  # no such file: the words themselves


def test_a_line_starts_on_the_second_it_names_and_never_talks_over_the_last() -> None:
    assert voice.placed("@7.25 Now, squeeze.") == (7.25, "Now, squeeze.")
    assert voice.placed("Meet me @7 sharp") == (None, "Meet me @7 sharp")
    line = _line(2.0, [("one", 0.5, 0.9), ("two", 1.0, 1.4)])
    mono, words, spans = voice.assemble([line, line, line], 0.3, [0.2, None, 5.0])
    assert [start for start, _ in spans] == pytest.approx(
        [0.2, 1.1 + 0.14 + 0.3 + 0.05, 5.0], abs=2e-3
    )
    assert words[4][1] == pytest.approx(5.0, abs=1e-3)
    assert np.abs(mono[round(3.0 * voice.RATE) : round(4.9 * voice.RATE)]).max() == 0  # waits
    late = r"before @0\.8 speaks until 1\.24 s: @1\.3 is free; the line before @0\.9 .*: @2\.4 is"
    with pytest.raises(KinetixError, match=late):  # both at once: one retry, not two
        voice.assemble([line, line, line], 0.3, [0.2, 0.8, 0.9])
