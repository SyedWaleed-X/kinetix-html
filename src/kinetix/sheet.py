"""Contact sheets: many frames of a clip in one labelled image, so an agent can see footage.

Built straight from the all-intra proxy: every proxy frame is self-contained, so the bytes
of the chosen frames are concatenated and decoded in ONE ffmpeg call, however far apart
the frames are. A 24-frame sheet of a 20-minute clip decodes 24 frames, not 72,000.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import cv2
import numpy as np

from kinetix import cache
from kinetix.errors import KinetixError
from kinetix.eyes import Shot
from kinetix.media import FFMPEG_FIX
from kinetix.proc import require, run_bytes
from kinetix.proxy import Proxy

SHEET_VERSION = 1
TILE_WIDTH = 320
MAX_TILES = 48
_SPEC = re.compile(r"^(\d+)(?:-(\d+)(?::(\d+))?)?$")


def parse_frames(spec: str, frames: int) -> list[int]:
    """'12,40-60:5,90' -> [12, 40, 45, 50, 55, 60, 90]. Ranges are inclusive."""
    chosen: list[int] = []
    for part in (p.strip() for p in spec.split(",") if p.strip()):
        match = _SPEC.match(part)
        if not match:
            raise KinetixError(f"bad frame spec {part!r}", fix="use e.g. '12,40-60:5,90'")
        first = int(match[1])
        last = int(match[2]) if match[2] else first
        step = int(match[3]) if match[3] else 1
        if step < 1 or last < first:
            raise KinetixError(f"bad frame range {part!r}", fix="ranges go low-high, step >= 1")
        chosen += range(first, last + 1, step)
    if not chosen:
        raise KinetixError("no frames requested", fix="use e.g. '12,40-60:5,90'")
    outside = [f for f in chosen if not 0 <= f < frames]
    if outside:
        raise KinetixError(
            f"frame {outside[0]} is outside 0..{frames - 1}", fix="use frames in range"
        )
    if len(chosen) > MAX_TILES:
        raise KinetixError(
            f"{len(chosen)} frames requested, max {MAX_TILES}", fix="use a step, e.g. 0-480:10"
        )
    return chosen


def overview_frames(shots: list[Shot], frames: int, *, tiles: int = 24) -> list[int]:
    """Frames that summarise a clip: the middle of every shot, thinned evenly if there are
    more shots than tiles, topped up with evenly spaced frames if there are few."""
    middles = sorted({(shot.start + shot.end - 1) // 2 for shot in shots})
    want = min(tiles, frames, max(len(middles), 12))
    if len(middles) >= want:
        return sorted({middles[round(i * (len(middles) - 1) / (want - 1))] for i in range(want)})
    # Few shots: keep every shot's middle, then add the evenly spaced frame that is farthest
    # from everything already chosen, until full. The first and last frame are always the
    # farthest at some point, so the sheet shows where the clip starts and ends.
    chosen = set(middles)
    spread = {round(i * (frames - 1) / max(want - 1, 1)) for i in range(want)} - chosen
    while len(chosen) < want and spread:
        best = max(spread, key=lambda f: min((abs(f - c) for c in chosen), default=frames))
        chosen.add(best)
        spread.discard(best)
    return sorted(chosen)


def _decode(proxy: Proxy, frames: list[int], width: int) -> np.ndarray:
    """Decode exactly ``frames`` of the proxy, scaled to ``width``. Shape (n, h, w, 3) BGR."""
    offsets: list[int] = json.loads(Path(proxy.index).read_text(encoding="utf-8"))
    size = Path(proxy.path).stat().st_size
    with Path(proxy.path).open("rb") as handle:
        parts = []
        for k in frames:
            handle.seek(offsets[k])
            end = offsets[k + 1] if k + 1 < len(offsets) else size
            parts.append(handle.read(end - offsets[k]))
    height = round(width * proxy.height / proxy.width / 2) * 2
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0"]
    cmd += ["-vf", f"scale={width}:{height}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24"]
    raw = run_bytes([*cmd, "pipe:1"], stdin=b"".join(parts), timeout=300.0)
    count = len(raw) // (width * height * 3)
    if count != len(frames):
        raise KinetixError(f"decoded {count} of {len(frames)} frames from the proxy")
    return np.frombuffer(raw, dtype=np.uint8).reshape(count, height, width, 3)


def _label(tile: np.ndarray, text: str) -> None:
    # Dark outline under light text: readable on both snow and night footage.
    origin = (8, tile.shape[0] - 10)
    font, scale = cv2.FONT_HERSHEY_SIMPLEX, 0.5
    cv2.putText(tile, text, origin, font, scale, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(tile, text, origin, font, scale, (235, 235, 235), 1, cv2.LINE_AA)


def build(proxy: Proxy, frames: list[int], labels: list[str], *, columns: int = 6) -> Path:
    """A labelled grid of ``frames`` from ``proxy``, cached. Returns the PNG path."""
    key = cache.key_of("sheet", SHEET_VERSION, Path(proxy.path).stem, frames, labels, columns)
    out = cache.entry("sheets", key, ".png")
    if out.is_file():
        return out
    tiles = _decode(proxy, frames, TILE_WIDTH).copy()  # copy: frombuffer is read-only
    for tile, text in zip(tiles, labels, strict=True):
        _label(tile, text)
    columns = max(1, min(columns, len(frames)))
    rows = -(-len(frames) // columns)
    height, width = tiles.shape[1], tiles.shape[2]
    gap = 4
    grid = np.full(
        (rows * height + (rows - 1) * gap, columns * width + (columns - 1) * gap, 3), 18, np.uint8
    )
    for i, tile in enumerate(tiles):
        r, c = divmod(i, columns)
        grid[
            r * (height + gap) : r * (height + gap) + height,
            c * (width + gap) : c * (width + gap) + width,
        ] = tile
    ok, encoded = cv2.imencode(".png", grid)
    if not ok:
        raise KinetixError("could not encode the contact sheet")
    # imencode + write_bytes, not imwrite: OpenCV cannot open non-ASCII paths on Windows.
    with cache.atomic_output(out) as tmp:
        tmp.write_bytes(encoded.tobytes())
    return out
