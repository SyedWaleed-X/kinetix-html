"""Talk made tight (ADR-126, ADR-128): a talking clip's dead air, fillers and stutters cut out.

The sound decides where a cut may go, the words only say what is worth cutting. whisper
stretches a word's end across the pause after it, so its times are a guide, not a ruler. Every cut
lands in measured quiet, and where there is none the sound is kept: half a word is worse than an um.

`tighten` does it for the windows of a recording in the order the edit plays them; `bake` writes
them as one clip, because a matte, a depth pass and a face track all want one continuous file.
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

from kinetix import cache, captions, ears, media
from kinetix.analysis import analyze
from kinetix.errors import KinetixError
from kinetix.media import FFMPEG_FIX
from kinetix.proc import require, run_bytes

type Word = tuple[str, float, float]  # (text, start s, end s)
type Range = tuple[float, float]  # seconds

FILLERS = frozenset({"um", "uh", "uhm", "umm", "erm", "er", "hmm", "mm", "ah", "eh"})
HOP_S = 0.01  # the energy curve's step: cuts land on a 10 ms grid


@dataclass(frozen=True, slots=True)
class Segment:
    at: float  # where it starts in the edit (s)
    src: float  # where it starts in the source (s)
    end: float  # where it ends in the source (s)


def _norm(text: str) -> str:
    return re.sub(r"[^\w']", "", text.lower())


def kept_words(words: list[Word]) -> tuple[list[Word], list[Word]]:
    """(words to keep, words to cut): fillers go, and a stutter's first copy ("I I think")."""
    kept: list[Word] = []
    cut: list[Word] = []
    for i, w in enumerate(words):
        word = _norm(w[0])
        nxt = _norm(words[i + 1][0]) if i + 1 < len(words) else ""
        # the repeat that follows within a breath is the one kept
        stutter = word and word == nxt and words[i + 1][1] - w[2] < 0.4
        (cut if word in FILLERS or stutter else kept).append(w)
    return kept, cut


# A pause sits near the room's noise floor, not at digital silence: on the ISS interview the
# fans hold the floor at ~-50 dB under speech at ~-24 dB, so "30 dB under speech" never fired.
# Quiet = under the point QUIET_AT of the way from the floor (p10) to the loud level (p95), in
# dB. Floor and loud are the WINDOW's: digital silence before a talk dragged the file's floor
# 30 dB down, and no pause in it qualified.
QUIET_AT = 0.35
REACH_S = 0.5  # how far out a window's edge, typed by ear, may move to leave a word whole
SOUND_S = 0.05  # less sound than this between two silences is a click or a breath, not a word
NEAR_S = 0.15  # how far from a filler's whisper times its own silences may be


def quiet_steps(rms: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """Which HOP_S steps of the recording are quiet, by the levels between lo and hi."""
    db = 20 * np.log10(rms + 1e-9)
    here = db[round(lo / HOP_S) : round(hi / HOP_S)]
    if not here.size:
        return np.zeros(len(db), bool)
    floor, loud = np.percentile(here, (10, 95))
    return db < floor + QUIET_AT * (loud - floor)


def settle(t: float, quiet: np.ndarray, before: float, after: float) -> float | None:
    """The quiet step nearest to t, from `before` s earlier to `after` s later; None: no quiet."""
    first = max(0, round((t - before) / HOP_S))
    steps = first + np.flatnonzero(quiet[first : round((t + after) / HOP_S) + 1])
    if not len(steps):
        return None
    return float(steps[np.argmin(np.abs(steps - t / HOP_S))]) * HOP_S


def window_edges(lo: float, hi: float, quiet: np.ndarray, rms: np.ndarray) -> Range:
    """The window grown outwards to the silences around it, so its first and last words are whole;
    in unbroken speech, each edge on the quietest step near it."""

    def dip(t: float) -> float:
        first = max(0, round((t - NEAR_S) / HOP_S))
        near = rms[first : round((t + NEAR_S) / HOP_S) + 1]
        return (first + int(np.argmin(near))) * HOP_S if len(near) else t

    start, end = settle(lo, quiet, REACH_S, 0), settle(hi, quiet, 0, REACH_S)
    return dip(lo) if start is None else start, dip(hi) if end is None else end


def speech(quiet: np.ndarray, lo: float, hi: float, max_gap: float, pad: float) -> list[Range]:
    """The stretches of sound between lo and hi. A silence longer than max_gap is cut down to
    `pad` on each side; a shorter one is how the person talks, and stays."""
    first = round(lo / HOP_S)
    loud = first + np.flatnonzero(~quiet[first : round(hi / HOP_S)])
    if not len(loud):
        return []
    breaks = np.flatnonzero(np.diff(loud) * HOP_S > max_gap) + 1
    return [
        (max(lo, run[0] * HOP_S - pad), min(hi, (run[-1] + 1) * HOP_S + pad))
        for run in np.split(loud, breaks)
    ]


def without(ranges: list[Range], words: list[Word], quiet: np.ndarray) -> tuple[list[Range], int]:
    """The ranges with each word cut out, from the silence before it to the silence after it,
    and how many could be: one run into its neighbours stays, because half a word is worse."""
    cut = 0
    for _, start, end in words:
        a, b = settle(start, quiet, NEAR_S, NEAR_S), settle(end, quiet, NEAR_S, NEAR_S)
        if a is None or b is None or b - a < (end - start) / 2:
            continue
        cut += 1
        pieces = [((x, min(y, a)), (max(x, b), y)) for x, y in ranges]
        ranges = [(x, y) for pair in pieces for x, y in pair if y > x]
    return ranges, cut


def heard(span: Range, quiet: np.ndarray) -> bool:
    """Is there enough sound in it to be a word?"""
    a, b = span
    return np.count_nonzero(~quiet[round(a / HOP_S) : round(b / HOP_S)]) * HOP_S >= SOUND_S


def segments(ranges: list[Range], fps: Fraction = Fraction(0), at: float = 0.0) -> list[Segment]:
    """Ranges laid end to end in the edit from ``at``. With ``fps`` every edge is a whole source
    frame, so picture, sound and captions agree however many cuts came before."""

    def edge(t: float) -> float:
        return float(round(Fraction(t) * fps) / fps) if fps else t

    out = []
    for a, b in ranges:
        first, last = edge(a), edge(b)
        out.append(Segment(round(at, 6), round(first, 6), round(last, 6)))
        at += last - first
    return out


def to_edit(segs: list[Segment], t: float) -> float | None:
    """A source second's edit second, or None when it was cut out."""
    for s in segs:
        if s.src <= t <= s.end:
            return round(s.at + t - s.src, 3)
    return None


def word_in_edit(segs: list[Segment], a: float, b: float) -> tuple[float, float] | None:
    """A word's (start, end) in the edit: the segment holding its middle, the word clamped into
    it (whisper's edges are +-50 ms: a start 20 ms before a snapped cut is still that word)."""
    # its middle, else its start, else its end: a word whose end whisper stretched across a
    # pause that was cut keeps the segment it starts in
    for t in ((a + b) / 2, a, b):
        for s in segs:
            if s.src <= t <= s.end:
                return round(s.at + max(a, s.src) - s.src, 3), round(
                    s.at + min(b, s.end) - s.src, 3
                )
    # wholly inside a cut pause: whisper timed it early into the silence; its sound is where
    # the next segment begins
    later = [s for s in segs if s.src >= b]
    if later:
        s = later[0]
        return round(s.at, 3), round(s.at + min(b - a, 0.3, s.end - s.src), 3)
    return None


def rms_curve(samples: np.ndarray, rate: int) -> np.ndarray:
    """RMS per HOP_S of mono samples. Every step starts on its own second: a fixed 220 samples
    for the 220.5 of 22,050 Hz ran 0.4 s ahead three minutes in, and cuts followed it."""
    starts = np.round(np.arange(int(len(samples) / rate / HOP_S) + 1) * rate * HOP_S).astype(int)
    total = np.r_[0.0, np.cumsum(samples.astype(np.float64) ** 2)][starts]
    return np.sqrt(np.diff(total) / np.diff(starts))


def read_windows(text: str, length: float) -> list[Range]:
    """ "40-52.5; 12-18" -> source windows in playing order; "" is the whole recording."""
    if not text.strip():
        return [(0.0, length)]
    found = []
    for part in text.split(";"):
        edges = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*", part)
        if not edges or float(edges[1]) >= float(edges[2]):
            raise KinetixError(
                f"talk: {part.strip()!r} is not a window", fix='windows="40-52.5; 12-18" (seconds)'
            )
        found.append((float(edges[1]), min(float(edges[2]), length)))
    return found


def tighten(
    words: list[Word],
    rms: np.ndarray,
    windows: list[Range],
    max_gap: float,
    pad: float,
    fps: Fraction,
) -> tuple[list[Segment], list[Word], int]:
    """The windows without their air, fillers and stutters: (segments, words in EDIT seconds, words
    cut). Each window is worked out alone, so they may play in any order."""
    segs: list[Segment] = []
    moved: list[Word] = []
    dropped = 0
    for asked_lo, asked_hi in windows:
        quiet = quiet_steps(rms, asked_lo, asked_hi)
        lo, hi = window_edges(asked_lo, asked_hi, quiet, rms)
        kept, lost = kept_words([w for w in words if lo <= (w[1] + w[2]) / 2 <= hi])
        if not kept:
            raise KinetixError(
                f"no words between {asked_lo:g} and {asked_hi:g} s",
                fix="captions(src) says where speech is",
            )
        ranges, cut = without(speech(quiet, lo, hi, max_gap, pad), lost, quiet)
        at = segs[-1].at + segs[-1].end - segs[-1].src if segs else 0.0
        here = segments([r for r in ranges if heard(r, quiet)], fps, at)
        spans = [(text, word_in_edit(here, a, b)) for text, a, b in kept]
        moved += [(text, *span) for text, span in spans if span]
        segs += here
        dropped += cut
    return segs, moved, dropped


FADE_S = 0.005  # at each end of a segment's sound: a cut in near-silence still must not click


def bake(src: Path, segs: list[Segment], out: Path, picture: bool) -> None:
    """The segments as one file: picture (if any) cut on whole frames, its sound with it."""
    cmd = [require("ffmpeg", fix=FFMPEG_FIX), "-y", "-v", "error"]
    chains, heads = [], ""
    for i, s in enumerate(segs):
        length = s.end - s.src
        cmd += ["-ss", f"{s.src:.6f}", "-t", f"{length:.6f}", "-i", str(src)]  # seeks, not decodes
        fades = f"afade=t=in:d={FADE_S},afade=t=out:st={length - FADE_S:.6f}:d={FADE_S}"
        chains.append(f"[{i}:a]{fades},apad,atrim=0:{length:.6f}[a{i}]")
        heads += f"[{i}:v][a{i}]" if picture else f"[a{i}]"
    joined = f"{heads}concat=n={len(segs)}:v={int(picture)}:a=1{'[v]' if picture else ''}[a]"
    cmd += ["-filter_complex", ";".join([*chains, joined]), "-map", "[a]"]
    cmd += ["-ar", "48000", "-ac", "2"]
    if picture:
        cmd += ["-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14"]
        cmd += ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k"]
    run_bytes([*cmd, str(out)])


@dataclass(frozen=True, slots=True)
class Talk:
    path: str  # the cut clip: one continuous video with its sound
    plan: str  # JSON beside it: {segments: [{at, src, end}] (s), captions: [...] in EDIT seconds}
    segments: int
    source_s: float  # the windows' length
    edit_s: float  # what is left
    dropped_words: int  # fillers and stutters
    preview: str  # the first words as they now run
    notes: list[str]
    seconds: float


def talk(
    src: str, out: str, windows: str = "", max_gap: float = 0.3, pad: float = 0.08,
    max_chars: int = 32,
) -> Talk:  # fmt: skip
    """See `api.talk`."""
    started = time.perf_counter()
    target = Path(out)
    picture = media.probe(Path(src)).video is not None
    wanted = ".mp4" if picture else ".wav"
    if target.suffix.lower() != wanted:
        raise KinetixError(f"talk: out must be a {wanted} path, not {out!r}",
                           fix=f"out='my-edit/talk{wanted}'")  # fmt: skip
    seen = analyze(src, words=True)
    full = cache.read_json(Path(seen.path))
    fps = Fraction(int(full["fps"][0]), int(full["fps"][1]))
    words = [(w["text"], float(w["start_frame"] / fps), float(w["end_frame"] / fps))
             for w in full.get("words") or []]  # fmt: skip
    asked = read_windows(windows, float(seen.frames / fps))
    rms = rms_curve(ears.decode_mono(Path(src)), ears.SAMPLE_RATE)
    segs, moved, dropped = tighten(words, rms, asked, max_gap, pad, fps)
    phrases = captions.phrases_of(moved, max_chars)
    record = {"segments": [asdict(s) for s in segs], "captions": [asdict(p) for p in phrases]}
    plan = target.with_suffix(".json")
    cache.write_json(plan, record)
    with cache.atomic_output(target) as tmp:
        bake(Path(src), segs, tmp, picture)
    source_s = round(sum(b - a for a, b in asked), 3)
    edit_s = round(sum(s.end - s.src for s in segs), 3)
    notes = [f"{len(segs)} segments: {source_s:.1f} s -> {edit_s:.1f} s "
             f"({100 * (1 - edit_s / max(source_s, 1e-6)):.0f} % air and fillers cut)"]  # fmt: skip
    if len(segs) / max(edit_s, 1e-6) > 1.2:
        notes.append("more than 1.2 jump cuts/s: raise max_gap or cover cuts with B-roll/punch-ins")
    return Talk(
        path=str(target.resolve()), plan=str(plan.resolve()), segments=len(segs),
        source_s=source_s, edit_s=edit_s, dropped_words=dropped,
        preview=" ".join(text for text, _, _ in moved[:16]), notes=notes,
        seconds=round(time.perf_counter() - started, 3),
    )  # fmt: skip
