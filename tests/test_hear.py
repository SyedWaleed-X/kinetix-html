"""The ear against sounds broken on purpose: each defect is found, where it is, and a clean film
stays silent. Everything is synthesised here; bench/ear_breaks.py does the same to real films."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from kinetix import hear

RATE = hear.RATE
SECONDS = 12.0
N = int(SECONDS * RATE)
T = np.arange(N) / RATE
BEAT = 0.5


def noise(seed: int, n: int = N) -> np.ndarray:
    return np.random.default_rng(seed).standard_normal(n)


def shaped(x: np.ndarray, low: float, high: float) -> np.ndarray:
    spec, f = np.fft.rfft(x), np.fft.rfftfreq(len(x), 1 / RATE)
    out = np.fft.irfft(spec * ((f > low) & (f < high)), len(x))
    return out / np.abs(out).max()


def pink(seed: int) -> np.ndarray:
    f = np.fft.rfftfreq(N, 1 / RATE)
    out = np.fft.irfft(np.fft.rfft(noise(seed)) / np.maximum(f, 40) ** 0.5 * (f > 40), N)
    return out / np.abs(out).max()


def stereo(x: np.ndarray) -> np.ndarray:
    return np.stack([x, x]).astype(np.float32)


def stem(
    name: str, wav: np.ndarray, at: float = 0.0, gain: hear.Curve = ((0.0, 1.0),)
) -> hear.Stem:
    path = Path(name.split("?")[0])
    return hear.Stem(hear.Placed(name, path, at, gain), round(at * RATE), stereo(wav))


def band(offset: float = 0.0, beat: float = BEAT) -> np.ndarray:
    """Music with a steady beat: pink-ish noise, a hit on every beat, a fade over the last 2 s."""
    since = (T + offset) % beat
    return pink(1) * (0.12 + 0.5 * np.exp(-since / 0.05)) * np.clip((SECONDS - T) / 2, 0, 1)


def picture(*cuts: float) -> np.ndarray:
    change = np.full(int(SECONDS * 60), 0.5)
    for t in cuts:
        change[round(t * 60)] = 60.0
    return change


def film(*stems: hear.Stem, wav: np.ndarray | None = None, **extra: object) -> hear.Film:
    mix = np.zeros((2, N), np.float32)
    for s in stems:
        mix[:, s.start : s.start + s.wav.shape[1]] += s.wav
    return hear.Film(mix if wav is None else wav, stems=list(stems), **extra)  # ty: ignore[invalid-argument-type]


def rules(f: hear.Film) -> list[str]:
    return [x.rule for x in hear.judge(f)]


def hit(at: float, gain: float = 0.8, seed: int = 1) -> hear.Stem:
    n = RATE // 2
    thump = noise(5, n) * np.exp(-np.arange(n) / RATE / 0.08)
    return stem(f"sfx:impact?seed={seed}", gain * thump / np.abs(thump).max(), at)


WORDS = [(1 + 0.5 * i, 1.35 + 0.5 * i, f"w{i}") for i in range(12)]


def voice() -> np.ndarray:
    on = np.zeros(N)
    for a, b, _ in WORDS:
        on[int(a * RATE) : int(b * RATE)] = 1
    return 0.4 * shaped(pink(2), 150, 9000) * on


def test_a_clean_film_is_left_alone():
    """Music, a clear voice, a hit on its cut: no finding, also 3 dB quieter."""
    made = [stem("song.mp3", 0.25 * band()), stem("vo.wav", voice()), hit(8.0)]
    for gain in (1.0, 0.7):
        quieter = [hear.Stem(s.placed, s.start, s.wav * np.float32(gain)) for s in made]
        assert rules(film(*quieter, words=WORDS, change=picture(8.0))) == []


def test_buried_words_are_named_with_a_gain_that_frees_them():
    loud = np.where((T > 3) & (T < 5), 1.0, 0.1)
    music = stem("song.mp3", loud * shaped(noise(3), 100, 8000))
    spoken = stem("vo.wav", voice())
    (found,) = hear.buried_words(film(music, spoken, words=WORDS))
    assert 2.4 <= found.at <= 3.1 and 4.8 <= found.until <= 5.5
    assert "w5" in found.what and "song.mp3" in found.what
    share = float(found.fix.split("gain by ")[1].split()[0])
    fixed = stem("song.mp3", np.where(loud == 1, share, loud) * shaped(noise(3), 100, 8000))
    assert hear.buried_words(film(fixed, spoken, words=WORDS)) == []


def test_a_song_with_lyrics_is_not_a_voice_over():
    assert hear.voices(film(stem("song.mp3", 0.5 * band()), words=WORDS)) == []
    assert hear.voices(film(stem("vo.wav", voice()), words=WORDS)) == [0]


@pytest.mark.parametrize("skip", [0.1, 0.17])
def test_a_join_that_breaks_the_beat_and_its_fix(skip: float):
    """The second part starts `skip` s too far into the song; the fix puts the beat back."""
    half = N // 2

    def joined(by: float) -> hear.Film:
        return film(stem("a.mp3", band()[:half]), stem("a.mp3", band(by)[half:], at=half / RATE))

    (found,) = hear.bad_joins(joined(skip))
    assert found.at == pytest.approx(6.0)
    move = float(found.fix.split("by ")[1].split()[0])
    assert move == pytest.approx(-skip, abs=0.03)
    assert hear.bad_joins(joined(skip + move)) == []
    assert hear.bad_joins(joined(0.0)) == []


def test_an_unbroken_song_stays_whole_at_a_tempo_between_the_clock_ticks():
    """0.625 s a beat on a 10 ms clock: a rounded period drifts off the beat within 8 s."""
    song, half = band(beat=0.625), N // 2
    joined = film(stem("a.mp3", song[:half]), stem("a.mp3", song[half:], at=half / RATE))
    assert hear.bad_joins(joined) == []


@pytest.mark.parametrize("late", [-0.2, 0.2])
def test_a_hit_off_its_picture_says_by_how_much(late: float):
    (found,) = hear.off_picture(film(hit(5.0 + late), change=picture(5.0)))
    assert found.rule == "hit_off"
    assert float(found.fix.split("by ")[1].split()[0]) == pytest.approx(-late * 60, abs=1)


def test_a_hit_on_its_picture_or_next_to_anothers_is_fine():
    assert hear.off_picture(film(hit(5.05), change=picture(5.0))) == []
    moving = picture(5.0)
    moving[301:] = 4.0  # the picture is alive; the cut at 5.0 has its own hit
    assert hear.off_picture(film(hit(5.0), hit(5.25), change=moving)) == []


def test_a_loud_hit_over_a_still_picture_but_not_a_faint_tick():
    music = stem("song.mp3", 0.25 * band())
    assert rules(film(music, hit(5.0), change=picture())) == ["sound_nothing"]
    assert "sound_nothing" not in rules(film(music, hit(5.0, gain=0.004), change=picture()))


def gap(at: float, seconds: float, wav: np.ndarray) -> np.ndarray:
    out = wav.copy()
    out[..., int(at * RATE) : int((at + seconds) * RATE)] = 0
    return out


def test_a_hole_is_found_and_a_written_silence_is_not():
    steady = 0.3 * shaped(noise(4), 60, 12000) * np.clip((SECONDS - T) / 2, 0, 1)
    broken = stereo(gap(5.0, 0.5, steady))
    (found,) = hear.holes(film(stem("song.mp3", steady), wav=broken))
    assert (found.at, found.until) == (pytest.approx(5.0, abs=0.03), pytest.approx(5.5, abs=0.03))
    written = ((4.99, 1.0), (5.0, 0.0), (5.5, 0.0), (5.51, 1.0))
    assert hear.holes(film(stem("song.mp3", steady, gain=written), wav=broken)) == []
    plan = "| s | what |\n|---|---|\n| 5-6 | silence, then the door |"
    assert hear.holes(film(stem("song.mp3", steady), wav=broken, plan=plan)) == []
    louder = broken * np.where(T > 5.5, 2.5, 1.0).astype(np.float32)  # it comes back as a drop
    assert hear.holes(film(wav=louder)) == []


def test_dropouts_clipping_and_not_a_loud_clean_mix():
    clean = stereo(0.5 * band())
    assert hear.faults(film(wav=clean)) == []
    broken = gap(3.0, 0.02, gap(4.0, 0.02, stereo(0.4 * shaped(noise(4), 60, 9000))))
    (found,) = hear.faults(film(wav=broken))
    assert found.rule == "dropouts" and found.at == pytest.approx(3.0, abs=0.01)
    (found,) = hear.faults(film(wav=np.clip(clean * 20, -0.5, 0.5)))
    assert found.rule == "distorted"


@pytest.mark.parametrize(
    ("rule", "low", "high", "gain"), [("mud", 180, 450, 4.0), ("harsh", 2400, 5500, 4.0)]
)
def test_tone(rule: str, low: float, high: float, gain: float):
    x = band()
    spec, f = np.fft.rfft(x), np.fft.rfftfreq(N, 1 / RATE)
    spec[(f > low) & (f < high)] *= gain
    assert [x.rule for x in hear.tone(film(wav=stereo(0.2 * np.fft.irfft(spec, N))))] == [rule]


def test_dull():
    spec, f = np.fft.rfft(band()), np.fft.rfftfreq(N, 1 / RATE)
    muffled = np.fft.irfft(spec * (1 / (1 + (f / 3000) ** 8)), N)
    assert [x.rule for x in hear.tone(film(wav=stereo(muffled)))] == ["dull"]


def test_endings():
    steady = stereo(0.3 * shaped(noise(4), 60, 12000))
    assert [f.rule for f in hear.cut_ending(film(wav=steady))] == ["cut_ending"]
    assert hear.cut_ending(film(wav=steady * np.clip((SECONDS - T) / 1, 0, 1))) == []


def test_sides():
    x = stereo(0.5 * band())
    assert hear.channels(film(wav=x)) == []
    apart = np.stack([band(), np.roll(band(), 4000)]).astype(np.float32)  # wide, not cancelling
    assert hear.channels(film(wav=apart)) == []
    flipped = x * np.array([[1], [-1]], np.float32)
    assert [f.rule for f in hear.channels(film(wav=flipped))] == ["antiphase"]
    leaning = x * np.array([[1], [0.3]], np.float32)
    assert [f.rule for f in hear.channels(film(wav=leaning))] == ["lopsided"]


def test_an_effect_nobody_hears_and_one_repeated():
    music = stem("song.mp3", 0.5 * shaped(noise(4), 40, 16000))
    assert [f.rule for f in hear.unheard(film(music, hit(5.0, gain=0.01)))] == ["unheard"]
    assert hear.unheard(film(music, hit(5.0))) == []
    same = [hit(2.0 + i) for i in range(4)]
    assert [f.rule for f in hear.same_sample(film(*same))] == ["same_sample"]
    assert hear.same_sample(film(*[hit(2.0 + i, seed=i) for i in range(4)])) == []


def test_rebuilt_mix_must_be_what_the_file_holds():
    made = [stem("song.mp3", 0.3 * band()), hit(5.0)]
    mix = film(*made).wav
    assert hear._proven(mix * 1.6, made) == pytest.approx(1.6, abs=0.01)  # normalised afterwards
    assert hear._proven(stereo(0.3 * shaped(noise(9), 60, 9000)), made) == 0.0


def test_picture_is_sized_for_a_model():
    f = film(stem("song.mp3", band()), hit(5.0), change=picture(5.0), words=WORDS)
    image = hear.draw(f, hear.judge(f))
    assert image.shape[1] == 1500 and image.shape[0] < 700


def test_the_words_come_from_the_files_the_voices_left(tmp_path: Path):
    vo, clip = tmp_path / "vo.wav", tmp_path / "talk.mp4"
    said = [{"words": [{"text": "one", "start_s": 0.5, "end_s": 0.9},
                       {"text": "two", "start_s": 3.0, "end_s": 3.4}]}]  # fmt: skip
    vo.with_suffix(".captions.json").write_text(json.dumps(said), "utf-8")
    clip.with_suffix(".json").write_text(json.dumps({"captions": said, "segments": []}), "utf-8")
    level = ((0.0, 1.0),)
    whole = hear.Placed("vo.wav", vo, 10.0, level)
    part = hear.Placed("talk.mp4", clip, 2.0, level, start=2.5, length=2.0)
    mute = hear.Placed("song.mp3", tmp_path / "song.mp3", 0.0, level)
    assert hear.spoken([whole, part, mute]) == [
        (2.5, pytest.approx(2.9), "two"), (10.5, 10.9, "one"), (13.0, 13.4, "two"),
    ]  # fmt: skip
