"""Words on the Studio timeline (ADR-089): any source, placed on the edit's clock, exported."""

import json
from pathlib import Path

import pytest

from kinetix import words
from kinetix.errors import KinetixError


def _doc(speed: list) -> dict:
    return {"frames": 600, "music": "m.mp3", "musicFrom": 1.5, "clips": {"v.mp4": ["v.mp4"]},
            "cuts": [{"at": 0.0, "clip": "other.mp4", "src": 0.0},
                     {"at": 1.0, "clip": "v.mp4", "src": 3.0, "speed": speed},
                     {"at": 4.0, "clip": "other.mp4", "src": 0.0}]}  # fmt: skip


def test_words_land_where_the_edit_plays_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    heard = [(3.5, 3.7, "half"), (4.4, 4.6, "speed"), (9.0, 9.2, "unused"), (0.5, 0.9, "gone"),
             (2.0, 2.4, "music")]  # fmt: skip
    monkeypatch.setattr(words, "_heard", lambda _src, _model: heard)
    slow = _doc([[0, 0.5, "linear"]])  # the shot plays its source at half speed: 1.5 s in 3 s
    got = words.transcribe(tmp_path, slow, "clip:v.mp4")
    assert [(s.w, s.t0) for s in got] == [("half", 2.0), ("speed", 3.8)]
    music = words.transcribe(tmp_path, slow, "music")  # the edit starts the song 1.5 s in
    expect = [("music", 0.5), ("half", 2.0), ("speed", 2.9), ("unused", 7.5)]
    assert [(s.w, s.t0) for s in music] == expect, "shifted by musicFrom; 'gone' ends before it"
    assert words.sources(tmp_path, slow) == ["music", "clip:v.mp4"]
    with pytest.raises(KinetixError, match="no source 'clip:nope'"):
        words.transcribe(tmp_path, slow, "clip:nope")


def test_words_export_as_subtitles_text_or_json_anywhere(tmp_path: Path) -> None:
    spoken = [words.Spoken(0.5, 0.9, "Cut"), words.Spoken(1.0, 1.3, "it."),
              words.Spoken(3.0, 3.4, "Again.")]  # fmt: skip
    srt = words.export(spoken, "srt", str(tmp_path / "new" / "folder"), "my words")
    assert srt.read_text(encoding="utf-8") == (
        "1\n00:00:00,500 --> 00:00:01,300\nCut it.\n\n2\n00:00:03,000 --> 00:00:03,400\nAgain.\n\n"
    ), "a pause over 0.6 s starts a new line"
    assert (tmp_path / "new" / "folder" / "my words.txt").exists() is False
    txt = words.export(spoken, "txt", str(tmp_path), "w")
    assert txt.read_text(encoding="utf-8") == "Cut it.\nAgain.\n"
    assert (
        json.loads(words.export(spoken, "json", str(tmp_path), "w").read_text())[2]["w"] == "Again."
    )
    with pytest.raises(KinetixError, match="not a full folder path"):
        words.export(spoken, "srt", "relative/dir", "w")
