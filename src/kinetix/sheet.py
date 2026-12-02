"""Contact sheets: many frames of a clip in one labelled image, so an agent can see footage.

Built straight from the all-intra proxy when there is one: every proxy frame is
self-contained, so the bytes of the chosen frames are concatenated and decoded in ONE ffmpeg
call, however far apart the frames are. A video with no proxy yet (typically a fresh export)
is seeked frame by frame instead: proxying a 20-minute export just to look at 9 frames took
58 s; seeking takes about a second.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from kinetix import cache
from kinetix.errors import KinetixError
from kinetix.eyes import Shot
from kinetix.media import FFMPEG_FIX
from kinetix.proc import require, run_bytes
from kinetix.proxy import Proxy, decodable

SHEET_VERSION = 2  # 2: labels on a dimmed strip
NOTE_BGR = (40, 210, 255)  # a person's note region: amber, apart from the red findings
Region = tuple[float, float, float, float]  # x, y, w, h in 0..1 of the frame
TILE_WIDTH = 320  # the widest a tile gets; `fit` narrows it to keep the sheet in MAX_WIDTH
MAX_TILES = 48
# Pictures are sized for tokens (V11-08b): an image costs ~width x height / 750 tokens, and
# a 6-column sheet was 1940 px wide (48 tiles: ~3.8K tokens). The model looks at most sheets
# once; 1,000 px keeps a label readable and the cost bounded.
MAX_WIDTH = 1000
GAP = 4
COLUMNS = 4  # default: 4 landscape tiles of 247 px fill 1,000 px
_SPEC = re.compile(r"^(\d+)(?:-(\d+)(?::(\d+))?)?$")


def png_size(path: Path) -> tuple[int, int]:
    """(width, height) from a PNG's header, without decoding it."""
    head = path.read_bytes()[:24]
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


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


def proxy_tiles(proxy: Proxy, frames: list[int], width: int = 0) -> np.ndarray:
    """Decode exactly ``frames`` of the proxy, scaled to ``width``. Shape (n, h, w, 3) BGR.
    One ffmpeg call: each frame's run (its keyframe through the frame) is concatenated, every
    run opens with an IDR, and only the last frame of each run is kept."""
    parts: list[bytes] = []
    wanted: list[int] = []  # position of each requested frame in the decoded sequence
    decoded = 0
    for k in frames:
        data, skip = decodable(proxy, k, k + 1)
        parts.append(data)
        wanted.append(decoded + skip)
        decoded += skip + 1
    width = width or TILE_WIDTH
    height = round(width * proxy.height / proxy.width / 2) * 2
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0"]
    cmd += ["-vf", f"scale={width}:{height}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24"]
    raw = run_bytes([*cmd, "pipe:1"], stdin=b"".join(parts), timeout=300.0)
    count = len(raw) // (width * height * 3)
    if count != decoded:
        raise KinetixError(f"decoded {count} of {decoded} frames from the proxy")
    every = np.frombuffer(raw, dtype=np.uint8).reshape(count, height, width, 3)
    return every[wanted]


def seek_time(frame: int, fps: Fraction) -> float:
    """Where to seek for exactly ``frame`` of a constant-rate video: a quarter frame early.
    ffmpeg returns the first frame at or after the seek point; aiming at frame / fps itself
    can round past it and return frame + 1."""
    return max(0.0, float((frame - Fraction(1, 4)) / fps))


def seek_command(path: Path, frame: int, fps: Fraction) -> list[str]:
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    start = f"{seek_time(frame, fps):.6f}"
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", start, "-i", str(path)]


def seek_tiles(
    path: Path, fps: Fraction, size: tuple[int, int], frames: list[int], width: int = 0
) -> np.ndarray:
    """Decode ``frames`` of a constant-rate video by seeking, in parallel. (n, h, w, 3) BGR."""
    width = width or TILE_WIDTH
    height = round(width * size[1] / size[0] / 2) * 2
    scale = ["-vf", f"scale={width}:{height}:flags=area", "-frames:v", "1"]

    def one(frame: int) -> bytes:
        cmd = [*seek_command(path, frame, fps), *scale, "-f", "rawvideo", "-pix_fmt", "bgr24"]
        raw = run_bytes([*cmd, "pipe:1"], timeout=120.0)
        if len(raw) != width * height * 3:
            raise KinetixError(f"could not decode frame {frame} of {path.name}")
        return raw

    with ThreadPoolExecutor(max_workers=8) as pool:
        raws = list(pool.map(one, frames))
    return np.frombuffer(b"".join(raws), dtype=np.uint8).reshape(len(frames), height, width, 3)


def _label(tile: np.ndarray, text: str) -> None:
    # Light text on a dimmed strip: readable on both snow and night footage. (A thick dark
    # outline drifted off the text: Hershey glyphs advance wider at thickness 3 than at 1.)
    font, scale = cv2.FONT_HERSHEY_SIMPLEX, 0.5
    (width, height), _ = cv2.getTextSize(text, font, scale, 1)
    top, bottom = tile.shape[0] - height - 18, tile.shape[0] - 4
    strip = tile[top:bottom, 4 : min(tile.shape[1], width + 12)]
    strip[:] = (strip * 0.35).astype(np.uint8)
    cv2.putText(tile, text, (8, tile.shape[0] - 10), font, scale, (235, 235, 235), 1, cv2.LINE_AA)


def fit(columns: int, widest: int = TILE_WIDTH) -> int:
    """The tile width (even, px) that keeps ``columns`` tiles and their gaps in MAX_WIDTH."""
    return min(widest, (MAX_WIDTH - GAP * (columns - 1)) // columns) // 2 * 2


def build(
    source: str,
    frames: list[int],
    labels: list[str],
    tiles: Callable[[int], np.ndarray],
    *,
    columns: int = COLUMNS,
    widest: int = TILE_WIDTH,
    marked: frozenset[int] = frozenset(),
    regions: Mapping[int, Sequence[Region]] | None = None,
) -> Path:
    """A labelled grid of the frames ``tiles(width)`` decodes, cached by ``source`` (a content
    key of the video) and the layout. The width is chosen here (`fit`, at most ``widest``): no
    sheet is wider than MAX_WIDTH. Tiles at positions in ``marked`` get a red frame (a lint
    finding sits there); ``regions`` outlines a box (x, y, w, h in 0..1) on a tile (where a
    person's note points). Returns the PNG path."""
    boxes = {i: list(found) for i, found in (regions or {}).items() if found}
    columns = max(1, min(columns, len(frames)))
    width = fit(columns, widest)
    key = cache.key_of("sheet", SHEET_VERSION, source, frames, labels, columns, width,
                       sorted(marked), sorted(boxes.items()))  # fmt: skip
    out = cache.entry("sheets", key, ".png")
    if out.is_file():
        return out
    grid_tiles = tiles(width).copy()  # copy: frombuffer is read-only
    if grid_tiles.shape[2] != width:
        raise ValueError(f"tiles are {grid_tiles.shape[2]} px wide, the sheet asked {width}")
    for i, (tile, text) in enumerate(zip(grid_tiles, labels, strict=True)):
        _label(tile, text)
        if i in marked:
            cv2.rectangle(tile, (1, 1), (tile.shape[1] - 2, tile.shape[0] - 2), (40, 40, 230), 3)
        th, tw = tile.shape[:2]
        for x, y, w, h in boxes.get(i, []):
            corner = (round(x * tw), round(y * th))
            cv2.rectangle(tile, corner, (round((x + w) * tw), round((y + h) * th)), NOTE_BGR, 2)
    rows = -(-len(frames) // columns)
    height, gap = grid_tiles.shape[1], GAP
    grid = np.full(
        (rows * height + (rows - 1) * gap, columns * width + (columns - 1) * gap, 3), 18, np.uint8
    )
    for i, tile in enumerate(grid_tiles):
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


# Images by bytes, never by path: OpenCV's imread/imwrite cannot open a non-ASCII path on
# Windows, and the pins and review tiles of an edit in a folder like `Łódź 日本` vanished (F-36).
def read_image(path: Path) -> np.ndarray | None:
    """A BGR image from ``path`` (any characters in it); None when the bytes do not decode."""
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)


def write_image(path: Path, image: np.ndarray, params: Sequence[int] = ()) -> None:
    """``image`` encoded by ``path``'s suffix (.png, .jpg) and written as bytes."""
    ok, encoded = cv2.imencode(path.suffix, image, list(params))
    if not ok:
        raise KinetixError(f"could not encode {path.name}")
    path.write_bytes(encoded.tobytes())
