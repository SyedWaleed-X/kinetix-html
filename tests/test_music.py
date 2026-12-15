"""Music made offline (kinetix.music), judged by an independent ear: the same name is the same
bytes; the cue is as long as its bars; Beat This! hears the tempo it was written at; the drop
finder hears the drop on the bar it was written on, and no drop in a chill cue."""

import importlib.util
import json
import wave
from fractions import Fraction
from pathlib import Path

import pytest

from kinetix import ears, music, sfx
from kinetix.errors import KinetixError

HEARS = importlib.util.find_spec("librosa") is not None and ears.beat_this_available()


def test_a_name_is_its_bytes_and_its_length() -> None:
    name = "music:drive?bars=8&drop=4&seed=1"
    first = music.path(name).read_bytes()
    assert music.path(name).read_bytes() == first
    with wave.open(str(music.path(name))) as f:
        seconds = f.getnframes() / f.getframerate()
    assert abs(seconds - (8 * 4 * 60 / 124 + 1.0)) < 0.01  # bars + one second of tail
    assert sfx.is_sfx(name) and sfx.path(name) == music.path(name)  # resolves like an effect


def test_bad_names_fail_with_the_grammar() -> None:
    for bad in ("music:jazz", "music:dark?tempo=90", "music:dark?bpm=300", "music:dark?key=H"):
        with pytest.raises(KinetixError) as caught:
            music.parse(bad)
        assert "music:dark?bpm=" in str(caught.value.fix)


@pytest.mark.slow
@pytest.mark.skipif(not HEARS, reason="needs the audio tier and beat_this")
@pytest.mark.parametrize(("name", "bpm", "drop_bar"), [
    ("music:dark?bars=16&drop=8&seed=2", 140, 8),
    ("music:epic?bars=8&drop=4", 100, 4),
    ("music:chill?bars=8", 84, None),
])  # fmt: skip
def test_an_independent_ear_hears_the_tempo_and_the_drop(
    name: str, bpm: int, drop_bar: int | None
) -> None:
    cue = music.parse(name)
    heard = ears.listen(music.path(name), Fraction(60), round(cue.seconds * 60))
    assert heard.beat_source == "beat_this" and abs(heard.tempo_bpm - bpm) / bpm < 0.03
    if drop_bar is None:
        assert heard.firm_drop_frames == []
    else:
        designed = drop_bar * 4 * 60 / bpm * 60
        assert [abs(f - designed) <= 3 for f in heard.firm_drop_frames] == [True], (
            heard.firm_drop_frames
        )


def test_sections_find_the_gears_of_a_known_energy_curve() -> None:
    # 12 bars of 2 s at 10 values/s: 4 quiet, 4 loud, 4 quiet again
    energy = [0.2] * 80 + [0.9] * 80 + [0.3] * 80
    downs = [i * 2.0 for i in range(12)]
    got = ears.sections(downs, energy, 10.0)
    assert [(x.start_s, x.end_s, x.bars) for x in got] == [
        (0.0, 8.0, 4),
        (8.0, 16.0, 4),
        (16.0, 24.0, 4),
    ]
    assert got[1].level == 1.0 and got[0].level < 0.3 < got[2].level < 0.4
    assert len(ears.sections(downs, [0.5] * 240, 10.0)) == 1  # one gear: one section
    assert ears.sections([0.0], energy, 10.0) == []


@pytest.mark.slow
def test_a_cues_drop_bar_starts_its_loudest_section() -> None:
    from kinetix import api

    cue = music.path("music:dark?bpm=120&bars=16&drop=8&seed=2")  # bar 8 at 120 BPM = 16.0 s
    got = api.audio_summary(cue, "cue", [])
    full = json.loads(Path(got.analysis).read_text(encoding="utf-8"))
    loudest = max(full["sections"], key=lambda x: x["level"])
    assert abs(loudest["start_s"] - 16.0) < 0.1, full["sections"]
    assert full["beat_source"] != "librosa" and len(full["downbeats_s"]) >= 14
