"""Music synthesised offline: a whole cue from a name, for edits made from nothing (a stickman
short, an explainer, a brand piece with no licensed track). No network, no licence, no model, the
same bytes every time, cached by name like `sfx:` effects, and usable wherever a file is:

    k.audio('music:dark?bpm=140&bars=16&drop=8&seed=2&lead=piano', { at: 0, gain: 0.8 })

This is the instant fallback; `kinetix compose` (kinetix.compose) makes real-sounding music.
Moods: dark (minor, half-time), epic (minor, big drums and brass), bright (major, pop), drive
(minor, four on the floor), chill (sevenths, lo-fi, no drop). `lead` plays the tune: piano,
pluck, bell, strings, brass, synth, or none (under a voice). The seed picks the chord
progression, the tune and the drum pattern, so two seeds are two pieces.
Structure (4/4): intro until `drop - 4` bars (pads, a hint of the tune), a 4-bar build (arp,
snare roll, a riser landing on the drop), the drop at bar `drop` (full kit, sidechained bass,
the whole tune), a fill, and the last bar is ONE hit of the home chord left to ring: put the
last picture on it. **The beats are exact:** beat i is at i * 60 / bpm seconds, the drop at
drop * 4 beats and the last hit at (bars - 1) * 4 beats, so an edit cuts without tracking.
"""

from __future__ import annotations

import functools
import math
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl

import numpy as np

from kinetix import cache, sfx
from kinetix.errors import KinetixError

MUSIC_VERSION = 7  # part of the cache key: bump when any synthesis changes
SCHEME = "music:"
NAME = re.compile(r"music:([a-z]+)(?:\?(.*))?$")
RATE = sfx.RATE
FIX = (
    "e.g. music:dark?bpm=140&bars=16&drop=8&seed=2&lead=piano (moods: dark, epic, bright, "
    "drive, chill; lead: piano, pluck, bell, strings, brass, synth, none)"
)
LEADS = ("piano", "pluck", "bell", "strings", "brass", "synth", "none")

MINOR, MAJOR = (0, 2, 3, 5, 7, 8, 10), (0, 2, 4, 5, 7, 9, 11)


@dataclass(frozen=True, slots=True)
class Mood:
    bpm: int
    scale: tuple[int, ...]  # semitones of the key's seven notes
    chords: tuple[tuple[int, ...], ...]  # progressions as scale steps (0 = home), one a bar
    kit: str
    lead: str
    room_s: float


MOODS: dict[str, Mood] = {
    "dark": Mood(140, MINOR, ((0, 5, 2, 6), (0, 3, 5, 4), (0, 0, 5, 6)), "half", "bell", 2.2),
    "epic": Mood(100, MINOR, ((0, 5, 2, 6), (0, 5, 3, 4), (0, 2, 6, 5)), "half", "strings", 3.0),
    "bright": Mood(118, MAJOR, ((0, 4, 5, 3), (3, 0, 4, 5), (0, 2, 3, 4)), "pop", "pluck", 1.4),
    "drive": Mood(124, MINOR, ((0, 5, 2, 6), (5, 6, 0, 0), (0, 3, 5, 6)), "four", "synth", 1.8),
    "chill": Mood(84, MINOR, ((0, 3, 6, 2), (5, 6, 0, 0), (0, 5, 3, 4)), "lofi", "piano", 1.6),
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
    lead: str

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
    extra = set(values) - {"bpm", "bars", "drop", "seed", "key", "lead"}
    if extra:
        raise KinetixError(f"{name}: unknown value {sorted(extra)[0]!r}", fix=FIX)
    try:
        bpm = float(values.get("bpm", MOODS[mood].bpm))
        bars = int(values.get("bars", "16"))
        drop = int(values.get("drop", str(bars // 2)))
        seed = int(values.get("seed", "0"))
    except ValueError as exc:
        raise KinetixError(f"{name}: bpm a number; bars, drop, seed integers", fix=FIX) from exc
    key = values.get("key", "A").upper()
    if key not in KEYS:
        raise KinetixError(f"{name}: key is one of {', '.join(KEYS)}", fix=FIX)
    lead = values.get("lead", MOODS[mood].lead)
    if lead not in LEADS:
        raise KinetixError(f"{name}: lead is one of {', '.join(LEADS)}", fix=FIX)
    if not (60 <= bpm <= 180 and 4 <= bars <= 64 and 0 <= drop <= bars and seed >= 0):
        raise KinetixError(f"{name}: bpm 60..180, bars 4..64, drop 0..bars, seed >= 0", fix=FIX)
    drop = 0 if mood == "chill" else drop  # chill: no build, no drop
    return Cue(mood, bpm, bars, drop, seed, KEYS[key], lead)


# --- what is played ---------------------------------------------------------------------


def pitch(cue: Cue, step: int) -> int:
    """Semitones above C4 of a step of the cue's own scale (step 7 = the octave). Every note
    goes through here, so a chord gets the third ITS root has in the key. (Until version 6
    each chord took the key's third: F minor in A minor, A major in C major.)"""
    octave, degree = divmod(step, 7)
    home = (cue.key + 6) % 12 - 6  # the key's note nearest C4: A is A3, C is C4
    return home + MOODS[cue.mood].scale[degree] + 12 * octave


def chords(cue: Cue) -> list[int]:
    """The root (a scale step, 0 = home) of every bar; the last bar is home: the piece ends."""
    options = MOODS[cue.mood].chords
    loop = options[cue.seed % len(options)]
    return [*(loop[bar % 4] for bar in range(cue.bars - 1)), 0]


# One bar of a tune, as (beat, length in beats): sparse, flowing, syncopated.
RHYTHMS = (
    ((0.0, 1.5), (1.5, 0.5), (2.0, 2.0)),
    ((0.0, 1.0), (1.0, 1.0), (2.0, 1.5), (3.5, 0.5)),
    ((0.0, 0.75), (0.75, 0.75), (1.5, 1.0), (2.5, 1.5)),
    ((0.5, 0.5), (1.0, 1.0), (2.0, 0.5), (2.5, 1.5)),
)


def tune(cue: Cue, rng: np.random.Generator) -> list[tuple[int, float, float, int]]:
    """(bar, beat, length in beats, scale step) of an 8-bar melody, repeated to the end: a
    2-bar motif, the motif answered over the next chords, the motif again, and a cadence that
    comes to rest. Steps move by one or two; a note on a strong beat belongs to its chord."""
    roots = chords(cue)
    cells = [RHYTHMS[i] for i in rng.choice(len(RHYTHMS), 2, replace=False)]
    moves = [[int(m) for m in rng.choice([-2, -1, -1, 1, 1, 2], len(c))] for c in cells]
    start = int(rng.choice([2, 4, 7]))
    notes = []
    at = start
    for bar in range(cue.bars - 1):
        if bar % 2 == 0:
            at = start + (1 if bar % 8 == 4 else 0)  # the motif comes back, the third time lifted
        rests = bar % 8 == 7
        cell = ((0.0, 3.0),) if rests else cells[bar % 2]
        for i, (beat, length) in enumerate(cell):
            at += 0 if i == 0 else moves[bar % 2][i]
            at = min(max(at, 0), 10)
            if rests or beat in (0.0, 2.0) or length >= 1.5:
                tones = [s for s in range(12) if (s - roots[bar]) % 7 in (0, 2, 4)]
                at = min(tones, key=lambda s: (abs(s - at), s))
            notes.append((bar, beat, length, at))
    return notes


def voicing(cue: Cue, root: int, before: list[int]) -> list[int]:
    """The chord's scale steps, each voice moved as little as it can from the chord before:
    hands on a keyboard do not jump, and parallel block chords are what sounds like a toy."""
    sizes = (0, 2, 4, 6) if cue.mood == "chill" else (0, 2, 4)
    close = [[root + s for s in sizes]]
    for _ in sizes:  # every inversion below and above
        close.append(sorted([close[-1][0] + 7, *close[-1][1:]]))
    options = [[s + 7 * o for s in c] for c in close for o in (-2, -1, 0)]
    return min(options, key=lambda c: sum(abs(a - b) for a, b in zip(c, before, strict=True)))


# --- instruments: (2, samples) of one note, peak about 1 ---------------------------------


def _hz(semitone: float) -> float:
    return 440.0 * 2 ** ((semitone - 9) / 12)  # semitone 0 = C4, 9 = A4


def _env(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n) / RATE
    return np.clip(t / max(attack, 1e-4), 0, 1) * np.exp(-t / decay)


def _section(f: float, t: np.ndarray, harmonics: int, cents: tuple[float, ...]) -> np.ndarray:
    """Detuned saws, spread across the ears with a slow vibrato each: an ensemble."""
    harmonics = max(1, min(harmonics, int(16_000 / f)))
    sides = []
    for side in (-1, 1):
        voices = []
        for i, c in enumerate(cents):
            wobble = 0.0025 * np.sin(2 * math.pi * (4.6 + 0.5 * i) * t + i + side)
            turns = f * 2 ** (side * c / 1200) * (t + np.cumsum(wobble * np.clip(t, 0, 1)) / RATE)
            voices.append(sfx._saw(2 * math.pi * turns + 1.7 * i, harmonics))
        sides.append(sum(voices) / len(cents))
    return np.stack(sides)


@functools.lru_cache(maxsize=48)  # an arp plays the same few notes hundreds of times
def play(name: str, semitone: int, seconds: float, velocity: float) -> np.ndarray:
    """One note. Louder is also brighter, as on anything that is struck, blown or bowed."""
    f = _hz(semitone)
    ring = {"piano": 1.2, "pluck": 0.7, "bell": 1.8, "strings": 0.3, "brass": 0.12, "synth": 0.15}
    t = np.arange(round((seconds + ring[name]) * RATE)) / RATE
    release = np.clip((seconds + ring[name] - t) / ring[name], 0, 1) ** 2
    if name == "piano":
        # A stiff string: partials a little sharp, the high ones gone first, two strings a
        # note a hair apart (the slow beat in a held note), a felt thump under the attack.
        sides = []
        for cents in (-0.7, 0.7):
            tone = np.zeros(t.size)
            for k in range(1, max(2, min(14, int(12_000 / f)))):
                partial = f * 2 ** (cents / 1200) * k * math.sqrt(1 + 0.0004 * k * k)
                fall = 2.6 * (220 / f) ** 0.5 / (1 + 0.35 * k)
                level = k ** -(1.9 - 0.6 * velocity) * abs(math.sin(math.pi * k / 7.3))
                tone += level * np.sin(2 * math.pi * partial * t) * np.exp(-t / fall)
            sides.append(tone)
        thump = np.sin(2 * math.pi * 95 * t) * np.exp(-t / 0.018) * 0.12
        note = (np.stack(sides) * 0.8 + thump) * np.clip(t / 0.002, 0, 1)
    elif name == "pluck":
        # Karplus-Strong: one period of noise, averaged with itself every trip of the string.
        period = round(RATE / f)
        loop = np.random.default_rng(semitone + 100).uniform(-1, 1, period)
        # In the spectrum a trip is one product, so every trip is a power: no Python loop.
        damp = np.exp(-2j * math.pi * np.arange(period // 2 + 1) / period)
        trip = (1 + damp) / 2 * 0.5 ** (period / RATE / 0.45)
        trips = np.arange(int(t[-1] * f) + 3)[:, None] + (0 if velocity > 0.8 else 1)
        string = np.fft.irfft(np.fft.rfft(loop) * trip**trips, n=period, axis=1).ravel()
        mono = np.interp(t * f * period, np.arange(string.size), string)  # tuned exactly
        note = np.stack([mono, sfx._delayed(mono, 200)]) * 0.9
    elif name == "bell":
        bite = np.exp(-t / 0.25) * (1 + velocity)
        body = np.sin(2 * math.pi * f * t + bite * np.sin(2 * math.pi * 3.5 * f * t))
        glint = np.sin(2 * math.pi * 2.0 * f * 1.002 * t) * np.exp(-t / 0.5) * 0.35
        note = np.stack([body + glint, body - glint]) * np.exp(-t / 0.9) * 0.75
    elif name == "strings":
        swell = np.clip(t / min(0.12, seconds / 2), 0, 1) ** 1.5
        note = _section(f, t, 14, (2.0, 7.0, -9.0, 13.0)) * swell * 1.3
    elif name == "brass":
        # Brass opens as it is blown: the bright section fades in over the dark one.
        open_ = np.clip(t / 0.07, 0, 1) * (0.35 + 0.65 * np.exp(-t / 0.35)) * velocity
        note = (
            _section(f, t, 4, (3.0, -6.0)) * (1 - open_) + _section(f, t, 20, (3.0, -6.0)) * open_
        )
        note = np.tanh(1.4 * note * np.clip(t / 0.03, 0, 1))
    else:  # synth: a unison saw lead with an opening filter (a crossfade of two spectra)
        open_ = 0.35 + 0.65 * np.exp(-t / 0.18)
        cents = (0.0, 8.0, -11.0)
        note = _section(f, t, 5, cents) * (1 - open_) + _section(f, t, 26, cents) * open_
        note = note * np.clip(t / 0.004, 0, 1) * 1.1
    return note * release * velocity


def _kit(rng: np.random.Generator, lofi: bool) -> dict[str, np.ndarray]:
    """The drums, each a transient, a body and some air, (2, samples)."""

    def mono(x: np.ndarray) -> np.ndarray:
        return np.stack([x, x])

    n = round(0.5 * RATE)
    t = np.arange(n) / RATE
    thud = np.sin(2 * math.pi * (46 * t + (170 - 46) * 0.03 * (1 - np.exp(-t / 0.03))))
    beater = sfx._noise(rng, n, 3200.0, 1.0)[0] * np.exp(-t / 0.004)
    kick = np.tanh(2.4 * (thud * _env(n, 0.001, 0.17) + 0.35 * beater))
    shell = np.sin(2 * math.pi * 188 * t) + 0.6 * np.sin(2 * math.pi * 331 * t)
    wires = sfx._noise(rng, n, 5200.0, 1.1) * _env(n, 0.001, 0.085)
    crack = sfx._noise(rng, n, 1900.0, 0.9) * _env(n, 0.0005, 0.03)
    snare = np.tanh(1.5 * (0.5 * mono(shell * _env(n, 0.001, 0.06)) + 0.75 * wires + 0.7 * crack))
    # Several hands, never quite together.
    claps = sum(np.where(t >= d, np.exp(-np.maximum(t - d, 0) / (0.007 if d < 0.03 else 0.07)), 0)
                for d in (0.0, 0.011, 0.021, 0.031))  # fmt: skip
    clap = sfx._noise(rng, n, 1500.0, 0.7) * claps * 0.6
    tom = np.sin(2 * math.pi * (72 * t + 60 * 0.06 * (1 - np.exp(-t / 0.06)))) * _env(n, 0.001, 0.2)
    tom = np.tanh(1.8 * (mono(tom) + 0.25 * sfx._noise(rng, n, 400.0, 1.0) * _env(n, 0.001, 0.05)))
    long = np.arange(round(2.6 * RATE)) / RATE
    metal = sfx._metal(long, rng)
    hat = metal[:, :n] * np.exp(-t / 0.022)
    open_hat = metal[:, :n] * np.exp(-t / 0.14)
    crash = metal * np.exp(-long / 0.75)
    kit = {"kick": mono(kick), "thin": mono(kick - sfx._lowpass(kick, 160.0)), "snare": snare,
           "clap": clap, "tom": tom, "hat": hat, "open": open_hat, "crash": crash}  # fmt: skip
    if lofi:  # a worn sampler: no top, no edge
        kit = {k: sfx._lowpass(v, 3200.0 if k in ("hat", "open") else 1800.0)
               for k, v in kit.items()}  # fmt: skip
    return kit


# --- the piece --------------------------------------------------------------------------

# Where the kick falls in a bar of the full groove (beats): the seed picks one.
KICKS = {
    "half": ((0, 2.5), (0, 0.75, 2.5), (0, 1.5, 2.5)),
    "pop": ((0, 1.5, 2), (0, 2, 2.5), (0, 1.75, 2.5)),
    "four": ((0, 1, 2, 3),),
    "lofi": ((0, 2.75), (0, 1.75, 2.5), (0, 2.5)),
}


def _add(track: np.ndarray, sound: np.ndarray, at: float) -> None:
    i = max(0, round(at * RATE))
    if i >= track.shape[-1]:
        return
    n = min(sound.shape[-1], track.shape[-1] - i)
    track[..., i : i + n] += sound[..., :n]


def synth(cue: Cue) -> np.ndarray:
    """(2, samples) float64 in -PEAK..PEAK."""
    rng = np.random.default_rng([MUSIC_VERSION, cue.seed, sum(map(ord, cue.mood))])
    mood = MOODS[cue.mood]
    kit, lofi, chill = mood.kit, mood.kit == "lofi", cue.mood == "chill"
    beat = 60.0 / cue.bpm
    n = round(cue.seconds * RATE) + RATE  # one second of tail
    drums, bass, pad, arp, lead, fx = (np.zeros((2, n)) for _ in range(6))
    roots, kits = chords(cue), _kit(rng, lofi)
    build, last = max(cue.drop - 4, 0), cue.bars - 1
    groove = KICKS[kit][cue.seed % len(KICKS[kit])]
    kicks: list[float] = []

    def hit(name: str, at: float, gain: float, loose: float = 0.004) -> None:
        # People land near the beat, not on it; the kick stays exact: edits cut on it.
        late = 0.0 if name in ("kick", "thin") else float(rng.normal(0.0, loose))
        _add(drums, kits[name] * gain * rng.uniform(0.9, 1.05), at + late)

    def is_full(bar: int) -> bool:
        return cue.drop <= bar < last and not chill

    voices = [0, 2, 4, 6][: 4 if chill else 3]
    for bar in range(cue.bars):
        t0 = bar * 4 * beat
        full, in_build = is_full(bar), build <= bar < cue.drop
        fill = bar in (last - 1, cue.drop + 3, cue.drop + 11) and (full or chill)
        # Drums. Before the drop the kick has no low end: the weight arrives with the drop.
        if bar < last and (full or lofi or in_build):
            for b in groove if (full or lofi) else ((0, 1, 2, 3) if kit == "four" else (0,)):
                if in_build:
                    hit("thin", t0 + b * beat, 0.7)
                else:
                    hit("kick", t0 + b * beat, 0.7 if lofi else 1.0)
                kicks.append(t0 + b * beat)
        if full or (lofi and bar < last):
            for b in (2,) if kit == "half" else (1, 3):
                hit("snare", t0 + b * beat, 0.5 if lofi else 0.8)
                if kit in ("pop", "four"):
                    hit("clap", t0 + b * beat, 0.6)
            if kit == "half" and bar % 2:  # a ghost note answers the backbeat
                hit("snare", t0 + 3.75 * beat, 0.16)
        if fill and not lofi:
            for k in range(6):
                hit("tom", t0 + (2.5 + k / 4) * beat, 0.35 + 0.07 * k)
        if cue.mood == "epic" and full:  # the trailer drums under it: big toms, a gallop
            for b, g in ((0, 0.9), (0.75, 0.4), (1, 0.6), (2, 0.8), (2.75, 0.4), (3, 0.6)):
                hit("tom", t0 + b * beat, g)
        if in_build:  # a roll that doubles every bar into the drop
            per = 2 ** min(bar - build + 1, 3)
            for k in range(4 * per):
                hit("snare", t0 + k * beat / per, 0.1 + 0.25 * k / (4 * per), 0.002)
        if 2 <= bar < last or full or (lofi and bar < last):
            step = 0.25 if full and kit != "four" else 0.5
            for k in range(round(4 / step)):
                # swung in lo-fi; the off-beat is the quiet one, except in four on the floor
                swing = 0.12 * beat * step * 2 if lofi and k % 2 else 0.0
                quarter, eighth = k * step % 1 == 0, k * step % 0.5 == 0
                # The quarters lead (a half-time groove is otherwise heard at half its bpm),
                # except in four on the floor, where the open off-beat is the point.
                gain = 0.32 if quarter != (kit == "four") else (0.18 if eighth else 0.1)
                gain *= 1.0 if full else 0.6
                name = "open" if kit == "four" and not quarter and full else "hat"
                hit(name, t0 + k * step * beat + swing, gain)
        # Harmony: voices led from chord to chord; strings under it once the piece is open.
        voices = voicing(cue, roots[bar], voices)
        hold = 4 * beat + (1.0 if bar == last else 0.0)
        # A pad's root is not below F3: the intro leaves the low end for the drop.
        for step in voices:
            semis = pitch(cue, step)
            semis += 12 * max(0, math.ceil((-7 - semis) / 12))
            _add(pad, play("strings", semis, hold, 0.8) * 0.2, t0)
            if cue.lead == "piano" or chill:  # the left hand
                _add(pad, play("piano", semis, hold, 0.5) * 0.3, t0 + rng.uniform(0, 0.012))
        # Bass, in the drop only (chill: throughout). The intro and the build keep the low end
        # out, so the drop is where the sub arrives (what a listener, and kinetix's drop finder,
        # hear as the drop). Every root folds into F1..E2 (44-82 Hz): a continuous sub.
        low = (pitch(cue, roots[bar]) + 31) % 12 - 31
        if full or chill or bar == last:
            if bar == last:
                line = [(0.0, 4.0)]
            elif lofi:
                line = [(0.0, 1.6), (1.75, 0.7), (2.75, 1.1)]
            elif kit == "half":
                line = [(float(b), 1.2) for b in groove] + [(3.5, 0.45)]
            else:
                line = [(k * 0.5, 0.42) for k in range(8)]
            for at, length in line:
                tb = np.arange(round(length * beat * RATE)) / RATE
                gate = np.clip(tb / 0.005, 0, 1) * np.clip((length * beat - tb) / 0.02, 0, 1)
                phase = 2 * math.pi * _hz(low) * tb
                growl = sfx._saw(2 * phase, 12) * (0.12 if lofi else 0.3 * np.exp(-tb / 0.2) + 0.08)
                tone = np.tanh(1.5 * (np.sin(phase) + 0.25 * np.sin(2 * phase) + growl))
                _add(bass, np.stack([tone, tone]) * gate * 0.42, t0 + at * beat)
        # Arp: 16ths over the chord in the build and the drop, quiet, moving round the head.
        if (in_build or full) and not chill:
            order = [roots[bar] + s for s in (0, 4, 7, 9, 7, 4, 9, 11)]
            for k in range(16):
                grow = 0.5 + 0.5 * k / 16 if in_build else 0.8
                note = play("pluck", pitch(cue, order[k % 8]), 0.12, 0.7) * grow * 0.2
                turn = 0.5 + 0.4 * math.sin(k * 0.8 + bar)
                at = t0 + k * beat / 4 + float(rng.normal(0, 0.002))
                _add(arp, note * np.array([[1 - turn], [turn]]), at)
    # The tune: whole in the drop (an octave up its second time), a hint of it before.
    if cue.lead != "none":
        lift = 0 if cue.lead in ("brass", "strings") else 1
        for bar, b, length, step in tune(cue, rng):
            if not (is_full(bar) or chill) and (bar < min(2, build) or b not in (0.0, 2.0)):
                continue
            instrument = cue.lead if is_full(bar) or chill else "piano"
            higher = 7 if bar >= cue.drop + 8 and not chill else 0
            semis = pitch(cue, step + 7 * lift * (cue.lead != "synth") + higher)
            gain = 0.42 * rng.uniform(0.9, 1.05)
            at = (bar * 4 + b) * beat + abs(float(rng.normal(0, 0.005)))
            _add(lead, play(instrument, semis, length * beat, 0.95 if b == 0 else 0.8) * gain, at)
    # The last bar: one hit of home, left to ring.
    end = last * 4 * beat
    for step in (0, 2, 4, 7):
        voice = cue.lead if cue.lead in ("brass", "synth", "strings") else "piano"
        _add(lead, play(voice, pitch(cue, step), 3 * beat, 0.9) * 0.24, end)
    hit("kick", end, 0.5 if lofi else 1.0)
    if not chill:
        hit("crash", end, 0.35)
    # FX: a riser into the drop, a sub hit and a crash on it, a brass stab for epic.
    if not chill and cue.drop > 0:
        drop_s = cue.drop * 4 * beat
        rise_s = min(4 * beat, drop_s)
        rt = np.arange(round(rise_s * RATE)) / RATE
        _add(fx, sfx._unit(sfx._riser(rt, rise_s, rng)) * 0.3, drop_s - rise_s)
        if cue.drop < cue.bars:
            two = np.arange(2 * RATE) / RATE
            _add(fx, sfx._unit(sfx._sub(two, 2.0, rng)) * 0.45, drop_s)
            hit("crash", drop_s, 0.4)
            if cue.mood == "epic":
                stab = sfx._unit(sfx._braam(two, 2.0, rng)) * 0.25
                for bar in range(cue.drop, last, 4):
                    _add(fx, stab, bar * 4 * beat)
    # Sidechain: pads and bass duck under every kick (the pump that makes it breathe).
    duck = np.ones(n)
    dip = 1 - (0.35 if lofi else 0.6) * np.exp(-np.arange(int(0.3 * RATE)) / RATE / 0.09)
    for k in kicks:
        i = round(k * RATE)
        m = min(dip.size, n - i)
        duck[i : i + m] = np.minimum(duck[i : i + m], dip[:m])
    return _master(drums, bass * duck, pad * duck, arp, lead, fx, mood.room_s)


def _master(
    drums: np.ndarray, bass: np.ndarray, pad: np.ndarray, arp: np.ndarray, lead: np.ndarray,
    fx: np.ndarray, room_s: float,
) -> np.ndarray:  # fmt: skip
    """One room for everything but the bass, a bus compressor, tape-like saturation."""
    send = 0.1 * (drums - sfx._lowpass(drums, 200.0)) + 0.35 * pad + 0.4 * arp + 0.4 * lead
    mix = drums + bass + pad + arp + lead + fx + 0.8 * sfx.reverb(send, room_s, 4500.0)
    n = mix.shape[1]
    # The bus compressor: 3:1 over the threshold on a 20 ms level, let go over ~150 ms.
    hop = RATE // 100
    blocks = np.pad(mix.mean(axis=0) ** 2, (0, -n % hop)).reshape(-1, hop).mean(axis=1)
    level = np.sqrt(np.convolve(blocks, np.exp(-np.arange(30) / 15) / 15, "full")[: blocks.size])
    gain = np.minimum(1.0, (np.maximum(level, 1e-9) / 0.25) ** (1 / 3 - 1))
    mix = mix * np.interp(np.arange(n), np.arange(gain.size) * hop, gain)
    mix = np.tanh(mix)
    mix *= np.clip((n - np.arange(n)) / (0.8 * RATE), 0, 1)
    return mix * (sfx.PEAK / max(float(np.abs(mix).max()), 1e-9))


def path(name: str) -> Path:
    """The cached WAV for a music name, synthesised on first use."""
    cue = parse(name)
    out = cache.entry(
        "music",
        cache.key_of(
            "music",
            MUSIC_VERSION,
            *map(str, (cue.mood, cue.bpm, cue.bars, cue.drop, cue.seed, cue.key, cue.lead)),
        ),
        ".wav",
    )
    if out.is_file():
        return out
    sfx.write_wav(out, synth(cue))
    return out
