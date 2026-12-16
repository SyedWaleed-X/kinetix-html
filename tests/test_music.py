"""Music made offline (kinetix.music), judged by an independent ear: the same name is the same
bytes; the cue is as long as its bars; Beat This! hears the tempo it was written at; the drop
finder hears the drop on the bar it was written on, and no drop in a chill cue."""

import importlib.util
import json
import wave
from fractions import Fraction
from pathlib import Path

import numpy as np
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
    assert sfx.is_sfx(name) and sfx.path(name, Path()) == music.path(
        name
    )  # resolves like an effect


def test_bad_names_fail_with_the_grammar() -> None:
    for bad in ("music:jazz", "music:dark?tempo=90", "music:dark?bpm=300", "music:dark?key=H"):
        with pytest.raises(KinetixError) as caught:
            music.parse(bad)
        assert "music:dark?bpm=" in str(caught.value.fix)


def test_every_chord_belongs_to_its_key() -> None:
    """Until MUSIC_VERSION 7 every chord took the key's third (F minor in A minor)."""

    def triad(name: str, root: int) -> set[int]:
        return {music.pitch(music.parse(name), root + s) % 12 for s in (0, 2, 4)}

    assert triad("music:dark?key=A", 0) == {9, 0, 4}  # A minor: A C E, the key as named
    assert triad("music:dark?key=A", 5) == {5, 9, 0}  # its VI is F major: F A C
    assert triad("music:bright?key=C", 0) == {0, 4, 7}
    assert triad("music:bright?key=C", 5) == {9, 0, 4}  # its vi is A minor


def test_what_sounds_is_in_the_key() -> None:
    cue = music.parse("music:epic?bars=4&drop=0&key=D&lead=strings&seed=1")
    x = music.synth(cue).mean(axis=0)
    power = np.abs(np.fft.rfft(x)) ** 2
    hz = np.fft.rfftfreq(x.size, 1 / music.RATE)
    band = (hz > 200) & (hz < 1000)
    off = np.rint(12 * np.log2(hz[band] / 440)).astype(int) + 9  # semitones from C
    share = np.bincount(off % 12, power[band], 12) / power[band].sum()
    assert share[[2, 4, 5, 7, 9, 10, 0]].sum() > 0.85, share  # D minor


def test_seeds_are_different_pieces_and_the_lead_is_a_choice() -> None:
    a, b = (music.parse(f"music:dark?seed={s}") for s in (0, 1))
    assert music.chords(a) != music.chords(b) and music.chords(a)[-1] == 0
    assert music.tune(a, np.random.default_rng(0)) != music.tune(a, np.random.default_rng(1))
    with pytest.raises(KinetixError, match="lead is one of"):
        music.parse("music:dark?lead=kazoo")
    piano, none = (
        music.synth(music.parse(f"music:chill?bars=4&lead={v}")) for v in ("piano", "none")
    )
    assert np.abs(piano - none).max() > 0.05


def test_the_last_bar_is_one_hit_left_to_ring() -> None:
    cue = music.parse("music:drive?bars=8&drop=4")
    x = np.abs(music.synth(cue)).max(axis=0)
    beat = 60 / cue.bpm * music.RATE
    levels = [float(x[round(b * beat) : round((b + 0.5) * beat)].max()) for b in (28, 29, 30, 31)]
    assert levels[0] > 0.5 and levels == sorted(levels, reverse=True), levels
    assert x[-200:].max() < 0.01


@pytest.mark.slow
@pytest.mark.skipif(not HEARS, reason="needs the audio tier and beat_this")
@pytest.mark.parametrize(("name", "bpm", "drop_bar"), [
    ("music:dark?bars=16&drop=8&seed=2", 140, 8),
    ("music:epic?bars=8&drop=4", 100, 4),
    ("music:drive?bars=16&drop=8", 124, 8),  # its build kicks used to hide the drop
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
    from kinetix import inventory

    cue = music.path("music:dark?bpm=120&bars=16&drop=8&seed=2")  # bar 8 at 120 BPM = 16.0 s
    got = inventory.audio_summary(cue, "cue", [])
    full = json.loads(Path(got.analysis).read_text(encoding="utf-8"))
    loudest = max(full["sections"], key=lambda x: x["level"])
    assert abs(loudest["start_s"] - 16.0) < 0.1, full["sections"]
    assert full["beat_source"] != "librosa" and len(full["downbeats_s"]) >= 14
