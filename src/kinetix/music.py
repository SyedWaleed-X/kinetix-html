"""Music synthesised offline: a whole cue from a name, for edits made from nothing (a stickman
short, an explainer, a brand piece with no licensed track). No network, no licence, the same
bytes every time, cached by name like `sfx:` effects, and usable wherever a file is:

    k.audio('music:dark?bpm=140&bars=16&drop=8&seed=2', { at: 0, gain: 0.8 })

Moods: dark (minor, i-VI-III-VII), epic (minor, i-VI-VII-i, brass hits), bright (major,
I-V-vi-IV), drive (four on the floor, minor), chill (minor sevenths, no drop, soft).
Structure (4/4): intro until `drop - 4` bars (pads, hats), a 4-bar build (arp, snare roll, a
riser landing on the drop), the drop at bar `drop` (full kit, sidechained bass, a sub hit and
a crash), the last 2 bars thin out. **The beats are exact:** beat i is at i * 60 / bpm seconds
and the drop at drop * 4 beats, so an edit cuts on them without tracking anything.
"""

from __future__ import annotations

import math
import re
import wave
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl

import numpy as np

from kinetix import cache, sfx
from kinetix.errors import KinetixError

MUSIC_VERSION = 6  # part of the cache key: bump when any synthesis changes
SCHEME = "music:"
NAME = re.compile(r"music:([a-z]+)(?:\?(.*))?$")
RATE = sfx.RATE
FIX = "e.g. music:dark?bpm=140&bars=16&drop=8&seed=2 (moods: dark, epic, bright, drive, chill)"

# mood -> (default bpm, scale degrees of the 4 chords (semitones from the key), minor?, kit)
MOODS: dict[str, tuple[int, list[int], bool, str]] = {
    "dark": (140, [0, 8, 3, 10], True, "half"),
    "epic": (100, [0, 8, 10, 0], True, "half"),
    "bright": (118, [0, 7, 9, 5], False, "pop"),
    "drive": (124, [0, 8, 3, 10], True, "four"),
    "chill": (84, [0, 5, 8, 3], True, "lofi"),
}
KEYS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


@dataclass(frozen=True, slots=True)
class Cue:
    mood: str
    bpm: float
    bars: int
    drop: int
    seed: int
    key: int  # semitones above C

    @property
    def seconds(self) -> float:
        return self.bars * 4 * 60.0 / self.bpm


def is_music(name: str) -> bool:
    return name.startswith(SCHEME)


def parse(name: str) -> Cue:
    found = NAME.match(name.strip())
    if not found or found.group(1) not in MOODS:
        raise KinetixError(f"unknown music {name!r}", fix=FIX)
    mood = found.group(1)
    values = dict(parse_qsl(found.group(2) or "", keep_blank_values=True))
    extra = set(values) - {"bpm", "bars", "drop", "seed", "key"}
    if extra:
        raise KinetixError(f"{name}: unknown value {sorted(extra)[0]!r}", fix=FIX)
    try:
        bpm = float(values.get("bpm", MOODS[mood][0]))
        bars = int(values.get("bars", "16"))
        drop = int(values.get("drop", str(bars // 2)))
        seed = int(values.get("seed", "0"))
    except ValueError as exc:
        raise KinetixError(f"{name}: bpm a number; bars, drop, seed integers", fix=FIX) from exc
    key = values.get("key", "A").upper()
    if key not in KEYS:
        raise KinetixError(f"{name}: key is one of {', '.join(KEYS)}", fix=FIX)
    if not (60 <= bpm <= 180 and 4 <= bars <= 64 and 0 <= drop <= bars):
        raise KinetixError(f"{name}: bpm 60..180, bars 4..64, drop 0..bars", fix=FIX)
    return Cue(
        mood, bpm, bars, 0 if mood == "chill" else drop, seed, KEYS[key]
    )  # chill: no build, no drop


def _hz(semitone: float) -> float:
    return 440.0 * 2 ** ((semitone - 9) / 12)  # semitone 0 = C4 region, 9 = A4


def _env(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n) / RATE
    return np.clip(t / max(attack, 1e-4), 0, 1) * np.exp(-t / decay)


def _lowpass(x: np.ndarray, hz: float) -> np.ndarray:
    """A gentle static low-pass (2nd-order-like roll-off) by one FFT of the whole track."""
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    return np.fft.irfft(spec / (1 + (f / hz) ** 4) ** 0.5, n=len(x))


def _add(track: np.ndarray, sound: np.ndarray, at: float) -> None:
    i = round(at * RATE)
    if i >= track.shape[-1]:
        return
    n = min(sound.shape[-1], track.shape[-1] - i)
    track[..., i : i + n] += sound[..., :n]


def synth(cue: Cue) -> np.ndarray:
    """(2, samples) float64 in -PEAK..PEAK."""
    rng = np.random.default_rng([MUSIC_VERSION, cue.seed, sum(map(ord, cue.mood))])
    _, degrees, minor, kit = MOODS[cue.mood]
    beat = 60.0 / cue.bpm
    n = round(cue.seconds * RATE) + RATE  # one second of tail
    drums, bass, pad, arp, fx = (np.zeros((2, n)) for _ in range(5))
    build = max(cue.drop - 4, 0)
    third = 3 if minor else 4
    # Pre-rendered one-shots.
    kick_n = int(0.45 * RATE)
    tk = np.arange(kick_n) / RATE
    kick = np.sin(2 * math.pi * (45 * tk + (150 - 45) * 0.035 * (1 - np.exp(-tk / 0.035))))
    kick = np.tanh(2.2 * kick * _env(kick_n, 0.001, 0.16))
    snare_n = int(0.3 * RATE)
    snare = sfx._band(rng.standard_normal(snare_n), np.full(snare_n, 2200.0), np.full(snare_n, 1.3))
    snare = snare / (np.abs(snare).max() + 1e-9) * _env(snare_n, 0.001, 0.09)
    snare += (
        0.5 * np.sin(2 * math.pi * 190 * np.arange(snare_n) / RATE) * _env(snare_n, 0.001, 0.05)
    )
    hat_n = int(0.06 * RATE)
    hat = sfx._band(rng.standard_normal(hat_n), np.full(hat_n, 9000.0), np.full(hat_n, 0.7))
    hat = hat / (np.abs(hat).max() + 1e-9) * _env(hat_n, 0.0005, 0.018)
    kicks: list[float] = []
    for bar in range(cue.bars):
        t0 = bar * 4 * beat
        chord = degrees[bar % 4] + cue.key
        in_drop = bar >= cue.drop and cue.mood != "chill"
        in_build = build <= bar < cue.drop
        outro = bar >= cue.bars - 2
        full = in_drop and not outro
        # Drums.
        if kit == "four" and (full or in_build):
            hits = [0, 1, 2, 3]
        elif kit in ("half", "pop") and full:
            hits = [0, 2.5] if kit == "half" else [0, 1.5, 2]
        elif kit == "lofi":
            hits = [0, 2.75]
        else:
            hits = [0] if (in_build or outro or bar == 0) and bar >= build else []
        for b in hits:  # a thinner kick before the drop: the full one is the drop's
            _add(
                drums,
                np.stack([kick, kick]) * (0.9 if full or kit == "lofi" else 0.4),
                t0 + b * beat,
            )
            kicks.append(t0 + b * beat)
        snares = [2] if kit == "half" else [1, 3]
        if full or kit == "lofi":
            for b in snares:
                _add(
                    drums,
                    np.stack([snare, snare]) * (0.55 if kit == "lofi" else 0.75),
                    t0 + b * beat,
                )
        if in_build:  # a roll that doubles every bar into the drop
            per = 2 ** (bar - build + 1)
            for k in range(4 * per):
                _add(
                    drums,
                    np.stack([snare, snare]) * 0.25 * (0.4 + 0.6 * k / (4 * per)),
                    t0 + k * beat / per,
                )
        if not (bar < build and bar < 2):  # hats from bar 2
            step = 0.5 if not full else 0.25
            for k in range(int(4 / step)):
                pan = 0.8 + 0.2 * rng.random()
                vel = (0.18 if k % 2 else 0.28) * (0.6 if kit == "lofi" else 1.0)
                _add(
                    drums,
                    np.stack([hat * vel * pan, hat * vel * (1.8 - pan)]),
                    t0 + k * step * beat,
                )
        # Pad: the chord, detuned per side, slow attack (from bar 0, thinner in the drop).
        root = _hz(chord - 12)
        bar_n = int(4 * beat * RATE)
        tt = np.arange(bar_n) / RATE
        attack = np.clip(tt / (0.6 * beat), 0, 1) * np.clip((4 * beat - tt) / 0.08, 0, 1)
        voicing = [0, third, 7, 10 if cue.mood == "chill" else 12]
        sides = []
        for detune in (0.996, 1.004):
            tone = sum(
                sfx._saw(2 * math.pi * root * 2 ** (v / 12) * detune * tt, 8) for v in voicing
            )
            sides.append(tone * attack * 0.11)
        _add(pad, np.stack(sides), t0)
        # Bass: root eighths in the drop only. The intro and the build keep the low end out,
        # so the drop is where the sub arrives (what a listener, and kinetix's drop finder,
        # hear as the drop); chill keeps a soft held root throughout.
        bass_hz = _hz(
            (chord + 31) % 12 - 31
        )  # every root folded into F1..E2 (44-82 Hz): a continuous sub
        notes = (
            [(k * 0.5, 0.45) for k in range(8)]
            if full
            else ([(0, 3.9)] if cue.mood == "chill" else [])
        )
        for at, length in notes:
            m = int(length * beat * RATE)
            tb = np.arange(m) / RATE
            tone = sfx._saw(2 * math.pi * bass_hz * tb, 6) * _env(
                m, 0.004 if full else 0.3, length * beat * (0.7 if full else 6.0)
            )
            _add(bass, np.stack([tone, tone]) * 0.32, t0 + at * beat)
        # Arp: 16ths over the chord tones in the build and the drop.
        if ((in_build or full) and cue.mood != "chill") or (cue.mood == "chill" and bar % 2):
            order = [0, 7, 12, third + 12, 7, 12, 19, third + 12]
            for k in range(16):
                m = int(0.24 * RATE)
                ta = np.arange(m) / RATE
                f = _hz(chord + order[k % len(order)])
                tone = (
                    np.sin(2 * math.pi * f * ta) + 0.3 * sfx._saw(2 * math.pi * f * ta, 4)
                ) * _env(m, 0.002, 0.07)
                pan = 0.5 + 0.4 * math.sin(k * 0.8)
                _add(arp, np.stack([tone * pan, tone * (1 - pan)]) * 0.09, t0 + k * beat / 4)
    # FX: a riser into the drop, a sub hit and a crash on it, a brass hit for epic.
    if cue.mood != "chill" and cue.drop > 0:
        drop_s = cue.drop * 4 * beat
        rise_s = min(4 * beat, drop_s)
        if rise_s > 0.3:
            rt = np.arange(round(rise_s * RATE)) / RATE
            _add(fx, sfx._riser(rt, rise_s, rng) * 0.22, drop_s - rise_s)
        st = np.arange(round(2.0 * RATE)) / RATE
        _add(fx, sfx._sub(st, 2.0, rng) * 0.55, drop_s)
        _add(fx, sfx._impact(np.arange(round(1.2 * RATE)) / RATE, 1.2, rng) * 0.35, drop_s)
        if cue.mood == "epic":
            for bar in range(cue.drop, cue.bars, 2):
                bt = np.arange(round(2.0 * RATE)) / RATE
                _add(fx, sfx._braam(bt, 2.0, rng) * 0.3, bar * 4 * beat)
    # Sidechain: pads and bass duck under every kick (the pump that makes it breathe).
    duck = np.ones(n)
    for k in kicks:
        i = round(k * RATE)
        m = min(int(0.3 * RATE), n - i)
        if m > 0:
            duck[i : i + m] = np.minimum(
                duck[i : i + m], 1 - 0.65 * np.exp(-np.arange(m) / RATE / 0.09)
            )
    pad = np.stack([_lowpass(c, 1400 if cue.mood != "bright" else 2600) for c in pad]) * duck
    bass = np.stack([_lowpass(c, 260) for c in bass]) * duck
    mix = drums + bass + pad + arp + fx
    mix = np.tanh(1.2 * mix) / np.tanh(1.2)
    fade = np.clip((n - np.arange(n)) / (0.8 * RATE), 0, 1)
    mix *= fade
    return mix * (sfx.PEAK / max(float(np.abs(mix).max()), 1e-9))


def path(name: str) -> Path:
    """The cached WAV for a music name, synthesised on first use."""
    cue = parse(name)
    out = cache.entry(
        "music",
        cache.key_of(
            "music",
            MUSIC_VERSION,
            *map(str, (cue.mood, cue.bpm, cue.bars, cue.drop, cue.seed, cue.key)),
        ),
        ".wav",
    )
    if out.is_file():
        return out
    pcm = np.round(synth(cue).T * 32767).astype("<i2")
    with cache.atomic_output(out) as tmp, wave.open(str(tmp), "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(pcm.tobytes())
    return out
