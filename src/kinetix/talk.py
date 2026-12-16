"""Talk made tight (ADR-126): a talking clip's dead air and fillers cut out, the cuts placed in
the silences. The podcast editor's first pass, done from data: whisper's word times (cached by
`analyze`) say where speech is; gaps longer than `max_gap` and filler words go; each cut is
snapped to the quietest 10 ms of the audio within `pad` of the word edge, so a cut never clips a
consonant (whisper's word edges are +-50 ms, measured against the waveform in test_voice).

`tighten` does it for the windows of a recording in the order the edit plays them; `bake` writes
them as one clip, because a matte, a depth pass and a face track all want one continuous file.
"""

from __future__ import annotations

import json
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

FILLERS = frozenset({"um", "uh", "uhm", "umm", "erm", "er", "hmm", "mm", "ah", "eh"})
HOP_S = 0.01  # the energy curve's step: cuts land on a 10 ms grid


@dataclass(frozen=True, slots=True)
class Segment:
    at: float  # where it starts in the edit (s)
    src: float  # where it starts in the source (s)
    end: float  # where it ends in the source (s)


def _norm(text: str) -> str:
    return re.sub(r"[^\w']", "", text.lower())


def kept_words(words: list[Word]) -> tuple[list[Word], int]:
    """Words without fillers and without a stutter's first copy ("I I think" -> "I think").
    Returns the kept words and how many were dropped."""
    kept: list[Word] = []
    for i, w in enumerate(words):
        word = _norm(w[0])
        if word in FILLERS:
            continue
        nxt = _norm(words[i + 1][0]) if i + 1 < len(words) else ""
        if word and word == nxt and words[i + 1][1] - w[2] < 0.4:
            continue  # the repeat that follows within a breath is the one kept
        kept.append(w)
    return kept, len(words) - len(kept)


def runs(
    words: list[Word], max_gap: float, pad: float, lo: float, hi: float
) -> list[tuple[float, float]]:
    """Source ranges of speech: words closer than max_gap share a range; each range is padded
    by `pad` (a breath of room for the snap) and clamped to [lo, hi] and to its neighbours."""
    groups: list[list[Word]] = []
    for w in words:
        if groups and w[1] - groups[-1][-1][2] <= max_gap:
            groups[-1].append(w)
        else:
            groups.append([w])
    out: list[tuple[float, float]] = []
    for g in groups:
        a, b = round(max(lo, g[0][1] - pad), 3), round(min(hi, g[-1][2] + pad), 3)
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def snap(
    ranges: list[tuple[float, float]], rms: np.ndarray, pad: float
) -> list[tuple[float, float]]:
    """Move each range edge to the quietest HOP_S step within +-pad of it (rms: one value per
    HOP_S from source second 0). Edges never cross: a start stays before its end."""

    def quietest(t: float) -> float:
        i0 = max(0, round((t - pad) / HOP_S))
        i1 = min(len(rms), round((t + pad) / HOP_S) + 1)
        if i1 <= i0:
            return t
        # ties (a flat stretch) keep the edge where it was: the nearest of the quietest steps
        steps = np.arange(i0, i1)
        cost = rms[i0:i1] + 1e-9 * np.abs(steps - t / HOP_S)
        return round(float(steps[int(np.argmin(cost))] * HOP_S), 3)

    out = []
    for a, b in ranges:
        sa, sb = quietest(a), quietest(b)
        out.append((round(sa, 3), round(sb if sb > sa + HOP_S else b, 3)))
    return out


# A pause sits near the room's noise floor, not at digital silence: on the ISS interview the
# fans hold the floor at ~-50 dB under speech at ~-24 dB, so "30 dB under speech" never fired.
# Quiet = under the point QUIET_AT of the way from the floor (p10) to the loud level (p95), in
# dB, on a 50 ms smoothed curve.
QUIET_AT = 0.35


def silences(
    ranges: list[tuple[float, float]], rms: np.ndarray, max_gap: float, pad: float
) -> list[tuple[float, float]]:
    """The ranges with every quiet stretch longer than max_gap cut out of them (pad kept on each
    side). whisper stretches a word's end across the pause after it, so word gaps alone found
    almost nothing to cut in a 17-minute interview (cold podcast agent, 2026-12-15): the
    audio decides where the silence is. Words whisper timed inside a cut pause are not lost:
    `word_in_edit` moves them to where the sound resumes (measured on the ISS interview: all
    15 such words peaked at -45..-51 dB, the room's floor, against speech at ~-24 dB: whisper
    had started them early, as it started a Kokoro word 0.42 s early after a pause)."""
    db = 20 * np.log10(np.convolve(rms, np.ones(5) / 5, "same") + 1e-9)
    # floor and loud level of THIS window: a whole file's digital silence before the talk
    # dragged the floor 30 dB down and no pause in the answer qualified (measured)
    lo = round(ranges[0][0] / HOP_S) if ranges else 0
    hi = min(len(db), round(ranges[-1][1] / HOP_S)) if ranges else 0
    here = db[lo:hi] if hi > lo else db
    floor, loud = (float(np.percentile(here, q)) for q in (10, 95)) if here.size else (0.0, 0.0)
    quiet = db < floor + QUIET_AT * (loud - floor)
    out: list[tuple[float, float]] = []
    for a, b in ranges:
        i, j = round(a / HOP_S), min(len(quiet), round(b / HOP_S))
        start = a
        k = i
        while k < j:
            if not quiet[k]:
                k += 1
                continue
            run = k
            while k < j and quiet[k]:
                k += 1
            qa, qb = run * HOP_S, k * HOP_S
            if qb - qa > max_gap and qa > a and qb < b:  # interior pauses only
                out.append((round(start, 3), round(qa + pad, 3)))
                start = qb - pad
        out.append((round(start, 3), round(b, 3)))
    return out


def segments(
    ranges: list[tuple[float, float]], fps: Fraction = Fraction(0), at: float = 0.0
) -> list[Segment]:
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
    """RMS per HOP_S of mono samples."""
    hop = max(1, int(rate * HOP_S))
    n = len(samples) // hop
    frames = samples[: n * hop].astype(np.float64).reshape(n, hop)
    return np.sqrt((frames**2).mean(axis=1))


def read_windows(text: str, length: float) -> list[tuple[float, float]]:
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
    windows: list[tuple[float, float]],
    max_gap: float,
    pad: float,
    fps: Fraction,
) -> tuple[list[Segment], list[Word], int]:
    """The windows without their air, fillers and stutters: (segments, words in EDIT seconds, words
    dropped). Each window is worked out alone, so they may play in any order."""
    segs: list[Segment] = []
    moved: list[Word] = []
    dropped = 0
    for lo, hi in windows:
        inside = [w for w in words if w[1] >= lo and w[2] <= hi]
        if not inside:
            raise KinetixError(
                f"no words between {lo:g} and {hi:g} s", fix="captions(src) says where speech is"
            )
        kept, lost = kept_words(inside)
        quiet = silences(runs(kept, max_gap, pad, lo, hi), rms, max_gap, pad)
        at = segs[-1].at + segs[-1].end - segs[-1].src if segs else 0.0
        here = segments(snap(quiet, rms, pad), fps, at)
        spans = [(text, word_in_edit(here, a, b)) for text, a, b in kept]
        moved += [(text, *span) for text, span in spans if span]
        segs += here
        dropped += lost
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
    full = json.loads(Path(seen.path).read_text(encoding="utf-8"))
    fps = Fraction(int(full["fps"][0]), int(full["fps"][1]))
    words = [(w["text"], float(w["start_frame"] / fps), float(w["end_frame"] / fps))
             for w in full.get("words") or []]  # fmt: skip
    asked = read_windows(windows, float(seen.frames / fps))
    rms = rms_curve(ears.decode_mono(Path(src)), ears.SAMPLE_RATE)
    segs, moved, dropped = tighten(words, rms, asked, max_gap, pad, fps)
    phrases = captions.phrases_of(moved, max_chars)
    record = {"segments": [asdict(s) for s in segs], "captions": [asdict(p) for p in phrases]}
    plan = target.with_suffix(".json")
    with cache.atomic_output(plan) as tmp:
        tmp.write_text(json.dumps(record, separators=(",", ":")), "utf-8")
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
