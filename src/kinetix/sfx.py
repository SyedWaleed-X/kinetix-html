"""Sound effects synthesised offline (C2): no network, no licences, the same bytes every time.

An edit names an effect as an audio source, `sfx:<kind>?seconds=<s>&seed=<n>`, wherever it
would name a file: `k.audio('sfx:riser?seconds=2&seed=3', { at, gain })`, or a draft's
`sfx` list in timeline.json. The preview fetches it through /__kinetix/media and the export
mixes it like any file: both resolve it here, to a WAV synthesised once and cached by its
name. Changing a value is a new name, so patches need no files.

Kinds (48 kHz stereo, peak ~-1 dBFS; set the level with the track's gain):
  impact  a hit: a pitched-down thump, a noise crack, a short body. Put it ON the beat.
  sub     a sub drop: a sine falling 80 -> 28 Hz with a little saturation (so small
          speakers hear it). On a drop.
  riser   noise swept up through a narrowing band plus a rising tone, growing to its END:
          place it to END on the drop (k.audio's `at` is FRAMES: drop - seconds * fps).
  whoosh  band-swept noise panned left to right, loudest in its middle: centre it on a
          whip or a fast move.
  glitch  stuttering grains, bit-crushed: a few frames of digital break-up.
  reverse a hit and its ringing tail played backwards: swells into its END, so place it to
          end on the hit (at = hit frame - seconds * fps), like a riser but shorter and percussive.
  braam   a trailer brass stab: detuned saws an octave apart at 55 Hz, low-passed, with a
          slow swell of grit. On the biggest hits and title slams.
  shing   a blade drawn and ringing: a downward scrape into inharmonic metal partials
          (2-7 kHz) that decay over the length. On a sword move or a type slam.
"""

from __future__ import annotations

import math
import re
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl

import numpy as np

from kinetix import cache
from kinetix.errors import KinetixError

RATE = 48_000
SFX_VERSION = 2  # part of the cache key: bump when any synthesis changes
# -2 dBFS: under the mix's limiter (export.LIMIT, -1.5 dBFS), so one sound alone passes it
# untouched; the mix never normalises (amix normalize=0).
PEAK = 0.79
FRAME = 2048  # spectral shaping window (43 ms): band sweeps stay smooth at 75 % overlap
HOP = FRAME // 4
SCHEME = "sfx:"
NAME = re.compile(r"sfx:([a-z]+)(?:\?(.*))?$")
FIX = (
    "e.g. sfx:riser?seconds=2&seed=3 "
    "(kinds: impact, sub, riser, whoosh, glitch, reverse, braam, shing)"
)


@dataclass(frozen=True, slots=True)
class Spec:
    kind: str
    seconds: float
    seed: int


def parse(name: str) -> Spec:
    """'sfx:riser?seconds=2&seed=3' -> Spec. Unknown kinds and values fail with the grammar.
    A `music:` cue answers with its mood and length."""
    if name.startswith("music:"):
        from kinetix import music

        cue = music.parse(name)
        return Spec(f"music {cue.mood}", cue.seconds, cue.seed)
    found = NAME.match(name.strip())
    if not found or found.group(1) not in KINDS:
        raise KinetixError(f"unknown sound effect {name!r}", fix=FIX)
    values = dict(parse_qsl(found.group(2) or "", keep_blank_values=True))
    extra = set(values) - {"seconds", "seed"}
    if extra:
        raise KinetixError(f"{name}: unknown value {sorted(extra)[0]!r}", fix=FIX)
    try:
        seconds = float(values.get("seconds", DEFAULT_SECONDS[found.group(1)]))
        seed = int(values.get("seed", "0"))
    except ValueError as exc:
        raise KinetixError(f"{name}: seconds must be a number, seed an integer", fix=FIX) from exc
    if not 0.05 <= seconds <= 10:
        raise KinetixError(f"{name}: seconds {seconds} is outside 0.05..10", fix=FIX)
    return Spec(found.group(1), seconds, seed)


def is_sfx(name: str) -> bool:
    """A synthesised sound: an `sfx:` effect or a `music:` cue (kinetix.music)."""
    return name.startswith((SCHEME, "music:"))


def _band(noise: np.ndarray, centre_hz: np.ndarray, width: np.ndarray) -> np.ndarray:
    """Noise shaped by a moving Gaussian band (centre, width in octaves, per output sample),
    by overlap-add of Hann-windowed FFT frames: one FFT per 11 ms hop, vectorised."""
    n = len(noise)
    pad = np.concatenate([np.zeros(FRAME), noise, np.zeros(FRAME)])
    starts = np.arange(0, len(pad) - FRAME, HOP)
    window = np.hanning(FRAME)
    frames = np.lib.stride_tricks.sliding_window_view(pad, FRAME)[starts] * window
    spectra = np.fft.rfft(frames, axis=1)
    freqs = np.fft.rfftfreq(FRAME, 1 / RATE)
    at = np.clip(starts + FRAME // 2 - FRAME, 0, n - 1)
    octaves = np.log2(np.maximum(freqs, 1.0)[None, :] / centre_hz[at][:, None])
    gains = np.exp(-0.5 * (octaves / width[at][:, None]) ** 2)
    shaped = np.fft.irfft(spectra * gains, n=FRAME, axis=1) * window
    out = np.zeros(len(pad))
    for start, frame in zip(starts, shaped, strict=True):
        out[start : start + FRAME] += frame
    # Hann^2 at 75 % overlap sums to 1.5: divide it back out.
    return out[FRAME : FRAME + n] / 1.5


def _sweep(start_hz: float, end_hz: float, t: np.ndarray, seconds: float) -> np.ndarray:
    """Phase of a sine gliding exponentially from start_hz to end_hz over `seconds`."""
    k = math.log(end_hz / start_hz) / seconds
    return 2 * math.pi * start_hz * (np.exp(k * t) - 1) / k


def _impact(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    thump = np.sin(_sweep(110, 42, t, 0.25 * seconds)) * np.exp(-t / (0.22 * seconds))
    crack = rng.standard_normal(len(t)) * np.exp(-t / 0.018)
    crack = _band(crack, np.full(len(t), 3500.0), np.full(len(t), 1.4))
    body = _band(rng.standard_normal(len(t)), np.full(len(t), 220.0), np.full(len(t), 1.0))
    body *= np.exp(-t / (0.12 * seconds))
    mono = (
        0.9 * thump
        + 0.8 * crack / (np.abs(crack).max() + 1e-9)
        + 0.5 * body / (np.abs(body).max() + 1e-9)
    )
    return np.stack([mono, mono])


def _sub(t: np.ndarray, seconds: float, _rng: np.random.Generator) -> np.ndarray:
    attack = np.clip(t / 0.006, 0, 1)
    mono = np.tanh(1.8 * np.sin(_sweep(80, 28, t, seconds)) * attack * np.exp(-t / (seconds / 3)))
    return np.stack([mono, mono])


def _riser(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    p = t / seconds
    centre = 300 * (6000 / 300) ** p
    width = 1.6 - 1.1 * p  # the band narrows as it climbs: it reads as tension
    sides = [_band(rng.standard_normal(len(t)), centre, width) for _ in range(2)]
    tone = 0.25 * np.sin(_sweep(180, 720, t, seconds))
    grow = p**2.2
    fade = np.clip((seconds - t) / 0.004, 0, 1)  # lands on its end without a click
    return np.stack([(s / (np.abs(s).max() + 1e-9) + tone) * grow * fade for s in sides])


def _whoosh(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    p = t / seconds
    centre = 600 * (3.2 ** np.sin(math.pi * p))  # up and back down: the pass-by
    noise = _band(rng.standard_normal(len(t)), centre, np.full(len(t), 0.7))
    noise /= np.abs(noise).max() + 1e-9
    level = np.exp(-0.5 * ((p - 0.5) / 0.17) ** 2)
    pan = np.clip(p, 0, 1)  # left to right, equal power
    return np.stack(
        [noise * level * np.cos(pan * math.pi / 2), noise * level * np.sin(pan * math.pi / 2)]
    )


def _glitch(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    grain = max(1, int(RATE * 0.03))  # 30 ms grains
    count = math.ceil(len(t) / grain)
    tones = rng.choice([220.0, 440.0, 880.0, 1760.0, 0.0], size=count)
    held = rng.random(count) < 0.4  # some grains repeat the one before: the stutter
    for k in range(1, count):
        if held[k]:
            tones[k] = tones[k - 1]
    freq = np.repeat(tones, grain)[: len(t)]
    phase = 2 * math.pi * np.cumsum(freq) / RATE
    square = np.sign(np.sin(phase)) * (freq > 0)
    noise = rng.standard_normal(len(t)) * np.repeat(rng.random(count) < 0.3, grain)[: len(t)]
    mono = np.round((0.6 * square + 0.4 * noise) * 6) / 6  # crushed to a few levels
    gate = np.repeat(rng.random(count) < 0.85, grain)[: len(t)]
    return np.stack([mono * gate, np.roll(mono * gate, grain // 3)])


def _reverse(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    # A hit with a long noise tail, then time-reversed: the tail becomes the swell.
    tail = _band(rng.standard_normal(len(t)), np.full(len(t), 2500.0), np.full(len(t), 1.8))
    tail *= np.exp(-t / (0.35 * seconds))
    hit = _impact(t, min(seconds, 1.0), rng)[0]
    mono = 0.7 * tail / (np.abs(tail).max() + 1e-9) + 0.6 * hit / (np.abs(hit).max() + 1e-9)
    mono = mono[::-1] * (t / seconds) ** 1.5  # from silence: a swell, not a reversed click
    return np.stack([mono, _delayed(mono, 240)])  # 5 ms apart: wide, not phasey in mono


def _delayed(x: np.ndarray, samples: int) -> np.ndarray:
    """x later by `samples`, silence in front (np.roll would wrap the end to the start)."""
    return np.concatenate([np.zeros(samples), x[: len(x) - samples]])


def _saw(phase: np.ndarray, harmonics: int) -> np.ndarray:
    """Band-limited sawtooth from its first harmonics (no aliasing at 48 kHz)."""
    return sum(np.sin(k * phase) / k for k in range(1, harmonics + 1))


def _braam(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    attack = np.clip(t / 0.04, 0, 1)
    decay = np.exp(-t / (0.45 * seconds))
    sides = []
    for detune in (0.993, 1.007):  # one per channel: the width of a brass section
        tone = sum(
            _saw(2 * math.pi * f * detune * t, 12) * g for f, g in ((55.0, 1.0), (110.0, 0.6))
        )
        grit = _band(rng.standard_normal(len(t)), np.full(len(t), 400.0), np.full(len(t), 0.8))
        grit *= np.clip(t / (0.5 * seconds), 0, 1) * 0.15 / (np.abs(grit).max() + 1e-9)
        sides.append(np.tanh(1.6 * (tone / 2.2 + grit)) * attack * decay)
    return np.stack(sides)


def _shing(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    scrape_s = min(0.16, 0.4 * seconds)
    centre = 8000 * (3000 / 8000) ** np.clip(t / scrape_s, 0, 1)
    scrape = _band(rng.standard_normal(len(t)), centre, np.full(len(t), 0.5))
    scrape *= np.exp(-t / (0.5 * scrape_s)) / (np.abs(scrape).max() + 1e-9)
    ring = sum(
        np.sin(2 * math.pi * f * t + rng.random() * 6.28) * np.exp(-t / (d * seconds))
        for f, d in ((2430.0, 0.5), (3710.0, 0.36), (5120.0, 0.26), (6880.0, 0.18))
    )
    mono = 0.7 * scrape + 0.45 * ring * np.clip(t / 0.01, 0, 1)
    return np.stack([mono, _delayed(mono, 96)])


KINDS: dict[str, Callable[[np.ndarray, float, np.random.Generator], np.ndarray]] = {
    "impact": _impact,
    "sub": _sub,
    "riser": _riser,
    "whoosh": _whoosh,
    "glitch": _glitch,
    "reverse": _reverse,
    "braam": _braam,
    "shing": _shing,
}
DEFAULT_SECONDS = {
    "impact": "1.2",
    "sub": "2.5",
    "riser": "2",
    "whoosh": "0.8",
    "glitch": "0.4",
    "reverse": "1",
    "braam": "2.5",
    "shing": "1.5",
}


def synth(spec: Spec) -> np.ndarray:
    """(2, samples) float64 in -PEAK..PEAK. Deterministic: seeded generator, no clocks."""
    t = np.arange(round(spec.seconds * RATE)) / RATE
    rng = np.random.default_rng([SFX_VERSION, spec.seed, sum(map(ord, spec.kind))])
    audio = KINDS[spec.kind](t, spec.seconds, rng)
    # 2 ms fades: no click at either end, whatever the kind did.
    edge = np.minimum(1.0, np.minimum(t, spec.seconds - t) / 0.002)
    audio = audio * edge
    return audio * (PEAK / max(float(np.abs(audio).max()), 1e-9))


def path(name: str) -> Path:
    """The cached WAV for an effect (or `music:` cue) name, synthesised on first use."""
    if name.startswith("music:"):
        from kinetix import music

        return music.path(name)
    spec = parse(name)
    out = cache.entry(
        "sfx", cache.key_of("sfx", SFX_VERSION, spec.kind, spec.seconds, spec.seed), ".wav"
    )
    if out.is_file():
        return out
    pcm = np.round(synth(spec).T * 32767).astype("<i2")
    with cache.atomic_output(out) as tmp, wave.open(str(tmp), "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(pcm.tobytes())
    return out
