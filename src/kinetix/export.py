"""Exporter: render only the segments whose pixels changed, then splice everything.

    timeline -> segments -> [cached? skip : render in headless Chrome via WebCodecs]
             -> concatenate Annex B bytes -> ffmpeg stream-copy into MP4

A segment is an independent H.264 elementary stream (ADR-017), so the splice is a byte
concatenation and a re-edit costs only its dirty segments. If nothing is dirty, no browser
is launched at all.
"""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from kinetix import assets, cache, edit
from kinetix.assets import VideoAsset
from kinetix.browser import chromium_page
from kinetix.errors import KinetixError
from kinetix.media import FFMPEG_FIX
from kinetix.proc import require, run
from kinetix.serve import serve
from kinetix.timeline import Timeline, segment_state

SEGMENT_SECONDS = 2  # short enough that an edit dirties little, long enough to amortise
#                      the ~tens of ms it costs to spin up an encoder per segment
_COPY_CHUNK = 1 << 20


@dataclass(frozen=True, slots=True)
class Export:
    path: str
    frames: int
    fps_num: int
    fps_den: int
    segments: int
    segments_rendered: int  # 0 means the whole export came from cache
    render_fps: float  # frames rendered+encoded per second, for the dirty segments only
    encoder: str  # "prefer-hardware" | "prefer-software" | "cached"
    browser: str
    seconds: float


def plan_segments(
    timeline: Timeline, bitrate: int, asset_keys: dict[str, str] | None = None
) -> list[tuple[int, int, Path]]:
    """(start, end, cache path) for every segment, keyed by what determines its pixels."""
    length = max(1, round(timeline.fps * SEGMENT_SECONDS))
    engine = edit.engine_hash()
    plan: list[tuple[int, int, Path]] = []
    for start in range(0, timeline.frames, length):
        end = min(start + length, timeline.frames)
        state = segment_state(timeline, start, end, asset_keys or {})
        key = cache.key_of("segment", engine, bitrate, state)
        plan.append((start, end, cache.entry("segments", key, ".h264")))
    return plan


def _render(
    timeline: Timeline,
    resolved: dict[str, VideoAsset],
    missing: list[tuple[int, int, Path]],
    bitrate: int,
) -> tuple[str, str, float]:
    """Render ``missing`` segments into the cache. Returns (encoder mode, browser, fps)."""
    sink = cache.folder("segments")
    page_dir = cache.folder("edits") / cache.key_of("edit", edit.engine_hash(), timeline.raw)
    page_dir.mkdir(exist_ok=True)
    (page_dir / "edit.html").write_text(edit.build(timeline, resolved), encoding="utf-8")
    jobs = [{"start": start, "end": end, "name": path.name} for start, end, path in missing]
    with (
        serve(root=page_dir, sink=sink, mounts=assets.mounts()) as server,
        chromium_page(server.url("edit.html"), width=timeline.width, height=timeline.height) as (
            page,
            browser,
        ),
    ):
        page.evaluate("() => window.__kinetix.ready")
        report = page.evaluate(
            "job => window.__kinetix.exportSegments(job.segments, job.options)",
            {"segments": jobs, "options": {"bitrate": bitrate}},
        )
    absent = [path.name for _, _, path in missing if not path.is_file()]
    if absent:
        raise KinetixError(f"browser reported success but segments are missing: {absent[:3]}")
    frames = sum(end - start for start, end, _ in missing)
    return str(report["hardwareAcceleration"]), browser, frames / (float(report["ms"]) / 1000)


def _splice(timeline: Timeline, plan: list[tuple[int, int, Path]], out: Path) -> None:
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    joined = cache.folder("segments") / f".joined-{os.getpid()}.h264"
    try:
        with joined.open("wb") as sink:
            for _, _, segment in plan:
                with segment.open("rb") as source:
                    shutil.copyfileobj(source, sink, _COPY_CHUNK)
        # A raw H.264 stream carries no timestamps; -framerate tells the demuxer the grid.
        rate = f"{timeline.fps.numerator}/{timeline.fps.denominator}"
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "h264", "-framerate", rate]
        with cache.atomic_output(out) as tmp_out:
            result = run(
                [*cmd, "-i", str(joined), "-c", "copy", "-movflags", "+faststart", str(tmp_out)],
                timeout=600.0,
            )
            if not result.ok:
                raise KinetixError(f"mux failed: {result.error_line}")
    finally:
        joined.unlink(missing_ok=True)


def _count_frames(path: Path) -> int:
    ffprobe = require("ffprobe", fix=FFMPEG_FIX)
    shown = ["-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0"]
    result = run(
        [ffprobe, "-v", "error", "-select_streams", "v:0", *shown, str(path)], timeout=300.0
    )
    if not result.ok or not result.stdout.strip().isdigit():
        raise KinetixError(f"cannot verify export: {result.error_line}")
    return int(result.stdout.strip())


def export(timeline: Timeline, out: Path, *, bitrate: int = 12_000_000) -> Export:
    """Export ``timeline`` to ``out`` (.mp4), re-rendering only dirty segments."""
    started = time.perf_counter()
    resolved = assets.resolve(timeline)
    plan = plan_segments(timeline, bitrate, assets.keys(resolved))
    missing = [item for item in plan if not item[2].is_file()]
    encoder, browser, render_fps = "cached", "none", 0.0
    if missing:
        encoder, browser, render_fps = _render(timeline, resolved, missing, bitrate)
    _splice(timeline, plan, out)
    written = _count_frames(out)
    if written != timeline.frames:
        raise KinetixError(f"export has {written} frames, timeline has {timeline.frames}")
    return Export(
        path=str(out.resolve()),
        frames=written,
        fps_num=timeline.fps.numerator,
        fps_den=timeline.fps.denominator,
        segments=len(plan),
        segments_rendered=len(missing),
        render_fps=round(render_fps, 1),
        encoder=encoder,
        browser=browser,
        seconds=round(time.perf_counter() - started, 3),
    )
