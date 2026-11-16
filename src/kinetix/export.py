"""Exporter: render only the segments whose pixels changed, then splice everything.

    open edit.html -> plan: hash each segment's draw commands (nothing is rendered)
                   -> cached? reuse : render via WebGL2 -> WebCodecs H.264 (Annex B)
    concatenate segment bytes -> ffmpeg: stream-copy video, mix audio -> MP4

A segment is an independent H.264 elementary stream (ADR-017), so the splice is a byte
concatenation and a re-edit costs only its dirty segments. If no project file changed
since the last export, the browser is not launched at all.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

from kinetix import cache, project
from kinetix.browser import chromium_page
from kinetix.errors import KinetixError
from kinetix.media import FFMPEG_FIX
from kinetix.proc import require, run

SEGMENT_SECONDS = 2  # short enough that an edit dirties little, long enough to amortise
#                      the ~tens of ms it costs to spin up an encoder per segment
_COPY_CHUNK = 1 << 20
_READY = """async () => {
  if (!window.__kinetix) throw new Error('edit.html never called Kinetix.edit()');
  await window.__kinetix.ready;
  return window.__kinetix.info;
}"""


@dataclass(frozen=True, slots=True)
class Export:
    path: str
    frames: int
    fps_num: int
    fps_den: int
    width: int
    height: int
    segments: int
    segments_rendered: int  # 0 means the whole picture came from cache
    render_fps: float  # frames rendered + encoded per second, dirty segments only
    encoder: str  # "prefer-hardware" | "prefer-software" | "cached"
    browser: str  # "none" when no browser had to be launched
    audio_tracks: int
    seconds: float


def _page_call(page: Page, script: str, argument: object = None) -> Any:  # noqa: ANN401
    # Any is honest here: the value is whatever JSON the page script returned.
    """Run page code; an error thrown in the edit becomes a KinetixError with its message."""
    try:
        return page.evaluate(script, argument)
    except PlaywrightError as exc:
        message = str(exc).splitlines()[0].removeprefix("Page.evaluate: ").removeprefix("Error: ")
        raise KinetixError(f"edit failed: {message}", fix="fix edit.html and run again") from exc


@contextmanager
def opened(edit: Path, *, sink: Path | None = None) -> Generator[tuple[Page, str, dict[str, Any]]]:
    """Serve an edit, open it headless and wait until it is ready.

    Yields (page, browser name, info) where info is {width, height, fps, frames, htmlMode}.
    """
    # The viewport does not affect output: the canvas keeps its true pixel size and is only
    # visually scaled, and VideoFrame reads the backing store.
    with (
        project.hosted(edit, sink=sink) as server,
        chromium_page(project.page_url(server, edit), width=1280, height=720) as (page, name),
    ):
        yield page, name, _page_call(page, _READY)


def _file_states(edit: Path, sources: list[str]) -> list[list[object]]:
    """(path, size, mtime) of media an edit uses. Media may live outside the project
    folder, where the project fingerprint cannot see it change."""
    states: list[list[object]] = []
    for name in sorted(set(sources)):
        file = (edit.parent / name).resolve()
        stat = file.stat() if file.is_file() else None
        states.append([str(file), stat.st_size if stat else -1, stat.st_mtime_ns if stat else -1])
    return states


def _plan(edit: Path, out: Path, bitrate: int) -> tuple[dict[str, Any], str, str, float]:
    """Decide which segment files make up the export, rendering the missing ones.

    Returns (plan, encoder, browser, render_fps). plan = {info, segments: [paths], audio,
    rendered}. Reuses the previous plan untouched when no file of the project changed.
    """
    runtime = project.runtime_hash()
    stamp = project.fingerprint(edit, exclude=out)
    memo = cache.entry("exports", cache.key_of("export", stamp, runtime, bitrate), ".json")
    if memo.is_file():
        saved: dict[str, Any] = json.loads(memo.read_text(encoding="utf-8"))
        unchanged = saved["media"] == _file_states(edit, saved["sources"])
        if unchanged and all(Path(p).is_file() for p in saved["segments"]):
            return {**saved, "rendered": 0}, "cached", "none", 0.0

    sink = cache.folder("segments")
    with opened(edit, sink=sink) as (page, browser, info):
        page.evaluate("stamp => window.__kinetix.setFingerprint(stamp)", stamp)
        rate = info["fps"][0] / info["fps"][1]
        described = _page_call(
            page, "n => window.__kinetix.plan(n)", max(1, round(rate * SEGMENT_SECONDS))
        )
        size = [info["width"], info["height"]]
        jobs, paths = [], []
        for segment in described["segments"]:
            key = cache.key_of("segment", runtime, bitrate, size, info["fps"], segment["hash"])
            path = cache.entry("segments", key, ".h264")
            paths.append(str(path))
            if not path.is_file():
                jobs.append({"start": segment["start"], "end": segment["end"], "name": path.name})
        encoder, render_fps = "cached", 0.0
        if jobs:
            report = _page_call(
                page,
                "job => window.__kinetix.exportSegments(job.jobs, job.options)",
                {"jobs": jobs, "options": {"bitrate": bitrate}},
            )
            frames = sum(job["end"] - job["start"] for job in jobs)
            encoder = str(report["hardwareAcceleration"])
            render_fps = frames / (float(report["ms"]) / 1000)
        assets = _page_call(page, "() => window.__kinetix.mediaSources()")
    absent = [Path(p).name for p in paths if not Path(p).is_file()]
    if absent:
        raise KinetixError(f"browser reported success but segments are missing: {absent[:3]}")
    plan = {
        "info": info,
        "segments": paths,
        "audio": described["audio"],
        "sources": assets,
        "media": _file_states(edit, assets),
    }
    with cache.atomic_output(memo) as tmp:
        tmp.write_text(json.dumps(plan), encoding="utf-8")
    return {**plan, "rendered": len(jobs)}, encoder, browser, render_fps


def _audio_args(
    edit: Path, tracks: list[dict[str, Any]], rate: float
) -> tuple[list[str], list[str]]:
    """ffmpeg inputs + filter graph that place every audio track on the edit's timeline."""
    inputs: list[str] = []
    chains: list[str] = []
    for index, track in enumerate(tracks, start=1):  # input 0 is the video stream
        source = (edit.parent / track["src"]).resolve()
        if not source.is_file():
            raise KinetixError(
                f"audio file not found: {track['src']}", fix="path is relative to the edit"
            )
        inputs += ["-i", str(source)]
        delay_ms = round(track["at"] / rate * 1000)
        chains.append(f"[{index}:a]adelay={delay_ms}:all=1,volume={track['gain']}[a{index}]")
    labels = "".join(f"[a{i}]" for i in range(1, len(tracks) + 1))
    # normalize=0: amix otherwise divides every track's level by the number of inputs.
    mix = f"{labels}amix=inputs={len(tracks)}:normalize=0[mix]" if len(tracks) > 1 else ""
    graph = ";".join([*chains, mix] if mix else chains)
    final = "[mix]" if mix else "[a1]"
    return inputs, [
        "-filter_complex",
        graph,
        "-map",
        "0:v:0",
        "-map",
        final,
        "-c:a",
        "aac",
        "-b:a",
        "192k",
    ]


def _splice(edit: Path, plan: dict[str, Any], out: Path) -> None:
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    info = plan["info"]
    rate = info["fps"][0] / info["fps"][1]
    joined = cache.folder("segments") / f".joined-{os.getpid()}.h264"
    try:
        with joined.open("wb") as sink:
            for segment in plan["segments"]:
                with Path(segment).open("rb") as source:
                    shutil.copyfileobj(source, sink, _COPY_CHUNK)
        # A raw H.264 stream carries no timestamps; -framerate tells the demuxer the grid.
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "h264"]
        cmd += ["-framerate", f"{info['fps'][0]}/{info['fps'][1]}", "-i", str(joined)]
        if plan["audio"]:
            inputs, mapping = _audio_args(edit, plan["audio"], rate)
            # -t: audio longer than the picture is cut at the last frame.
            cmd += [*inputs, *mapping, "-t", f"{info['frames'] / rate:.6f}"]
        with cache.atomic_output(out) as tmp_out:
            result = run(
                [*cmd, "-c:v", "copy", "-movflags", "+faststart", str(tmp_out)], timeout=1800.0
            )
            if not result.ok:
                raise KinetixError(f"mux failed: {result.error_line}")
    finally:
        joined.unlink(missing_ok=True)


def _count_frames(path: Path) -> int:
    ffprobe = require("ffprobe", fix=FFMPEG_FIX)
    shown = ["-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0"]
    result = run(
        [ffprobe, "-v", "error", "-select_streams", "v:0", *shown, str(path)], timeout=600.0
    )
    count = result.stdout.strip().split("\n")[0].strip(",") if result.ok else ""
    if not count.isdigit():
        raise KinetixError(f"cannot verify export: {result.error_line}")
    return int(count)


def export(edit: Path, out: Path, *, bitrate: int = 12_000_000) -> Export:
    """Export the edit at ``edit`` to ``out`` (.mp4), re-rendering only dirty segments."""
    started = time.perf_counter()
    plan, encoder, browser, render_fps = _plan(edit, out, bitrate)
    _splice(edit, plan, out)
    info = plan["info"]
    written = _count_frames(out)
    if written != info["frames"]:
        raise KinetixError(f"export has {written} frames, the edit declares {info['frames']}")
    return Export(
        path=str(out.resolve()),
        frames=written,
        fps_num=info["fps"][0],
        fps_den=info["fps"][1],
        width=info["width"],
        height=info["height"],
        segments=len(plan["segments"]),
        segments_rendered=plan["rendered"],
        render_fps=round(render_fps, 1),
        encoder=encoder,
        browser=browser,
        audio_tracks=len(plan["audio"]),
        seconds=round(time.perf_counter() - started, 3),
    )


def render_frame(edit: Path, frame: int) -> tuple[Path, dict[str, Any]]:
    """Render one frame of the edit to a PNG in the cache. Returns (png path, edit info)."""
    sink = cache.folder("frames")
    name = f"{cache.key_of('frame', str(edit), frame, time.time_ns())}.png"
    with opened(edit, sink=sink) as (page, _, info):
        if not 0 <= frame < info["frames"]:
            raise KinetixError(
                f"frame {frame} is outside 0..{info['frames'] - 1}", fix="use a frame in range"
            )
        _page_call(
            page,
            "job => window.__kinetix.savePng(job.frame, job.name)",
            {"frame": frame, "name": name},
        )
    return sink / name, info
