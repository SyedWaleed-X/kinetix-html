"""Kinetix Studio: the human door onto an edit's data (PLAN B1, ADR-057).

The Studio never edits code. It reads timeline.json and changes it with the same JSON
Patch ops an agent sends (`api.patch`), so a person and an agent edit one file, every
change is logged, and `undo` walks back either one's. This module holds the pure parts
(the ops for a split, a roll, a delete or a marker, computed with the director's own speed
math so a split shot plays exactly the source time it played before; the model the page
draws) and `hosted`, which serves the page and its endpoints next to the edit.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import time
from collections.abc import Callable, Generator, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.parse import quote

import cv2
import numpy as np

from kinetix import (
    api,
    cache,
    director,
    inventory,
    media,
    pins,
    project,
    proxy,
    review,
    roto,
    sfx,
    sheet,
    timeline,
    words,
)
from kinetix.errors import KinetixError
from kinetix.patching import Patched
from kinetix.proxy import build_proxy
from kinetix.serve import CSP_SCRIPTS, Handler, LocalServer, PostHandler, Route, serve

Json = Any  # parsed timeline.json: user data
Stop = tuple[int, float, str]  # [edit frame in the shot, speed, ease]
FPS = director.EDIT_FPS
MIN_SHOT_FRAMES = 3  # a split, roll or delete never leaves a shot shorter than this
ENERGY_POINTS = 2400  # the energy row: enough for a 2400 px wide timeline
THUMB_WIDTH = 160
MAX_THUMB = 960  # the crop view: enough to see a face; a 720p proxy frame at most
STUDIO_PAGE = Path(__file__).parent / "runtime" / "studio.html"
PANELS_JS = STUDIO_PAGE.with_name(
    "studio_panels.js"
)  # the workspaces: pins, roto, words, beats, guides
EDIT_KINDS = ("split", "roll", "delete", "marker", "apply", "speed", "fx", "remove_sfx", "crop")
MAX_SPEED = 16.0  # the curve editor's ceiling: past it a shot is a flash, not a ramp


# --- edits as patch ops -------------------------------------------------------------------


def _stops(cut: Json) -> list[Stop]:
    """A cut's speed stops; a cut without a stop list (a bespoke engine's) plays real time."""
    speed = cut.get("speed")
    if not _is_stops(speed):
        return [(0, 1.0, "linear")]
    return [(int(s[0]), float(s[1]), str(s[2]) if len(s) > 2 else "linear") for s in speed]


def shift_stops(stops: list[Stop], by: int) -> list[list[Json]]:
    """The same speed curve seen from `by` frames later. Keeps the last stop at or before
    the new frame 0, at a negative frame: K.key interpolates across it, so the curve after
    a split is the old curve exactly (re-anchoring a stop at 0 would bend an eased
    segment). A curve that is constant from there on is one stop at 0."""
    moved = [(f - by, v, e) for f, v, e in stops]
    before = [s for s in moved if s[0] <= 0]
    after = [s for s in moved if s[0] > 0]
    if not after:
        return [[0, before[-1][1], "linear"]]
    return [list(s) for s in (before[-1:] + after)]


def _cuts(doc: Json) -> list[Json]:
    if not isinstance(doc, dict) or not isinstance(doc.get("cuts"), list) or not doc["cuts"]:
        raise KinetixError("timeline.json has no cuts", fix="drafts write them: kinetix draft")
    return doc["cuts"]


def _order(doc: Json) -> list[int]:
    """Cut indices in time order (the engine plays cuts sorted by `at`)."""
    cuts = _cuts(doc)
    return sorted(range(len(cuts)), key=lambda i: float(cuts[i]["at"]))


def _span(doc: Json, i: int) -> tuple[int, int]:
    """Edit frames [start, end) cut i covers."""
    if not 0 <= i < len(_cuts(doc)):
        raise KinetixError(f"no cut {i}", fix=f"cuts are 0..{len(doc['cuts']) - 1}")
    order = _order(doc)
    k = order.index(i)
    start = round(float(doc["cuts"][i]["at"]) * FPS)
    if k + 1 < len(order):
        return start, round(float(doc["cuts"][order[k + 1]]["at"]) * FPS)
    return start, int(doc["frames"])


def _guard(doc: Json, i: int) -> dict[str, Json]:
    """A test op: the edit fails instead of landing on a cut someone else just moved."""
    return {"op": "test", "path": f"/cuts/{i}/at", "value": doc["cuts"][i]["at"]}


def _on_grid(at: float, frames: int) -> float:
    """Edit seconds of the frame `frames` after the frame `at` falls on (the engine plays
    a cut from round(at * FPS)): new times land on the edit's frame grid."""
    return round((round(at * FPS) + frames) / FPS, 6)


def _later(cut: Json, local: int) -> Json:
    """Cut `cut` as seen from `local` edit frames after its start: same footage and speed
    curve, starting where it had got to by then."""
    stops = _stops(cut)
    return {
        **cut,
        "at": _on_grid(float(cut["at"]), local),
        "src": float(cut["src"]) + director.consumed_s(tuple(stops), local),
        "speed": shift_stops(stops, local),
    }


def _earlier(cut: Json, local: int, i: int) -> Json:
    """Cut `cut` starting `local` frames earlier (local > 0), at its first speed."""
    stops = _stops(cut)
    src = float(cut["src"]) - local * stops[0][1] / FPS
    if src < 0:
        raise KinetixError(
            f"cut {i} would start {-src:.2f} s before its clip does", fix="move it less far"
        )
    # Stops move later by `local`; before the first one K.key holds its speed, so the new
    # opening frames play at it. (Pinning the first stop to 0 instead stretched its segment.)
    shifted = [[f + local, v, e] for f, v, e in stops]
    return {**cut, "at": _on_grid(float(cut["at"]), -local), "src": src,
            "speed": shifted}  # fmt: skip


def split_ops(doc: Json, i: int, frame: int) -> list[dict[str, Json]]:
    """Split cut i at edit frame `frame`: the second half is a new cut right after it,
    playing on from where the first half got to. What belongs to the moment a shot starts
    (the drop punch, a whip into it, a match) stays with the first half."""
    start, end = _span(doc, i)
    local = frame - start
    if not MIN_SHOT_FRAMES <= local <= end - start - MIN_SHOT_FRAMES:
        raise KinetixError(
            f"frame {frame} is not inside cut {i} ({start}..{end - 1}) with room on both sides",
            fix=f"split between frames {start + MIN_SHOT_FRAMES} and {end - MIN_SHOT_FRAMES}",
        )
    second = {**_later(doc["cuts"][i], local), "drop": False, "whip": None, "match": None}
    return [_guard(doc, i), {"op": "add", "path": f"/cuts/{i + 1}", "value": second}]


def roll_ops(doc: Json, i: int, frame: int) -> list[dict[str, Json]]:
    """Move cut i's start to edit frame `frame` (a roll edit): the shot before ends there,
    cut i starts later in its footage (or earlier, at its first speed), and everything
    after the cut plays as it did."""
    order = _order(doc)
    k = order.index(i) if 0 <= i < len(order) else -1
    if k <= 0:
        raise KinetixError(f"cut {i} opens the edit (or does not exist)", fix="roll a later cut")
    start, end = _span(doc, i)
    previous = round(float(doc["cuts"][order[k - 1]]["at"]) * FPS)
    if not previous + MIN_SHOT_FRAMES <= frame <= end - MIN_SHOT_FRAMES:
        raise KinetixError(
            f"cut {i} can start between frames {previous + MIN_SHOT_FRAMES} and "
            f"{end - MIN_SHOT_FRAMES}, not {frame}",
            fix=f"keep both shots at least {MIN_SHOT_FRAMES} frames long",
        )
    cut = doc["cuts"][i]
    moved = frame - start
    rolled = _later(cut, moved) if moved >= 0 else _earlier(cut, -moved, i)
    return [_guard(doc, i), {"op": "replace", "path": f"/cuts/{i}", "value": rolled}]


def delete_ops(doc: Json, i: int) -> list[dict[str, Json]]:
    """Remove cut i; the shot before it plays on over its time. Not a ripple: the music is
    the timeline's clock, and closing the gap would pull every later cut off the beat.
    Deleting the first cut makes the next one open the edit, reaching back at its first
    speed so it still plays what it played after its old start."""
    start, _ = _span(doc, i)
    order = _order(doc)
    if len(order) == 1:
        raise KinetixError("an edit needs at least one cut", fix="split it first")
    ops = [_guard(doc, i), {"op": "remove", "path": f"/cuts/{i}"}]
    if order[0] == i:
        nxt = order[1]
        reach = round(float(doc["cuts"][nxt]["at"]) * FPS) - start
        opened = _earlier(doc["cuts"][nxt], reach, nxt) if reach else doc["cuts"][nxt]
        ops.append({"op": "replace", "path": f"/cuts/{nxt - (nxt > i)}", "value": opened})
    return ops


def delete_many_ops(doc: Json, cuts: list[int]) -> list[dict[str, Json]]:
    """Delete several cuts in one patch: the last first, each against the data the ones
    before it left (so every guard and index names what is there when it applies)."""
    ops: list[dict[str, Json]] = []
    current = doc
    for i in sorted(set(cuts), reverse=True):
        step = delete_ops(current, i)
        ops += step
        current = timeline.apply(current, step)
    return ops


def apply_ops(select: str, field: str, value: Json) -> list[dict[str, Json]]:
    """Set one field of every cut a selector names (B2): one replace op with a [selector]
    path, which `patch` expands, checks and logs like any other op."""
    field = field.strip().strip("/")
    if not select.strip() or not field or "[" in field:
        raise KinetixError(
            f"apply needs a selector and a field, not {select!r} / {field!r}",
            fix="e.g. drops whip=0, 2-5 speed/0/1=0.4, or select cuts and type whip=90",
        )
    return [{"op": "replace", "path": f"/cuts/[{select.strip()}]/{field}", "value": value}]


def _check_stops(stops: Json) -> list[list[Json]]:
    """Speed stops as the engine reads them, or an error naming the first bad one."""
    fix = '[[frame in the shot, speed > 0, ease], ...], frames ascending: [[0, 1, "linear"]]'
    if not isinstance(stops, list) or not stops:
        raise KinetixError("speed needs at least one stop", fix=fix)
    clean: list[list[Json]] = []
    for n, stop in enumerate(stops):
        ok = isinstance(stop, list) and len(stop) == 3 and isinstance(stop[2], str)
        ok = ok and all(isinstance(v, int | float) and not isinstance(v, bool) for v in stop[:2])
        if not ok or not 0 < stop[1] <= MAX_SPEED:
            raise KinetixError(f"bad speed stop {n}: {json.dumps(stop)[:80]}", fix=fix)
        if director.ease_of(stop[2]) is director.EASES["linear"] and stop[2] != "linear":
            raise KinetixError(
                f"stop {n}: unknown ease {stop[2]!r}",
                fix=f"{', '.join(director.EASES)} or cubic-bezier(x1, y1, x2, y2), x1 x2 in 0..1",
            )
        if clean and round(stop[0]) <= clean[-1][0]:
            raise KinetixError(f"stop {n} is not after stop {n - 1}", fix=fix)
        clean.append([round(stop[0]), round(float(stop[1]), 4), stop[2]])
    return clean


def speed_ops(doc: Json, i: int, stops: Json, clip_s: float) -> list[dict[str, Json]]:
    """Replace cut i's speed curve (the curve editor, B4). The cut after it stays where it
    is (the music is the clock), so the shot plays more or less of its footage: refused when
    that runs past the clip's end (`clip_s` seconds long), which would freeze its last frame."""
    start, end = _span(doc, i)
    clean = _check_stops(stops)
    cut = doc["cuts"][i]
    used = director.consumed_s(tuple((f, v, e) for f, v, e in clean), end - start)
    if float(cut["src"]) + used > clip_s + 1 / FPS:
        raise KinetixError(
            f"cut {i} would play {used:.2f} s of {cut['clip']} from {float(cut['src']):.2f} s: "
            f"past its end at {clip_s:.2f} s",
            fix="lower the speed, or start the cut earlier in its clip (/cuts/i/src)",
        )
    return [{"op": "test", "path": f"/cuts/{i}/speed", "value": cut["speed"]},
            {"op": "replace", "path": f"/cuts/{i}/speed", "value": clean}]  # fmt: skip


def fx_ops(doc: Json, i: int, request: Json) -> list[dict[str, Json]]:
    """Change cut i's effect stack (B4): {"add": "kx_grain"} appends an effect (on, with the
    engine's defaults), {"toggle": n} switches effect n, {"move": [n, to]} reorders,
    {"remove": n} deletes. Guarded by a test op on the stack, so a lost race fails."""
    _span(doc, i)
    stack = doc["cuts"][i].get("fx")
    if stack is not None and not _is_stack(stack):
        raise KinetixError(
            f"cut {i}'s fx is this edit's own value {json.dumps(stack)[:60]}, not an effect stack",
            fix=f"change it with the apply bar: {i} fx=<value> (its engine reads it), "
            f'or make it a stack: {i} fx=[{{"fx": "kx_grain"}}]',
        )
    have = stack if isinstance(stack, list) else []
    guard = [{"op": "test", "path": f"/cuts/{i}/fx", "value": stack}] if stack is not None else []
    if "add" in request:
        name = str(request["add"])
        if not name.startswith("kx_"):
            raise KinetixError(f"no effect {name!r}", fix="effects are named kx_*, e.g. kx_grain")
        value = {"fx": name, "on": True}
        if stack is None:
            return [{"op": "add", "path": f"/cuts/{i}/fx", "value": [value]}]
        return [*guard, {"op": "add", "path": f"/cuts/{i}/fx/-", "value": value}]
    verb = next((v for v in ("toggle", "remove", "move") if v in request), "")
    if not verb:
        raise KinetixError("an fx request needs add, toggle, move or remove", fix='{"toggle": 0}')
    n = int(request[verb][0] if verb == "move" else request[verb])
    if not 0 <= n < len(have):
        raise KinetixError(f"cut {i} has no effect {n}", fix=f"effects are 0..{len(have) - 1}")
    if verb == "toggle":
        on = have[n].get("on", True) is not False
        # add, not replace: it also sets "on" on an effect written without it
        return [*guard, {"op": "add", "path": f"/cuts/{i}/fx/{n}/on", "value": not on}]
    if verb == "remove":
        return [*guard, {"op": "remove", "path": f"/cuts/{i}/fx/{n}"}]
    to = max(0, min(len(have) - 1, int(request["move"][1])))
    moved = [e for k, e in enumerate(have) if k != n]
    moved.insert(to, have[n])
    return [*guard, {"op": "replace", "path": f"/cuts/{i}/fx", "value": moved}]


def marker_ops(doc: Json, seconds: float) -> list[dict[str, Json]]:
    """Add a marker (edit seconds) to `markers`, creating the list on first use."""
    value = round(seconds, 3)
    if isinstance(doc, dict) and isinstance(doc.get("markers"), list):
        return [{"op": "add", "path": "/markers/-", "value": value}]
    return [{"op": "add", "path": "/markers", "value": [value]}]


def _unit_point(value: Json) -> list[float] | None:
    if value is None:
        return None
    ok = isinstance(value, list) and len(value) == 2
    ok = ok and all(isinstance(v, int | float) and 0 <= v <= 1 for v in value)
    if not ok:
        raise KinetixError(f"bad point {value!r}", fix="[x, y] in 0..1 of the frame")
    return [round(float(value[0]), 4), round(float(value[1]), 4)]


def note_value(
    doc: Json,
    frame: int,
    text: str,
    region: Json,
    beats_s: list[float],
    point: Json = None,
    until: Json = None,
) -> dict[str, Json]:
    """A note for the agent (B3) at edit frame `frame`: the words, an optional box or point
    on the frame and an optional end frame (`until`: a range), and what was on screen when
    it was written (the cut, its clip and source second, the nearest beat as bar.beat), so
    it still means the same after the cut moves. Pins (ADR-088) add `kinds` and `when`."""
    words = text.strip()
    if not words:
        raise KinetixError("a note needs words", fix="write what you want changed")
    if not 0 <= frame < int(doc["frames"]):
        raise KinetixError(f"frame {frame} is outside the edit", fix="seek inside it")
    box = None
    if region is not None:
        ok = isinstance(region, list) and len(region) == 4
        ok = ok and all(isinstance(v, int | float) for v in region)
        x, y, w, h = (float(v) for v in region) if ok else (0.0, 0.0, 0.0, 0.0)
        if not ok or not (x >= 0 and y >= 0 and w > 0.005 and h > 0.005):
            raise KinetixError(f"bad region {region!r}", fix="[x, y, w, h] in 0..1 of the frame")
        box = [round(x, 4), round(y, 4), round(min(w, 1 - x), 4), round(min(h, 1 - y), 4)]
    order = _order(doc)
    i = next(k for k in reversed(order) if round(float(doc["cuts"][k]["at"]) * FPS) <= frame)
    cut = doc["cuts"][i]
    local = frame - round(float(cut["at"]) * FPS)
    t = frame / FPS
    end = None
    if until is not None:
        end = int(until)
        if not frame < end <= int(doc["frames"]):
            raise KinetixError(f"range end {end} is not after {frame}", fix="end inside the edit")
    return {
        "frame": frame,
        "at": round(t, 3),
        "when": pins.clock(t) + (f"-{pins.clock(end / FPS)}" if end else ""),
        "until": end,
        "beat": round(min(beats_s, key=lambda b: abs(b - t)), 3) if beats_s else None,
        "bar": pins.bar_beat(beats_s, t),
        "cut": i,
        "clip": cut["clip"],
        "src": round(float(cut["src"]) + director.consumed_s(tuple(_stops(cut)), local), 3),
        "region": box,
        "point": _unit_point(point),
        "kinds": pins.kinds_of(words),
        "text": words[:500],
        "done": False,
        "reply": "",
    }


def ops_for(
    doc: Json, request: Json, clip_s: Callable[[str], float] = lambda _name: math.inf
) -> list[dict[str, Json]]:
    """A Studio request ({"kind": "split", "cut": 4, "frame": 310}, ...) as patch ops.
    `clip_s`: a clip's length in seconds (a speed curve must not run past it)."""
    kind = request.get("kind") if isinstance(request, dict) else None
    named: dict[str, Json] = dict(request) if isinstance(request, dict) else {}
    if "cut" in named:  # an id ("c12") -> its index in the data now
        named["cut"] = timeline.cut_index(doc, named["cut"])
    if isinstance(named.get("cuts"), list):
        named["cuts"] = [timeline.cut_index(doc, c) for c in named["cuts"]]
    request = named
    try:
        if kind == "split":
            return split_ops(doc, int(request["cut"]), int(request["frame"]))
        if kind == "roll":
            return roll_ops(doc, int(request["cut"]), int(request["frame"]))
        if kind == "delete" and "cuts" in request:
            return delete_many_ops(doc, [int(i) for i in request["cuts"]])
        if kind == "delete":
            return delete_ops(doc, int(request["cut"]))
        if kind == "apply":
            return apply_ops(str(request["select"]), str(request["field"]), request["value"])
        if kind == "marker":
            return marker_ops(doc, float(request["seconds"]))
        if kind == "speed":
            i = whole(request, "cut")
            _span(doc, i)
            return speed_ops(doc, i, request["stops"], clip_s(str(doc["cuts"][i]["clip"])))
        if kind == "fx":
            return fx_ops(doc, int(request["cut"]), request)
        if kind == "remove_sfx":
            return remove_sfx_ops(doc, int(request["i"]), str(request["src"]))
        if kind == "crop":
            end = bool(request.get("end", False))
            return crop_ops(doc, int(request["cut"]), float(request["x"]), end=end)
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise KinetixError(
            f"studio {kind} request is missing or has a bad field: {exc}",
            fix='e.g. {"kind": "split", "cut": 4, "frame": 310}',
        ) from exc
    raise KinetixError(f"unknown studio edit {kind!r}", fix=f"one of {', '.join(EDIT_KINDS)}")


def crop_ops(doc: Json, i: int, x: float, *, end: bool = False) -> list[dict[str, Json]]:
    """Set where cut i's 9:16 window sits (x = its centre, 0..1 of the source width): a still
    crop, or with `end` a pan from where the shot starts now to x over the whole shot.
    Guarded by a test op on the crop the page drew, so a lost race fails."""
    start, stop = _span(doc, i)
    if not 0 <= x <= 1:
        raise KinetixError(f"crop x {x} is outside the frame", fix="x in 0..1 of the source width")
    crop = doc["cuts"][i].get("crop")
    x = round(x, 4)
    if end:
        first = crop[0][1] if isinstance(crop, list) and crop else 0.5
        value: Json = [[0, first], [max(1, stop - start - 1), x, "inOutCubic"]]
    else:
        value = [[0, x]]
    guard = [{"op": "test", "path": f"/cuts/{i}/crop", "value": crop}] if crop is not None else []
    return [*guard, {"op": "add", "path": f"/cuts/{i}/crop", "value": value}]


def remove_sfx_ops(doc: Json, i: int, src: str) -> list[dict[str, Json]]:
    """Remove /sfx/i, guarded on its src: if someone changed the list since the page drew
    it, the test fails instead of removing another effect."""
    effects = doc.get("sfx") if isinstance(doc, dict) else None
    if not isinstance(effects, list) or not 0 <= i < len(effects):
        raise KinetixError(f"no sound effect /sfx/{i}", fix="reload the Studio: the list changed")
    return [
        {"op": "test", "path": f"/sfx/{i}/src", "value": src},
        {"op": "remove", "path": f"/sfx/{i}"},
    ]


# --- what the page draws ------------------------------------------------------------------


def effect_row(edit: Path, i: int, entry: Json) -> dict[str, Json]:
    """One /sfx entry as the sfx row draws it: its index (/sfx/i), edit seconds, length in
    seconds (an sfx: name says it; a file is probed), gain and a short label. A name or a
    file that does not resolve still shows, labelled, so it can be found and removed."""
    src = str(entry.get("src", "")) if isinstance(entry, dict) else ""
    at = float(entry.get("at", 0)) if isinstance(entry, dict) else 0.0
    gain = float(entry.get("gain", 1)) if isinstance(entry, dict) else 1.0
    try:
        if sfx.is_sfx(src):
            spec = sfx.parse(src, edit.parent)
            seconds, label = spec.seconds, spec.kind
        else:
            seconds, label = media.probe((edit.parent / src).resolve()).duration_s, Path(src).stem
    except KinetixError:
        seconds, label = 0.0, f"? {src[:24]}"
    return {
        "i": i,
        "src": src,
        "at": at,
        "seconds": round(seconds, 3),
        "gain": gain,
        "label": label,
    }


def _peaks(values: list[float], rate: float) -> tuple[list[float], float]:
    """At most ENERGY_POINTS values (max per bucket: peaks survive), 0..1, and their rate."""
    if not values:
        return [], rate
    data = np.asarray(values, dtype=np.float64)
    buckets = min(len(data), ENERGY_POINTS)
    edges = np.linspace(0, len(data), buckets + 1).astype(int)
    peaks = np.array([data[a : max(b, a + 1)].max() for a, b in pairwise(edges)])
    top = float(np.percentile(peaks, 99)) or 1.0
    return [round(float(v), 3) for v in np.clip(peaks / top, 0, 1)], rate * buckets / len(data)


def data_key(edit: Path) -> str:
    """Changes whenever timeline.json, the notes, edit.html or the last review do (size +
    mtime: no read, polled ~3x a second): an agent's patch, its reply to a note, its code
    edits and its reviews all reach the open Studio."""
    stamps = []
    files = (timeline.DATA_FILE, timeline.NOTES_FILE, edit.name, review.LAST_REVIEW)
    for file in (edit.parent / name for name in files):
        stat = file.stat() if file.is_file() else None
        stamps.append(f"{stat.st_mtime_ns}-{stat.st_size}" if stat else "-")
    return "/".join(stamps)


EVENTS_TICK_S = 0.05  # how often the stream looks at the stamps: a change shows within 50 ms
EVENTS_LIFE_S = 300.0  # a stream's deadline; the page's EventSource reconnects by itself
EVENTS_PING_S = 10.0  # a comment line keeps a quiet stream inside SOCKET_TIMEOUT_S


def events(
    edit: Path, life_s: float = EVENTS_LIFE_S, tick_s: float = EVENTS_TICK_S
) -> Iterator[bytes]:
    """The Studio's change feed (server-sent events, V11-14; it replaced the page's 300 ms
    poll of /key, ADR-057): `data: <key>` now and whenever an agent's patch, a note, the
    code or a review changes the stamps. Stat calls only, 50 ms apart, in this server's
    own thread; ends at its deadline."""
    started = last_ping = time.monotonic()
    sent = ""
    yield b"retry: 1000\n\n"
    while time.monotonic() - started < life_s:
        key = data_key(edit)
        if key != sent:
            sent = key
            yield f"data: {key}\n\n".encode()
        elif time.monotonic() - last_ping > EVENTS_PING_S:
            last_ping = time.monotonic()
            yield b": ping\n\n"
        time.sleep(tick_s)


def notes(edit: Path) -> list[dict[str, Json]]:
    """Every note in directives.json with its index (/notes/i), for the timeline."""
    file = edit.parent / timeline.NOTES_FILE
    if not file.is_file():
        return []
    doc, _ = timeline.read(file)
    found = doc.get("notes") if isinstance(doc, dict) else None
    keys = ("frame", "text", "region", "done", "reply", "cut", "point", "until", "kinds",
            "track", "look", "show", "when", "bar", "track_note")  # fmt: skip
    return [
        {"i": i, **{k: n.get(k) for k in keys}}
        for i, n in enumerate(found if isinstance(found, list) else [])
        if isinstance(n, dict)
    ]


def read_object(data: bytes, what: str, fix: str) -> dict[str, Any]:
    """``data`` as a JSON object, or a KinetixError naming ``what`` (the request or the file).

    A bare `json.loads` here raised JSONDecodeError (or, for `[]`, an AttributeError later),
    which the server answered by dropping the socket: the page said "failed to fetch"."""
    try:
        value = json.loads(data or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise KinetixError(f"{what} is not JSON: {exc}", fix=fix) from exc
    if not isinstance(value, dict):
        raise KinetixError(f"{what} must be a JSON object, not {type(value).__name__}", fix=fix)
    return value


def whole(request: dict[str, Any], name: str, default: Json = None) -> int:
    """request[name] as an int, or a KinetixError naming the field (F-44: `"i": "x"` was
    a ValueError, and the server dropped the socket: the page said "failed to fetch")."""
    value = request.get(name, default)
    if isinstance(value, bool) or value is None:
        raise KinetixError(f"field {name!r} is missing or not a number", fix=f'"{name}": 3')
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise KinetixError(f"field {name!r} is not a whole number: {value!r}",
                           fix=f'"{name}": 3') from exc  # fmt: skip


def _request(body: bytes) -> dict[str, Any]:
    return read_object(body, "studio request", 'send a JSON object, e.g. {"kind": "note"}')


def last_review(edit: Path) -> dict[str, Json] | None:
    """The edit's last review (review.LAST_REVIEW) for the timeline's findings row, or None.
    `stale`: a file of the edit changed since it was judged (the markers may have moved)."""
    file = edit.parent / review.LAST_REVIEW
    if not file.is_file():
        return None
    kept = read_object(file.read_bytes(), str(file), "press R in the Studio to review again")
    now = project.fingerprint(edit, exclude=edit.parent / "out.mp4")
    keys = ("score", "counts", "findings", "moments")
    return {**{k: kept.get(k) for k in keys}, "stale": kept.get("state") != now}


def shot_source(edit: Path, doc: Json, i: int) -> tuple[Path, int, int]:
    """Cut i's clip and the clip frames [start, end) it plays (its speed curve integrated as
    k.ramp does), one frame past the last so a rounding never leaves the matte short."""
    start_f, end_f = _span(doc, i)
    cut = doc["cuts"][i]
    entry = (doc.get("clips") or {}).get(cut["clip"])
    if not entry:
        raise KinetixError(f"no clip {cut['clip']!r} in timeline.json", fix="check `clips`")
    src = (edit.parent / entry[0]).resolve()
    video = media.probe(src).video
    if video is None:
        raise KinetixError(f"{cut['clip']} has no video stream", fix="clips are video files")
    rate = float(video.fps)
    first = float(cut["src"])
    last = first + director.consumed_s(tuple(_stops(cut)), end_f - start_f)
    start = max(0, math.floor(first * rate + 1e-9))
    return src, start, min(video.frames, math.ceil(last * rate - 1e-9) + 1)


def roto_frame(edit: Path, i: int) -> Route:
    """Cut i's first source frame as a JPEG: what the person clicks on (C1). It is encoded
    for clicks on the way, so the first click runs only SAM2's prompt decoder."""
    doc, _ = timeline.read(edit.parent / timeline.DATA_FILE)
    src, start, _ = shot_source(edit, doc, i)
    image = roto.click_frame(src, start)
    ok, encoded = cv2.imencode(".jpg", cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
    if not ok:
        raise KinetixError("could not encode the frame")
    return encoded.tobytes(), "image/jpeg"


def _points(value: Json) -> list[tuple[float, float]]:
    """[[x, y], ...] in 0..1 of the frame, as the page sends them."""
    try:
        points = [(float(x), float(y)) for x, y in value or []]
    except (TypeError, ValueError) as exc:
        raise KinetixError(f"bad points {value!r}", fix="[[x, y], ...] in 0..1") from exc
    if not all(0 <= x <= 1 and 0 <= y <= 1 for x, y in points):
        raise KinetixError(f"points {value!r} leave the frame", fix="[[x, y], ...] in 0..1")
    return points


def _as_text(points: list[tuple[float, float]]) -> str:
    """`rotoscope`'s point syntax: 'x,y;x,y'."""
    return ";".join(f"{x:.4f},{y:.4f}" for x, y in points)


def roto_mask(edit: Path, request: Json) -> dict[str, Json]:
    """The mask clicks on cut i's first source frame make: a PNG (white = subject) as a
    data URL, and SAM2's score. Exactly the mask a bake seeds from."""
    doc, _ = timeline.read(edit.parent / timeline.DATA_FILE)
    i = whole(request, "cut")
    src, start, _ = shot_source(edit, doc, i)
    mask, score = roto.click_mask(
        src, start, _points(request.get("include")), _points(request.get("exclude"))
    )
    ok, encoded = cv2.imencode(".png", mask)
    if not ok:
        raise KinetixError("could not encode the mask")
    data = base64.b64encode(encoded.tobytes()).decode("ascii")
    return {"mask": f"data:image/png;base64,{data}", "score": round(score, 3)}


def bake_matte(edit: Path, request: Json) -> Patched:
    """Bake the clicks into a matte over everything cut i plays (`rotoscope`, cached), copy
    it to mattes/ next to edit.html and set /cuts/i/matte: the draft draws the subject
    over its type there. Guarded on the cut's source, so a moved shot fails instead."""
    data = edit.parent / timeline.DATA_FILE
    doc, _ = timeline.read(data)
    i = whole(request, "cut")
    src, start, end = shot_source(edit, doc, i)
    include, exclude = _points(request.get("include")), _points(request.get("exclude"))
    if not include:
        raise KinetixError("no point on the subject", fix="click on the subject first")
    name = f"mattes/{src.stem}-{start}-{end}.mp4"
    api.rotoscope(
        str(src), _as_text(include), start, end, _as_text(exclude), str(edit.parent / name)
    )
    ops = [
        {"op": "test", "path": f"/cuts/{i}/src", "value": doc["cuts"][i]["src"]},
        {"op": "add", "path": f"/cuts/{i}/matte", "value": {"src": name, "start": start}},
    ]
    return api.patch(str(edit.parent), json.dumps(ops), author="you")


def review_image(edit: Path, which: str) -> Route:
    """The last review's sheet or map PNG (only those two: the paths come from the file)."""
    if which not in ("sheet", "map"):
        raise KinetixError(f"no review image {which!r}", fix="which=sheet or which=map")
    file = edit.parent / review.LAST_REVIEW
    if not file.is_file():
        raise KinetixError("this edit has not been reviewed yet", fix="press R in the Studio")
    kept = read_object(file.read_bytes(), str(file), "press R to review again")
    image = Path(str(kept.get(which)))
    if not image.is_file():
        raise KinetixError("the review's images were cleared from the cache", fix="review again")
    return image.read_bytes(), "image/png"


def _source_frame(src: Path, frame: int) -> np.ndarray:
    built = proxy.build_proxy(media.probe(src))
    return next(proxy.rgb_blocks(built, frame, frame + 1))[0]


DRAFT_SIGN = "First draft from `kinetix draft`"  # runtime/draft.html's header comment
LOOK_MAX_BYTES = 400_000


PIN_LOOK = re.compile(r"\d{1,7}-[0-9a-f]{10}\.jpg")


def look_image(edit: Path, name: str) -> Route:
    """A pin's look (`save_look`) by its file name: the only hidden files the Studio shows."""
    file = edit.parent / ".kinetix" / "pins" / name
    if not PIN_LOOK.fullmatch(name) or not file.is_file():
        raise KinetixError(f"no pin look {name!r}", fix="pin the frame again")
    return file.read_bytes(), "image/jpeg"


def save_look(edit: Path, frame: int, data_url: str) -> str:
    """The Studio's own picture of the pinned frame (a JPEG data URL, ring drawn by the
    page): exactly what the person saw, whatever the edit's engine does to its picture."""
    head, _, body = data_url.partition(",")
    if head != "data:image/jpeg;base64" or not body:
        raise KinetixError("a look must be a JPEG data URL", fix="canvas.toDataURL('image/jpeg')")
    raw = base64.b64decode(body, validate=True)
    if len(raw) > LOOK_MAX_BYTES:
        raise KinetixError(f"look is {len(raw)} bytes", fix=f"under {LOOK_MAX_BYTES}: 480 px wide")
    look = Path(".kinetix") / "pins" / f"{frame}-{hashlib.sha256(raw).hexdigest()[:10]}.jpg"
    (edit.parent / look).parent.mkdir(parents=True, exist_ok=True)
    (edit.parent / look).write_bytes(raw)
    return look.as_posix()


def pin_track(edit: Path, doc: Json, note: Json) -> dict[str, Json]:
    """Where a pinned point (or a box's centre) goes through its whole shot, and a picture of
    what was pinned: `track` = [[edit frame, x, y], ...] every TRACK_EVERY frames in edit
    coords (0..1, through the shot's crop), ending where Lucas-Kanade loses it; `look` = a
    JPEG (relative to the edit folder) of the source frame with the pin and its path drawn.
    Costs one half-size luma decode of the shot (~0.1-0.3 s for a 2 s shot)."""
    point, box = note.get("point"), note.get("region")
    if point is None and box is None:
        return {"track": None, "look": None}
    if DRAFT_SIGN not in edit.read_text(encoding="utf-8"):
        # A bespoke engine moves its picture itself (ae_showcase: a 2.5D camera, zooms): a
        # point on the edit is not a known point on the source, so a source track would
        # follow the wrong thing. The look the Studio sends (what the person saw) stays.
        return {
            "track": None,
            "look": None,
            "track_note": "no track: this edit's own engine "
            "moves the picture; the look image shows what was pinned",
        }
    x, y = (point[0], point[1]) if point else (box[0] + box[2] / 2, box[1] + box[3] / 2)
    i, frame = int(note["cut"]), int(note["frame"])
    cut = doc["cuts"][i]
    src, first, last = shot_source(edit, doc, i)
    start_f, end_f = _span(doc, i)
    rate = float(media.probe(src).video.fps)  # ty: ignore[missing-union-attribute]
    stops = tuple(_stops(cut))

    def clip_index(f: int) -> int:  # edit frame -> index into the shot's clip frames
        at = float(cut["src"]) + director.consumed_s(stops, f - start_f)
        return min(max(round(at * rate) - first, 0), last - first - 1)

    crop = cut.get("crop") if _is_stops(cut.get("crop")) else None
    gray = proxy.half_gray(proxy.build_proxy(media.probe(src)), first, last)
    h, w = gray.shape[1:]
    size = doc.get("size") or [1920, 1080]
    window = min(1.0, (h * float(size[0]) / float(size[1])) / w) if crop else 1.0

    def centre(f: int) -> float | None:
        return pins.crop_x(crop, f - start_f) if crop else None

    sx, sy = pins.to_source(x, y, centre(frame), window)
    path = pins.follow(gray, clip_index(frame), sx, sy)
    track: list[list[float]] = []
    for f in range(start_f, end_f, pins.TRACK_EVERY):
        at = path[clip_index(f)]
        if at is None:
            if f > frame:
                break
            continue  # lost before the clicked frame: the track starts where it holds
        ex, ey = pins.to_edit(at[0], at[1], centre(f), window)
        track.append([f, round(ex, 4), round(ey, 4)])
    # The look: the clicked source frame, the pin ringed, the path it takes drawn in amber.
    image = cv2.cvtColor(_source_frame(src, first + clip_index(frame)), cv2.COLOR_RGB2BGR)
    ih, iw = image.shape[:2]
    pts = [(round(p[0] * iw), round(p[1] * ih)) for p in path if p is not None]
    if len(pts) > 1:
        cv2.polylines(image, [np.array(pts, np.int32)], False, (40, 200, 255), 2, cv2.LINE_AA)
    if box is not None:
        bx, by = pins.to_source(box[0], box[1], centre(frame), window)
        p0 = (round(bx * iw), round(by * ih))
        p1 = (round((bx + box[2] * window) * iw), round((by + box[3]) * ih))
        cv2.rectangle(image, p0, p1, (40, 210, 255), 2, cv2.LINE_AA)
    cv2.circle(image, (round(sx * iw), round(sy * ih)), 14, (40, 210, 255), 3, cv2.LINE_AA)
    scale = 480 / iw
    small = cv2.resize(image, (480, round(ih * scale)), interpolation=cv2.INTER_AREA)
    look = Path(".kinetix") / "pins" / f"{frame}-{round(sx * 1e4)}-{round(sy * 1e4)}.jpg"
    (edit.parent / look).parent.mkdir(parents=True, exist_ok=True)
    sheet.write_image(edit.parent / look, small, [cv2.IMWRITE_JPEG_QUALITY, 82])
    return {"track": track, "look": look.as_posix()}


def add_note(edit: Path, request: Json) -> Patched:
    """Append a note to directives.json (created on the first one), as a logged patch."""
    data = edit.parent / timeline.DATA_FILE
    doc, _ = timeline.read(data)
    try:
        frame, text = int(request["frame"]), str(request["text"])
    except (KeyError, TypeError, ValueError) as exc:
        raise KinetixError(
            f"a note needs frame and text: {exc}", fix='{"frame": 430, ...}'
        ) from exc
    try:
        beats = inventory.timeline_beats(doc, data)
    except KinetixError:
        beats = []  # no music or no grid: the note just has no nearest beat
    value = note_value(
        doc, frame, text, request.get("region"), beats, request.get("point"), request.get("until")
    )
    if isinstance(request.get("show"), str) and request["show"].strip():
        value["show"] = request["show"].strip()[:300]  # a text pin: the exact words to show
        value["kinds"] = ["text"]
    value.update(pin_track(edit, doc, value))
    if isinstance(request.get("look_jpeg"), str):  # the Studio's picture beats a source frame
        value["look"] = save_look(edit, frame, str(request["look_jpeg"]))
    file = edit.parent / timeline.NOTES_FILE
    if not file.is_file():
        file.write_bytes(timeline.dumps({"notes": []}).encode("utf-8"))
    ops = [{"op": "add", "path": "/notes/-", "value": value}]
    return api.patch(str(edit.parent), json.dumps(ops), file=timeline.NOTES_FILE, author="you")


def remove_note(edit: Path, i: int, text: str) -> Patched:
    """Delete pin /notes/i, guarded by its words (a lost race fails), as a logged patch."""
    ops = [{"op": "test", "path": f"/notes/{i}/text", "value": text},
           {"op": "remove", "path": f"/notes/{i}"}]  # fmt: skip
    return api.patch(str(edit.parent), json.dumps(ops), file=timeline.NOTES_FILE, author="you")


def _is_stack(value: Json) -> bool:
    return isinstance(value, list) and all(isinstance(e, dict) and "fx" in e for e in value)


def _is_stops(value: Json) -> bool:
    return isinstance(value, list) and all(isinstance(s, list) and len(s) >= 2 for s in value)


def studio_shapes(cut: Json) -> dict[str, Json]:
    """The fields the Studio edits, in the shape it edits them, plus `own` naming any the
    edit's own engine shapes differently (kept, shown, not edited here). A bespoke engine
    (ae_showcase) writes `fx: "flare"` where drafts keep a B4 stack; passing that through
    made the timeline throw in draw() and the Studio sat on "loading" forever."""
    fx, speed, crop = cut.get("fx"), cut.get("speed"), cut.get("crop")
    own = {name: value for name, value, fits in (
        ("fx", fx, fx is None or _is_stack(fx)),
        ("speed", speed, speed is None or _is_stops(speed)),
        ("crop", crop, crop is None or _is_stops(crop)),
    ) if not fits}  # fmt: skip
    return {
        "fx": fx if _is_stack(fx) else [],
        "speed": speed if _is_stops(speed) else [],
        "crop": crop if _is_stops(crop) else None,  # [[frame, x], [frame, x, ease]]
        "own": own,
    }


def model(edit: Path) -> dict[str, Json]:
    """Everything the timeline draws, in edit seconds: cuts in time order with their
    timeline index `i` (= /cuts/i), drops, sound effects (/sfx/i), markers, the music's
    beats and energy."""
    doc, _ = timeline.read(edit.parent / timeline.DATA_FILE)
    order = _order(doc)
    frames = int(doc["frames"])
    cuts = []
    for k, i in enumerate(order):
        cut = doc["cuts"][i]
        end = doc["cuts"][order[k + 1]]["at"] if k + 1 < len(order) else frames / FPS
        cuts.append({"i": i, "id": str(cut.get("id", "")), "at": cut["at"], "end": end,
                     "clip": str(cut.get("clip", "")),
                     "src": float(cut.get("src", 0)), "drop": bool(cut.get("drop")),
                     "section": str(cut.get("section", "")), **studio_shapes(cut),
                     "matte": bool(cut.get("matte"))})  # fmt: skip
    music = str(doc.get("music") or "")
    beats, energy, rate = (
        inventory.music_beats((edit.parent / music).resolve()) if music else ([], [], 1.0)
    )
    peaks, peak_rate = _peaks(energy, rate)
    return {
        "key": data_key(edit),
        "page": edit.name,
        "folder": edit.parent.resolve().as_posix(),  # the agent prompt names directives.json
        "fps": FPS,
        "frames": frames,
        "title": doc.get("title", ""),
        "size": doc.get("size", [1920, 1080]),  # a vertical draft crops its shots (C, crop)
        "cuts": cuts,
        "drops": list(doc.get("drops", [])),
        "sfx": [effect_row(edit, i, e) for i, e in enumerate(doc.get("sfx") or [])],
        "markers": list(doc.get("markers", [])),
        "notes": notes(edit),
        # The Words page (ADR-089): what can be transcribed and the words on the edit's clock.
        "word_sources": words.sources(edit.parent, doc),
        "words": words.load(edit.parent),
        "review": last_review(edit),
        # Clip lengths (s): the curve editor shows where a faster curve runs out of footage.
        "clips": {name: clip_seconds(edit, doc, name) for name in {str(c["clip"]) for c in cuts}},
        "beats": beats,
        "energy": peaks,
        "energy_rate": peak_rate,
    }


def clip_seconds(edit: Path, doc: Json, clip: str) -> float:
    """How long a clip's footage is (frames / rate): where a speed curve must stop."""
    entry = (doc.get("clips") or {}).get(clip) if isinstance(doc, dict) else None
    if not entry:
        raise KinetixError(f"no clip {clip!r} in timeline.json", fix="use a name from `clips`")
    video = media.probe((edit.parent / entry[0]).resolve()).video
    if video is None:
        raise KinetixError(f"{clip} has no video stream", fix="clips are video files")
    return float(video.frames / video.fps)


def thumb(edit: Path, clip: str, at: str, width: str = "") -> Route:
    """A JPEG of a clip's frame at `at` seconds, from its cached proxy: THUMB_WIDTH wide
    for the timeline, up to MAX_THUMB for the crop view (`width`)."""
    try:
        seconds = float(at)
        wide = min(MAX_THUMB, max(THUMB_WIDTH, int(width))) if width else THUMB_WIDTH
    except ValueError as exc:
        raise KinetixError(
            f"t={at!r} / w={width!r} are not numbers", fix="e.g. t=2.5&w=960"
        ) from exc
    doc, _ = timeline.read(edit.parent / timeline.DATA_FILE)
    entry = (doc.get("clips") or {}).get(clip) if isinstance(doc, dict) else None
    if not entry:
        raise KinetixError(f"no clip {clip!r} in timeline.json", fix="use a name from `clips`")
    proxy = build_proxy(media.probe((edit.parent / entry[0]).resolve()))
    frame = min(max(0, round(seconds * proxy.fps_num / proxy.fps_den)), proxy.frames - 1)
    out = cache.entry("thumbs", cache.key_of("thumb", proxy.path, frame, wide), ".jpg")
    if not out.is_file():
        tile = sheet.proxy_tiles(proxy, [frame], wide)[0]
        ok, encoded = cv2.imencode(".jpg", tile, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            raise KinetixError(f"could not encode a thumbnail of {clip}")
        with cache.atomic_output(out) as tmp:
            tmp.write_bytes(encoded.tobytes())
    return out.read_bytes(), "image/jpeg"


def selected(edit: Path, spec: str) -> list[int]:
    """The cut indices a selector names (the apply bar's live preview): the same code the
    patch runs, so what lights up is what changes."""
    data = edit.parent / timeline.DATA_FILE
    doc, _ = timeline.read(data)
    return timeline.select(_cuts(doc), spec, lambda: inventory.timeline_beats(doc, data))


def _json(value: Json) -> Route:
    return json.dumps(value, separators=(",", ":")).encode("utf-8"), "application/json"


def studio_csp(player: str) -> str:
    """The Studio page's policy: its own scripts (inline ones by hash), its own server for data,
    the edit only as a frame from the player's origin, and never framed itself (ADR-111)."""
    return (
        f"default-src 'none'; script-src 'self' {CSP_SCRIPTS}; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; media-src 'self'; "
        f"frame-src {player}; object-src 'none'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'"
    )


@contextmanager
def hosted(edit: Path) -> Generator[LocalServer]:
    """Serve the Studio at /__kinetix/studio, and the edit on a server of its own (`.player`,
    another origin): the edit's code cannot call the Studio's routes or read its page; the two
    talk by postMessage (runtime bridge, ADR-111)."""
    folder = str(edit.parent)

    def edit_request(_query: dict[str, str], body: bytes) -> Route:
        request = _request(body)
        # The writer lock from the read to the write: a cut named by id is resolved to its
        # index in the data the change lands on (re-entered by api.patch below).
        with timeline.locked(edit.parent):
            return _edited(request)

    def _edited(request: dict[str, Any]) -> Route:
        timeline.recover(edit.parent / timeline.DATA_FILE)
        doc, _ = timeline.read(edit.parent / timeline.DATA_FILE)
        if request.get("kind") == "note":
            patched = add_note(edit, request)
        elif request.get("kind") == "unpin":
            patched = remove_note(edit, whole(request, "i", -1), str(request.get("text", "")))
        elif request.get("kind") == "roto":
            patched = bake_matte(edit, request)
        else:
            ops = ops_for(doc, request, lambda name: clip_seconds(edit, doc, name))
            patched = api.patch(folder, json.dumps(ops), author="you")
        answer = {"ops": patched.ops, "paths": patched.paths, "changed": patched.changed,
                  "key": data_key(edit)}  # fmt: skip
        if request.get("kind") == "roto" and "MATTES" not in edit.read_text(encoding="utf-8"):
            # A draft keeps the engine it was made with: one made before C1 ignores mattes.
            answer["note"] = (
                f"{edit.name} does not read /cuts/i/matte (drafted before C1): "
                f"copy {director.DRAFT_HTML} over it, or draw the matte yourself"
            )
        return _json(answer)

    def words_request(_query: dict[str, str], body: bytes) -> Route:
        # Whisper over one source of the edit, placed on its clock (ADR-089): the Studio's
        # Words page and its lane. Slow the first time (model load + speech), cached after.
        request = _request(body)
        doc, _ = timeline.read(edit.parent / timeline.DATA_FILE)
        source = str(request.get("source", "music"))
        spoken = words.transcribe(edit.parent, doc, source, str(request.get("model", words.LYRICS)))
        words.save(edit.parent, source, spoken)
        return _json({"source": source, "count": len(spoken), "key": data_key(edit)})

    def words_export_request(_query: dict[str, str], body: bytes) -> Route:
        request = _request(body)
        spoken = [words.Spoken(**w) for w in words.load(edit.parent)["words"]]
        if not spoken:
            raise KinetixError("no words yet", fix="transcribe a source on the Words page first")
        folder = str(request.get("folder") or edit.parent.resolve())
        path = words.export(
            spoken, str(request.get("format", "srt")), folder, str(request.get("name", "words"))
        )
        return _json({"path": path.resolve().as_posix()})

    def vocals_request(_query: dict[str, str], body: bytes) -> Route:
        # The source's isolated vocals as a WAV wherever the person wants it (ADR-092).
        request = _request(body)
        doc, _ = timeline.read(edit.parent / timeline.DATA_FILE)
        folder = str(request.get("folder") or edit.parent.resolve())
        path = words.export_vocals(edit.parent, doc, str(request.get("source", "music")), folder,
                                   str(request.get("name", "vocals")))  # fmt: skip
        return _json({"path": path.resolve().as_posix()})

    def review_request(_query: dict[str, str], _body: bytes) -> Route:
        # The agent's own review (the same function, the same sheet): its findings land in
        # LAST_REVIEW, which the page's poll picks up like any other change.
        done = api.review(folder)
        return _json({"score": done.score, "findings": sum(done.counts.values()),
                      "seconds": done.seconds, "key": data_key(edit)})  # fmt: skip

    def undo_request(query: dict[str, str], _body: bytes) -> Route:
        done = api.undo(folder, redo=query.get("redo") == "1", author="you")
        return _json({"done": done.done, "key": data_key(edit)})

    data = edit.parent / timeline.DATA_FILE
    if data.is_file() and (ids := timeline.cut_id_ops(timeline.read(data)[0])):
        api.patch(folder, json.dumps(ids))  # cuts made before ids get them: one change, once
    with ExitStack() as stack:
        player = stack.enter_context(project.hosted(edit))
        studio_origin: list[str] = []  # the player names who may drive it; known once up

        def model_route(_query: dict[str, str]) -> Route:
            playing = player.url(f"{quote(edit.name)}?studio={studio_origin[0]}")
            return _json({**model(edit), "player": playing})

        handlers: dict[str, Handler] = {
            "/__kinetix/studio": lambda _q: (STUDIO_PAGE.read_bytes(), "text/html; charset=utf-8"),
            "/__kinetix/studio/panels.js": lambda _q: (
                PANELS_JS.read_bytes(),
                "text/javascript; charset=utf-8",
            ),
            "/__kinetix/studio/ease.js": lambda _q: (
                project.EASE_JS.read_bytes(),
                "text/javascript; charset=utf-8",
            ),
            "/__kinetix/studio/model": model_route,
            "/__kinetix/studio/look": lambda q: look_image(edit, q.get("name", "")),
            "/__kinetix/studio/key": lambda _q: _json({"key": data_key(edit)}),
            "/__kinetix/studio/select": lambda q: _json(
                {"cuts": selected(edit, q.get("spec", ""))}
            ),
            "/__kinetix/studio/thumb": lambda q: thumb(
                edit, q.get("clip", ""), q.get("t", "0"), q.get("w", "")
            ),
            "/__kinetix/studio/review.png": lambda q: review_image(edit, q.get("which", "sheet")),
            "/__kinetix/studio/roto/frame": lambda q: roto_frame(edit, whole(q, "cut", "0")),
        }
        posts: dict[str, PostHandler] = {
            "/__kinetix/studio/edit": edit_request,
            "/__kinetix/studio/undo": undo_request,
            "/__kinetix/studio/review": review_request,
            "/__kinetix/studio/words": words_request,
            "/__kinetix/studio/words/export": words_export_request,
            "/__kinetix/studio/words/vocals": vocals_request,
            "/__kinetix/studio/roto/mask": lambda _q, body: _json(roto_mask(edit, _request(body))),
        }
        streams = {"/__kinetix/studio/events": lambda _q: events(edit)}
        server = stack.enter_context(
            serve(handlers=handlers, posts=posts, csp=studio_csp(player.origin), streams=streams)
        )
        studio_origin.append(server.origin)
        try:
            yield replace(server, player=player)
        finally:
            roto.release_clicks()  # the click model is this Studio's; free it with it
