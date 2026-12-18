"""Scores as data (kinetix.score): a wrong bar names itself, the notes sound at the pitch and on
the sample they were written, a cut is silence, a reversed piece is the same recording backwards,
and an edit's export follows a change to the file."""

from __future__ import annotations

import json
import shutil
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pytest

from kinetix import api, project, score, sfx, vendor
from kinetix.errors import KinetixError
from kinetix.proc import run_bytes, which

HAS_FONT = vendor.model_present(score.font_spec())
needs_font = pytest.mark.skipif(not HAS_FONT, reason="uv run kinetix models --download")


def _score(notes: object, instrument: str = "piano", **top: object) -> str:
    track = {"instrument": instrument, "grid" if isinstance(notes, dict) else "notes": notes}
    return json.dumps({"bpm": 120, "tracks": [track], **top})


def _play(text: str) -> np.ndarray:
    return score.synth(score.parse(text), score.font())


def test_notes_chords_rests_holds_and_repeats_read_as_written() -> None:
    read = score.parse(_score("C4:1 F#3:.5@1 -:.5 [C3 Eb3 Bb5]:2 | ~:1 A4:3 | % | | B4:4 |"))
    notes = [(n.beat, n.beats, n.keys, n.velocity) for n in read.tracks[0].notes]
    assert notes == [
        (0, 1, (60,), 0.75),
        (1, 0.5, (54,), 1.0),
        (2, 3, (48, 51, 82), 0.75),  # held a beat into bar 2
        (5, 4, (69,), 0.75),  # `%` repeats bar 2, so its ~ holds this A4 on
        (9, 3, (69,), 0.75),
        (16, 4, (71,), 0.75),  # after the empty bar; the closing bar line is not a bar
    ]
    assert read.bars == 5 and read.seconds == 10.0
    # a lone `-` rests its bar in any meter, as an empty one does
    waltz = score.parse(_score("C4:3 | - | D4:3", meter="3/4")).tracks[0].notes
    assert [n.beat for n in waltz] == [0, 6]


def test_meter_triplets_and_looped_grids() -> None:
    waltz = score.parse(
        _score("C4:1/3 D4:1/3 E4:1/3 F4:2 | G4:.33 A4:.33 B4:.34 C5:2", meter="3/4")
    )
    assert [n.beat for n in waltz.tracks[0].notes][3:5] == [1.0, 3.0]
    six = score.parse(_score("C4:1.5 D4:1.5", meter="6/8"))
    assert six.bar_beats == 3
    again = score.parse(_score({"kick": "x---|%|--x-"}, "drums")).tracks[0].notes
    assert [n.beat for n in again] == [0, 4, 10]
    both = json.loads(_score("C4:4 | C4:4 | C4:4"))
    both["tracks"].append({"instrument": "drums", "grid": {"kick": "x---x--- | X---o---"}})
    kicks = score.parse(json.dumps(both)).tracks[1].notes
    assert [(n.beat, n.velocity) for n in kicks] == [
        (0, 0.75), (2, 0.75), (4, 1.0), (6, 0.4), (8, 0.75), (10, 0.75)
    ]  # fmt: skip


@pytest.mark.parametrize(("text", "where", "what"), [
    (_score("C4:4 | C4:1 D4:1 E4:.5 | C4:4"), "track 1 (piano), bar 2", "2.5 beats, a bar holds 4"),
    (_score("C4:4 | C4:3 H4:1"), "bar 2", "'H4:1'"),
    (_score("C4:4 | C4:3 [C4 E4:1"), "bar 2", "cannot read '[C4'"),
    (_score("C4:x"), "bar 1", "'C4:x'"),
    (_score("C4:4@7"), "bar 1", "'C4:4@7'"),
    (_score("-:1 ~:3"), "bar 1", "'~:3'"),
    (_score("% | C4:4"), "bar 1", "'%'"),
    (_score("C4:4", "pianno"), "track 1", "no instrument 'pianno'"),
    (_score({"kick": "x---x--"}, "drums"), "'kick', bar 1", "7 steps do not fit a bar of 4"),
    (_score({"kick": "x---|x-y-"}, "drums"), "'kick', bar 2", "step 3 is 'y'"),
    (_score({"kik": "x---"}, "drums"), "track 1 (drums)", "no drum 'kik'"),
    (_score("C4:4", "drums"), "track 1 (drums)", "grid"),
    (_score("C4:4", tempo=90), "t.json", "unknown key 'tempo'"),
    ('{"bpm": 120, "tracks": [}', "t.json", "line 1 column 25"),
])  # fmt: skip
def test_a_mistake_names_its_track_bar_and_token(text: str, where: str, what: str) -> None:
    with pytest.raises(KinetixError) as caught:
        score.parse(text, "t.json")
    assert where in str(caught.value) and what in str(caught.value) and caught.value.fix


def test_a_near_miss_is_offered_the_right_name() -> None:
    with pytest.raises(KinetixError) as caught:
        score.parse(_score("C4:4", "musicbox"))
    assert "music box" in str(caught.value.fix)
    known = [*score.INSTRUMENTS]
    assert len(known) == 128 and known[10] == "music box" and known[127] == "gun shot"
    assert set(score.ALIASES.values()) <= set(known)


def _onset(x: np.ndarray) -> float:
    loud = np.abs(x).max(axis=0)
    return float(np.argmax(loud > 0.1 * loud.max())) / score.RATE


def _pitch(x: np.ndarray, near: float) -> float:
    """The frequency of the strongest partial within a third of `near`, in Hz."""
    mono = x.mean(axis=0) * np.hanning(x.shape[1])
    spectrum = np.abs(np.fft.rfft(mono, 1 << 19))
    hz = np.fft.rfftfreq(1 << 19, 1 / score.RATE)
    inside = (hz > near / 1.2) & (hz < near * 1.2)
    return float(hz[inside][np.argmax(spectrum[inside])])


@needs_font
@pytest.mark.parametrize("instrument", ["piano", "music box", "flute", "strings", "trumpet",
                                        "pizzicato", "nylon guitar", "harpsichord"])  # fmt: skip
@pytest.mark.parametrize(("name", "hz"), [("A4", 440.0), ("C5", 523.25), ("F#5", 739.99)])
def test_an_instrument_sounds_the_written_pitch(instrument: str, name: str, hz: float) -> None:
    heard = _pitch(_play(_score(f"{name}:4", instrument, reverb=0)), hz)
    assert abs(1200 * np.log2(heard / hz)) < 15, heard  # cents


@needs_font
def test_every_instrument_and_kit_makes_sound() -> None:
    font = score.font()
    for program, name in enumerate(score.INSTRUMENTS):
        sound = max(float(np.abs(score._play(font, (0, program, k, 95, 0.5))).max())
                    for k in (48, 60, 72))  # fmt: skip
        assert 0.005 < sound < 4, (name, sound)
    for name, program in score.KITS.items():
        for drum in ("kick", "snare", "hat"):
            assert (
                np.abs(score._play(font, (128, program, score.DRUMS[drum], 95, 1.0))).max() > 0.005
            ), (name, drum)


@needs_font
def test_beats_are_exact_and_only_the_notes_between_them_are_loose() -> None:
    # 7/8 at 133 BPM: nothing lands on a round sample by luck. Rim: a transient, no attack.
    text = _score({"rim": "x-x-x-x"}, "drums", bpm=133, meter="7/8", reverb=0, humanise=1)
    clean = _play(text)
    first = _onset(clean)
    assert first < 0.002, first  # the stick's own rise, nothing more
    for beat in (1, 2, 3):
        at = beat * 60 / 133
        window = clean[:, round((at - 0.05) * score.RATE) : round((at + 0.1) * score.RATE)]
        assert _onset(window) - 0.05 == pytest.approx(first, abs=0.0008), beat
    straight, swung = (_play(_score({"rim": "--------|-x------"}, "drums", reverb=0, humanise=0,
                                    swing=s)) for s in (0, 1))  # fmt: skip
    assert _onset(straight) == pytest.approx(2.25 + first, abs=0.001)
    assert _onset(swung) == pytest.approx(2 + 0.5 * 2 / 3 + first, abs=0.001)  # the last triplet


@needs_font
def test_an_end_rings_or_cuts_dead_and_reverse_is_the_recording_backwards() -> None:
    notes = "C5:1 E5:1 G5:1 C6:1"
    rings, cuts, back = (_play(_score(notes, "music box", reverb=0.3, **how))
                         for how in ({}, {"end": "cut"}, {"reverse": True}))  # fmt: skip
    bars = 2 * score.RATE
    assert cuts.shape[1] == back.shape[1] == bars and rings.shape[1] > bars + score.RATE // 2
    tail = np.abs(rings[:, -480:]).max()
    assert tail < 0.003 and np.abs(cuts[:, -4800:-480]).max() > 0.05, "one dies, one is cut"
    inside = slice(1000, bars - 1000)  # away from the two edge fades
    flipped = cuts[:, ::-1]
    assert np.corrcoef(back[0, inside], flipped[0, inside])[0, 1] > 0.9999


@needs_font
def test_dynamics_pan_and_headroom() -> None:
    text = _score("A4:4 | A4:4", "flute", dynamics={"1": 0.25, "2": 1}, humanise=0, reverb=0)
    x = _play(text)
    first, second = (float(np.sqrt((x[:, i * 96000 + 24000 : i * 96000 + 72000] ** 2).mean()))
                     for i in range(2))  # fmt: skip
    assert 3 < second / first < 4.5
    left = json.loads(_score("A4:4", "flute", reverb=0))
    left["tracks"][0]["pan"] = -1
    x = _play(json.dumps(left))
    assert np.abs(x[1]).max() < 1e-6 < np.abs(x[0]).max()
    loud = _play(_score({"kick": "XXXX", "snare": "XXXX", "crash": "XXXX"}, "drums"))
    n = loud.shape[1]
    between = np.abs(np.fft.irfft(np.fft.rfft(loud), 4 * n)).max() * 4
    assert 20 * np.log10(between) < -1.0, "true peak"


PAGE = """<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>
  const k = Kinetix.edit({ size: [320, 180], fps: 60, frames: 120 });
  k.audio('score:music/tune.json', { at: 30, gain: 1 });
  const fill = k.shader('vec4 pixel(vec2 uv) { return vec4(uv, 0.5, 1.0); }');
  k.scene('a', 0, 120, (s) => s.fill(fill));
</script>"""


@pytest.mark.slow
@needs_font
def test_an_edit_plays_its_score_and_follows_a_change_to_it(tmp_path: Path) -> None:
    folder = tmp_path / "tune"
    (folder / "music").mkdir(parents=True)
    edit = folder / "edit.html"
    edit.write_text(PAGE, encoding="utf-8")
    tune = folder / "music" / "tune.json"
    ffmpeg = which("ffmpeg")
    assert ffmpeg is not None

    def heard() -> np.ndarray:
        done = api.export(str(folder))
        pcm = run_bytes([ffmpeg, "-v", "error", "-i", done.path, "-ac", "1", "-ar", "48000",
                         "-f", "f32le", "-"])  # fmt: skip
        return np.frombuffer(pcm, "<f4")[None, :].astype(np.float64)

    tune.write_text(_score("A4:2 -:2", "harpsichord", reverb=0), encoding="utf-8")
    first = heard()
    assert _onset(first) == pytest.approx(0.5, abs=0.01)
    assert _pitch(first[:, 30000:70000], 440) == pytest.approx(440, abs=3)
    tune.write_text(_score("C5:2 -:2", "harpsichord", reverb=0), encoding="utf-8")
    assert _pitch(heard()[:, 30000:70000], 523.25) == pytest.approx(523.25, abs=3)
    with project.hosted(edit) as server:
        url = server.url("__kinetix/media?src=" + urllib.parse.quote("score:music/tune.json"))
        with urllib.request.urlopen(url, timeout=30) as reply:
            assert reply.read() == sfx.path("score:music/tune.json", folder).read_bytes()
    with pytest.raises(KinetixError, match="outside the edit"):
        project._source(edit, {"src": "score:../secret.json"})
    tune.write_text(_score("C5:2 -:1 | C5:4", "harpsichord"), encoding="utf-8")
    with pytest.raises(KinetixError, match=r"tune\.json: track 1 \(harpsichord\), bar 1: 3 beats"):
        api.export(str(folder))
    shutil.rmtree(folder / "music")
    with pytest.raises(KinetixError, match="score not found"):
        api.export(str(folder))


def test_every_mistake_is_named_at_once() -> None:
    text = """{"bpm": 120, "tracks": [
      {"instrument": "kazoo", "notes": "C4:4"},
      {"instrument": "piano", "notes": "C4:3 | H4:4 | D4:4"},
      {"instrument": "drums", "grid": {"kick": "x--", "snoot": "x---"}}]}"""
    with pytest.raises(KinetixError) as raised:
        score.parse(text)
    for part in ("'kazoo'", "bar 1: 3 beats", "'H4", "3 steps", "'snoot'"):
        assert part in str(raised.value), part


def test_a_name_said_another_way_and_a_short_last_bar_are_understood() -> None:
    known = [*score.ALIASES, *score.INSTRUMENTS]
    picked = {n: score._pick(n, known, "instrument", "x") for n in
              ("slap bass", "electric guitar clean", "Grand  Piano", "upright bass")}  # fmt: skip
    assert picked["slap bass"] == "slap bass 1" and picked["Grand  Piano"] == "grand piano"
    assert score.ALIASES.get(picked["electric guitar clean"], "clean guitar") == "clean guitar"
    assert score._pick("closed hat", list(score.DRUMS), "drum", "x") == "hat"
    piece = score.parse('{"bpm": 60, "tracks": [{"instrument": "piano", "notes": "C4:4 | D4:1"}]}')
    assert piece.bars == 2 and piece.seconds == 8
