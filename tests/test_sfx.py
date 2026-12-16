"""Sound effects (C2): synthesised by name, the same bytes every time, shaped as named, mixed
where the edit puts them, and placed by drafts where the music asks for them."""

import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pytest

from kinetix import api, director, project, sfx
from kinetix.errors import KinetixError
from kinetix.proc import run_bytes, which


def _rms_tenths(name: str) -> list[float]:
    mono = sfx.synth(sfx.parse(name)).mean(axis=0)
    return [float(np.sqrt((p**2).mean())) for p in np.array_split(mono, 10)]


def _centroid(x: np.ndarray) -> float:
    spectrum = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return float((spectrum * np.fft.rfftfreq(len(x), 1 / sfx.RATE)).sum() / spectrum.sum())


def test_an_effect_is_its_name_byte_for_byte() -> None:
    a = sfx.path("sfx:riser?seconds=1.5&seed=4", Path()).read_bytes()
    sfx_again = sfx.synth(sfx.parse("sfx:riser?seconds=1.5&seed=4"))
    other = sfx.synth(sfx.parse("sfx:riser?seconds=1.5&seed=5"))
    assert a[:4] == b"RIFF" and len(a) == 44 + round(1.5 * sfx.RATE) * 4  # 16-bit stereo
    assert not np.array_equal(sfx_again, other), "the seed varies it"
    assert np.abs(sfx_again).max() == pytest.approx(sfx.PEAK)
    bad_names = {
        "sfx:boom": "unknown sound",
        "sfx:sub?seconds=20": "outside",
        "sfx:sub?pitch=2": "unknown value",
        "sfx:sub?seed=x": "integer",
    }
    for bad, why in bad_names.items():
        with pytest.raises(KinetixError, match=why):
            sfx.parse(bad)


def test_each_kind_is_shaped_as_its_name_says() -> None:
    impact = _rms_tenths("sfx:impact?seed=1")
    assert impact == sorted(impact, reverse=True) and impact[0] > 20 * impact[-1], "a hit decays"
    riser = _rms_tenths("sfx:riser?seconds=2&seed=1")
    assert riser == sorted(riser) and riser[-1] > 20 * max(riser[0], 1e-6), "it grows to its end"
    whoosh = _rms_tenths("sfx:whoosh?seed=1")
    assert max(range(10), key=whoosh.__getitem__) in (4, 5), "loudest in its middle"
    sub = sfx.synth(sfx.parse("sfx:sub?seconds=2.5&seed=1")).mean(axis=0)
    third = len(sub) // 3
    assert _centroid(sub[:third]) > 1.8 * _centroid(sub[-third:]), "the sub falls"
    climb = sfx.synth(sfx.parse("sfx:riser?seconds=2&seed=1")).mean(axis=0)
    assert _centroid(climb[-len(climb) // 3 :]) > 2 * _centroid(climb[: len(climb) // 3])
    pan = sfx.synth(sfx.parse("sfx:whoosh?seed=1"))
    first = len(pan[0]) // 4
    assert np.abs(pan[0][:first]).mean() > 3 * np.abs(pan[1][:first]).mean(), "starts left"
    swell = _rms_tenths("sfx:reverse?seconds=1&seed=1")
    assert max(range(10), key=swell.__getitem__) == 9 and swell[9] > 8 * swell[0], "into its end"
    braam = sfx.synth(sfx.parse("sfx:braam?seed=1")).mean(axis=0)
    assert _centroid(braam[: len(braam) // 2]) < 700, "low brass"
    shing = sfx.synth(sfx.parse("sfx:shing?seed=1")).mean(axis=0)
    assert _centroid(shing) > 2500, "metal rings high"
    ring = _rms_tenths("sfx:shing?seed=1")
    assert ring[1] > ring[5] > ring[9], "the ring decays"


def test_the_everyday_sounds_are_shaped_as_their_names_say() -> None:
    def mono(kind: str) -> np.ndarray:
        return sfx.synth(sfx.parse(f"sfx:{kind}?seed=1")).mean(axis=0)

    def loudest_hz(x: np.ndarray) -> float:
        return (
            float(np.argmax(np.abs(np.fft.rfft(x * np.hanning(len(x)), 1 << 17))))
            * sfx.RATE
            / 2**17
        )

    def rms(x: np.ndarray) -> float:
        return float(np.sqrt((x**2).mean()))

    click = mono("click")
    gap = click[round(0.03 * sfx.RATE) : round(0.06 * sfx.RATE)]
    up = click[round(0.066 * sfx.RATE) : round(0.076 * sfx.RATE)]
    assert np.abs(click[:480]).max() > 1.2 * np.abs(up).max() > 4 * np.abs(gap).max(), "down, up"
    pop = mono("pop")
    assert loudest_hz(pop[1500:4000]) > 1.3 * loudest_hz(pop[:700]), "a bubble's note climbs"
    bonk = mono("bonk")
    assert 290 < loudest_hz(bonk) < 360 and rms(bonk[:4800]) > 10 * rms(bonk[-4800:]), "wood"
    assert 2800 < loudest_hz(mono("chirp")) < 5200, "a small bird"
    horn = np.abs(np.fft.rfft(mono("horn"), sfx.RATE))  # 1 Hz a bin
    low, third = horn[340:360].max(), horn[430:450].max()
    assert min(low, third) > 10 * horn[385:405].max(), "two notes, a third apart"
    levels = [rms(p) for p in np.array_split(mono("horn"), 10)]
    assert min(levels[1:9]) > 0.6 * max(levels), "held"
    for kind, climbs in (("powerup", True), ("powerdown", False)):
        x = mono(kind)
        first, last = _centroid(x[: len(x) // 4]), _centroid(x[len(x) // 2 : 3 * len(x) // 4])
        assert (last > 1.3 * first) if climbs else (last < 0.8 * first), kind
    wet = _rms_tenths("sfx:squelch?seed=1")
    assert max(wet[0], wet[9]) < 0.6 * max(wet), "opens and closes"


def test_drafts_place_effects_where_the_music_asks() -> None:
    cut = director.Cut
    plan = director.Plan(
        duration_s=20.0,
        cuts=(
            cut(0.0, 6.0, "a", 0.0, "build", False),
            cut(6.0, 4.0, "a", 6.0, "run", False, whip_deg=90.0),
            cut(10.0, 10.0, "a", 10.0, "run", True),
        ),
        drops_s=(4.0, 10.0, 13.0),
        big_drop_s=10.0,
        voice=(12.0, 14.0),
    )
    placed = [(e.src.split("?")[0], e.at, e.gain) for e in director.sound_effects(plan, 0.5)]
    assert placed == [
        ("sfx:impact", 4.0, director.SFX_GAINS["impact"]),
        ("sfx:whoosh", 5.75, director.SFX_GAINS["whoosh"]),  # centred on the whip at 6.0
        ("sfx:riser", 8.0, director.SFX_GAINS["riser"]),  # one bar at 120 BPM, ENDS on 10.0
        ("sfx:impact", 10.0, director.SFX_GAINS["impact_big"]),
    ], "nothing sounding into the voice: the 2.5 s sub at 10.0, the drop at 13.0"


IMPACT_PAGE = """<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>
  const k = Kinetix.edit({ size: [320, 180], fps: 60, frames: 90 });
  k.audio('sfx:impact?seconds=0.8&seed=2', { at: 30, gain: 0.5 });
  k.audio('sfx:sub?seconds=0.5&seed=2', { at: 60, gain: 1 });  // stacked at full gain:
  k.audio('sfx:impact?seconds=0.5&seed=3', { at: 60, gain: 1 });  // the limiter's job
  const fill = k.shader('vec4 pixel(vec2 uv) { return vec4(uv, 0.5, 1.0); }');
  k.scene('a', 0, 90, (s) => s.fill(fill));
</script>"""


@pytest.mark.slow
def test_an_effect_is_mixed_where_the_edit_puts_it(tmp_path: Path) -> None:
    folder = tmp_path / "hit"
    folder.mkdir()
    (folder / "edit.html").write_text(IMPACT_PAGE, encoding="utf-8")
    done = api.export(str(folder))
    ffmpeg = which("ffmpeg")
    assert ffmpeg is not None
    pcm = run_bytes([ffmpeg, "-v", "error", "-i", done.path, "-ac", "1", "-ar", "48000",
                     "-f", "s16le", "-"])  # fmt: skip
    audio = np.abs(np.frombuffer(pcm, "<i2").astype(np.float64)) / 32768
    onset = int(np.argmax(audio > 0.05)) / 48_000
    # Frame 30 at 60 fps = 0.500 s. AAC priming is trimmed by the mux; 2 ms of slack.
    assert onset == pytest.approx(0.5, abs=0.002), onset
    assert audio[: int(0.49 * 48_000)].max() < 0.01, "silence before it"
    # Two effects on one frame sum past the ceiling; the mix's limiter holds -1.5 dBFS (and the
    # AAC file's peak stays under -1 dBFS: 0.891).
    assert 0.78 < audio.max() <= 0.891, audio.max()
    # The preview plays the very same WAV through the edit's media route.
    with project.hosted(folder / "edit.html") as server:
        url = server.url(
            "__kinetix/media?src=" + urllib.parse.quote("sfx:impact?seconds=0.8&seed=2")
        )
        with urllib.request.urlopen(url, timeout=30) as reply:
            assert reply.read() == sfx.path("sfx:impact?seconds=0.8&seed=2", Path()).read_bytes()
