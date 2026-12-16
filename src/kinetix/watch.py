"""Watch the finished file the way a viewer does: every second of it, then its sound level.

The lint (`taste`) asks whether an edit breaks a rule; a film can pass all of them and still be
dead for four seconds. This pass decodes the MP4 that ships and asks of each second: does anything
happen, was it meant, have we seen it already? It returns numbers, the few weakest seconds and
contact sheets labelled with what the plan promised there.

Thresholds were calibrated on real exports (2026-12-14): frozen seconds move 4-30 of 255 levels,
every second of a lively edit >= 92; re-used photos differ by 0.31-0.39, new shots by >= 1.0.
"""

from __future__ import annotations

import math
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import numpy.typing as npt

from kinetix import cache, exported, media
from kinetix.errors import KinetixError
from kinetix.export import Plan
from kinetix.media import FFMPEG_FIX
from kinetix.proc import require, run, run_bytes

WATCH_VERSION = 2  # part of the cache key: bump when a verdict or the sheet changes
W, H = exported.WATCH_W, exported.WATCH_H  # every film is judged at one size
DEAD, FLAT, HOOK = (
    40.0,
    70.0,
    90.0,
)  # activity: nothing moves / barely / a second that stops a thumb
REPEAT, AWAY = 0.4, 1.0  # thumbnail distance: the same picture / somewhere else
LOUD = (-16.5, -11.0)  # integrated LUFS that streams leave alone (they normalise to ~-14)
PEAK_DBTP = -1.0  # above this, AAC encoding and phone speakers clip
TARGET_LUFS = -14.0
SHEET_WIDE = 1560  # px: a longer side is shrunk before a model sees it
STRIP = 22  # px of label above each row of tiles
LISTED = 12  # seconds named per verdict

# A plan's table row: | 4 | ... |, | 4-6 s | ... | (a range's end belongs to the next row).
ROW = re.compile(r"\s*\|\s*(\d+(?:\.\d+)?)(?:\s*[-\u2013]\s*(\d+(?:\.\d+)?))?\s*s?\s*\|(.*)")
HEAD = re.compile(r"\s*\|\s*([A-Za-z][^|]*)\|")
SECONDS_HEAD = re.compile(r"(?i)s|secs?|seconds?|time|t \(s\)|second \(s\)")
# A plan that names the return ("back in the same room") has chosen it; anything else is padding.
CALLBACK = re.compile(r"\b(callback|again|back|return|returns|repeat|reprise|echo|same)\b", re.I)

type Frames = npt.NDArray[np.float32]


@dataclass(frozen=True, slots=True)
class Second:
    s: int
    activity: int  # how far the liveliest 2 % of pixels moved from the second's first frame, 0..255
    events: int  # cuts, flashes, slams


@dataclass(frozen=True, slots=True)
class Loudness:
    lufs: float | None  # None: no sound at all
    true_peak_db: float | None
    fix: str = ""  # the one change that puts the mix right, "" when it is


@dataclass(frozen=True, slots=True)
class Watched:
    sheets: list[str]  # the whole film, each row labelled with its seconds and their intent
    hook: bool  # second 0 moves enough to stop a thumb
    dead_s: list[int]  # nothing happens and the plan did not say `hold`
    flat_s: list[tuple[int, int]]  # [from, to): three or more seconds where little happens
    repeats: list[tuple[int, int]]  # (second, earlier second): the same picture again, unplanned
    unplanned_s: list[int]  # no row of EDIT_PLAN.md covers them
    loudness: Loudness


# --- the picture, second by second ---------------------------------------------------------------


def decode(film: Path) -> tuple[Frames, float]:
    """Any video file as the frames the judgement reads (a reference, a film of another tool)."""
    video = media.probe(film).video
    if video is None:
        raise KinetixError(f"{film.name} has no picture")
    cmd = [require("ffmpeg", fix=FFMPEG_FIX), "-v", "error", "-i", str(film)]
    cmd += ["-vf", f"scale={W}:{H}:flags=area", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    frames = np.frombuffer(run_bytes(cmd), np.uint8).reshape(-1, H, W).astype(np.float32)
    return frames, video.fps_num / video.fps_den


def jumps(frames: Frames) -> npt.NDArray[np.bool_]:
    """Per frame step, whether the picture jumps. Either the mean change spikes (a cut, a flash),
    or >= 30 % of the 6x8 px blocks change while their neighbours in time do not: a cut between two
    shots of one palette keeps the mean (a paper-and-ink fight: 7 of 47 cuts by mean, 33 by block).
    """
    change = np.abs(np.diff(frames, axis=0))
    mean = change.mean(axis=(1, 2))
    blocks = change.reshape(-1, H // 6, 6, W // 8, 8).mean(axis=(2, 4))
    share = (blocks > 20).mean(axis=(1, 2))
    near = np.maximum(np.r_[0.0, share[:-1]], np.r_[share[1:], 0.0])
    return (mean > np.median(mean) * 6 + 8) | ((share > 0.3) & (share > 2.0 * near + 0.05))


def per_second(frames: Frames, fps: float) -> list[Second]:
    """A small corner event counts as much as a big one: a global mean would miss a spark."""
    jumped = jumps(frames)
    rows = []
    for s in range(int(len(frames) // fps)):
        a, b = round(s * fps), round((s + 1) * fps)
        furthest = np.abs(frames[a:b] - frames[a]).max(axis=0)
        activity = round(float(np.percentile(furthest, 98)))
        rows.append(Second(s, activity, int(jumped[a : b - 1].sum())))
    return rows


def thumbs(frames: Frames, fps: float) -> list[Frames]:
    """Each second's middle frame, tiny and normalised, without its letterbox: in a dark shot the
    bars are most of the contrast, and two different shots read as one."""
    out = []
    for s in range(int(len(frames) // fps)):
        image = frames[int((s + 0.5) * fps)]
        lit = np.flatnonzero(image.max(axis=1) > 24)
        if lit.size and lit[-1] - lit[0] > H // 3:
            image = image[lit[0] : lit[-1] + 1]
        small = cv2.resize(image, (24, 14), interpolation=cv2.INTER_AREA)
        out.append((small - small.mean()) / (small.std() + 1e-6))
    return out


def repeats(thumb: list[Frames], intent: dict[int, str]) -> list[tuple[int, int]]:
    """(second, earlier second) where the film comes back to a picture after cutting AWAY from it.
    A shot that simply continues never left, so it is not a repeat."""

    def apart(a: int, b: int) -> float:
        return float(np.mean((thumb[a] - thumb[b]) ** 2))

    found = []
    for s in range(len(thumb)):
        if CALLBACK.search(intent.get(s, "")):
            continue
        for early in range(s - 2):
            left = (apart(s, m) > AWAY and apart(early, m) > AWAY for m in range(early + 1, s))
            if apart(s, early) < REPEAT and any(left):
                found.append((s, early))
                break
    return found


def _runs(seconds: list[int], least: int) -> list[tuple[int, int]]:
    """Runs of consecutive seconds at least ``least`` long, as [from, to)."""
    starts = [s for s in seconds if s - 1 not in seconds]
    ends = [s + 1 for s in seconds if s + 1 not in seconds]
    return [(a, b) for a, b in zip(starts, ends, strict=True) if b - a >= least]


# --- the plan ------------------------------------------------------------------------------------


def read_plan(text: str) -> dict[int, str]:
    """Second -> what EDIT_PLAN.md's seconds table promises there. Only the table whose first
    heading is a time counts. "| 4-5 |" then "| 6-7 |" covers 5 and 7 too: that is what the person
    who wrote it meant."""
    out: dict[int, str] = {}
    last: dict[int, str] = {}  # a whole-second range's end, used only if no row starts there
    inside = False
    for line in text.splitlines():
        if head := HEAD.match(line):
            inside = bool(SECONDS_HEAD.fullmatch(head.group(1).strip()))
            continue
        inside = inside and line.strip().startswith("|")
        row = ROW.match(line)
        if not inside or not row:
            continue
        begin, end, rest = row.groups()
        said = " ".join(cell.strip() for cell in rest.split("|") if cell.strip())
        first = int(float(begin))
        for s in range(first, max(first + 1, int(np.ceil(float(end or begin))))):
            out.setdefault(s, said)
        if end and "." not in begin + end:
            last[int(end)] = said
    return last | out


# --- the level -----------------------------------------------------------------------------------


def loudness_of(report: str) -> Loudness:
    """The verdict from ffmpeg's ebur128 summary (its last values are the whole file's)."""

    def final(label: str) -> float | None:
        found = re.findall(rf"{label}:\s+(-?[\d.]+|-inf)", report)
        return None if not found or found[-1] == "-inf" else float(found[-1])

    lufs, peak = final("I"), final("Peak")
    if lufs is None:
        return Loudness(None, None, "no sound at all: is that the idea?")
    if not LOUD[0] <= lufs <= LOUD[1]:
        db = TARGET_LUFS - lufs
        return Loudness(lufs, peak, f"multiply every k.audio gain by {10 ** (db / 20):.2f}")
    if peak is not None and peak > PEAK_DBTP:
        return Loudness(lufs, peak, "peaks clip: lower the loudest effect's gain by a fifth")
    return Loudness(lufs, peak)


def loudness(film: Path) -> Loudness:
    if media.probe(film).audio is None:
        return loudness_of("")
    cmd = [require("ffmpeg", fix=FFMPEG_FIX), "-hide_banner", "-nostats", "-i", str(film), "-vn"]
    done = run([*cmd, "-af", "ebur128=peak=true", "-f", "null", "-"], timeout=600)
    return loudness_of(done.stderr)


# --- the sheets ----------------------------------------------------------------------------------


def sheets(
    tiles: npt.NDArray[np.uint8], rate: int, intent: dict[int, str], out: Path
) -> list[Path]:
    """The film as pages of ``tiles`` (``rate`` a second, in time order), what the plan promised
    each second printed above the frames that must keep the promise."""
    _, tile_h, tile_w, _ = tiles.shape
    across, lines = SHEET_WIDE // tile_w, SHEET_WIDE // (tile_h + STRIP)
    made = []
    for page, first in enumerate(range(0, len(tiles), across * lines)):
        part = tiles[first : first + across * lines]
        used = -(-len(part) // across)
        picture = np.zeros((used * (tile_h + STRIP), SHEET_WIDE, 3), np.uint8)
        for i, tile in enumerate(part):
            y, x = (i // across) * (tile_h + STRIP) + STRIP, (i % across) * tile_w
            picture[y : y + tile_h, x : x + tile_w] = tile
            if i % rate == 0:
                s = (first + i) // rate
                text = f"{s}s {intent.get(s, '')}"[: (rate * tile_w) // 9]
                label = text.encode("ascii", "replace").decode()
                at, font = (x + 3, y - 6), cv2.FONT_HERSHEY_SIMPLEX
                cv2.putText(picture, label, at, font, 0.45, (0, 230, 255), 1, cv2.LINE_AA)
        ok, png = cv2.imencode(".png", picture)
        if not ok:  # cv2.imwrite would have said nothing and left no file
            raise KinetixError("could not encode the watch sheet")
        path = out.with_name(f"{out.stem}_{page + 1}.png")
        with cache.atomic_output(path) as tmp:
            tmp.write_bytes(png.tobytes())
        made.append(path)
    return made


def _pages(plan: Plan, intent: dict[int, str], text: str) -> list[Path]:
    """The export's sheets: 3 frames a second (2 past a minute), two or three seconds to a row."""
    out = cache.entry("watch", cache.key_of("watch", WATCH_VERSION, plan.segments, text), ".png")
    if known := sorted(out.parent.glob(f"{out.stem}_*.png")):
        return known
    fps = float(plan.fps)
    rate = 3 if plan.frames / fps <= 60 else 2
    picks = [round(i * fps / rate) for i in range(math.ceil(plan.frames * rate / fps))]
    across = 6 if plan.width >= plan.height else 12
    shown = [f for f in picks if f < plan.frames]
    return sheets(exported.tiles(plan, shown, SHEET_WIDE // across), rate, intent, out)


# --- the pass ------------------------------------------------------------------------------------


def judge(frames: Frames, fps: float, intent: dict[int, str]) -> dict[str, Any]:
    """Every verdict the picture alone allows, as `Watched`'s fields."""
    rows = per_second(frames, fps)
    held = {s for s, said in intent.items() if said.lower().startswith("hold")}
    quiet = [r for r in rows if r.events == 0 and r.s not in held]
    first = rows[0] if rows else Second(0, 0, 0)
    return {
        "hook": first.events > 0 or first.activity >= HOOK,
        "dead_s": [r.s for r in quiet if r.activity < DEAD][:LISTED],
        "flat_s": _runs([r.s for r in quiet if r.activity < FLAT], 3)[:LISTED],
        "repeats": repeats(thumbs(frames, fps), intent)[:LISTED],
        "unplanned_s": [r.s for r in rows if r.s not in intent][:LISTED] if intent else [],
    }


def watch(plan: Plan, film: Path, text: str) -> Watched:
    """Judge an export (already observed) against ``text``, EDIT_PLAN.md's, "" without one."""
    intent = read_plan(text)
    with ThreadPoolExecutor(max_workers=2) as pool:
        level = pool.submit(loudness, film)
        pages = pool.submit(_pages, plan, intent, text)
        verdicts = judge(exported.film(plan).astype(np.float32), float(plan.fps), intent)
    return Watched(sheets=[str(p) for p in pages.result()], loudness=level.result(), **verdicts)
