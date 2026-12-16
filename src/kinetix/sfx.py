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
  click   a switch or a mouse button: down, then the softer up.
  pop     a bubble or a cork: a tiny note that jumps up. Things appearing.
  bonk    a knock on a hollow block of wood: comedy hits, a head on a beam.
  chirp   a small bird: three quick whistled notes.
  squelch something wet: a mouth-like filter opening and closing on slime.
  horn    a car's two-note horn, held for the length.
  powerup, powerdown  a machine starting (a climbing whirr that locks on its top note) or
          dying (it slides down, slows and stops).
"""

from __future__ import annotations

import functools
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
SFX_VERSION = 3  # part of the cache key: bump when any synthesis changes
# -2 dBFS: under the mix's limiter (export.LIMIT, -1.5 dBFS), so one sound alone passes it
# untouched; the mix never normalises (amix normalize=0).
PEAK = 0.79
FRAME = 2048  # spectral shaping window (43 ms): band sweeps stay smooth at 75 % overlap
HOP = FRAME // 4
SCHEME = "sfx:"
NAME = re.compile(r"sfx:([a-z]+)(?:\?(.*))?$")
FIX = (
    "e.g. sfx:riser?seconds=2&seed=3 "
    "(kinds: impact, sub, riser, whoosh, glitch, reverse, braam, shing, click, pop, bonk, "
    "chirp, squelch, horn, powerup, powerdown)"
)


@dataclass(frozen=True, slots=True)
class Spec:
    kind: str
    seconds: float
    seed: int


def parse(name: str, folder: Path = Path()) -> Spec:
    """'sfx:riser?seconds=2&seed=3' -> Spec. Unknown kinds and values fail with the grammar.
    A `music:` cue answers with its mood and length, a `score:` file (in `folder`) with its own."""
    if name.startswith("music:"):
        from kinetix import music

        cue = music.parse(name)
        return Spec(f"music {cue.mood}", cue.seconds, cue.seed)
    if name.startswith("score:"):
        from kinetix import score

        file = folder / name.removeprefix("score:")
        return Spec(f"score {file.stem}", score.read(file).seconds, 0)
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
    """A synthesised sound: an `sfx:` effect, a `music:` cue (kinetix.music) or a `score:` file
    (kinetix.score)."""
    return name.startswith((SCHEME, "music:", "score:"))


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


def _lowpass(x: np.ndarray, hz: float) -> np.ndarray:
    """A gentle static low-pass (2nd-order-like roll-off) by one FFT of the last axis."""
    n = x.shape[-1]
    f = np.fft.rfftfreq(n, 1 / RATE)
    return np.fft.irfft(np.fft.rfft(x) / (1 + (f / hz) ** 4) ** 0.5, n=n)


def _unit(x: np.ndarray) -> np.ndarray:
    return x / max(float(np.abs(x).max()), 1e-9)


def reverb(dry: np.ndarray, seconds: float, hz: float = 5000.0, seed: int = 7) -> np.ndarray:
    """The wet signal of (2, n) `dry` in a room: convolution with two different decaying noises
    (one per ear: that is what makes it wide), 12 ms after the direct sound. Walls eat treble,
    so the tail above `hz` dies four times sooner. `seconds` = time to fall 60 dB."""
    rng = np.random.default_rng(seed)  # the room is fixed: a seed varies the sound, not the hall
    t = np.arange(round(seconds * RATE)) / RATE
    noise = rng.standard_normal((2, t.size))
    dark = _lowpass(noise, hz)
    decay = 6.9 / seconds
    room = dark * np.exp(-decay * t) + (noise - dark) * np.exp(-4 * decay * t)
    room = np.concatenate([np.zeros((2, round(0.012 * RATE))), room], axis=1)
    room /= np.sqrt((room**2).sum(axis=1, keepdims=True))  # unit energy: wet is as loud as dry
    room = room.astype(dry.dtype)  # a float32 mix is convolved at float32 speed
    n = dry.shape[1]
    size = 1 << math.ceil(math.log2(n + room.shape[1]))
    return np.fft.irfft(np.fft.rfft(dry, size) * np.fft.rfft(room, size), n=size)[:, :n]


def _noise(rng: np.random.Generator, n: int, hz: float, octaves: float) -> np.ndarray:
    """(2, n) noise round `hz`, different in each ear, peak 1."""
    return np.stack([_unit(_band(rng.standard_normal(n), np.full(n, hz), np.full(n, octaves)))
                     for _ in range(2)])  # fmt: skip


def _impact(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    # Transient, body, weight, room: what a recorded hit has and a lone falling sine has not.
    n = len(t)
    click = _noise(rng, n, 4500.0, 1.2) * np.exp(-t / 0.006)
    crack = _noise(rng, n, 1500.0, 1.0) * np.exp(-t / 0.03)
    knock = np.sin(_sweep(210, 62, t, 0.12 * seconds)) * np.exp(-t / (0.07 * seconds))
    weight = np.sin(_sweep(95, 36, t, 0.4 * seconds)) * np.exp(-t / (0.2 * seconds))
    rubble = _noise(rng, n, 260.0, 1.1) * np.exp(-t / (0.13 * seconds))
    dry = 0.55 * click + 0.6 * crack + 0.6 * knock + 0.95 * weight + 0.45 * rubble
    dry = np.tanh(1.7 * dry)
    return dry + 0.3 * reverb(dry, 0.7 * seconds, 2500.0) * np.exp(-t / (0.35 * seconds))


def _sub(t: np.ndarray, seconds: float, _rng: np.random.Generator) -> np.ndarray:
    attack = np.clip(t / 0.006, 0, 1)
    phase = _sweep(80, 28, t, seconds)
    # The 2nd and 3rd harmonics are what a phone plays of a 40 Hz note.
    tone = np.sin(phase) + 0.22 * np.sin(2 * phase) + 0.12 * np.sin(3 * phase)
    mono = np.tanh(1.8 * tone * attack * np.exp(-t / (seconds / 3)))
    return np.stack([mono, mono])


def _riser(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    p = t / seconds
    centre = 300 * (7000 / 300) ** p
    width = 1.6 - 0.9 * p  # the band narrows as it climbs: it reads as tension
    sides = []
    for detune in (0.994, 1.006):
        air = _unit(_band(rng.standard_normal(len(t)), centre, width))
        # A fifth of saws sliding up two octaves, its pulse speeding up from 2 to 16 a second.
        tone = sum(_saw(_sweep(f * detune, 4 * f * detune, t, seconds), 8) for f in (110.0, 165.0))
        pulse = 0.65 + 0.35 * np.cos(_sweep(2.0, 16.0, t, seconds))
        sides.append(air + 0.16 * tone * pulse)
    dry = np.stack(sides) * p**2.2
    wet = reverb(dry, 1.2, 7000.0)
    return (dry + 0.35 * wet) * np.clip((seconds - t) / 0.004, 0, 1)  # its end has no click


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


def _thump(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    """A dry one-ear hit: what `reverse` turns round (its own tail is the room)."""
    thump = np.sin(_sweep(110, 42, t, 0.25 * seconds)) * np.exp(-t / (0.22 * seconds))
    crack = rng.standard_normal(len(t)) * np.exp(-t / 0.018)
    crack = _band(crack, np.full(len(t), 3500.0), np.full(len(t), 1.4))
    body = _band(rng.standard_normal(len(t)), np.full(len(t), 220.0), np.full(len(t), 1.0))
    body *= np.exp(-t / (0.12 * seconds))
    return (
        0.9 * thump
        + 0.8 * crack / (np.abs(crack).max() + 1e-9)
        + 0.5 * body / (np.abs(body).max() + 1e-9)
    )


def _reverse(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    # A hit with a long noise tail, then time-reversed: the tail becomes the swell.
    tail = _band(rng.standard_normal(len(t)), np.full(len(t), 2500.0), np.full(len(t), 1.8))
    tail *= np.exp(-t / (0.35 * seconds))
    hit = _thump(t, min(seconds, 1.0), rng)
    mono = 0.7 * tail / (np.abs(tail).max() + 1e-9) + 0.6 * hit / (np.abs(hit).max() + 1e-9)
    mono = mono[::-1] * (t / seconds) ** 1.5  # from silence: a swell, not a reversed click
    return np.stack([mono, _delayed(mono, 240)])  # 5 ms apart: wide, not phasey in mono


def _delayed(x: np.ndarray, samples: int) -> np.ndarray:
    """x later by `samples`, silence in front (np.roll would wrap the end to the start)."""
    return np.concatenate([np.zeros(samples), x[: len(x) - samples]])


def _metal(t: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """(2, n) undamped cymbal metal, peak 1: 24 inharmonic partials a side under bright noise."""
    sides = []
    for _ in range(2):
        freqs = 900 * 2 ** (rng.random(24) * 3.6)
        ring = sum(np.sin(2 * math.pi * f * t + rng.random() * 6.28) for f in freqs)
        noise = _band(rng.standard_normal(len(t)), np.full(len(t), 7000.0), np.full(len(t), 0.9))
        sides.append(_unit(_unit(ring) + 1.2 * _unit(noise)))
    return np.stack(sides)


SAW_STEPS = 1 << 16  # table entries a period: nearest-entry error is under -90 dB


@functools.lru_cache(maxsize=32)
def _saw_period(harmonics: int) -> np.ndarray:
    cycle = 2 * math.pi * np.arange(SAW_STEPS) / SAW_STEPS
    return sum(np.sin(k * cycle) / k for k in range(1, harmonics + 1))


def _saw(phase: np.ndarray, harmonics: int) -> np.ndarray:
    """Band-limited sawtooth from its first harmonics (no aliasing at 48 kHz), read from one
    stored period: a section of nine saws costs nine lookups, not two hundred sines."""
    steps = (phase * (SAW_STEPS / (2 * math.pi))).astype(np.int64) & (SAW_STEPS - 1)
    return _saw_period(harmonics)[steps]


def _braam(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    blare = np.exp(-t / (0.22 * seconds)) * np.clip(t / 0.09, 0, 1)
    decay = np.clip(t / 0.03, 0, 1) * np.exp(-t / (0.45 * seconds))
    sides = []
    for side in (-1, 1):  # three players a side, each a little off: a section, not an organ
        dark = bright = np.zeros(len(t))
        for f, gain in ((55.0, 1.0), (82.5, 0.45), (110.0, 0.7)):
            for cents in (-7.0, 3.0, 9.0):
                phase = 2 * math.pi * f * 2 ** (side * cents / 1200) * t + rng.random() * 6.28
                dark = dark + gain * _saw(phase, 4)
                bright = bright + gain * _saw(phase, 22)
        # Brass opens as it is blown: the upper harmonics come and go with the attack.
        sides.append(np.tanh(0.55 * (dark * (1 - 0.7 * blare) + bright * 0.7 * blare)))
    low = np.tanh(2 * np.sin(2 * math.pi * 41.2 * t))
    dry = (np.stack(sides) + 0.35 * low) * decay
    return dry + 0.35 * reverb(dry, seconds, 2500.0)


def _shing(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    n = len(t)
    scrape_s = min(0.16, 0.4 * seconds)
    centre = 8500 * (3200 / 8500) ** np.clip(t / scrape_s, 0, 1)
    sides = []
    for _ in range(2):
        scrape = _unit(_band(rng.standard_normal(n), centre, np.full(n, 0.5)))
        scrape *= np.exp(-t / (0.5 * scrape_s))
        ring = np.zeros(n)
        for f in 2100 * 2 ** (np.arange(11) * 0.19):  # a blade's crowded upper modes
            # each mode is two a few Hz apart (the shimmer), and the high ones die first
            beat = 1 + 0.5 * np.sin(2 * math.pi * rng.uniform(3, 9) * t + rng.random() * 6.28)
            off = rng.uniform(0.997, 1.003)
            ring += np.sin(2 * math.pi * f * off * t) * beat * np.exp(-t * f / 1400 / seconds)
        sides.append(0.8 * scrape + 0.6 * _unit(ring) * np.clip(t / 0.01, 0, 1))
    dry = np.stack(sides)
    return dry + 0.3 * reverb(dry, 0.9 * seconds, 9000.0)


def _click(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    out = np.zeros((2, len(t)))
    # A button is a spring: the press is lower and louder than the release.
    for at, hz, level in ((0.0, 2300.0, 1.0), (0.55 * seconds, 3400.0, 0.45)):
        u = np.maximum(t - at, 0)
        snap = _noise(rng, len(t), 1.6 * hz, 0.8) * np.exp(-u / 0.0012)
        body = np.sin(2 * math.pi * hz * u) * np.exp(-u / 0.003)
        knock = np.sin(2 * math.pi * 420 * u) * np.exp(-u / 0.006)
        out += (t >= at) * level * (0.8 * snap + 0.5 * body + 0.4 * knock)
    return out


def _pop(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    rise = 1 - np.exp(-t / 0.018)
    phase = 2 * math.pi * np.cumsum(330 + 620 * rise) / RATE  # a bubble's note climbs as it opens
    body = np.sin(phase) + 0.25 * np.sin(2 * phase)
    lips = _noise(rng, len(t), 1800.0, 1.0) * np.exp(-t / 0.002)
    dry = body * np.clip(t / 0.0015, 0, 1) * np.exp(-t / (0.2 * seconds)) + 0.35 * lips
    return dry + 0.12 * reverb(dry, 0.25, 5000.0)


def _bonk(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    dry = np.zeros((2, len(t)))
    drop = 1 + 0.12 * np.exp(-t / 0.012)  # struck wood starts a little sharp
    for ratio, level, ring in ((1.0, 1.0, 0.16), (2.72, 0.5, 0.07), (5.1, 0.25, 0.03)):
        phase = 2 * math.pi * np.cumsum(310 * ratio * drop) / RATE
        dry += level * np.sin(phase) * np.exp(-t / (ring * seconds / 0.5))
    dry += 0.5 * _noise(rng, len(t), 2200.0, 1.0) * np.exp(-t / 0.003)
    dry = np.tanh(1.4 * dry)
    return dry + 0.18 * reverb(dry, 0.4, 3500.0)


def _chirp(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    mono = np.zeros(len(t))
    for k in range(3):
        u = (t - k * seconds * 0.3) / (seconds * 0.2)  # 0..1 inside this note
        hz = 3100 * rng.uniform(0.92, 1.12) * (1 + 0.45 * np.sin(math.pi * np.clip(u, 0, 1)) ** 2)
        trill = 1 + 0.02 * np.sin(2 * math.pi * 55 * t)
        note = np.sin(2 * math.pi * np.cumsum(hz * trill) / RATE)
        mono += note * np.sin(math.pi * np.clip(u, 0, 1)) ** 1.5 * (0.7, 0.85, 1.0)[k]
    dry = np.stack([mono, 0.8 * mono])
    return dry + 0.2 * reverb(dry, 0.9, 7000.0)  # a bird is always out in the open


def _squelch(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    p = t / seconds
    mouth = 350 * 6.0 ** (np.sin(math.pi * p) ** 2 * (0.75 + 0.25 * np.sin(2 * math.pi * 13 * t)))
    slime = _unit(_band(rng.standard_normal(len(t)), mouth, np.full(len(t), 0.22)))
    # Wet is many tiny bubbles bursting, not one hiss: a rough, random gate.
    beads = np.repeat(rng.random(math.ceil(len(t) / 240)) ** 2, 240)[: len(t)]
    beads = np.convolve(beads, np.hanning(480) / 240, "same")
    gulp = np.sin(2 * math.pi * np.cumsum(90 + 0.12 * mouth) / RATE)
    mono = (slime * (0.25 + beads) + 0.45 * gulp) * np.sin(math.pi * p) ** 0.7
    return np.stack([mono, _delayed(mono, 120)])


def _horn(t: np.ndarray, seconds: float, rng: np.random.Generator) -> np.ndarray:
    blow = np.clip(t / 0.03, 0, 1) * np.clip((seconds - t) / 0.05, 0, 1)
    sides = []
    for side in (-1, 1):
        # Two steel diaphragms a major third apart, each rattling: the beating is the car.
        reeds = sum(_saw(2 * math.pi * f * (1 + 0.0015 * side) * t + side, 20)
                    for f in (349.0, 440.0, 441.7))  # fmt: skip
        sides.append(np.tanh(0.9 * reeds) * blow)
    dry = np.stack(sides)
    dry -= _lowpass(dry, 300.0)  # a small trumpet has no low end
    return dry + 0.2 * reverb(dry, 0.5, 4000.0) * np.clip((seconds - t) / 0.05, 0, 1)


def _power(t: np.ndarray, seconds: float, up: bool) -> np.ndarray:
    p = np.clip(t / (0.75 * seconds), 0, 1) if up else t / seconds
    # A motor spins up fast then settles; dying, it holds on and then falls away.
    speed = 1 - (1 - p) ** 2.2 if up else 1 - p**1.6
    hz = 70 * 12.0**speed
    phase = 2 * math.pi * np.cumsum(hz) / RATE
    whirr = np.stack([_saw(phase * d, 10) for d in (0.997, 1.003)])
    whine = 0.35 * np.sin(4 * phase) + 0.2 * np.sin(6.01 * phase)
    turns = 0.75 + 0.25 * np.sin(phase / 16)  # one bump a turn of the rotor
    dry = (whirr * 0.6 + whine) * turns * (0.25 + 0.75 * speed)
    if up:
        locked = np.maximum(t - 0.75 * seconds, 0)
        dry += 0.5 * np.sin(2 * math.pi * 1680 * t) * (locked > 0) * np.exp(-locked / 0.12)
        dry *= np.clip((seconds - t) / (0.2 * seconds), 0, 1)
    dry = _lowpass(dry, 6500.0)
    return dry + 0.2 * reverb(dry, 0.8, 5000.0)


def _powerup(t: np.ndarray, seconds: float, _rng: np.random.Generator) -> np.ndarray:
    return _power(t, seconds, True)


def _powerdown(t: np.ndarray, seconds: float, _rng: np.random.Generator) -> np.ndarray:
    return _power(t, seconds, False)


KINDS: dict[str, Callable[[np.ndarray, float, np.random.Generator], np.ndarray]] = {
    "impact": _impact,
    "sub": _sub,
    "riser": _riser,
    "whoosh": _whoosh,
    "glitch": _glitch,
    "reverse": _reverse,
    "braam": _braam,
    "shing": _shing,
    "click": _click,
    "pop": _pop,
    "bonk": _bonk,
    "chirp": _chirp,
    "squelch": _squelch,
    "horn": _horn,
    "powerup": _powerup,
    "powerdown": _powerdown,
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
    "click": "0.12",
    "pop": "0.2",
    "bonk": "0.5",
    "chirp": "0.6",
    "squelch": "0.45",
    "horn": "0.8",
    "powerup": "1.2",
    "powerdown": "1.4",
}


def synth(spec: Spec) -> np.ndarray:
    """(2, samples) float64 in -PEAK..PEAK. Deterministic: seeded generator, no clocks."""
    t = np.arange(round(spec.seconds * RATE)) / RATE
    rng = np.random.default_rng([2, spec.seed, sum(map(ord, spec.kind))])
    audio = KINDS[spec.kind](t, spec.seconds, rng)  # 2: a kind left alone keeps its bytes
    # 2 ms fades: no click at either end, whatever the kind did.
    edge = np.minimum(1.0, np.minimum(t, spec.seconds - t) / 0.002)
    audio = audio * edge
    return audio * (PEAK / max(float(np.abs(audio).max()), 1e-9))


def write_wav(out: Path, audio: np.ndarray) -> None:
    """(2, n) floats in -1..1 as the 16-bit 48 kHz stereo WAV at `out`, whole or not at all."""
    pcm = np.round(audio.T * 32767).astype("<i2")
    with cache.atomic_output(out) as tmp, wave.open(str(tmp), "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(pcm.tobytes())


def path(name: str, folder: Path = Path()) -> Path:
    """The cached WAV for an effect, a `music:` cue or a `score:` file (relative to `folder`,
    the edit's), synthesised on first use."""
    if name.startswith("music:"):
        from kinetix import music

        return music.path(name)
    if name.startswith("score:"):
        from kinetix import score

        return score.path(folder / name.removeprefix("score:"))
    spec = parse(name)
    out = cache.entry(
        "sfx", cache.key_of("sfx", SFX_VERSION, spec.kind, spec.seconds, spec.seed), ".wav"
    )
    if out.is_file():
        return out
    write_wav(out, synth(spec))
    return out
