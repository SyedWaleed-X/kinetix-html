"""Sounds broken on purpose: the known truth `kinetix.hear` is calibrated on.

    python bench/ear_breaks.py <truth folder> <out folder>

<truth folder>/<film>.json holds {video, folder, fps, frames, tracks} (the edit's k.audio
calls) and optionally words [[start_s, end_s, text], ...]. Every break is made at a known time
in 2-3 severities, mixed and AAC-coded by the export's own rules, and written as
<out>/<id>.m4a + <id>.json. Media stays out of the repository. Seeded: the same set each run.
"""

from __future__ import annotations

import functools
import json
import sys
import zlib
from pathlib import Path

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import butter, sosfilt

from kinetix import hear
from kinetix.export import LIMIT
from kinetix.proc import feed, require

RATE = hear.RATE
# Thresholds are set on TUNE and reported on HELD (films no threshold has seen).
TUNE = ("ad2", "podcast", "cool", "stickman", "amv", "travel")
HELD = ("explainer", "stick2", "amv2", "hospital", "ad", "travel2", "lyric2")
MAX_S = {"amv2": 55.0, "lyric2": 45.0}  # long songs: a window is enough
HITS = ("impact", "sub", "braam", "shing", "glitch")


# One edit is mixed ~60 times: its files (a 4 min talk) are decoded once.
hear.decode = functools.lru_cache(maxsize=64)(hear.decode)  # ty: ignore[invalid-assignment]


def kind(track: dict) -> str:
    name = track["src"]
    return name.split(":")[1].split("?")[0] if name.startswith("sfx:") else "other"


def is_voice(film: str, track: dict) -> bool:
    return "vo" in track["src"] or (film == "podcast" and "main.mp4" in track["src"])


def is_music(film: str, track: dict) -> bool:
    return kind(track) == "other" and not is_voice(film, track)


def encode(out: Path, wav: np.ndarray, bitrate: str = "192k", rate: int = RATE) -> None:
    cmd = [require("ffmpeg", fix="install ffmpeg"), "-v", "error", "-y"]
    cmd += ["-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "-"]
    cmd += ["-ar", str(rate), "-c:a", "aac", "-b:a", bitrate, str(out)]
    result = feed(cmd, [wav.T.astype("<f4").tobytes()])
    if not result.ok:
        raise SystemExit(result.error_line)


def eq(wav: np.ndarray, low: float, high: float, db: float) -> np.ndarray:
    """A broad boost: the band itself added back on top."""
    band = sosfilt(butter(2, (low, high), "bandpass", fs=RATE, output="sos"), wav)
    return wav + (10 ** (db / 20) - 1) * band


class Film:
    def __init__(self, name: str, truth: dict) -> None:
        self.name, self.truth = name, truth
        self.fps = truth["fps"]
        self.seconds = min(truth["frames"] / self.fps, MAX_S.get(name, 1e9))
        self.tracks = [t for t in truth["tracks"] if t["at"] / self.fps < self.seconds]
        self.words = [w for w in truth.get("words", []) if w[1] < self.seconds]
        self.rng = np.random.default_rng(zlib.crc32(name.encode()))

    def mix(self, tracks: list[dict], seconds: float = 0.0) -> np.ndarray:
        n = round((seconds or self.seconds) * RATE)
        placed = hear.placed_from_tracks(tracks, Path(self.truth["folder"]), self.fps)
        total = np.zeros((2, n), np.float32)
        for stem in hear.stems(placed, n):
            total[:, stem.start : stem.start + stem.wav.shape[1]] += stem.wav
        return total

    def pick(self, low: float = 0.25, high: float = 0.7) -> float:
        return round(float(self.rng.uniform(low, high)) * self.seconds, 2)


def limited(wav: np.ndarray) -> np.ndarray:
    """The export's ceiling. A static tanh knee near it, not ffmpeg's look-ahead limiter."""
    ceiling = LIMIT
    over = np.abs(wav) > 0.8 * ceiling
    out = wav.copy()
    x = (np.abs(wav[over]) - 0.8 * ceiling) / (0.2 * ceiling)
    out[over] = np.sign(wav[over]) * ceiling * (0.8 + 0.2 * np.tanh(x))
    return out


def breaks(film: Film) -> list[dict]:
    """Every broken version of a film: dicts with kind, severity, at, until, wav, tracks..."""
    out: list[dict] = []
    tracks, fps, total = film.tracks, film.fps, film.seconds
    base = film.mix(tracks)
    music = [t for t in tracks if is_music(film.name, t)]
    others = [t for t in tracks if not is_music(film.name, t)]

    def add(
        name: str, severity: int, at: float, until: float, wav: np.ndarray, **extra: object
    ) -> None:
        out.append({"kind": name, "severity": severity, "at": at, "until": until,
                    "wav": limited(wav), "tracks": tracks,
                    "words": film.words, **extra})  # fmt: skip

    # --- untouched and harmless: nothing may fire that the plain film does not also fire
    add("control", 0, 0, 0, base)
    add("harmless_quieter", 0, 0, 0, base * 10 ** (-1 / 20))
    add("harmless_3db", 0, 0, 0, base * 10 ** (-3 / 20))
    add("harmless_reencode", 0, 0, 0, base, bitrate="112k")
    add("harmless_44k", 0, 0, 0, base, rate=44100)

    # --- 1 voice buried: the music under a 3 s stretch of words raised to a known speech-band SNR
    if any(is_voice(film.name, t) for t in tracks):
        voice = film.mix([t for t in tracks if is_voice(film.name, t)])
        rest = base - voice
        starts = [w[0] for w in film.words if w[0] < total - 3.5 and w[0] > 1.0]
        at = starts[int(film.rng.integers(len(starts)))]
        a, b = round(at * RATE), round((at + 3) * RATE)
        band = butter(2, (300, 4000), "bandpass", fs=RATE, output="sos")

        def level(x: np.ndarray) -> float:
            return float(np.sqrt(np.mean(sosfilt(band, x[:, a:b]) ** 2)) + 1e-9)

        for severity, snr in enumerate((2, -3, -8), 1):
            lift = level(voice) / level(rest) / 10 ** (snr / 20)
            gain = [[0, 1], [at - 0.2, 1], [at, lift], [at + 3, lift], [at + 3.2, 1]]
            changed = [
                t if is_voice(film.name, t) else {**t, "gain": times(t["gain"], gain, fps)}
                for t in tracks
            ]
            add("buried", severity, at, at + 3, film.mix(changed), tracks=changed, snr=snr)

    # --- 2 joins: a raw cut in the waveform, a level jump, a lost beat, a wrong key
    t = film.pick()
    i = round(t * RATE)
    for severity, size in enumerate((0.08, 0.2, 0.45), 1):
        # What an unfaded cut leaves: the wave jumps by `size` and settles within 30 ms.
        step = np.zeros_like(base)
        m = min(RATE // 4, base.shape[1] - i)
        step[:, i : i + m] = size * np.exp(-np.arange(m) / (0.03 * RATE))
        add("click", severity, t, t, base + step)
    bed = next((x for x in music if x["at"] == 0 and not x.get("from")), None)
    if bed is not None and total > 8:
        at_f = round(film.pick(0.35, 0.65) * fps)
        t = at_f / fps
        head = {**bed, "length": at_f}

        def joined(skip: float, gain: float = 1.0, src: str = "") -> list[dict]:
            g = times(bed["gain"], [[0, gain]], fps)
            tail = {**bed, "src": src or bed["src"], "at": at_f, "from": t + skip, "gain": g}
            rest = [x for x in music if x is not bed and x["at"] > at_f]
            return [head, tail, *rest, *others]

        for severity, db in enumerate((4, 7, 11), 1):
            # quieter after the join: a louder one would only meet the limiter
            new = joined(0.0, 10 ** (-db / 20))
            add("join_level", severity, t, t, film.mix(new), tracks=new)
        beat = film.truth.get("beat_s")
        if beat:
            for severity, part in enumerate((0.2, 0.35, 0.5), 1):
                new = joined(part * beat)
                add("join_beat", severity, t, t, film.mix(new), tracks=new)
            add("harmless_join", 0, t, t, film.mix(joined(0.0)), tracks=joined(0.0))
        shifted = film.truth.get("shifted", {})  # semitones -> a pitch-shifted copy of the bed
        for severity, (_, src) in enumerate(sorted(shifted.items(), key=lambda p: int(p[0])), 1):
            new = joined(0.0, 1.0, src)
            add("join_key", severity, t, t, film.mix(new), tracks=new)

    # --- 3 a hit off its picture: the hits on one moment all moved
    hits = [t for t in tracks if kind(t) in HITS and 1 < t["at"] / fps < total - 1]
    if hits:
        loud = max(hits, key=lambda t: t["gain"] if isinstance(t["gain"], int | float) else 0)
        for severity, ms in enumerate((100, 170, 260), 1):
            for sign in (-1, 1):
                by = round(sign * ms / 1000 * fps)
                moved = [t for t in hits if abs(t["at"] - loud["at"]) <= 3]
                new = [{**t, "at": t["at"] + by} if t in moved else t for t in tracks]
                at = (loud["at"] + by) / fps
                add("hit_off", severity, at, at, film.mix(new), tracks=new, ms=sign * ms)
    for severity, ms in enumerate((90, 150, 250), 1):
        by = round(ms / 1000 * RATE)
        late = np.concatenate([np.zeros((2, by), np.float32), base[:, :-by]], axis=1)
        add("all_late", severity, 0, total, late, ms=ms)

    # --- 4 an event without a sound (a flash put in the picture), a sound without an event
    quiet = film.truth.get("quiet_at")  # a still, silent-ish moment, measured once (see lab)
    if quiet:
        add("event_silent", 2, quiet, quiet, base, flash=quiet)
    still = film.truth.get("still_at")
    if still:
        for severity, gain in enumerate((0.5, 0.9), 1):
            new = [*tracks, {"src": "sfx:impact?seed=77", "at": round(still * fps), "gain": gain,
                             "from": 0, "length": None}]  # fmt: skip
            add("sound_nothing", severity, still, still, film.mix(new), tracks=new)

    # --- 5 clipping, crackle, dropouts
    peak = float(np.abs(base).max())
    for severity, db in enumerate((6, 12, 18), 1):
        crushed = np.clip(base * 10 ** (db / 20), -peak, peak)
        crushed *= np.sqrt(np.mean(base**2) / np.mean(crushed**2))  # as loud as before
        add("clipping", severity, 0, total, crushed)
    a, b = film.pick(0.2, 0.4), film.pick(0.6, 0.8)
    for severity, (rate, size) in enumerate(((4, 0.08), (12, 0.15), (30, 0.3)), 1):
        wav = base.copy()
        for at in film.rng.uniform(a, b, round(rate * (b - a))):
            i = round(at * RATE)
            wav[:, i : i + 3] += size * np.array([1, -0.8, 0.4]) * film.rng.choice([-1, 1])
        add("crackle", severity, a, b, wav)
    for severity, ms in enumerate((8, 20, 50), 1):
        wav = base.copy()
        for at in np.linspace(a, b, 4):
            i = round(at * RATE)
            wav[:, i : i + round(ms / 1000 * RATE)] = 0
        add("dropouts", severity, a, b, wav)

    # --- 6 looping: two bars (or 4 s) of the music repeated over and over
    if bed is not None and total >= 14:
        stem, rest = film.mix(music), film.mix(others)
        bar = 4 * (beat or 0.5)
        n = round(2 * bar * RATE)
        start = round(0.3 * total / bar) * bar
        i = round(start * RATE)
        for severity, seconds in enumerate((10, 16, 24), 1):
            m = round(seconds * RATE)
            if i + m > stem.shape[1]:
                continue
            wav = stem.copy()
            piece = stem[:, i : i + n]
            wav[:, i : i + m] = np.tile(piece, (1, m // n + 1))[:, :m]
            add("loop", severity, start, start + seconds, wav + rest)

    # --- 7 a hole of digital silence
    t = film.pick(0.3, 0.7)
    for severity, seconds in enumerate((0.25, 0.7, 2.0), 1):
        wav = base.copy()
        i, m, fade = round(t * RATE), round(seconds * RATE), 240
        wav[:, i : i + m] = 0
        wav[:, i - fade : i] *= np.linspace(1, 0, fade)
        add("hole", severity, t, t + seconds, wav)

    # --- 8 tone
    for severity, db in enumerate((6, 10, 14), 1):
        for name, low, high in (("mud", 180, 450), ("harsh", 2500, 5500)):
            wav = eq(base, low, high, db)
            wav *= np.sqrt(np.mean(base**2) / np.mean(wav**2))
            add(name, severity, 0, total, wav)
    for severity, hz in enumerate((6000, 3500, 2000), 1):
        add("dull", severity, 0, total, sosfilt(butter(4, hz, fs=RATE, output="sos"), base))

    # --- 9 one sample over and over
    at0 = film.pick(0.2, 0.4)
    for severity, count in enumerate((4, 6, 10), 1):
        same = [{"src": "sfx:whoosh?seconds=0.5&seed=3", "at": round((at0 + 0.9 * k) * fps),
                 "gain": 0.5, "from": 0, "length": None} for k in range(count)]  # fmt: skip
        same = [s for s in same if s["at"] / fps < total - 0.6]
        new = [*tracks, *same]
        add("same_sample", severity, at0, at0 + 0.9 * len(same), film.mix(new), tracks=new)

    # --- 10 the film stops where the music is loudest, not where it ends
    rms = np.sqrt(uniform_filter1d(base.mean(0).astype(np.float64) ** 2, RATE // 4) + 1e-12)
    span = rms[round(0.5 * total * RATE) : round(0.85 * total * RATE)]
    end = 0.5 * total + float(np.argmax(span)) / RATE
    wav = base[:, : round(end * RATE)].copy()
    wav[:, -480:] *= np.linspace(1, 0, 480)
    cut = [t for t in tracks if t["at"] / fps < end]
    add("cut_ending", 2, end, end, wav, tracks=cut, seconds=end)

    # --- 11 phase and balance
    wav = base.copy()
    wav[1] = -wav[1]
    add("antiphase", 3, 0, total, wav)
    mid, side = base.mean(0), (base[0] - base[1]) / 2
    noise = np.roll(mid, 400)  # 8 ms decorrelated copy, the cheap "widener"
    add("antiphase", 2, 0, total, np.stack([0.4 * mid + side + noise, 0.4 * mid - side - noise]))
    for severity, db in enumerate((8, 14, 60), 1):
        add("lopsided", severity, 0, total, base * np.array([[1.0], [10 ** (-db / 20)]]))

    # --- a placed sound nobody can hear
    t = film.pick(0.3, 0.7)
    for severity, gain in enumerate((0.05, 0.02, 0.006), 1):
        new = [*tracks, {"src": "sfx:whoosh?seconds=0.6&seed=8", "at": round(t * fps),
                         "gain": gain, "from": 0, "length": None}]  # fmt: skip
        add("unheard", severity, t, t + 0.6, film.mix(new), tracks=new)
    return out


def times(gain: float | list, by: list, fps: float) -> list:
    """Two gain curves multiplied (`by` in seconds): stops in edit frames."""
    own = gain if isinstance(gain, list) else [[0, gain]]
    frames = sorted({round(f) for f, _ in own} | {max(0, round(s * fps)) for s, _ in by})
    a = np.interp(frames, [f for f, _ in own], [g for _, g in own])
    b = np.interp(frames, [s * fps for s, _ in by], [g for _, g in by])
    return [[f, float(x * y)] for f, x, y in zip(frames, a, b, strict=True)]


def main() -> None:
    truth, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    count = 0
    for name in (*TUNE, *HELD):
        film = Film(name, json.loads((truth / f"{name}.json").read_text(encoding="utf-8")))
        for n, item in enumerate(breaks(film)):
            ident = f"{name}-{n:03d}-{item['kind']}-{item['severity']}"
            encode(out / f"{ident}.m4a", item.pop("wav"), item.pop("bitrate", "192k"),
                   item.pop("rate", RATE))  # fmt: skip
            item |= {"id": ident, "film": name, "fps": film.fps, "folder": film.truth["folder"],
                     "video": film.truth["video"],
                     "set": "tune" if name in TUNE else "held"}  # fmt: skip
            item.setdefault("seconds", film.seconds)
            (out / f"{ident}.json").write_text(json.dumps(item), encoding="utf-8")
            count += 1
        print(name, count, flush=True)


if __name__ == "__main__":
    main()
