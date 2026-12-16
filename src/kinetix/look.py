"""Looking at pictures: frames of a clip, an export or an unfinished edit as one labelled
grid, and where the faces are in them."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from kinetix import cache, export, media, project, sheet
from kinetix import proxy as proxies
from kinetix.errors import KinetixError
from kinetix.faces import MODEL, Face, detect
from kinetix.media import FFMPEG_FIX, MediaInfo, VideoStream
from kinetix.proc import require, run_bytes
from kinetix.proxy import Proxy


@dataclass(frozen=True, slots=True)
class FrameImage:
    path: str
    frame: int
    time_s: float
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class FrameSheet:
    path: str  # PNG: the frames in a labelled grid; ONE frame: that frame alone, full size
    frames: list[int]
    columns: int
    width: int  # the PNG's size in px (one frame: the frame's own size, for positions)
    height: int


def _look_source(src: str, height: int = 720) -> tuple[MediaInfo, VideoStream, Proxy | None]:
    """What to read frames from: the proxy if it is already built; a constant-rate video
    directly by seeking (a fresh export: proxying 20 minutes to look at 9 frames took 58 s);
    otherwise build the proxy, whose CFR conform is what makes VFR frame indices exact."""
    info = media.probe(Path(src))
    if info.video is None:
        raise KinetixError(f"{Path(src).name} has no video stream", fix="pass a video file")
    proxy = proxies.cached_proxy(info, height=height)
    if proxy is None and info.video.vfr:
        proxy = proxies.build_proxy(info, height=height)
    return info, info.video, proxy


def _frame_png(src: str, frame: int, height: int = 720) -> FrameImage:
    """One exact frame of a video as a PNG at its proxy size (or the file's own size when
    it is read by seeking)."""
    info, video, proxy = _look_source(src, height)
    count = proxy.frames if proxy else video.frames
    if not 0 <= frame < count:
        raise KinetixError(
            f"frame {frame} is outside 0..{count - 1}", fix="use a frame index in range"
        )
    if proxy is None:
        out = cache.entry("inspect", cache.key_of("inspect-seek", info.sha256, frame), ".png")
        if not out.is_file():
            cmd = sheet.seek_command(Path(src), frame, video.fps)
            png = run_bytes(
                [*cmd, "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "pipe:1"],
                timeout=120.0,
            )
            with cache.atomic_output(out) as tmp:
                tmp.write_bytes(png)
        return FrameImage(
            path=str(out),
            frame=frame,
            time_s=round(float(frame / video.fps), 4),
            width=video.width,
            height=video.height,
        )
    out = cache.entry("inspect", cache.key_of("inspect", proxy.path, frame), ".png")
    if not out.is_file():
        ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
        # The bytes from the frame's keyframe through the frame, decoded in order; the
        # frame is the `skip`-th one out. No seeking, so no off-by-one from timestamps.
        data, skip = proxies.decodable(proxy, frame, frame + 1)
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0"]
        cmd += ["-vf", f"select=eq(n\\,{skip})", "-fps_mode", "passthrough", "-frames:v", "1"]
        png = run_bytes(
            [*cmd, "-f", "image2pipe", "-c:v", "png", "pipe:1"], stdin=data, timeout=60.0
        )
        with cache.atomic_output(out) as tmp:
            tmp.write_bytes(png)
    return FrameImage(
        path=str(out),
        frame=frame,
        time_s=round(frame * proxy.fps_den / proxy.fps_num, 4),
        width=proxy.width,
        height=proxy.height,
    )


def inspect_frames(src: str, frames: str, columns: int = 4) -> FrameSheet:
    """See `api.inspect_frames`."""
    # An export is held to its own timing check first: frames read from a mistimed file are
    # not the frames a viewer sees (KX-COLD-20's 1,270 frames played as 51, V11-00).
    export.check_written(Path(src))
    info, video, proxy = _look_source(src)
    chosen = sheet.parse_frames(frames, proxy.frames if proxy else video.frames)
    if len(chosen) == 1:
        shot = _frame_png(src, chosen[0])
        return FrameSheet(shot.path, chosen, 1, shot.width, shot.height)
    rate = float(video.fps)
    labels = [f"{k}  {k / rate:.2f}s" for k in chosen]
    if proxy is not None:
        found = proxy
        path = sheet.build(
            Path(found.path).stem,
            chosen,
            labels,
            lambda width: sheet.proxy_tiles(found, chosen, width),
            columns=columns,
        )
    else:
        size = (video.width, video.height)
        path = sheet.build(
            info.sha256,
            chosen,
            labels,
            lambda width: sheet.seek_tiles(Path(src), video.fps, size, chosen, width),
            columns=columns,
        )
    return FrameSheet(str(path), chosen, min(columns, len(chosen)), *sheet.png_size(path))


def render_frames(edit: str, frames: str, columns: int = 4) -> FrameSheet:
    """See `api.render_frames`."""
    source = project.locate(Path(edit))
    asked = sheet.parse_frames(frames, 1 << 30)  # the page checks the range
    if len(asked) == 1:
        png, info = export.render_frame(source, asked[0])
        return FrameSheet(str(png), asked, 1, int(info["width"]), int(info["height"]))
    path, chosen = export.render_sheet(source, frames, columns)
    return FrameSheet(str(path), chosen, min(columns, len(chosen)), *sheet.png_size(path))


FACE_FRAMES_CAP = 60  # ~30 ms each at 720p on the CPU: a bounded look, not a pass


@dataclass(frozen=True, slots=True)
class FrameFaces:
    frame: int
    time_s: float
    faces: list[Face]  # largest first; x, y, w, h in 0..1 of the frame


@dataclass(frozen=True, slots=True)
class Faces:
    frames: list[FrameFaces]
    seconds: float


def faces(src: str, frames: str) -> Faces:
    """See `api.faces`: memoised per frame."""
    started = time.perf_counter()
    info, video, proxy = _look_source(src, 720)
    count = proxy.frames if proxy else video.frames
    chosen = sheet.parse_frames(frames, count)
    if len(chosen) > FACE_FRAMES_CAP:
        raise KinetixError(
            f"{len(chosen)} frames asked; faces looks at {FACE_FRAMES_CAP} at most",
            fix="pass a sparser spec, e.g. '0-3000:60'",
        )
    found: list[FrameFaces] = []
    for frame in chosen:
        key = cache.key_of("faces", MODEL, info.sha256, proxy.path if proxy else "", frame)
        memo = cache.entry("faces", key, ".json")
        if memo.is_file():
            boxes = [Face(**f) for f in json.loads(memo.read_text(encoding="utf-8"))]
        else:
            shot = _frame_png(src, frame)
            image = sheet.read_image(Path(shot.path))
            if image is None:
                raise KinetixError(f"cannot read frame {frame} of {Path(src).name}")
            boxes = detect(image)
            with cache.atomic_output(memo) as tmp:
                tmp.write_text(json.dumps([asdict(b) for b in boxes]), encoding="utf-8")
        found.append(FrameFaces(frame, round(frame / float(video.fps), 4), boxes))
    return Faces(found, round(time.perf_counter() - started, 3))
