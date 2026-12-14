"""Talk made tight (ADR-126): a talking clip's dead air and fillers cut out, the cuts placed in
the silences. The podcast editor's first pass, done from data: whisper's word times (cached by
`analyze`) say where speech is; gaps longer than `max_gap` and filler words go; each cut is
snapped to the quietest 10 ms of the audio within `pad` of the word edge, so a cut never clips a
consonant (whisper's word edges are +-50 ms, measured against the waveform in test_voice).

Pure functions here; `api.talk` reads the words and the audio and writes the plan.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

FILLERS = frozenset({"um", "uh", "uhm", "umm", "erm", "er", "hmm", "mm", "ah", "eh"})
HOP_S = 0.01  # the energy curve's step: cuts land on a 10 ms grid


@dataclass(frozen=True, slots=True)
class Segment:
    at: float  # where it starts in the edit (s)
    src: float  # where it starts in the source (s)
    end: float  # where it ends in the source (s)


def _norm(text: str) -> str:
    return re.sub(r"[^\w']", "", text.lower())


def kept_words(words: list[tuple[str, float, float]]) -> tuple[list[tuple[str, float, float]], int]:
    """Words without fillers and without a stutter's first copy ("I I think" -> "I think").
    Returns the kept words and how many were dropped."""
    kept: list[tuple[str, float, float]] = []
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
    words: list[tuple[str, float, float]], max_gap: float, pad: float, lo: float, hi: float
) -> list[tuple[float, float]]:
    """Source ranges of speech: words closer than max_gap share a range; each range is padded
    by `pad` (a breath of room for the snap) and clamped to [lo, hi] and to its neighbours."""
    groups: list[list[tuple[str, float, float]]] = []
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


def segments(ranges: list[tuple[float, float]]) -> list[Segment]:
    """Ranges laid end to end in the edit."""
    at, out = 0.0, []
    for a, b in ranges:
        out.append(Segment(round(at, 3), a, b))
        at += b - a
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
    mid = (a + b) / 2
    for s in segs:
        if s.src <= mid <= s.end:
            return round(s.at + max(a, s.src) - s.src, 3), round(s.at + min(b, s.end) - s.src, 3)
    return None


def rms_curve(samples: np.ndarray, rate: int) -> np.ndarray:
    """RMS per HOP_S of mono samples."""
    hop = max(1, int(rate * HOP_S))
    n = len(samples) // hop
    frames = samples[: n * hop].astype(np.float64).reshape(n, hop)
    return np.sqrt((frames**2).mean(axis=1))
