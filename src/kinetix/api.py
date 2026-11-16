"""The capability functions. This module IS the product surface.

Each function: primitives in, frozen dataclass out, no printing, idempotent through the
content-addressed cache. `kinetix.capabilities` turns each one into both a CLI command and
an MCP tool, so the docstrings below are what humans read in `--help` and what agents read
as tool descriptions. Write them for someone who has never seen the code.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from kinetix import cache, ears, eyes, media, project
from kinetix import export as export_pass
from kinetix import proxy as proxy_pass
from kinetix.errors import KinetixError
from kinetix.export import Export
from kinetix.eyes import Shot
from kinetix.media import FFMPEG_FIX, MediaInfo
from kinetix.proc import require, run_bytes
from kinetix.proxy import Proxy

ANALYZER_VERSION = 2  # bump when eyes/ears output changes: it is part of the cache key


@dataclass(frozen=True, slots=True)
class Analysis:
    """Summary an editor needs to make cut decisions. Per-frame curves live in ``path``."""

    path: str  # full analysis.json: adds per-frame `motion`, `energy`, `onset_frames`, `words`
    proxy: str
    fps_num: int
    fps_den: int
    frames: int
    duration_s: float
    shots: list[Shot]
    impacts: list[int]
    tempo_bpm: float | None
    beat_frames: list[int]
    drop_frames: list[int]
    word_count: int
    notes: list[str]  # every skipped pass or fallback, with its reason
    seconds: float
    cache_hit: bool


@dataclass(frozen=True, slots=True)
class FrameImage:
    path: str
    frame: int
    time_s: float
    width: int
    height: int


def probe(src: str) -> MediaInfo:
    """Inspect a media file: codec, size, exact rational fps, frame count, VFR flag, audio."""
    return media.probe(Path(src))


def preview_proxy(src: str, height: int = 720) -> Proxy:
    """Build the all-intra constant-frame-rate scrub proxy (every frame a keyframe). Cached."""
    return proxy_pass.build_proxy(media.probe(Path(src)), height=height)


def _summary(full: dict[str, Any], path: Path, seconds: float, *, cache_hit: bool) -> Analysis:
    audio: dict[str, Any] = full.get("audio") or {}
    return Analysis(
        path=str(path),
        proxy=str(full["proxy"]["path"]),
        fps_num=int(full["fps"][0]),
        fps_den=int(full["fps"][1]),
        frames=int(full["frames"]),
        duration_s=float(full["duration_s"]),
        shots=[Shot(**shot) for shot in full["shots"]],
        impacts=list(full["impacts"]),
        tempo_bpm=audio.get("tempo_bpm"),
        beat_frames=list(audio.get("beat_frames", [])),
        drop_frames=list(audio.get("drop_frames", [])),
        word_count=len(full.get("words") or []),
        notes=list(full["notes"]),
        seconds=round(seconds, 3),
        cache_hit=cache_hit,
    )


def analyze(src: str, words: bool = False, height: int = 720) -> Analysis:
    """Analyse footage once: shots/cuts, motion, optical-flow direction, impact frames, tempo,
    beats, energy drops, optional word timestamps (words=True). All positions are frame indices.
    """
    started = time.perf_counter()
    info = media.probe(Path(src))
    if info.video is None:
        raise KinetixError(f"{Path(src).name} has no video stream", fix="pass a video file")
    # ears.available() is in the key: installing the audio tier later must not be answered
    # by a cached, audio-less analysis.
    key = cache.key_of("analysis", ANALYZER_VERSION, info.sha256, height, words, ears.available())
    out = cache.entry("analysis", key, ".json")
    if out.is_file():
        full = json.loads(out.read_text(encoding="utf-8"))
        return _summary(full, out, time.perf_counter() - started, cache_hit=True)

    proxy = proxy_pass.build_proxy(info, height=height)
    fps = info.video.fps
    seen = eyes.observe(Path(proxy.path), fps)
    notes = [proxy.note] if proxy.note else []
    heard, transcript = None, None
    if info.audio is None:
        notes.append("no audio stream: beats/energy skipped")
    elif not ears.available():
        notes.append(f"audio tier not installed: beats/energy skipped (fix: {ears.AUDIO_FIX})")
    else:
        heard = ears.listen(Path(src), fps, seen.frames)
        if words:
            transcript = ears.transcribe(Path(src), fps)
            if transcript.note:
                notes.append(f"whisper ran on {transcript.device} ({transcript.note})")
    full = {
        "version": ANALYZER_VERSION,
        "source": asdict(info),
        "proxy": asdict(proxy),
        "fps": [fps.numerator, fps.denominator],
        "frames": seen.frames,
        "duration_s": round(float(seen.frames / fps), 4),
        "cuts": seen.cuts,
        "shots": [asdict(shot) for shot in seen.shots],
        "impacts": seen.impacts,
        "motion": seen.motion,
        "audio": asdict(heard) if heard else None,
        "words": [asdict(word) for word in transcript.words] if transcript else None,
        "notes": notes,
    }
    with cache.atomic_output(out) as tmp:
        tmp.write_text(json.dumps(full, separators=(",", ":")), encoding="utf-8")
    return _summary(full, out, time.perf_counter() - started, cache_hit=False)


def inspect_frame(src: str, frame: int, height: int = 720) -> FrameImage:
    """Write one exact frame as a PNG and return its path, so you can look before you cut."""
    proxy = preview_proxy(src, height)
    if not 0 <= frame < proxy.frames:
        raise KinetixError(
            f"frame {frame} is outside 0..{proxy.frames - 1}", fix="use a frame index in range"
        )
    out = cache.entry("inspect", cache.key_of("inspect", proxy.path, frame), ".png")
    if not out.is_file():
        ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
        # Every proxy frame is self-contained, so exactness is free: hand ffmpeg the bytes
        # of that one frame. No seeking, so no off-by-one from timestamp rounding.
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "h264", "-i", "pipe:0"]
        png = run_bytes(
            [*cmd, "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "pipe:1"],
            stdin=proxy_pass.frame_bytes(proxy, frame),
            timeout=60.0,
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


@dataclass(frozen=True, slots=True)
class NewEdit:
    path: str
    preview: str
    export: str


@dataclass(frozen=True, slots=True)
class RenderedFrame:
    path: str
    frame: int
    time_s: float
    width: int
    height: int
    html_mode: str  # how DOM layers were rasterised: "html-in-canvas" or "foreignObject"


def new_edit(folder: str) -> NewEdit:
    """Create a new edit project: a folder with an edit.html you write freely in HTML, CSS,
    JS and GLSL against the Kinetix SDK. Read SKILL.md for the SDK.
    """
    path = project.create(Path(folder))
    return NewEdit(
        path=str(path),
        preview=f"uv run kinetix preview {folder}",
        export=f"uv run kinetix export {folder}",
    )


def export(edit: str, out: str = "", bitrate_mbps: float = 12.0) -> Export:
    """Render an edit (folder or edit.html) to MP4 on the GPU, with its audio. Only segments
    whose draw commands changed since the last export re-render; the rest is spliced from
    cache, so re-exporting after a small change is fast.
    """
    source = project.locate(Path(edit))
    target = Path(out) if out else source.parent / "out.mp4"
    return export_pass.export(source, target, bitrate=round(bitrate_mbps * 1_000_000))


def render_frame(edit: str, frame: int) -> RenderedFrame:
    """Render one frame of an edit to a PNG and return its path, so you can look at your
    own work before exporting.
    """
    source = project.locate(Path(edit))
    path, info = export_pass.render_frame(source, frame)
    return RenderedFrame(
        path=str(path),
        frame=frame,
        time_s=round(frame * info["fps"][1] / info["fps"][0], 4),
        width=info["width"],
        height=info["height"],
        html_mode=str(info["htmlMode"]),
    )
