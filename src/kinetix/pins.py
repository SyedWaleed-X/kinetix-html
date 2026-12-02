"""Pins (ADR-088): a person's note anchored to a point, a box or a range of the edit, made
ready for an agent to act on from the note alone.

A note says "a red glint on his eye here". The agent needs: when (edit frame, m:ss, bar.beat),
what (the cut, its clip and source second), what kind of change (sound, effect, text...),
WHERE through the whole shot (the point followed frame by frame: the eye moves), and a
picture of what the person pointed at. These are pure functions; `studio.add_note` does the
I/O (proxy frames, the look image).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

import cv2
import numpy as np
import numpy.typing as npt

# Words -> what kind of change a note asks for (several may apply). Plain keywords, no
# model: a note is a sentence, and an agent only needs the routing hint.
KINDS: dict[str, tuple[str, ...]] = {
    "sfx": ("sound", "sfx", "whoosh", "swoosh", "boom", "bass", "riser", "audio", "noise",
            "shing", "braam", "scream", "hit sound", "impact sound", "ring", "clang", "voice"),
    "vfx": ("glow", "flash", "shake", "blur", "glitch", "effect", "fx", "particle", "ember",
            "fire", "light", "flare", "shockwave", "rgb", "chromatic", "spark", "smoke", "lens",
            "zoom", "punch", "impact frame", "ink", "glint", "shine", "sparkle", "glare"),
    "text": ("text", "title", "lyric", "caption", "word", "quote", "type", "letter", "font"),
    "cut": ("cut", "transition", "whip", "swap", "replace", "remove", "delete", "shorter",
            "longer", "trim", "shot"),
    "speed": ("slow", "speed", "ramp", "faster", "freeze", "time remap", "slo-mo", "slowmo"),
    "look": ("color", "colour", "grade", "darker", "brighter", "contrast", "mono", "tint",
             "saturat", "vignette"),
}  # fmt: skip
TRACK_EVERY = 2  # edit frames between track samples (60 fps: 30 per second)
# Lucas-Kanade on the half-size proxy luma (360 px tall). A forward-backward error past
# this many half-size pixels means the point slid off what was clicked (an occlusion, a
# cut inside the shot): the track stops there instead of drifting onto something else.
LOST_PX = 2.0
LK = {"winSize": (21, 21), "maxLevel": 3,
      "criteria": (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01)}  # fmt: skip

Gray = npt.NDArray[np.uint8]


def kinds_of(text: str) -> list[str]:
    """The kinds of change a note's words ask for, in KINDS order; quoted words are text."""
    low = text.lower()
    found = [k for k, words in KINDS.items() if any(re.search(rf"\b{w}", low) for w in words)]
    # Double quotes only: apostrophes ("don't ... it's") are not quotes.
    if re.search(r'["“”].{2,}["“”]', text) and "text" not in found:
        found.append("text")
    return found or ["other"]


def clock(seconds: float) -> str:
    """m:ss.ss, the way a person reads a timeline."""
    minutes, rest = divmod(max(0.0, seconds), 60.0)
    return f"{int(minutes)}:{rest:05.2f}"


def bar_beat(beats_s: list[float], t: float) -> str | None:
    """'bar.beat' of the beat nearest t, counted from the first beat in 4/4 (assumed, not
    measured: the ears find beats, not downbeats)."""
    if not beats_s:
        return None
    k = min(range(len(beats_s)), key=lambda j: abs(beats_s[j] - t))
    return f"{k // 4 + 1}.{k % 4 + 1}"


def follow(gray: Gray, start: int, x: float, y: float) -> list[tuple[float, float] | None]:
    """The point (x, y in 0..1 of the frame) clicked on frame `start` of `gray` (n, h, w),
    followed forwards and backwards through every frame; None where it was lost."""
    n, h, w = gray.shape
    out: list[tuple[float, float] | None] = [None] * n
    out[start] = (x, y)
    for step in (1, -1):
        p = np.array([[[x * w, y * h]]], np.float32)
        i = start
        while 0 <= i + step < n:
            a, b = gray[i], gray[i + step]
            q, ok, _ = cv2.calcOpticalFlowPyrLK(a, b, p, None, **LK)  # ty: ignore[no-matching-overload]
            back, ok2, _ = cv2.calcOpticalFlowPyrLK(b, a, q, None, **LK)  # ty: ignore[no-matching-overload]
            if not (ok[0][0] and ok2[0][0]) or float(np.linalg.norm(back - p)) > LOST_PX:
                break
            qx, qy = float(q[0, 0, 0]), float(q[0, 0, 1])
            if not (0 <= qx < w and 0 <= qy < h):
                break
            i += step
            out[i] = (qx / w, qy / h)
            p = q
    return out


def crop_x(stops: list[list[float]], local: int) -> float:
    """A 9:16 crop window's centre (0..1 of the source width) at cut-local frame `local`:
    linear between stops (the edit eases them; a pin is a pointer, not a render)."""
    if not stops:
        return 0.5
    frames = [float(s[0]) for s in stops]
    xs = [float(s[1]) for s in stops]
    return float(np.interp(local, frames, xs))


def to_source(x: float, y: float, centre: float | None, window: float) -> tuple[float, float]:
    """Edit coords (0..1) -> source coords: identity, or through a crop window `window` wide
    (0..1 of the source width) centred at `centre` (clamped inside the frame)."""
    if centre is None:
        return x, y
    left = min(max(centre - window / 2, 0.0), 1.0 - window)
    return left + x * window, y


def to_edit(x: float, y: float, centre: float | None, window: float) -> tuple[float, float]:
    if centre is None:
        return x, y
    left = min(max(centre - window / 2, 0.0), 1.0 - window)
    return (x - left) / window, y


def pin_id(note: Mapping[str, object]) -> str:
    """A pin's identity: what it says and where it points, never its index. Keyed by index,
    removing one pin re-announced every later one, and a new pin landing on a freed index
    with the same words was never announced (F-45)."""
    import json

    keys = ("frame", "text", "point", "region", "until", "show")
    return json.dumps({k: note.get(k) for k in keys}, sort_keys=True, default=str)


def fresh_pins(found: Sequence[Mapping[str, object]], seen: set[str]) -> list[int]:
    """Indices of pending pins not seen before (they are added to ``seen``)."""
    fresh: list[int] = []
    for i, note in enumerate(found):
        mark = pin_id(note)
        if mark in seen or note.get("done"):
            continue
        seen.add(mark)
        fresh.append(i)
    return fresh


def watch(folder: str) -> None:
    """Print each new pending pin of the edit in `folder` as one JSON line, until stopped.

    An agent works in turns; it does not hear a pin when you drop it. Run this under an
    agent's background monitor (Claude Code: Monitor) and each pin wakes the agent, which
    then does it and patches /notes/i/done. `uv run python -m kinetix.pins <edit folder>`.
    """
    import json
    import time
    from pathlib import Path

    file = Path(folder) / "directives.json"
    seen: set[str] = set()
    first = True
    print(f"watching {file.resolve()} for pins (Ctrl+C stops)", flush=True)
    while True:
        try:
            found = json.loads(file.read_text(encoding="utf-8")).get("notes", [])
        except (OSError, ValueError):
            found = []  # not written yet, or caught mid-write: read again next tick
        for i in fresh_pins(found, seen):
            n = found[i]
            if first:
                continue  # pins already there when the watch started: listed once, below
            brief = {k: n.get(k) for k in ("when", "bar", "cut", "clip", "src", "kinds", "point",
                                            "region", "until", "show", "text", "look")}  # fmt: skip
            print(
                json.dumps({"pin": i, **{k: v for k, v in brief.items() if v is not None}}),
                flush=True,
            )
        if first:
            print(f"{len(seen)} pending pin(s) already there", flush=True)
            first = False
        time.sleep(0.5)


if __name__ == "__main__":
    import sys

    watch(sys.argv[1] if len(sys.argv) > 1 else ".")
