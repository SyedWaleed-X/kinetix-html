"""Hear an exported film: what is wrong with its sound, where, and what to change.

    heard = hear.hear(Path("out.mp4"), placed=hear.placed_from_tracks(tracks, folder, fps),
                      words=[(0.05, 0.42, "Squeeze"), ...], plan=EDIT_PLAN_text)
    heard.findings  # worst first: time, what is wrong in plain words, the fix in k.audio terms
    heard.picture   # one PNG: spectrogram, picture motion, cuts, placed sounds, words, findings

Everything is measured on the decoded file (law 1). `placed` (the edit's own k.audio calls)
adds what a file alone cannot say: each sound is rebuilt by the export's rules, so "how loud is
the voice against everything else" is a measurement, not a guess. The rebuilt mix is checked
against the file first; where the file holds something else, nothing is claimed from it.

Every threshold was set on sounds broken on purpose (bench/ear_breaks.py: 13 films, 23 defects,
2-3 severities). What the numbers cannot hear (is the music any good?) is not claimed.
"""

from __future__ import annotations

import json
import math
import re
import wave
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.sparse import csr_array

from kinetix import cache, media, sfx, watch
from kinetix.errors import KinetixError
from kinetix.export import EDGE_FADE_S
from kinetix.media import FFMPEG_FIX
from kinetix.proc import require, run_bytes

RATE = 48_000
Word = tuple[float, float, str]  # start s, end s, text (lyrics.Heard.words)
Curve = tuple[tuple[float, float], ...]  # (s, gain) stops, joined linearly, held outside


@dataclass(frozen=True, slots=True)
class Placed:
    """One k.audio call, in seconds."""

    name: str  # as the edit wrote it: 'sfx:impact?seed=2', 'clips/song.mp3'
    path: Path
    at: float
    gain: Curve
    start: float = 0.0  # seconds into the file
    length: float | None = None  # None: to the file's end

    @property
    def kind(self) -> str:
        """impact, whoosh, ... for an sfx; 'music' for a cue; 'file' for anything else."""
        if self.name.startswith("music:"):
            return "music"
        return self.name[4:].split("?")[0] if self.name.startswith(sfx.SCHEME) else "file"


@dataclass(frozen=True, slots=True)
class Stem:
    """A placed sound as it reaches the mix: cut, faded, gained, from sample `start`."""

    placed: Placed
    start: int
    wav: np.ndarray  # (2, samples) float32


def placed_from_tracks(tracks: Sequence[dict[str, Any]], folder: Path, fps: float) -> list[Placed]:
    """The edit's audio tracks (`plan.audio`: src, at, gain, from, length in frames)."""
    out = []
    for track in tracks:
        name, gain = str(track["src"]), track["gain"]
        stops = [[0, gain]] if isinstance(gain, int | float) else gain
        length = track.get("length")
        out.append(
            Placed(
                name=name,
                path=sfx.path(name, folder) if sfx.is_sfx(name) else (folder / name).resolve(),
                # the export's adelay takes whole milliseconds: so does the rebuilt mix
                at=round(track["at"] / fps * 1000) / 1000,
                gain=tuple((f / fps, float(g)) for f, g in stops),
                start=float(track.get("from") or 0),
                length=length / fps if length else None,
            )
        )
    return out


def spoken(placed: Sequence[Placed]) -> list[Word]:
    """The words of every placed voice in film seconds, from the captions `voice` and `talk` leave
    beside their files (vo.captions.json, talk.json). Words outside the part played are dropped."""
    words: list[Word] = []
    for p in placed:
        beside = (p.path.with_suffix(".captions.json"), p.path.with_suffix(".json"))
        said = next((json.loads(f.read_text("utf-8")) for f in beside if f.is_file()), [])
        phrases = said.get("captions", []) if isinstance(said, dict) else said
        last = p.start + (p.length if p.length is not None else math.inf)
        words += [
            (p.at + w["start_s"] - p.start, p.at + w["end_s"] - p.start, w["text"])
            for phrase in phrases
            for w in phrase["words"]
            if p.start <= w["start_s"] and w["end_s"] <= last
        ]
    return sorted(words)


def decode(src: Path, seconds: float = 0.0) -> np.ndarray:
    """(2, samples) float32 at RATE; mono is heard from both sides."""
    if src.suffix == ".wav":
        # the synthesised effects: 80 of them in one fight, 60 ms each through ffmpeg
        with wave.open(str(src), "rb") as file:
            if (file.getframerate(), file.getsampwidth(), file.getnchannels()) == (RATE, 2, 2):
                raw = file.readframes(file.getnframes())
                return np.frombuffer(raw, "<i2").reshape(-1, 2).T.astype(np.float32) / 32768
    cmd = [require("ffmpeg", fix=FFMPEG_FIX), "-v", "error"]
    cmd += ["-t", f"{seconds:.3f}"] if seconds else []
    cmd += ["-i", str(src), "-vn", "-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"]
    return np.frombuffer(run_bytes(cmd), np.float32).reshape(-1, 2).T.copy()


def stems(placed: Sequence[Placed], samples: int) -> list[Stem]:
    """Every placed sound rebuilt by the export's rules (`export._audio_track`)."""
    need: dict[Path, float] = {}
    for p in placed:
        end = p.start + (p.length if p.length is not None else samples / RATE - p.at)
        need[p.path] = max(need.get(p.path, 0.0), end + 1.0)
    files = {path: decode(path, seconds) for path, seconds in need.items()}
    out = []
    fade = int(EDGE_FADE_S * RATE)
    for p in placed:
        first, at = round(p.start * RATE), round(p.at * RATE)
        last = None if p.length is None else first + round(p.length * RATE)
        wav = files[p.path][:, first:last][:, : max(samples - at, 0)].copy()
        if wav.shape[1] < 2 * fade:
            continue
        if p.start > 0:
            wav[:, :fade] *= np.linspace(0, 1, fade, dtype=np.float32)
        if p.length is not None:
            wav[:, -fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
        t = at / RATE + np.arange(wav.shape[1]) / RATE
        wav *= np.interp(t, [s for s, _ in p.gain], [g for _, g in p.gain]).astype(np.float32)
        out.append(Stem(p, at, wav))
    return out


# ---- what is measured ------------------------------------------------------------------

HOP = 480  # 10 ms: the clock of every curve below
FFT = 2048
FRAME_S = HOP / RATE
# Third-octave bands, 31 Hz to 16 kHz.
BANDS = 31.25 * 2 ** (np.arange(28) / 3)
FLOOR = 1e-9  # -90 dBFS: quieter than this is nothing
# How much each band carries of a voice's words (ANSI S3.5, the shape, 160 Hz-8 kHz).
SPEECH = np.interp(
    np.log2(BANDS),
    np.log2([125, 200, 400, 1000, 2000, 4000, 8000, 10000]),
    [0.0, 0.5, 0.8, 0.9, 1.0, 0.8, 0.3, 0.0],
)


def _bank() -> np.ndarray:
    """(bands, bins): each FFT bin shared between the two nearest band centres."""
    at = np.log2(np.maximum(np.fft.rfftfreq(FFT, 1 / RATE), 1.0) / BANDS[0]) * 3
    return np.maximum(0.0, 1 - np.abs(np.arange(len(BANDS))[:, None] - at[None, :]))


# Sparse: 28 x 1025 with two entries a bin. As a dense product, 80 stems took a minute of BLAS
# threads fighting each other.
_BANK = csr_array(_bank().astype(np.float32))


def band_power(mono: np.ndarray, frames: int, start: int = 0) -> np.ndarray:
    """(bands, frames) power of a sound that begins at sample `start` of the film."""
    out = np.zeros((len(BANDS), frames), np.float32)
    first = start // HOP
    pad = np.concatenate([np.zeros(FFT // 2 + start % HOP), mono, np.zeros(FFT)])
    count = min(frames - first, (len(pad) - FFT) // HOP + 1)
    if count <= 0:
        return out
    window = np.hanning(FFT).astype(np.float32)
    view = np.lib.stride_tricks.sliding_window_view(pad.astype(np.float32), FFT)[::HOP][:count]
    for a in range(0, count, 2048):  # 20 s at a time: the spectra of a long song are 1 GB
        spec = np.abs(np.fft.rfft(view[a : a + 2048] * window, axis=1)) ** 2
        out[:, first + a : first + a + len(spec)] = _BANK @ spec.T * (4 / FFT**2)
    return out


def db(power: np.ndarray | float) -> Any:  # noqa: ANN401 (an array or a float, as given)
    return 10 * np.log10(np.asarray(power) + FLOOR)


@dataclass(slots=True)
class Film:
    """Everything the checks read: arrays only, so a test can build one without a file."""

    wav: np.ndarray  # (2, samples) at RATE
    fps: float = 60.0
    change: np.ndarray = field(default_factory=lambda: np.zeros(0))  # picture_change
    stems: list[Stem] = field(default_factory=list)
    words: Sequence[Word] = ()
    plan: str = ""
    power: np.ndarray = field(init=False)  # band_power of the film
    parts: list[np.ndarray] = field(init=False)  # ... of each stem

    def __post_init__(self) -> None:
        frames = self.wav.shape[1] // HOP
        self.power = band_power(self.wav.mean(axis=0), frames)
        self.parts = [band_power(s.wav.mean(axis=0), frames, s.start) for s in self.stems]

    @property
    def seconds(self) -> float:
        return self.wav.shape[1] / RATE


def picture_change(frames: np.ndarray) -> np.ndarray:
    """How far each of `watch.decode`'s frames is from the one before (gray levels)."""
    return np.concatenate([[0.0], np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))])


@dataclass(frozen=True, slots=True)
class Finding:
    rule: str
    at: float
    until: float
    weight: float  # 0..1: how much a listener would mind
    what: str
    fix: str


# ---- the checks: each reads a Film and returns findings ----------------------------------


def _frames(a: float, b: float, count: int) -> slice:
    """The curve frames of [a, b) s: at least one, inside the film."""
    first = min(max(int(a / FRAME_S), 0), max(count - 1, 0))
    return slice(first, min(max(int(np.ceil(b / FRAME_S)), first + 1), count))


def _runs(flags: np.ndarray) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(np.concatenate([[0], flags.astype(np.int8), [0]])))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist(), strict=True))


def _gain(stem: Stem, at: float) -> float:
    return float(np.interp(at, [s for s, _ in stem.placed.gain], [g for _, g in stem.placed.gain]))


def voices(film: Film) -> list[int]:
    """The stems that speak the words: files whose sound follows them (10 dB over its gaps).
    A song with lyrics does not: its band plays on between the words."""
    count = film.power.shape[1]
    said = np.zeros(count, bool)
    for a, b, _ in film.words:
        said[_frames(a, b, count)] = True
    files: dict[Path, list[int]] = {}  # a talk cut into ten pieces is one voice
    for i, stem in enumerate(film.stems):
        if stem.placed.kind == "file":
            files.setdefault(stem.placed.path, []).append(i)
    out: list[int] = []
    for group in files.values():
        level = np.sum([film.parts[i][8:22] for i in group], axis=0).sum(axis=0)
        on = np.zeros(count, bool)
        for i in group:
            stem = film.stems[i]
            on[_frames(stem.start / RATE, (stem.start + stem.wav.shape[1]) / RATE, count)] = True
        words, gaps = level[on & said], level[on & ~said]
        if len(words) < 0.3 * max(1, on.sum()):
            continue
        # A tight cut leaves no gap to compare with: words over nearly all of it are enough.
        if len(words) > 0.9 * on.sum() or db(np.median(words)) - db(np.median(gaps)) > 10:
            out += group
    return out


# Clean speech in three mixes: >= 0.58. Music raised to 3 dB over the voice: ~0.51, 8 dB: ~0.35.
CLEAR = 0.53
FREED = 0.7  # what the fix aims at: every word in the stretch clears the bar, not their average


def clarity(voice: np.ndarray, rest: np.ndarray) -> float:
    """0..1, the articulation index's idea: per band, how far the voice stands over the rest
    (-15 dB: nothing, +15 dB: all of it), weighted by how much that band carries of words."""
    over = np.clip((db(voice.mean(axis=1)) - db(rest.mean(axis=1)) + 15) / 30, 0, 1)
    return float((over * SPEECH).sum() / SPEECH.sum())


def buried_words(film: Film) -> list[Finding]:
    """Words that the music or an effect covers."""
    spoken = voices(film)
    if not spoken:
        return []
    others = [i for i in range(len(film.stems)) if i not in spoken]
    if not others:
        return []
    voice = np.sum([film.parts[i] for i in spoken], axis=0)
    rest = np.sum([film.parts[i] for i in others], axis=0)
    count = film.power.shape[1]
    words = [w for w in film.words if w[0] < film.seconds]
    bad = []
    for i, (a, b, _) in enumerate(words):
        # With its neighbours: a short "of" alone is quiet in anyone's mouth.
        if i and a - words[i - 1][1] < 0.3:
            a = words[i - 1][0]
        if i + 1 < len(words) and words[i + 1][0] - b < 0.3:
            b = words[i + 1][1]
        span = _frames(a, b, count)
        bad.append(clarity(voice[:, span], rest[:, span]) < CLEAR)
    out = []
    for first, last in _runs(np.array(bad)):
        group = words[first:last]
        a, b = group[0][0], group[-1][1]
        if len(group) < 2 or b - a < 0.3:  # one swallowed "the" is how people talk
            continue
        span = _frames(a, b, count)
        covering, score = rest[:, span], clarity(voice[:, span], rest[:, span])
        share = 1.0
        while share > 0.1 and clarity(voice[:, span], covering * share**2) < FREED:
            share *= 0.9
        heavy = {i: float((film.parts[i][:, span].mean(axis=1) * SPEECH).sum()) for i in others}
        names = [film.stems[i].placed.name for i in sorted(heavy, key=heavy.__getitem__)[::-1]
                 if heavy[i] > 0.2 * sum(heavy.values())]  # fmt: skip
        said = " ".join(w[2] for w in group)
        said = said if len(said) < 50 else f"{said[:30]} ... {said[-15:]}"
        out.append(
            Finding("voice_buried", a, b, min(1.0, 0.6 + (CLEAR - score) + 0.05 * len(group)),
                    f'"{said}" is covered by {" + ".join(names)}',
                    f"multiply {'its' if len(names) == 1 else 'their'} gain by {share:.2f} from "
                    f"{max(a - 0.2, 0):.1f} to {b + 0.2:.1f} s")
        )  # fmt: skip
    return out


# Sounds that strike, so a viewer ties them to one moment of the picture.
# A shing or a glitch is a texture: one drew a title on for half a second and was "late".
HITS = ("impact", "sub", "braam")


def moment(stem: Stem) -> float:
    """The second a hit strikes: where its first half second reaches half its peak."""
    power = (stem.wav[:, : RATE // 2] ** 2).sum(axis=0)
    step = RATE // 200  # 5 ms
    level = np.sqrt(np.add.reduceat(power, np.arange(0, len(power), step)))
    return stem.start / RATE + float(np.argmax(level >= 0.5 * level.max())) * 0.005


def events(change: np.ndarray, fps: float) -> list[tuple[float, float]]:
    """(s, strength) of every moment the picture jumps: a cut, a flash, an impact. Strength is
    the change (gray levels) over what the half second around it does anyway."""
    if len(change) < 3:
        return []
    reach = max(2, round(0.5 * fps))
    pad = np.pad(change, reach, mode="reflect") if len(change) > reach else change
    around = np.array(
        [np.median(pad[i : i + 2 * reach + 1]) for i in range(len(pad) - 2 * reach)]
        if len(change) > reach
        else [np.median(change)] * len(change)
    )
    over = change - 2 * around
    near = max(1, round(0.05 * fps))
    out = []
    for i in np.flatnonzero(over > 3.0):
        window = over[max(0, i - near) : i + near + 1]
        if over[i] == window.max() and (not out or i / fps - out[-1][0] > 0.05):
            out.append((float(i / fps), float(over[i])))
    return out


def onset_strength(power: np.ndarray) -> np.ndarray:
    """Per 10 ms: how much louder (dB, mean over bands that are audible) it just became."""
    level = db(power)
    level = np.maximum(level, level.max() - 60)
    rise = np.zeros(power.shape[1])
    rise[2:] = np.maximum(level[:, 2:] - level[:, :-2], 0).mean(axis=0)
    return rise


def loudness(power: np.ndarray) -> np.ndarray:
    """Per 10 ms: dB as an ear weighs it (A-weighting), smoothed over 50 ms."""
    f2 = BANDS**2
    a = 12194**2 * f2**2 / (
        (f2 + 20.6**2) * np.sqrt((f2 + 107.7**2) * (f2 + 737.9**2)) * (f2 + 12194**2)
    )  # fmt: skip
    weighted = (power * ((a * 1.2589) ** 2)[:, None]).sum(axis=0)
    return db(np.convolve(weighted, np.ones(5) / 5, "same"))


def joins(film: Film, spoken: list[int]) -> list[tuple[float, int, int]]:
    """(s, stem that ends, stem that takes over): where one piece of music is cut to another."""
    beds = [
        i
        for i, s in enumerate(film.stems)
        if s.placed.kind in ("file", "music") and i not in spoken and s.wav.shape[1] > 2 * RATE
    ]
    out = []
    for i in beds:
        end = (film.stems[i].start + film.stems[i].wav.shape[1]) / RATE
        for j in beds:
            start = film.stems[j].start / RATE
            if i != j and start > 0.5 and abs(end - start) < 0.15:
                out.append((start, i, j))
    return out


def grid(onsets: np.ndarray) -> tuple[float, float]:
    """(period s, share of the onset energy on the beat) of some seconds of music."""
    rise = onsets - onsets.mean()
    n = len(rise)
    spec = np.fft.rfft(rise, 4 * n)
    auto = np.fft.irfft(np.abs(spec) ** 2)[: n // 2] / (n - np.arange(n // 2))
    lags = np.arange(int(0.3 / FRAME_S), min(int(1.0 / FRAME_S), len(auto)))
    if not len(lags) or auto[0] <= 0:
        return 0.0, 0.0
    best = int(lags[np.argmax(auto[lags])])
    share = float(auto[best] / auto[0])
    # The same peak four beats on pins the period to 2.5 ms: rounded to 10, the grid had
    # drifted 60 ms after 8 s and an unbroken song read as broken.
    far = np.arange(4 * best - 4, min(4 * best + 5, len(auto)))
    period = float(far[np.argmax(auto[far])]) / 4 if len(far) == 9 else float(best)
    return period * FRAME_S, share


def slip(before: np.ndarray, after: np.ndarray, period: float) -> float:
    """How far (s) the pulse of `after` sits off the pulse of `before` (0 = it runs on): the
    shift at which their onsets, folded on the beat, look most alike."""
    beat = round(period / FRAME_S)
    if min(len(before), len(after)) < 4 * beat:
        return 0.0

    def folded(onsets: np.ndarray, first: float) -> np.ndarray:
        phase = (first + np.arange(len(onsets)) * FRAME_S) / period % 1.0
        at = np.minimum((phase * beat).astype(int), beat - 1)
        shape = np.bincount(at, onsets, beat) / np.maximum(np.bincount(at, minlength=beat), 1)
        return shape - shape.mean()

    old, new = folded(before, -len(before) * FRAME_S), folded(after, 0.0)
    fits = [float(old @ np.roll(new, k)) for k in range(beat)]
    k = int(np.argmax(fits))
    # Half a beat off, the off-beat hats still line up: the true place wins by as little as 6 %.
    if fits[k] < 1.03 * max(fits[-1], fits[0], fits[1]):
        return 0.0
    return (k if k <= beat // 2 else k - beat) * FRAME_S


def bad_joins(film: Film) -> list[Finding]:
    """Where one piece of music is cut to another: does the beat run on?"""
    out = []
    count = film.power.shape[1]
    for t, i, j in joins(film, voices(film)):
        a, b = film.parts[i], film.parts[j]
        left, right = _frames(t - 8, t, count), _frames(t, t + 8, count)
        pulse, following = onset_strength(a)[left], onset_strength(b)[right]
        period, steady = grid(pulse)
        _, steady_after = grid(following)
        if min(steady, steady_after) > STEADY:
            late = slip(pulse, following, period)
            if abs(late) > SLIP_S:
                out.append(
                    Finding("join_beat", t, t, 0.8,
                            f"the beat breaks at the song join: the new part comes "
                            f"{abs(late) * 1000:.0f} ms {'late' if late < 0 else 'early'} on the "
                            "old pulse",
                            f"move that track's `from` by {-late:+.2f} s")
                )  # fmt: skip
    return out


STEADY, SLIP_S = 0.3, 0.05


def off_picture(film: Film) -> list[Finding]:
    """Placed hits against what the eye sees: early, late, or nothing there at all."""
    if not len(film.change):
        return []
    seen = events(film.change, film.fps)
    groups: list[list[int]] = []
    times = {i: moment(s) for i, s in enumerate(film.stems) if s.placed.kind in HITS}
    for i in sorted(times, key=times.__getitem__):
        if groups and times[i] - times[groups[-1][0]] < 0.05:
            groups[-1].append(i)
        else:
            groups.append([i])
    # A picture that has its own hit accuses nobody else of missing it.
    taken = {at for at, _ in seen if any(-EARLY_S <= t - at <= LATE_S for t in times.values())}
    usual = float(np.median(loudness(film.power)))
    out = []
    for group in groups:
        t = times[group[0]]
        if not 0.2 < t < film.seconds - 0.2:
            continue
        names = " + ".join(dict.fromkeys(film.stems[i].placed.kind for i in group))
        near = [(at, s) for at, s in seen if abs(at - t) < 0.4]
        if any(-EARLY_S <= t - at <= LATE_S for at, _ in near):
            continue
        near = [(at - t, s) for at, s in near if at not in taken]
        strong = max(near, key=lambda g: g[1], default=None)
        if strong and strong[1] > STRONG:
            gap = strong[0]
            frames = round(gap * film.fps)
            out.append(
                Finding("hit_off", t, t, min(1.0, 0.5 + abs(gap)),
                        f"the {names} lands {abs(gap) * 1000:.0f} ms "
                        f"{'before' if gap > 0 else 'after'} its picture ({t + gap:.2f} s)",
                        f"move its `at` by {frames:+d} frames")
            )  # fmt: skip
        elif (
            film.change[slice(*_at(film, t, 0.25))].max(initial=0.0) < STILL
            # a faint tick under the music needs no picture; a blow as loud as the film does
            and max(loudness(film.parts[i])[_frames(t, t + 0.2, film.power.shape[1])].max()
                    for i in group) > usual - 8
        ):  # fmt: skip
            out.append(
                Finding("sound_nothing", t, t, 0.5, f"{names} with nothing on screen",
                        "put a cut, a push or a flash on it, or remove the sound")
            )  # fmt: skip
    return out


EARLY_S, LATE_S, STRONG, STILL = 0.07, 0.09, 12.0, 2.0


def _at(film: Film, t: float, reach: float) -> tuple[int, int]:
    return max(0, round((t - reach) * film.fps)), round((t + reach) * film.fps) + 1


def holes(film: Film) -> list[Finding]:
    """Digital silence nobody asked for. Silence before a hit is a tool: it is left alone when
    the edit's gains wrote it, the plan names it, or the sound comes back clearly louder."""
    count = film.power.shape[1]
    step = film.wav[:, : count * HOP].reshape(2, count, HOP)
    level = db((step**2).mean(axis=(0, 2)))
    loud = loudness(film.power)
    out = []
    for a, b in _runs(level < SILENT_DB):
        start, end = a * FRAME_S, b * FRAME_S
        if end - start < 0.1:
            continue
        before = level[max(0, a - 50) : a]
        if a < 5 or len(before) < 5:
            if end - start > 0.5:
                out.append(Finding("hole", start, end, 0.5,
                                   f"the film opens on {end - start:.1f} s of dead silence",
                                   "start the music or a room tone at frame 0"))  # fmt: skip
            continue
        if b > count - 5:
            if end - start > 1.0:
                out.append(Finding("hole", start, end, 0.5,
                                   f"the last {end - start:.1f} s are dead silence",
                                   "let the music ring to the last frame or end the picture "
                                   "with it"))  # fmt: skip
            continue
        playing = [s for s in film.stems
                   if s.start < start * RATE and s.start + s.wav.shape[1] > end * RATE]  # fmt: skip
        written = playing and all(_gain(s, (start + end) / 2) < 0.01 for s in playing)
        faded = before[-10:].mean() < before.max() - 15  # it rang out; nothing was cut
        drop = loud[b : b + 30].max() > loud[max(0, a - 100) : a].max() + 4
        if written or faded or drop or _planned(film.plan, start, end):
            continue
        out.append(
            Finding("hole", start, end, min(1.0, 0.6 + (end - start) / 2),
                    f"{end - start:.2f} s of dead digital silence in the middle of the sound",
                    "a track ends or a file has a gap here: extend its `length` or lay another "
                    "under it; if you want the silence, write it as a gain of 0")
        )  # fmt: skip
    return out


SILENT_DB = -70.0
QUIET = re.compile(r"(?i)silen|quiet|breath|hush|mute|sound (?:cuts|drops) out|no sound")


def _planned(plan: str, start: float, end: float) -> bool:
    """Does the plan's table ask for silence in these seconds?"""
    said = watch.read_plan(plan)
    return any(QUIET.search(said.get(s, "")) for s in range(int(start), int(end) + 1))


def cut_ending(film: Film) -> list[Finding]:
    """The film stops while the sound is still at full level: no ring-out, no fade."""
    loud = loudness(film.power)
    if len(loud) < 400:
        return []
    last, body = loud[-16:-3].mean(), np.percentile(loud[-400:-16], 75)
    if body < -45 or last < body - END_DB:
        return []
    return [
        Finding("cut_ending", film.seconds - 0.1, film.seconds, 0.7,
                "the sound is cut off at full level on the last frame",
                "end on a downbeat and fade the music's gain to 0 over the last second, or let "
                "the last hit ring")
    ]  # fmt: skip


END_DB = 8.0


def channels(film: Film) -> list[Finding]:
    """Sides that cancel on one speaker (a phone), or a film that leans to one side."""
    left, right = film.wav
    out = []
    power = float((left**2).mean() + (right**2).mean()) / 2 + FLOOR
    kept = db(float((((left + right) / 2) ** 2).mean()) / power)
    if kept < MONO_DB:
        out.append(
            Finding("antiphase", 0, film.seconds, 0.9,
                    f"left and right cancel: {-kept:.0f} dB of it vanishes on a phone or any one "
                    "speaker",
                    "a source has one side flipped: ffmpeg -i in.wav -af \"pan=stereo|c0=c0|c1=-1*"
                    "c1\" out.wav, or use one side")
        )  # fmt: skip
    lean = float(db((left**2).mean()) - db((right**2).mean()))
    if abs(lean) > LEAN_DB:
        side = "left" if lean > 0 else "right"
        out.append(
            Finding("lopsided", 0, film.seconds, 0.6, f"it leans {abs(lean):.0f} dB to the {side}",
                    "a one-sided source: ffmpeg -i in.wav -af \"pan=stereo|c0=c0|c1=c0\" out.wav")
        )  # fmt: skip
    return out


MONO_DB, LEAN_DB = -5.0, 5.0


def unheard(film: Film) -> list[Finding]:
    """Effects the edit pays for that nobody can hear under the rest."""
    out = []
    for i, stem in enumerate(film.stems):
        if stem.placed.kind in ("file", "music"):
            continue
        rest = np.maximum(film.power - film.parts[i], 1e-8)  # -80 dB: a quiet room
        # a 100 ms stretch in which three bands stand within reach of what masks them
        over = uniform_filter1d(film.parts[i][3:26] / rest[3:26], 10, axis=1)
        best = float(db(np.sort(over, axis=0)[-3]).max())
        if best < MASKED_DB:
            at = moment(stem)
            gain = _gain(stem, at)
            out.append(
                Finding("unheard", stem.start / RATE, at, 0.3,
                        f"the {stem.placed.kind} cannot be heard under the rest",
                        f"raise {stem.placed.name} gain to "
                        f"{min(1.0, gain * 10 ** ((AUDIBLE_DB - best) / 20)):.2f} (now {gain:.2f})"
                        " or remove it")
            )  # fmt: skip
    return out


MASKED_DB, AUDIBLE_DB = -8.0, 0.0


def same_sample(film: Film) -> list[Finding]:
    """One effect, the very same sound, again and again."""
    by: dict[str, list[float]] = {}
    for stem in film.stems:
        if stem.placed.kind not in ("file", "music"):
            by.setdefault(stem.placed.name, []).append(moment(stem))
    out = []
    for name, times in by.items():
        times.sort()
        near = [t for t in times if sum(abs(t - u) < 10 for u in times) >= SAME]
        if near:
            out.append(
                Finding("same_sample", near[0], near[-1], min(0.7, 0.2 + 0.05 * len(near)),
                        f"the identical {name} plays {len(near)} times",
                        "give each its own &seed= and vary seconds and gain")
            )  # fmt: skip
    return out


SAME = 4


def faults(film: Film) -> list[Finding]:
    """Damage inside the sound itself: gaps of a few ms, and flat-topped (clipped) waves."""
    level = np.abs(film.wav).max(axis=0)
    out = []
    step = RATE // 500  # 2 ms
    n = len(level) // step
    peaks = level[: n * step].reshape(n, step).max(axis=1)
    gaps = [
        a * step / RATE
        for a, b in _runs(peaks < 0.004)
        if 2 <= b - a <= 40  # 4-80 ms: a rest in the music fades into it, this does not
        and a > 6
        and b < n - 6
        and min(peaks[a - 4 : a].max(), peaks[b : b + 4].max()) > 0.06
    ]
    if len(gaps) >= 2:
        out.append(
            Finding("dropouts", gaps[0], gaps[-1], 0.9,
                    f"the sound drops out {len(gaps)} times for a few ms (first at "
                    f"{gaps[0]:.2f} s)", "a damaged source file: decode it again or replace it")
        )  # fmt: skip
    block = RATE // 50
    n = len(level) // block
    blocks = level[: n * block].reshape(n, block)
    top = blocks.max(axis=1)
    loud = (top > 0.5 * np.percentile(top, 95)) & (top > 0.05) if n else np.zeros(0, bool)
    if loud.any():
        flat = float(np.median((blocks[loud] > 0.9 * top[loud, None]).mean(axis=1)))
        if flat > FLAT_TOP:
            out.append(
                Finding("distorted", 0, film.seconds, 0.8,
                        "the loud parts are clipped flat: it sounds crushed and fuzzy",
                        "use a cleaner source, or lower the gains that were raised before it")
            )  # fmt: skip
    return out


FLAT_TOP = 0.06  # 13 clean mixes <= 0.047, 6 published edits <= 0.026, +18 dB into a clip 0.13+


def tone(film: Film) -> list[Finding]:
    """The film's balance against the range 13 mixes and 8 published tracks keep to."""
    if not film.power.any():
        return []
    level = db(film.power.mean(axis=1))

    def band(low: float, high: float) -> float:
        return float(level[(low <= BANDS) & (high >= BANDS)].mean())

    mud = band(200, 420) - (band(60, 160) + band(600, 2000)) / 2
    harsh = band(2400, 5200) - (band(700, 1700) + band(6500, 10500)) / 2
    air = band(9000, 14000) - band(400, 2000)
    lows = band(60, 160) > band(600, 2000) - 12  # a 1905 record has none: its age, not mud
    found = [
        ("mud", mud > 6 and lows, "muddy: 200-400 Hz stands {:.0f} dB over the rest", mud,
         "equalizer=f=300:t=q:w=1:g=-{:.0f}"),
        ("harsh", harsh > 5 and air >= -32, "harsh: 2.5-5 kHz stands {:.0f} dB over the rest",
         harsh, "equalizer=f=3600:t=q:w=1:g=-{:.0f}"),
        ("dull", air < -32, "dull, like through a wall: nothing above 6-8 kHz ({:.0f} dB)", air,
         ""),
    ]  # fmt: skip
    return [
        Finding(rule, 0, film.seconds, 0.5, what.format(value),
                f"ffmpeg -i in.wav -af {fix.format(min(value, 9))} out.wav on the loudest track"
                if fix else "use a better source: no EQ brings back what is not there")
        for rule, wrong, what, value, fix in found if wrong
    ]  # fmt: skip


CHECKS: tuple[Callable[[Film], list[Finding]], ...] = (
    buried_words, bad_joins, off_picture, holes, cut_ending, channels, unheard, same_sample,
    faults, tone,
)  # fmt: skip


def judge(film: Film) -> list[Finding]:
    """Every finding, worst first. Pure: arrays in, findings out."""
    found = [f for check in CHECKS for f in check(film)]
    return sorted(found, key=lambda f: (-f.weight, f.at))


# ---- the picture: the same sound for an agent's eyes -------------------------------------

WIDE, LEFT = 1500, 70
INK, DIM, RED = (235, 235, 235), (120, 120, 120), (80, 80, 255)  # BGR


def _write(image: np.ndarray, text: str, x: int, y: int, color: tuple[int, int, int]) -> None:
    ascii_only = text.encode("ascii", "replace").decode()
    cv2.putText(image, ascii_only, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1, cv2.LINE_AA)


def _lanes(spans: list[tuple[int, int, str]], lanes: int) -> list[tuple[int, int, int, str]]:
    """(lane, x0, x1, label): each label on the first line where it has room, else left out."""
    ends, out = [0] * lanes, []
    for x0, x1, label in sorted(spans):
        lane = next((i for i, end in enumerate(ends) if x0 >= end), None)
        if lane is not None:
            ends[lane] = max(x1, x0 + 7 * len(label)) + 4
            out.append((lane, x0, x1, label))
    return out


def draw(film: Film, findings: Sequence[Finding]) -> np.ndarray:
    """Spectrogram, picture motion with its jumps, placed sounds, words and findings (red,
    numbered as listed) on one time axis."""
    inner = WIDE - LEFT - 10
    scale = inner / max(film.seconds, 0.1)

    def x(t: float) -> int:
        return LEFT + round(min(max(t, 0.0), film.seconds) * scale)

    sound, motion, lane = 280, 70, 15
    tops = {"hear": 34, "see": 34 + sound + 8}
    tops["placed"] = tops["see"] + motion + 8
    tops["words"] = tops["placed"] + 6 * lane + 8
    image = np.full((tops["words"] + 4 * lane + 24, WIDE, 3), 18, np.uint8)
    level = np.clip((db(film.power) + 75) / 65, 0, 1)
    tall = cv2.resize((level[::-1] * 255).astype(np.uint8), (inner, sound))
    image[tops["hear"] : tops["hear"] + sound, LEFT : LEFT + inner] = cv2.applyColorMap(
        tall, cv2.COLORMAP_INFERNO
    )
    for hz in (60, 250, 1000, 4000, 12000):
        y = tops["hear"] + round(sound * (1 - (np.log2(hz / BANDS[0]) * 3 + 0.5) / len(BANDS)))
        _write(image, f"{hz} Hz", 4, y + 4, DIM)
    base = tops["see"] + motion
    if len(film.change):
        top = max(float(np.percentile(film.change, 99.5)), 8.0)
        for i, value in enumerate(film.change):
            high = round(min(value / top, 1.0) * motion)
            cv2.line(image, (x(i / film.fps), base), (x(i / film.fps), base - high), DIM, 1)
        for t, strength in events(film.change, film.fps):
            if strength > STRONG:
                cv2.line(image, (x(t), tops["see"]), (x(t), base), (90, 220, 90), 1)
    spans = [(x(s.start / RATE), x((s.start + s.wav.shape[1]) / RATE),
              s.placed.kind if s.placed.kind != "file" else s.placed.path.stem)
             for s in film.stems]  # fmt: skip
    for row, x0, x1, label in _lanes(spans, 6):
        y = tops["placed"] + row * lane
        cv2.rectangle(image, (x0, y), (max(x1, x0 + 2), y + lane - 3), (110, 80, 40), -1)
        _write(image, label, x0 + 2, y + 10, INK)
    for row, x0, _, label in _lanes([(x(a), x(b), w) for a, b, w in film.words], 4):
        _write(image, label, x0, tops["words"] + row * lane + 10, INK)
    for name, y in tops.items():
        _write(image, name, 4, y + 12, INK)
    step = next(s for s in (1, 2, 5, 10, 30, 60) if film.seconds / s <= 30)
    for t in range(0, int(film.seconds) + 1, step):
        cv2.line(image, (x(t), 28), (x(t), 34), DIM, 1)
        _write(image, f"{t}s", x(t) + 2, image.shape[0] - 6, DIM)
    for n, f in enumerate(findings, 1):
        cv2.line(image, (x(f.at), 18), (x(f.at), image.shape[0] - 20), RED, 1)
        cv2.line(image, (x(f.at), 24), (x(f.until), 24), RED, 3)
        _write(image, f"{n} {f.rule}", min(x(f.at) + 2, WIDE - 110), 12, RED)
    return image


# ---- the one call --------------------------------------------------------------------------

HEAR_VERSION = 1  # part of the picture's cache key: bump when a verdict or the drawing changes
LISTED = 6


@dataclass(frozen=True, slots=True)
class Heard:
    findings: list[Finding]  # worst first, at most LISTED
    more: int  # findings not listed
    picture: str  # PNG: look at it when a finding surprises you
    note: str = ""  # what could not be judged, and why


def _proven(wav: np.ndarray, made: list[Stem]) -> float:
    """The gain the file has over the rebuilt mix; 0 when the file holds something else.
    (A podcast was normalised after its export: the same sound, 1.63 times as loud.)"""
    mix = np.zeros(wav.shape[1])
    for stem in made:
        mix[stem.start : stem.start + stem.wav.shape[1]] += stem.wav.mean(axis=0)
    real = wav.mean(axis=0)
    both, own = float(mix @ real), float(mix @ mix)
    alike = both / (np.sqrt(own * float(real @ real)) + FLOOR)
    return both / own if alike > 0.8 else 0.0


def hear(
    video: Path,
    placed: Sequence[Placed] = (),
    words: Sequence[Word] = (),
    plan: str = "",
    frames: tuple[np.ndarray, float] | None = None,
) -> Heard:
    """Judge the sound of an exported film. `placed`: `placed_from_tracks` of the edit's audio;
    `words`: the voice's (start s, end s, text); `plan`: EDIT_PLAN.md's text; `frames`:
    `watch.decode(video)` when the caller already has it (then ~1 s for 30 s of film; the
    picture decode is the rest of the time). No model."""
    info = media.probe(video)
    if info.audio is None:
        raise KinetixError(f"{video.name} has no sound", fix="add a k.audio(...) track")
    pictures, fps = frames or watch.decode(video)
    samples = round(len(pictures) / fps * RATE)
    wav = decode(video)[:, :samples]
    # Sound that ends before the picture is silence to a viewer (a travel film: 5 s of it).
    wav = np.pad(wav, ((0, 0), (0, samples - wav.shape[1])))
    made, note = stems(placed, wav.shape[1]), ""
    if not made:
        note = "no placed sounds given: voice, hits, joins and repeats were not checked"
    elif gain := _proven(wav, made):
        made = [Stem(s.placed, s.start, s.wav * np.float32(gain)) for s in made]
    else:
        made, note = [], "the file does not hold the mix this edit describes: export it again"
    film = Film(wav, fps, picture_change(pictures), made, words, plan)
    found = judge(film)
    key = cache.key_of("hear", HEAR_VERSION, info.sha256, [str(f) for f in found], list(words))
    out = cache.entry("hear", key, ".png")
    if not out.is_file():
        ok, png = cv2.imencode(".png", draw(film, found[:LISTED]))
        if not ok:
            raise KinetixError("could not encode the sound picture")
        with cache.atomic_output(out) as tmp:
            tmp.write_bytes(png.tobytes())
    return Heard(found[:LISTED], max(0, len(found) - LISTED), str(out), note)
