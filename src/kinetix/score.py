"""A score as data: a small JSON file the edit plays with real sampled instruments, for music
composed to the picture. Named as an audio source wherever a file is:

    k.audio('score:tune.json', { at: 0, gain: 0.8 })     // the path is relative to the edit

    { "bpm": 96, "meter": "3/4", "reverb": 0.3, "end": "ring",
      "tracks": [
        { "instrument": "music box", "volume": 0.9, "pan": -0.2,
          "notes": "E5:1 G5:.5 C6:.5 B5:1 | [C5 E5 G5]:2 -:1 | % | C6:3@.5" },
        { "instrument": "drums", "grid": { "kick": "x-----", "hat": "--x-x-" } } ] }

Notes: bars split by `|`; a token is PITCH:BEATS@VELOCITY. Pitch C4 (middle C), F#3, Bb5, a
chord [C3 E3 G3], a rest `-`, or `~` (hold the last note on); beats 1, .5, 1.5 or 1/3 (default
1), velocity 0..1 (default .75). Every bar must fill the meter; `%` repeats the bar before, an
empty bar rests. A wrong bar is an error that names the track, the bar and the token.
Grid: one character a step, x hit, X accent, o soft, - rest; the bar is split evenly by its
count, `%` works here too, and a pattern shorter than the piece loops. Instruments: the 128
of INSTRUMENTS, their everyday names (ALIASES), and the kits (KITS).
Whole piece: swing 0..1 (1 = triplets), humanise 0..1 (notes off the beat and loudness only),
reverb 0..1, dynamics {"1": 0.4, "9": 1} (gain from that bar on), end "ring" (the last notes
die away) or "cut" (dead silence at the end of the last bar), reverse true (the recording
backwards: a note written at beat b swells into its place at beat `total - b`).
**Exact by construction:** beat i starts at i * 60 / bpm seconds; nothing needs tracking.

The instruments are GeneralUser GS 2.0.3 (S. Christian Collins; free for any music, commercial
too, and in software), one 32 MB SoundFont fetched once, played by the sampler below: numpy
only. Cached by the score's content.
"""

from __future__ import annotations

import difflib
import functools
import json
import math
import re
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

from kinetix import cache, sfx, vendor
from kinetix.errors import KinetixError

SCORE_VERSION = 1  # part of the cache key: bump when the sampler or the mix changes
SCHEME = "score:"
RATE = sfx.RATE
FONT = "generaluser_gs"  # vendor.toml [models.*]
MAX_S = 900.0  # bounded: a runaway score is an error, not a 40 GB array
EXAMPLE = '{"bpm": 120, "tracks": [{"instrument": "piano", "notes": "C4:1 E4:.5 G4:.5 C5:2"}]}'
NOTE_FIX = "a token is PITCH:BEATS@VELOCITY: C4:1, F#3:.5, [C3 E3 G3]:2@.6, a rest -:1, a hold ~:1"

# The font's names for the 128 General MIDI programs, in order.
INSTRUMENTS = tuple(
    """grand piano,bright grand piano,electric grand piano,honky-tonk piano,tine electric piano,
fm electric piano,harpsichord,clavinet,celeste,glockenspiel,music box,vibraphone,marimba,
xylophone,tubular bells,dulcimer,tonewheel organ,percussive organ,rock organ,pipe organ,
reed organ,accordion,harmonica,bandoneon,nylon guitar,steel guitar,jazz guitar,clean guitar,
muted guitar,overdrive guitar,distortion guitar,guitar harmonics,acoustic bass,finger bass,
pick bass,fretless bass,slap bass 1,slap bass 2,synth bass 1,synth bass 2,violin,viola,cello,
double bass,tremolo strings,pizzicato strings,orchestral harp,timpani,fast strings,
slow strings,synth strings 1,synth strings 2,concert choir,voice oohs,synth voice,
orchestra hit,trumpet,trombone,tuba,muted trumpet,french horns,brass section,synth brass 1,
synth brass 2,soprano sax,alto sax,tenor sax,baritone sax,oboe,english horn,bassoon,clarinet,
piccolo,flute,recorder,pan flute,bottle blow,shakuhachi,whistle,ocarina,square lead,saw lead,
synth calliope,chiffer lead,charang,solo vox,5th saw wave,bass & lead,fantasia,warm pad,
polysynth,space voice,bowed glass,metal pad,halo pad,sweep pad,ice rain,soundtrack,crystal,
atmosphere,brightness,goblin,echo drops,star theme,sitar,banjo,shamisen,koto,kalimba,bagpipes,
fiddle,shenai,tinker bell,agogo,steel drums,wood block,taiko drum,melodic tom,synth drum,
reverse cymbal,fret noise,breath noise,seashore,birds,telephone,helicopter,applause,
gun shot""".replace("\n", "").split(",")
)
ALIASES = {
    "piano": "grand piano", "acoustic grand piano": "grand piano",
    "electric piano": "tine electric piano", "rhodes": "tine electric piano",
    "celesta": "celeste", "bells": "tubular bells", "organ": "tonewheel organ",
    "church organ": "pipe organ", "guitar": "steel guitar", "acoustic guitar": "steel guitar",
    "electric guitar": "clean guitar", "distorted guitar": "distortion guitar",
    "bass": "finger bass", "electric bass": "finger bass", "upright bass": "acoustic bass",
    "synth bass": "synth bass 1", "contrabass": "double bass", "pizzicato": "pizzicato strings",
    "harp": "orchestral harp", "strings": "fast strings", "string ensemble": "fast strings",
    "choir": "concert choir", "voice": "voice oohs", "french horn": "french horns",
    "horn": "french horns", "horns": "french horns", "brass": "brass section",
    "sax": "tenor sax", "saxophone": "tenor sax", "pad": "warm pad", "synth lead": "saw lead",
    "taiko": "taiko drum", "vibes": "vibraphone", "steel drum": "steel drums",
    "synth": "polysynth",
}  # fmt: skip
KITS = {"drums": 0, "room drums": 8, "power drums": 16, "electronic drums": 24, "808 drums": 25,
        "dance drums": 26, "jazz drums": 32, "brush drums": 40, "orchestral drums": 48}  # fmt: skip
DRUMS = {"kick": 36, "rim": 37, "snare": 38, "clap": 39, "low tom": 43, "hat": 42,
         "pedal hat": 44, "tom": 47, "open hat": 46, "crash": 49, "high tom": 50, "ride": 51,
         "china": 52, "ride bell": 53, "tambourine": 54, "splash": 55, "cowbell": 56,
         "high bongo": 60, "low bongo": 61, "conga": 63, "low conga": 64, "claves": 75,
         "wood block": 76, "triangle": 81, "shaker": 82}  # fmt: skip
STEPS = {"x": 0.75, "X": 1.0, "o": 0.4, "-": 0.0, ".": 0.0}
SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
TOKEN = re.compile(r"(\[[^\]]*\]|[^\s:@\[\]]+)(?::([^\s:@]+))?(?:@([^\s:@]+))?")
PITCH = re.compile(r"([A-Ga-g])(#{1,2}|b{1,2}|)(-?\d)")
Hit = tuple[float, float]  # (beat, velocity)


@dataclass(frozen=True, slots=True)
class Note:
    beat: float  # from the start of the piece
    beats: float
    keys: tuple[int, ...]  # MIDI: 60 = C4
    velocity: float  # 0..1


@dataclass(frozen=True, slots=True)
class Track:
    bank: int
    program: int
    volume: float
    pan: float
    notes: tuple[Note, ...]


@dataclass(frozen=True, slots=True)
class Score:
    bpm: float
    bar_beats: float
    bars: int
    tracks: tuple[Track, ...]
    swing: float
    humanise: float
    reverb: float
    dynamics: tuple[tuple[int, float], ...]  # (bar from 0, gain), in order
    cut: bool
    reverse: bool
    seed: int

    @property
    def seconds(self) -> float:
        """To the end of the last bar (a ringing end lasts longer)."""
        return self.bars * self.bar_beats * 60.0 / self.bpm

    def level(self, beat: float) -> float:
        """The section gain at a beat."""
        bar = int(beat / self.bar_beats + 1e-6)
        return next((gain for start, gain in reversed(self.dynamics) if start <= bar), 1.0)


# --- reading: every mistake names where it is ---------------------------------------------


def _number(
    data: Mapping[str, object], key: str, default: float, lo: float, hi: float, where: str
) -> float:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float) or not lo <= value <= hi:
        raise KinetixError(f"{where}: {key} is {value!r}", fix=f"{key}: a number {lo:g}..{hi:g}")
    return float(value)


def _only(data: Mapping[str, object], known: tuple[str, ...], where: str) -> None:
    for key in data:
        if key not in known:
            raise KinetixError(f"{where}: unknown key {key!r}", fix=f"keys: {', '.join(known)}")


def _pick(name: object, known: list[str], what: str, where: str) -> str:
    """The known name meant by ``name``: itself, its first number ("slap bass" is "slap bass 1"), or
    the one name made of its words ("electric guitar clean" is "clean guitar"); else an error."""
    text = " ".join(str(name).lower().split())
    for exact in (text, f"{text} 1"):
        if exact in known:
            return exact
    words = set(text.split())
    inside = [k for k in known if set(k.split()) <= words]
    longest = [k for k in inside if len(k.split()) == max(len(i.split()) for i in inside)]
    if len({ALIASES.get(k, k) for k in longest}) == 1:
        return longest[0]
    near = difflib.get_close_matches(text, known, n=4, cutoff=0.5) or known[:12]
    raise KinetixError(f"{where}: no {what} {name!r}", fix=f"nearest: {', '.join(near)}")


def _each[T](jobs: Iterable[Callable[[], T]]) -> list[T]:
    """Every job's result, or ONE error that names every mistake: a score is written blind, and
    meeting its mistakes one a run cost a stranger four renders."""
    done: list[T] = []
    wrong: list[KinetixError] = []
    for job in jobs:
        try:
            done.append(job())
        except KinetixError as exc:
            wrong.append(exc)
    if wrong:
        fixes = dict.fromkeys(exc.fix for exc in wrong if exc.fix)
        raise KinetixError("; ".join(map(str, wrong)), fix="; ".join(fixes))
    return done


def key_of(text: str) -> int | None:
    """'C4' -> 60, 'F#3' -> 54, 'Bb5' -> 82; None when it is not a pitch from 0 to 127."""
    found = PITCH.fullmatch(text)
    if not found:
        return None
    letter, sign, octave = found.groups()
    key = SEMITONES[letter.upper()] + sign.count("#") - sign.count("b") + 12 * (int(octave) + 1)
    return key if 0 <= key <= 127 else None


def _token(token: str, at: str) -> tuple[str, Fraction, float]:
    """(pitch part, beats, velocity) of one token."""
    found = TOKEN.fullmatch(token)
    try:
        if found:
            beats, velocity = Fraction(found[2] or 1), float(found[3] or 0.75)
            if 0 < beats <= 64 and 0 < velocity <= 1:
                return found[1], beats, velocity
    except (ValueError, ZeroDivisionError):
        pass  # reported below, with the token
    raise KinetixError(f"{at}: cannot read {token!r}", fix=NOTE_FIX)


def _keys(what: str, token: str, at: str) -> tuple[int, ...]:
    names = what.strip("[]").replace(",", " ").split()
    keys = [key_of(name) for name in names]
    wrong = [name for name, key in zip(names, keys, strict=True) if key is None]
    if wrong or not names:
        raise KinetixError(
            f"{at}: {token!r}: no such pitch {' '.join(wrong)!r}",
            fix="C4 is middle C; sharps F#3, flats Bb5; a rest is -:1",
        )
    return tuple(key for key in keys if key is not None)


def _rows(text: str) -> list[str]:
    """The bars of a string: a bar line before the first and after the last is decoration."""
    text = text.strip()
    return text.removeprefix("|").removesuffix("|").split("|")


def _read_notes(text: str, bar_beats: Fraction, where: str) -> tuple[list[Note], int]:
    """The notes of a track and how many bars it has. The last bar may stop early."""
    notes: list[Note] = []
    rows = _rows(text)
    for bar, row in enumerate(rows):
        if row.strip() == "%" and bar:
            rows[bar] = rows[bar - 1]

    def read(bar: int) -> None:
        at, row = f"{where}, bar {bar + 1}", rows[bar].strip()
        if row == "-":  # a rest alone rests the whole bar, whatever the meter
            return
        if row == "%":
            raise KinetixError(f"{at}: '%' has no bar before it", fix="write bar 1 out")
        beat = Fraction(0)
        for token in re.findall(r"\[[^\]]*\]\S*|\S+", row):
            what, beats, velocity = _token(token, at)
            start = float(bar * bar_beats + beat)
            beat += beats
            if what == "~":
                last = notes[-1] if notes else Note(-1, 0, (), 0)
                if abs(last.beat + last.beats - start) > 0.03:
                    raise KinetixError(f"{at}: {token!r} has no note right before it", fix=NOTE_FIX)
                held = last.beats + float(beats)
                notes[-1] = Note(last.beat, held, last.keys, last.velocity)
            elif what != "-":
                notes.append(Note(start, float(beats), _keys(what, token, at), velocity))
        short = beat < bar_beats and bar == len(rows) - 1
        # 0.02: three notes written :.33 are a triplet, not a mistake. Nothing at all is a rest.
        if row and not short and abs(beat - bar_beats) > Fraction(1, 50):
            raise KinetixError(
                f"{at}: {float(beat):g} beats, a bar holds {float(bar_beats):g}: {row!r}",
                fix='make the beats add up (a rest is -:1), or set "meter", e.g. "3/4"',
            )

    _each(functools.partial(read, bar) for bar in range(len(rows)))
    return notes, len(rows)


def _read_drum(
    name: str, text: object, bar_beats: Fraction, count: int, where: str
) -> tuple[int, int, list[Hit]]:
    """(key, pattern length in bars, hits) of one line of a grid."""
    at = f"{where}, {name!r}"
    key = DRUMS[_pick(name, list(DRUMS), "drum", where)]
    if not isinstance(text, str) or not text.strip(" |"):
        raise KinetixError(f"{at}: the pattern is {text!r}", fix='e.g. "x---x---|x---x-x-"')
    rows = ["".join(row.split()) for row in _rows(text)]
    hits: list[Hit] = []
    for bar, row in enumerate(rows):
        if row == "%" and bar > 0:
            row = rows[bar] = rows[bar - 1]
        # A dropped character would quietly play 15 even steps: refuse it.
        if len(row) % count:
            raise KinetixError(
                f"{at}, bar {bar + 1}: {len(row)} steps do not fit a bar of {count}: {row!r}",
                fix=f"write {count}, {2 * count} or {4 * count} characters a bar",
            )
        for i, step in enumerate(row):
            if step not in STEPS:
                raise KinetixError(
                    f"{at}, bar {bar + 1}: step {i + 1} is {step!r}",
                    fix="x hit, X accent, o soft, - rest; bars split by |",
                )
            if STEPS[step]:
                hits.append((float(bar_beats * (bar + Fraction(i, len(row)))), STEPS[step]))
    return key, len(rows), hits


def _read_track(
    row: object, index: int, bar_beats: Fraction, count: int, name: str
) -> tuple[Track, int, list[tuple[int, int, list[Hit]]]]:
    """(the track with its written notes, its bars, its drum lines: they loop, so their notes
    are laid once the piece's length is known)."""
    where = f"{name}: track {index + 1}"
    if not isinstance(row, dict):
        raise KinetixError(f"{where} is not an object", fix=EXAMPLE)
    _only(row, ("instrument", "volume", "pan", "notes", "grid"), where)
    known = [*ALIASES, *INSTRUMENTS, *KITS]
    instrument = _pick(row.get("instrument"), known, "instrument", where)
    where += f" ({instrument})"
    volume, pan = _number(row, "volume", 0.8, 0, 2, where), _number(row, "pan", 0, -1, 1, where)
    notes, grid = row.get("notes"), row.get("grid")
    if instrument in KITS:
        if not isinstance(grid, dict) or not grid or notes is not None:
            raise KinetixError(
                f"{where}: drums are written as a grid",
                fix='"grid": {"kick": "x---x---", "snare": "--x---x-"}',
            )
        drums = _each(
            functools.partial(_read_drum, str(k), v, bar_beats, count, where)
            for k, v in grid.items()
        )
        return Track(128, KITS[instrument], volume, pan, ()), 0, drums
    if isinstance(notes, list) and all(isinstance(n, str) for n in notes):
        notes = "|".join("|".join(_rows(n)) for n in notes)  # a line a phrase
    if not isinstance(notes, str) or grid is not None:
        raise KinetixError(f"{where}: notes is a string of bars", fix=EXAMPLE)
    found, bars = _read_notes(notes, bar_beats, where)
    program = INSTRUMENTS.index(ALIASES.get(instrument, instrument))
    return Track(0, program, volume, pan, tuple(found)), bars, []


def _looped(drums: list[tuple[int, int, list[Hit]]], bars: int, bar_beats: float) -> list[Note]:
    return [
        Note(turn * length * bar_beats + beat, 4.0, (key,), velocity)
        for key, length, hits in drums
        for turn in range(math.ceil(bars / length))
        for beat, velocity in hits
        if turn * length * bar_beats + beat < bars * bar_beats - 1e-9
    ]


def parse(text: str, name: str = "score") -> Score:
    """The score in `text` (JSON). `name` is how errors call it."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise KinetixError(f"{name}: not JSON: {exc}", fix=EXAMPLE) from exc
    if not isinstance(data, dict) or "bpm" not in data:
        raise KinetixError(f"{name}: a score is a JSON object with a bpm and tracks", fix=EXAMPLE)
    _only(data, ("bpm", "meter", "tracks", "swing", "humanise", "reverb", "dynamics", "end",
                 "reverse", "seed"), name)  # fmt: skip
    bpm = _number(data, "bpm", 120, 20, 400, name)
    meter = re.fullmatch(r"([1-9]\d?)/(2|4|8|16)", str(data.get("meter", "4/4")))
    if not meter:
        raise KinetixError(f"{name}: meter is {data.get('meter')!r}", fix='e.g. "3/4" or "6/8"')
    count = int(meter[1])
    bar_beats = Fraction(count * 4, int(meter[2]))  # a beat is a quarter note, whatever the meter
    rows = data.get("tracks")
    if not isinstance(rows, list) or not rows:
        raise KinetixError(f"{name}: tracks is a list of at least one track", fix=EXAMPLE)
    read = _each(
        functools.partial(_read_track, row, i, bar_beats, count, name) for i, row in enumerate(rows)
    )
    # Drums follow the tune; a piece of drums alone is as long as its longest pattern.
    bars = max(bars for _, bars, _ in read) or max(n for _, _, drums in read for _, n, _ in drums)
    if bars * float(bar_beats) * 60 / bpm > MAX_S:
        raise KinetixError(f"{name}: {bars} bars is too long", fix=f"at most {MAX_S / 60:g} min")
    tracks = tuple(
        Track(t.bank, t.program, t.volume, t.pan,
              t.notes or tuple(_looped(drums, bars, float(bar_beats))))
        for t, _, drums in read
    )  # fmt: skip
    if not any(t.notes for t in tracks):
        raise KinetixError(f"{name}: no notes", fix=EXAMPLE)
    levels = data.get("dynamics", {})
    if not isinstance(levels, dict) or not all(re.fullmatch(r"[1-9]\d*", b) for b in levels):
        raise KinetixError(f"{name}: dynamics is {levels!r}", fix='bar to gain: {"1": 0.4, "9": 1}')
    gains = [(int(b) - 1, _number(levels, b, 1, 0, 2, f"{name}: dynamics")) for b in levels]
    end, reverse = data.get("end", "ring"), data.get("reverse", False)
    if end not in ("ring", "cut") or not isinstance(reverse, bool):
        raise KinetixError(
            f"{name}: end is {end!r}, reverse {reverse!r}",
            fix='"end": "ring" or "cut"; "reverse": true or false',
        )
    return Score(
        bpm=bpm,
        bar_beats=float(bar_beats),
        bars=bars,
        tracks=tracks,
        swing=_number(data, "swing", 0, 0, 1, name),
        humanise=_number(data, "humanise", 0.25, 0, 1, name),
        reverb=_number(data, "reverb", 0.25, 0, 1, name),
        dynamics=tuple(sorted(gains)),
        cut=end == "cut",
        reverse=reverse,
        seed=int(_number(data, "seed", 0, 0, 2**31, name)),
    )


# --- the sampler: SoundFont 2.04, the parts a recorded instrument needs -------------------

# Generator numbers (SoundFont 2.04, section 8.1.2).
START, END, LOOP_START, LOOP_END, START_COARSE = 0, 1, 2, 3, 4
VIB_PITCH, MOD_ENV_PITCH, FILTER, RESONANCE, MOD_ENV_FILTER, END_COARSE = 6, 7, 8, 9, 11, 12
PAN, VIB_DELAY, VIB_HZ, MOD_ENV, VOL_ENV, INSTRUMENT = 17, 23, 24, 25, 33, 41
KEYS, VELOCITIES, LOOP_START_COARSE, ATTENUATION, LOOP_END_COARSE = 43, 44, 45, 48, 50
COARSE, FINE, SAMPLE, MODES, SCALE, ROOT = 51, 52, 53, 54, 56, 58
# Not generators: how far velocity turns the loudness and the filter (two modulators).
VELOCITY_LOUDNESS, VELOCITY_FILTER = -1, -2
MODULATORS = {(0x502, ATTENUATION): VELOCITY_LOUDNESS, (0x102, FILTER): VELOCITY_FILTER}
NO_TIME = -12000  # timecents: instantly
DEFAULTS = {FILTER: 13500, VIB_DELAY: NO_TIME, SCALE: 100, ROOT: -1, VELOCITY_LOUDNESS: 960,
            **dict.fromkeys((25, 26, 27, 28, 30, 33, 34, 35, 36, 38), NO_TIME)}  # fmt: skip
# What a preset may shift; the rest (sample addresses, ranges, root) belongs to the instrument.
SHIFTED = {VIB_PITCH, MOD_ENV_PITCH, FILTER, RESONANCE, MOD_ENV_FILTER, PAN, ATTENUATION, COARSE,
           FINE, VIB_DELAY, VIB_HZ, VELOCITY_LOUDNESS, VELOCITY_FILTER, *range(25, 41)}  # fmt: skip
Zone = dict[int, int]
Sound = tuple[int, int, int, int, float]  # bank, program, key, velocity, seconds held


class Font:
    """The tables of one SoundFont file: presets -> instruments -> zones of samples."""

    def __init__(self, file: Path) -> None:
        data = file.read_bytes()
        parts: dict[bytes, tuple[int, int]] = {}
        at = 12
        while at < len(data):  # three LISTs (INFO, sdta, pdta), each a row of chunks
            end = at + 8 + int.from_bytes(data[at + 4 : at + 8], "little")
            inner = at + 12
            while inner < end:
                size = int.from_bytes(data[inner + 4 : inner + 8], "little")
                parts[data[inner : inner + 4]] = (inner + 8, size)
                inner += 8 + size + (size & 1)
            at = end + (end & 1)

        def table(tag: bytes, kind: str) -> np.ndarray:
            start, size = parts[tag]
            names = [f"f{i}" for i in range(kind.count(",") + 1)]
            dtype = np.dtype(list(zip(names, kind.split(","), strict=True)))
            return np.frombuffer(data, dtype, size // dtype.itemsize, start)

        self.samples = table(b"smpl", "<i2")["f0"]
        self.presets = table(b"phdr", "S20,<u2,<u2,<u2,V12")  # name, program, bank, first bag
        self.instruments = table(b"inst", "S20,<u2")["f1"]  # first bag
        # name, start, end, loop start, loop end, rate, root key, cents, link and type
        self.headers = table(b"shdr", "S20,<u4,<u4,<u4,<u4,<u4,u1,i1,V4")
        bags = "<u2,<u2"  # first generator, first modulator
        gens, mods = "<u2,<i2", "<u2,<u2,<i2,<u2,<u2"  # op, amount; from, to, amount, by, how
        self._outer = table(b"pbag", bags), table(b"pgen", gens), table(b"pmod", mods)
        self._inner = table(b"ibag", bags), table(b"igen", gens), table(b"imod", mods)
        self._known: dict[tuple[int, int], list[Zone]] = {}

    @staticmethod
    def _zones(tables: tuple[np.ndarray, ...], first: int, last: int, leaf: int) -> list[Zone]:
        """The zones of bags first..last, each over the shared zone (a first one with no leaf)."""
        bags, gens, mods = tables
        shared: Zone = {}
        zones = []
        for bag in range(first, last):
            zone = dict(shared)
            (g0, m0), (g1, m1) = bags[bag].item(), bags[bag + 1].item()
            zone.update((op, amount) for op, amount in gens[g0:g1].tolist())
            for source, to, amount, by, _ in mods[m0:m1].tolist():
                kind = MODULATORS.get((source, to))
                if kind is not None and (by == 0 or amount == 0):
                    zone[kind] = amount
            if leaf in zone:
                zones.append(zone)
            elif bag == first:
                shared = zone
        return zones

    def zones(self, bank: int, program: int) -> list[Zone]:
        """Every sample zone of a preset: the instrument's values plus the preset's shifts."""
        if (bank, program) in self._known:
            return self._known[bank, program]
        match = (self.presets["f2"] == bank) & (self.presets["f1"] == program)
        index = int(np.flatnonzero(match)[0])
        bags = self.presets["f3"]
        found = []
        for outer in self._zones(self._outer, int(bags[index]), int(bags[index + 1]), INSTRUMENT):
            a, b = self.instruments[outer[INSTRUMENT] : outer[INSTRUMENT] + 2].tolist()
            for inner in self._zones(self._inner, a, b, SAMPLE):
                zone = {**DEFAULTS, **inner}
                for op in outer.keys() & SHIFTED:
                    zone[op] = zone.get(op, 0) + outer[op]
                for op in (KEYS, VELOCITIES):  # the note must be in both ranges
                    (lo, hi), (low, high) = _range(inner.get(op)), _range(outer.get(op))
                    zone[op] = max(lo, low) | min(hi, high) << 8
                found.append(zone)
        self._known[bank, program] = found
        return found


def _range(amount: int | None) -> tuple[int, int]:
    return (0, 127) if amount is None else (amount & 0xFF, amount >> 8 & 0xFF)


def _seconds(timecents: int) -> float:
    return 0.0 if timecents <= NO_TIME else 2 ** (timecents / 1200)


def _envelope(zone: Zone, first: int, key: int, t: np.ndarray, held: float) -> np.ndarray:
    """The delay-attack-hold-decay-sustain-release curve at times t, 0..1. The volume envelope
    falls in straight decibels (100 dB a full time), the modulation one in straight amplitude."""
    delay, attack, hold, decay, sustain, release, hold_key, decay_key = (
        zone.get(first + i, 0) for i in range(8)
    )
    start, rise = _seconds(delay), max(_seconds(attack), 1e-4)
    level = np.clip((t - start) / rise, 0, 1)
    flat = start + rise + _seconds(hold + (60 - key) * hold_key)
    fall = np.maximum(t - flat, 0) / max(_seconds(decay + (60 - key) * decay_key), 1e-3)
    let_go = np.maximum(t - held, 0) / max(_seconds(release), 0.008)
    if first == VOL_ENV:
        loss = np.minimum(fall * 100, max(sustain, 0) / 10)
        return level * 10 ** (-(loss + 100 * let_go) / 20)
    return np.clip(level - np.minimum(fall, min(max(sustain, 0), 1000) / 1000) - let_go, 0, 1)


def _low_pass(x: np.ndarray, hz: float, resonance_db: float) -> np.ndarray:
    """The font's two-pole filter with its peak at the corner; zero phase, by one FFT."""
    size = 1 << math.ceil(math.log2(x.size + 512))
    r = np.fft.rfftfreq(size, 1 / RATE) / hz
    q = 10 ** (resonance_db / 20) / math.sqrt(2)
    gain = 1 / np.sqrt((1 - r * r) ** 2 + (r / q) ** 2)
    return np.fft.irfft(np.fft.rfft(x, size) * gain, size)[: x.size]


def _voice(font: Font, zone: Zone, key: int, velocity: int, held: float) -> np.ndarray:
    """One sample zone sounding one key for `held` seconds and its release: (2, n)."""
    _, start, end, loop, loop_end, rate, root, tuning, _ = font.headers[zone[SAMPLE]].item()
    start += zone.get(START, 0) + 32768 * zone.get(START_COARSE, 0)
    end += zone.get(END, 0) + 32768 * zone.get(END_COARSE, 0)
    loop += zone.get(LOOP_START, 0) + 32768 * zone.get(LOOP_START_COARSE, 0) - start
    turn = loop_end + zone.get(LOOP_END, 0) + 32768 * zone.get(LOOP_END_COARSE, 0) - start - loop
    root = zone[ROOT] if zone[ROOT] >= 0 else root
    cents = (key - root) * zone[SCALE] + 100 * zone.get(COARSE, 0) + zone.get(FINE, 0) + tuning
    step = rate / RATE * 2 ** (cents / 1200)
    looped = zone.get(MODES, 0) in (1, 3) and turn > 8
    # Until the note is 60 dB down: in its release, in its decay (a plucked or struck one
    # dies while still held), or at the end of a one-shot sample.
    lasts = held + 0.6 * min(_seconds(zone[VOL_ENV + 5]), 8.0)
    if zone.get(VOL_ENV + 4, 0) >= 600:
        before = sum(_seconds(zone[VOL_ENV + i]) for i in range(3))
        decay = zone[VOL_ENV + 3] + (60 - key) * zone.get(VOL_ENV + 7, 0)
        lasts = min(lasts, before + 0.6 * _seconds(decay))
    n = round((lasts + 0.01) * RATE)
    if not looped:
        n = min(n, int((end - start - 4) / step))
    if n < 2:
        return np.zeros((2, 1))
    t = np.arange(n, dtype=np.float32) / RATE  # float32 but for the position: twice the speed
    where = np.arange(n) * step
    bend, vibrato = zone.get(MOD_ENV_PITCH, 0), zone.get(VIB_PITCH, 0)
    if bend or vibrato:
        moved = bend * _envelope(zone, MOD_ENV, key, t, held) if bend else np.zeros(n)
        if vibrato:
            turns = np.maximum(t - _seconds(zone[VIB_DELAY]), 0) * _hz(zone.get(VIB_HZ, 0))
            moved = moved + vibrato * np.sin(2 * math.pi * turns)
        where = np.concatenate([[0.0], np.cumsum(step * 2 ** (moved[:-1] / 1200))])
    if looped:
        where = np.where(where < loop + turn, where, loop + (where - loop) % turn)
    whole = where.astype(np.int64)
    f = (where - whole).astype(np.float32)
    # Four-point Hermite between samples: straight lines dull and alias a pitched-up recording.
    a, b, c, d = (
        font.samples.take(start + whole + i, mode="clip").astype(np.float32) / 32768
        for i in (-1, 0, 1, 2)
    )
    x = b + 0.5 * f * (c - a + f * (2 * a - 5 * b + 4 * c - d + f * (3 * (b - c) + d - a)))
    corner = zone[FILTER] + zone.get(VELOCITY_FILTER, 0) * (1 - velocity / 127)
    peak_db = max(zone.get(RESONANCE, 0), 0) / 10

    def filtered(cents: float) -> np.ndarray:
        hz = _hz(cents)
        return x if hz > 16_000 else _low_pass(x, max(hz, 60.0), peak_db)

    opens = zone.get(MOD_ENV_FILTER, 0)
    if opens:  # the filter follows its envelope: a crossfade between the ends of its travel
        mix = _envelope(zone, MOD_ENV, key, t, held)
        x = filtered(corner) * (1 - mix) + filtered(corner + opens) * mix
    else:
        x = filtered(corner)
    # The standard's concave velocity curve, then the font's own attenuation at 40 %: what the
    # EMU8000 did, what FluidSynth does, and what every font is balanced for.
    loss = zone[VELOCITY_LOUDNESS] / 10 * min(1.0, -40 / 96 * math.log10(velocity / 127))
    loss += 0.4 * max(zone.get(ATTENUATION, 0), 0) / 10
    x = x * _envelope(zone, VOL_ENV, key, t, held) * 10 ** (-loss / 20)
    edge = min(240, n)
    x[-edge:] *= np.linspace(1, 0, edge)  # 5 ms: a sample's end is not a click
    side = (min(max(zone.get(PAN, 0), -500), 500) / 500 + 1) * math.pi / 4
    return np.stack([x * math.cos(side), x * math.sin(side)]) * math.sqrt(2)


def _hz(cents: float) -> float:
    return 8.176 * 2 ** (cents / 1200)


def _play(font: Font, sound: Sound) -> np.ndarray:
    """One key of an instrument: the sum of the zones it lands in."""
    bank, program, key, velocity, held = sound
    parts = []
    for zone in font.zones(bank, program):
        (low, high), (soft, loud) = _range(zone[KEYS]), _range(zone[VELOCITIES])
        if low <= key <= high and soft <= velocity <= loud:
            parts.append(_voice(font, zone, key, velocity, held))
    out = np.zeros((2, max((p.shape[1] for p in parts), default=1)), dtype=np.float32)
    for part in parts:
        out[:, : part.shape[1]] += part
    return out


def font_spec() -> vendor.ModelSpec:
    return next(m for m in vendor.load_manifest().models if m.name == FONT)


@functools.lru_cache(maxsize=1)
def _font(file: Path) -> Font:
    return Font(file)


def font() -> Font:
    """The SoundFont, fetched (32 MB, sha256 checked) the first time a score is played."""
    spec = font_spec()
    with cache.lock("soundfont"):
        if not vendor.model_present(spec):
            try:
                vendor.fetch_model(spec, source_dir=None, download=True)
            except (vendor.VendorError, OSError) as exc:
                raise KinetixError(
                    f"score: its instruments (32 MB, once) could not be fetched: {exc}",
                    fix="go online and run `uv run kinetix models --download`",
                ) from exc
        return _font(vendor.model_path(spec))


# --- the performance ----------------------------------------------------------------------


def synth(score: Score, font: Font) -> np.ndarray:
    """(2, samples) float64 in -PEAK..PEAK; beat i starts at sample i * 60 / bpm * RATE."""
    rng = np.random.default_rng([SCORE_VERSION, score.seed])
    beat_s = 60.0 / score.bpm
    end = round(score.seconds * RATE)
    ringing = not (score.cut or score.reverse)
    mix = np.zeros((2, end + (8 * RATE if ringing else 0)), dtype=np.float32)
    placed: list[tuple[Sound, int, float, float]] = []  # (sound, sample, left, right gain)
    for track in score.tracks:
        for note in track.notes:
            late = 0.0
            if abs(note.beat - round(note.beat)) > 1e-6:  # on the beat is exact: edits cut there
                late = score.humanise * float(np.clip(rng.normal(0, 0.008), -0.016, 0.016))
                if abs(note.beat % 1 - 0.5) < 1e-6:  # swing 1 = the last third of the beat
                    late += score.swing * beat_s / 6
            at = round((note.beat * beat_s + late) * RATE)
            gain = track.volume * score.level(note.beat)
            gain *= 1 + score.humanise * float(rng.uniform(-0.2, 0.1))
            # Balance, not pan: the recording is stereo, its far side is turned down.
            sides = gain * min(1.0, 1 - track.pan), gain * min(1.0, 1 + track.pan)
            velocity, held = max(1, round(note.velocity * 127)), round(note.beats * beat_s, 4)
            for key in note.keys:
                placed.append(((track.bank, track.program, key, velocity, held), at, *sides))
    # A pattern played fifty times is one recording; numpy lets the threads run side by side.
    sounds = list(dict.fromkeys(sound for sound, *_ in placed))
    with ThreadPoolExecutor(max_workers=8) as pool:
        played = dict(zip(sounds, pool.map(functools.partial(_play, font), sounds), strict=True))
    for sound, at, left, right in placed:
        n = min(played[sound].shape[1], mix.shape[1] - at)
        for side, gain in enumerate((left, right)):
            mix[side, at : at + n] += played[sound][side, :n] * gain
    if score.reverb > 0:
        mix += 1.2 * score.reverb * sfx.reverb(mix, 1.0 + 2.0 * score.reverb, 5000.0)
    if score.reverse:
        mix = mix[:, ::-1] * np.clip(np.arange(end) / 480, 0, 1)  # it starts inside a note
    mix = mix / max(float(np.abs(mix).max()), 1e-9)
    if ringing:  # until the last notes have died away (-60 dB), never less than the bars
        mix = mix[:, : max(end, int(np.flatnonzero(np.abs(mix).max(axis=0) > 1e-3)[-1]) + 1)]
    edge = min(240, mix.shape[1])
    mix[:, -edge:] *= np.linspace(1, 0, edge)
    # A soft knee takes the few highest peaks down, so a piece is as loud as a mastered one.
    mix = np.tanh(1.5 * mix)
    return mix * (sfx.PEAK / max(float(np.abs(mix).max()), 1e-9))


def read(file: Path) -> Score:
    return _read(file)[1]


def _read(file: Path) -> tuple[str, Score]:
    try:
        text = file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise KinetixError(
            f"score not found or not text: {file}", fix="score:<a .json file, relative to the edit>"
        ) from exc
    return text, parse(text, file.name)


def path(file: Path) -> Path:
    """The cached WAV of a score file, by its content: performed on first use."""
    text, score = _read(file)
    key = cache.key_of("score", SCORE_VERSION, font_spec().sha256, text)
    out = cache.entry("score", key, ".wav")
    if not out.is_file():
        sfx.write_wav(out, synth(score, font()))
    return out
