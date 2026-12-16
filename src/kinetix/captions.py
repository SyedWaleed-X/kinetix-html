"""Word timestamps -> caption phrases a viewer can read: pure functions, seconds out.

A phrase ends where speech does (a pause or a sentence end). A run too long for one line is
split into balanced lines that break at punctuation when they can and never end on a weak
word ("you watch it, and" | "you cut it again." was the first version's output). Phrases
stay up a little after their last word (reading time) but never overlap the next one.

Emphasis is not guessed here: duration per character marked "you", "is", "the" on real
transcripts (short words and phrase-final lengthening). Which word matters is a reading
decision; the agent makes it and styles it by word (K.captionInto writes data-w).
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path

from kinetix import cache, media
from kinetix import lyrics as lyrics_pass
from kinetix.analysis import analyze
from kinetix.ears import Word
from kinetix.errors import KinetixError

PAUSE_S = 0.35  # a breath; whisper puts 0 between words inside a clause
HOLD_S = 0.6  # reading time after the last word, unless the next phrase starts sooner
SENTENCE_END = (".", "!", "?", "…")
CLAUSE_END = (",", ";", ":", "—", "-")
# Words a line should not end on: they lean on the next word.
WEAK = frozenset((
    "a", "an", "the", "and", "or", "but", "nor", "so", "to", "of", "in", "on", "at", "by",
    "for", "with", "from", "as", "is", "are", "was", "be", "if", "that", "than", "then",
    "my", "your", "our", "their", "his", "her", "its", "we", "you", "i",
))  # fmt: skip


@dataclass(frozen=True, slots=True)
class CaptionWord:
    text: str
    start_s: float
    end_s: float


@dataclass(frozen=True, slots=True)
class Phrase:
    text: str
    start_s: float  # first word starts
    end_s: float  # last word ends
    until_s: float  # keep it on screen until here (reading time, never past the next phrase)
    words: list[CaptionWord]


def _runs(words: list[Word], fps: Fraction, pause_s: float) -> list[list[Word]]:
    """Split at pauses and sentence ends: where a listener hears the phrase end."""
    runs: list[list[Word]] = []
    for word in words:
        if runs:
            last = runs[-1][-1]
            gap = float((word.start_frame - last.end_frame) / fps)
            if gap < pause_s and not last.text.endswith(SENTENCE_END):
                runs[-1].append(word)
                continue
        runs.append([word])
    return runs


def _line_cost(line: list[Word], target: float, max_chars: int) -> float:
    length = sum(len(w.text) for w in line) + len(line) - 1
    if length > max_chars and len(line) > 1:
        return math.inf
    cost = (length - target) ** 2
    end = line[-1].text
    if end.endswith(CLAUSE_END + SENTENCE_END):
        cost -= (0.3 * target) ** 2  # a break the speaker already made
    elif end.strip(".,!?;:").casefold() in WEAK:
        cost += (0.5 * target) ** 2
    return cost


def _lines(run: list[Word], max_chars: int) -> list[list[Word]]:
    """Fewest lines that fit, then the break points with the lowest total cost (exact DP)."""
    total = sum(len(w.text) for w in run) + len(run) - 1
    count = max(1, math.ceil(total / max_chars))
    target = total / count
    n = len(run)
    # best[k][j]: cheapest split of run[:j] into k lines; back[k][j]: where the last line starts.
    best = [[math.inf] * (n + 1) for _ in range(count + 1)]
    back = [[0] * (n + 1) for _ in range(count + 1)]
    best[0][0] = 0.0
    for k in range(1, count + 1):
        for j in range(1, n + 1):
            for i in range(k - 1, j):
                cost = best[k - 1][i] + _line_cost(run[i:j], target, max_chars)
                if cost < best[k][j]:
                    best[k][j], back[k][j] = cost, i
    if math.isinf(best[count][n]):  # a word longer than a line: fall back to one per line
        return [[w] for w in run]
    lines, j = [], n
    for k in range(count, 0, -1):
        i = back[k][j]
        lines.append(run[i:j])
        j = i
    return lines[::-1]


def _s(frame: int, fps: Fraction) -> float:
    return round(float(frame / fps), 3)


def phrases(
    words: list[Word],
    fps: Fraction,
    max_chars: int = 32,
    pause_s: float = PAUSE_S,
    hold_s: float = HOLD_S,
) -> list[Phrase]:
    """Caption phrases from frame-timed words; times in seconds of the clip."""
    chunks = [line for run in _runs(words, fps, pause_s) for line in _lines(run, max_chars)]
    out: list[Phrase] = []
    for i, chunk in enumerate(chunks):
        start = float(chunk[0].start_frame / fps)
        end = float(chunk[-1].end_frame / fps)
        following = float(chunks[i + 1][0].start_frame / fps) if i + 1 < len(chunks) else math.inf
        out.append(
            Phrase(
                text=" ".join(w.text for w in chunk),
                start_s=round(start, 3),
                end_s=round(end, 3),
                until_s=round(min(end + hold_s, max(following, end)), 3),
                words=[
                    CaptionWord(
                        w.text,
                        round(float(w.start_frame / fps), 3),
                        round(float(w.end_frame / fps), 3),
                    )
                    for w in chunk
                ],
            )
        )
    return out


def phrases_of(words: Iterable[tuple[str, float, float]], max_chars: int) -> list[Phrase]:
    """Phrases of (text, start s, end s) words, on a 1 ms grid."""
    grid = [
        Word(round(a * 1000), max(round(a * 1000) + 1, round(b * 1000)), text)
        for text, a, b in words
    ]
    return phrases(grid, Fraction(1000), max_chars=max_chars)


CAPTION_PREVIEW = 6  # phrases shown in the response (~90 chars a word); the rest is in `path`


@dataclass(frozen=True, slots=True)
class Captions:
    path: str  # JSON list of every phrase in the window: load it with k.data(...)
    phrase_count: int  # in the window
    word_count: int  # whole clip
    preview: list[Phrase]  # the first few, to see the shape and the timing
    notes: list[str]
    seconds: float


def captions(
    src: str, out: str = "", start: int = 0, end: int = 0, max_chars: int = 32,
    song: bool = False, lyrics: str = "",
) -> Captions:  # fmt: skip
    """See `api.captions`."""
    started = time.perf_counter()
    notes: list[str] = []
    if lyrics and not song:
        raise KinetixError("lyrics= aligns sung words", fix="add song=true")
    if song:  # music: the lyrics pass separates the vocals first (plain speech: analyze)
        info = media.probe(Path(src))
        fps = info.video.fps if info.video else Fraction(100)
        if lyrics:
            heard, missing = lyrics_pass.transcribe_confirmed(Path(src), lyrics)
            if missing:
                gone = " ".join(missing[:12])
                notes.append(f"{len(missing)} confirmed word(s) the aligner could not place: "
                             f"{gone}: time them by hand on the stem")  # fmt: skip
        else:
            heard = lyrics_pass.transcribe(Path(src))
        words = [Word(round(a * fps), max(round(a * fps) + 1, round(b * fps)), w)
                 for a, b, w in heard.words]  # fmt: skip
        frames = round(info.duration_s * fps)
        stamp = f"{info.sha256}-lyrics-{cache.key_of(lyrics) if lyrics else ''}"
        notes.append(f"lyrics of {Path(src).name} ({heard.language}); vocals stem: {heard.vocals}")
        remote = heard.heard_by.startswith("gemini")
        sent = "; its vocals went to Google, not stored" if remote else ""
        notes.append(f"heard by {heard.heard_by}{sent}: confirm the words before painting them")
    else:
        seen = analyze(src, words=True)
        full = json.loads(Path(seen.path).read_text(encoding="utf-8"))
        fps = Fraction(int(full["fps"][0]), int(full["fps"][1]))
        words = [Word(**w) for w in full.get("words") or []]
        frames, stamp = seen.frames, seen.path
        notes += list(seen.notes)
    if not words:
        notes.append("no words found: no phrases (song=true for music with vocals)")
    first = max(0, start)
    last = frames if end <= 0 else end
    window = [w for w in words if w.end_frame > first and w.start_frame < last]
    found = phrases(window, fps, max_chars=max_chars)
    key = cache.key_of("captions", stamp, first, last, max_chars)
    path = cache.entry("captions", key, ".json")
    with cache.atomic_output(path) as tmp:
        tmp.write_text(json.dumps([asdict(p) for p in found], separators=(",", ":")), "utf-8")
    return Captions(
        path=cache.copied(str(path), out) if out else str(path),
        phrase_count=len(found),
        word_count=len(words),
        preview=found[:CAPTION_PREVIEW],
        notes=notes,
        seconds=round(time.perf_counter() - started, 3),
    )
