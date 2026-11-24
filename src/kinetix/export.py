"""Exporter: render only the segments whose pixels changed, then splice everything.

    open edit.html -> plan: hash each segment's draw commands (nothing is rendered)
                   -> cached? reuse : render via WebGL2 -> WebCodecs H.264 (Annex B)
    concatenate segment bytes -> ffmpeg: stream-copy video, mix audio -> MP4

A segment is an independent H.264 elementary stream (ADR-017), so the splice is a byte
concatenation and a re-edit costs only its dirty segments. If no project file changed
since the last export, the browser is not launched at all. Inside a long-running process
(`kinetix mcp`, `kinetix watch`) the browser is a warm `session.Session`.
"""

from __future__ import annotations

import itertools
import json
import time
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Any

from kinetix import cache, mp4, paths, project, session, sfx
from kinetix.errors import KinetixError
from kinetix.media import FFMPEG_FIX
from kinetix.proc import feed, require, run

if TYPE_CHECKING:  # playwright costs ~0.3 s to import: only pay for it when a page opens
    import numpy as np
    from playwright.sync_api import Page

# Measured (bench/bench_reedit.py, wolf edit, one keyframe changed): 1 s segments re-export
# in 0.83 s warm vs 2.0 s for 2 s segments, for +6% file size (one more IDR per second);
# 0.5 s is slower again (more encoder start-ups). An edit dirties whole segments, so this
# is the granularity of every re-edit.
SEGMENT_SECONDS: float = 1.0
_COPY_CHUNK = 1 << 20
_READY = """async () => {
  if (!window.__kinetix) throw new Error('edit.html never called Kinetix.edit()');
  await window.__kinetix.ready;
  return window.__kinetix.info;
}"""


@dataclass(frozen=True, slots=True)
class RenderPhases:
    """Milliseconds per rendered frame in each phase (all 0 when nothing was rendered)."""

    record: float  # running scene callbacks, the clock, animation seeking
    video: float  # waiting for video frames to decode + uploading them
    dom: float  # snapshotting changed HTML layers
    draw: float  # issuing the WebGL draws
    capture: float  # canvas -> VideoFrame -> encoder.encode
    wait: float  # blocked on the encoder (backpressure)


NO_PHASES = RenderPhases(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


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
    ms_per_frame: RenderPhases  # where render time went: the first place to look when slow
    notes: list[str]  # measured performance advice for this edit ([] when nothing to say)


def _page_call(page: Page, script: str, argument: object = None) -> Any:  # noqa: ANN401
    # Any is honest here: the value is whatever JSON the page script returned.
    """Run page code; an error thrown in the edit becomes a KinetixError with its message."""
    from playwright.sync_api import Error as PlaywrightError

    try:
        return page.evaluate(script, argument)
    except PlaywrightError as exc:
        message = str(exc).splitlines()[0].removeprefix("Page.evaluate: ").removeprefix("Error: ")
        # The runtime's watchdog (V11-00): a stall is the browser's or the GPU's, not the edit's.
        stalled = message.startswith("export stalled")
        fix = "uv run kinetix doctor" if stalled else "fix edit.html and run again"
        raise KinetixError(f"edit failed: {message}", fix=fix) from exc


@contextmanager
def opened(edit: Path) -> Generator[tuple[Page, str, dict[str, Any]]]:
    """Open an edit headless and wait until it is ready, in the warm session if one is
    active (and we are on its thread), else in a one-shot browser.

    Yields (page, browser name, info) where info is {width, height, fps, frames, htmlMode}.
    The page may upload to `/__sink/<folder>/<file>` for any folder of the cache.
    """
    active = session.ACTIVE
    if active is not None and active.on_thread():
        with active.page(edit) as page:
            yield page, active.browser_name, _page_call(page, _READY)
        return
    from kinetix.browser import chromium_page

    # The viewport does not affect output: the canvas keeps its true pixel size and is only
    # visually scaled, and VideoFrame reads the backing store.
    with (
        project.hosted(edit, sink=paths.cache_dir()) as server,
        chromium_page(project.page_url(server, edit), width=1280, height=720) as (page, name),
    ):
        yield page, name, _page_call(page, _READY)


@dataclass(frozen=True, slots=True)
class Plan:
    """What an export is made of: for tools that read the export piecewise (review, lint)."""

    segments: list[str]  # segment .h264 paths in picture order; each opens with an IDR
    segment_frames: int  # frames per segment (the last one may be shorter)
    frames: int
    fps: Fraction
    width: int
    height: int
    audio: str  # the mixed AAC track ("" for a silent edit)
    # The segments' YUV range, as their encoder reported it: they carry no colour VUI, and
    # Chrome 158's hardware encoder writes full range where earlier builds wrote limited.
    full_range: bool


def _memo(edit: Path, out: Path, bitrate: int) -> Path:
    stamp = project.fingerprint(edit, exclude=out)
    # 2: out.mp4 states recorded before the timing check (ADR-098) are never trusted again.
    key = cache.key_of("export", 2, stamp, project.runtime_hash(), bitrate)
    return cache.entry("exports", key, ".json")


def _segment_frames(info: dict[str, Any]) -> int:
    return max(1, round(info["fps"][0] / info["fps"][1] * SEGMENT_SECONDS))


@dataclass(frozen=True, slots=True)
class Rendered:
    """Every segment of an export is on disk; the MP4 is not spliced yet (`finish`)."""

    plan: Plan
    edit: Path
    out: Path
    bitrate: int
    saved: str  # the plan as the export memo holds it (JSON): what `finish` splices
    rendered: int  # segments rendered by this call
    encoder: str
    browser: str
    render_fps: float
    phases: RenderPhases
    started: float  # perf_counter at the start of the export


def render(edit: Path, out: Path, *, bitrate: int = 12_000_000) -> Rendered:
    """Render the edit's dirty segments (and its audio mix) without splicing the MP4.
    Readers of the picture (review, lint) start on the segments while `finish` muxes."""
    active = session.ACTIVE
    if active is not None and not active.on_thread():
        return active.run(render, edit, out, bitrate=bitrate)
    started = time.perf_counter()
    plan, encoder, browser, render_fps, phases = _plan(edit, out, bitrate)
    info = plan["info"]
    rendered = plan.pop("rendered")
    # Mixed here, not in finish: a reader running alongside the splice needs the file too.
    audio = str(_audio_track(edit, plan["audio"], info)) if plan["audio"] else ""
    return Rendered(
        plan=Plan(
            segments=list(plan["segments"]),
            segment_frames=_segment_frames(info),
            frames=int(info["frames"]),
            fps=Fraction(info["fps"][0], info["fps"][1]),
            width=int(info["width"]),
            height=int(info["height"]),
            audio=audio,
            full_range=bool(plan["full_range"]),
        ),
        edit=edit,
        out=out,
        bitrate=bitrate,
        saved=json.dumps(plan),
        rendered=rendered,
        encoder=encoder,
        browser=browser,
        render_fps=render_fps,
        phases=phases,
        started=started,
    )


def _out_state(out: Path) -> list[object]:
    stat = out.stat() if out.is_file() else None
    return [str(out.resolve()), stat.st_size if stat else -1, stat.st_mtime_ns if stat else -1]


def _file_states(edit: Path, sources: list[str]) -> list[list[object]]:
    """(path, size, mtime) of media an edit uses. Media may live outside the project
    folder, where the project fingerprint cannot see it change."""
    states: list[list[object]] = []
    for name in sorted(set(sources)):
        file = (edit.parent / name).resolve()
        stat = file.stat() if file.is_file() else None
        states.append([str(file), stat.st_size if stat else -1, stat.st_mtime_ns if stat else -1])
    return states


def _plan(
    edit: Path, out: Path, bitrate: int
) -> tuple[dict[str, Any], str, str, float, RenderPhases]:
    """Decide which segment files make up the export, rendering the missing ones.

    Returns (plan, encoder, browser, render_fps). plan = {info, segments: [paths], audio,
    rendered}. Reuses the previous plan untouched when no file of the project changed.
    """
    runtime = project.runtime_hash()
    stamp = project.fingerprint(edit, exclude=out)
    memo = _memo(edit, out, bitrate)
    earlier_notes: list[str] = []
    if memo.is_file():
        saved: dict[str, Any] = json.loads(memo.read_text(encoding="utf-8"))
        earlier_notes = list(saved.get("notes", []))
        unchanged = saved["media"] == _file_states(edit, saved["sources"])
        if unchanged and all(Path(p).is_file() for p in saved["segments"]):
            return {**saved, "rendered": 0}, "cached", "none", 0.0, NO_PHASES

    cache.folder("segments")  # the page uploads into it by name
    with opened(edit) as (page, browser, info):
        page.evaluate("stamp => window.__kinetix.setFingerprint(stamp)", stamp)
        described = _page_call(page, "n => window.__kinetix.plan(n)", _segment_frames(info))
        config = _page_call(page, "b => window.__kinetix.encoderConfig(b)", bitrate)
        # Segments are keyed by the encoder that made them (browser build + its resolved
        # config): Chrome 158's output differs in SPS and colour range, and a warm re-export
        # after an update would otherwise splice two encoders into one stream (ADR-098).
        identity = [browser, config]
        made_by = cache.entry("encoders", cache.key_of("encoder", identity), ".json")
        size = [info["width"], info["height"]]
        jobs, paths = [], []
        for segment in described["segments"]:
            parts = (runtime, bitrate, size, info["fps"], identity, segment["hash"])
            path = cache.entry("segments", cache.key_of("segment", *parts), ".h264")
            paths.append(str(path))
            # Without the encoder's colour report a segment cannot be tagged: render it again.
            if not path.is_file() or not made_by.is_file():
                name = f"segments/{path.name}"
                jobs.append({"start": segment["start"], "end": segment["end"], "name": name})
        encoder, render_fps, phases, hints = "cached", 0.0, NO_PHASES, []
        if jobs:
            report = _page_call(
                page,
                "job => window.__kinetix.exportSegments(job.jobs, job.options)",
                {"jobs": jobs, "options": {"bitrate": bitrate, "config": config}},
            )
            if not report.get("colorSpace"):
                raise KinetixError(
                    f"{browser}'s encoder did not report the colour space it wrote",
                    fix="uv run kinetix doctor",
                )
            with cache.atomic_output(made_by) as tmp:
                tmp.write_text(json.dumps(report["colorSpace"]), encoding="utf-8")
            frames = sum(job["end"] - job["start"] for job in jobs)
            encoder = str(report["hardwareAcceleration"])
            render_fps = frames / (float(report["ms"]) / 1000)
            per = {k: round(float(v) / frames, 3) for k, v in report["phases"].items()}
            phases = RenderPhases(**per)
            hints = [str(hint) for hint in report["hints"]]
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
        "full_range": bool(json.loads(made_by.read_text(encoding="utf-8")).get("fullRange")),
        # Advice comes from rendering; an all-cached export keeps what the last render said.
        "notes": hints if jobs else earlier_notes,
    }
    with cache.atomic_output(memo) as tmp:
        tmp.write_text(json.dumps(plan), encoding="utf-8")
    return {**plan, "rendered": len(jobs)}, encoder, browser, render_fps, phases


def gain_filter(gain: float | list[list[float]], rate: float) -> str:
    """ffmpeg volume filter for a track's gain: a constant, or [[edit frame, gain], ...]
    joined linearly (held before the first stop and after the last), evaluated per audio
    frame on the edit's clock (``t`` after adelay is edit seconds). Same curve as the
    runtime's gainAt, which the preview plays."""
    if isinstance(gain, int | float):
        return f"volume={float(gain)}"
    stops = [(float(f) / rate, float(g)) for f, g in gain]
    expr = f"{stops[-1][1]}"
    for (t0, g0), (t1, g1) in reversed(list(itertools.pairwise(stops))):
        expr = f"if(lt(t,{t1:.6f}),{g0}+({g1 - g0})*(t-{t0:.6f})/{t1 - t0:.6f},{expr})"
    expr = f"if(lt(t,{stops[0][0]:.6f}),{stops[0][1]},{expr})"
    return f"volume='{expr}':eval=frame"


MIX_VERSION = 3  # part of the audio cache key: 2 = the limiter after amix, 3 = edge fades
# A cut into a waveform mid-cycle is a click: a 440 Hz sine cut in and out at arbitrary
# phases stepped 9-10x its own steepest slope (bench/click_spike.py). 10 ms is below what
# reads as a fade and long enough to round off any audible frequency's step.
EDGE_FADE_S = 0.01
LIMIT = 0.955  # -0.4 dBFS: the mix's ceiling (AAC overshoots a little past its input peak)


def _audio_track(edit: Path, tracks: list[dict[str, Any]], info: dict[str, Any]) -> Path:
    """The edit's audio mixed to one AAC file, cached by everything that determines it.

    Re-encoding the mix on every export cost ~0.45 s for 10 s of audio and grows with the
    video's length; a picture-only edit should not pay for audio that did not change.
    """
    rate = info["fps"][0] / info["fps"][1]
    # `sfx:` names are synthesised effects (C2), cached WAVs by name; the rest are files.
    sources = [
        sfx.path(track["src"])
        if sfx.is_sfx(track["src"])
        else (edit.parent / track["src"]).resolve()
        for track in tracks
    ]
    missing = [t["src"] for t, s in zip(tracks, sources, strict=True) if not s.is_file()]
    if missing:
        raise KinetixError(
            f"audio file not found: {missing[0]}", fix="path is relative to the edit"
        )
    states = [[str(s), s.stat().st_size, s.stat().st_mtime_ns] for s in sources]
    key = cache.key_of("audio", MIX_VERSION, tracks, states, info["frames"], info["fps"])
    out = cache.entry("audio", key, ".m4a")
    if out.is_file():
        return out
    inputs: list[str] = []
    chains: list[str] = []
    for index, (track, source) in enumerate(zip(tracks, sources, strict=True)):
        inputs += ["-i", str(source)]
        delay_ms = round(track["at"] / rate * 1000)
        start = float(track.get("from", 0))
        trim = f"atrim=start={start:.6f}"
        if track.get("length"):
            trim += f":duration={track['length'] / rate:.6f}"
        trim += ",asetpts=PTS-STARTPTS"
        # Fade only where the mix cuts into the signal: a file's own start keeps its attack
        # (an impact's transient is the point of it).
        if start > 0:
            trim += f",afade=t=in:d={EDGE_FADE_S}"
        if track.get("length"):
            end = track["length"] / rate
            trim += f",afade=t=out:st={max(0.0, end - EDGE_FADE_S):.6f}:d={EDGE_FADE_S}"
        chains.append(
            f"[{index}:a]{trim},adelay={delay_ms}:all=1,"
            f"{gain_filter(track['gain'], rate)}[a{index}]"
        )
    labels = "".join(f"[a{i}]" for i in range(len(tracks)))
    # normalize=0: amix otherwise divides every track's level by the number of inputs.
    # A limiter after the sum: tracks stacked on one moment (music + riser + sub + impact on a
    # drop, C2) clipped 150 samples of a 60 s draft. level=0: no auto make-up gain;
    # latency=1: its 5 ms look-ahead is taken back out (without it the mix was 238 samples
    # late, and test_sfx's impact landed 5.9 ms late); apad first, because compensating
    # leaves the mix 5 ms short (-t trims the pad). Below LIMIT it is transparent: music
    # through it = music to 1 LSB (ADR-064).
    limiter = f"apad=pad_dur=0.05,alimiter=limit={LIMIT}:level=0:latency=1"
    # The picture's end cuts whatever still plays (music outlasting the edit): fade it too.
    last = info["frames"] / rate
    limiter += f",afade=t=out:st={max(0.0, last - EDGE_FADE_S):.6f}:d={EDGE_FADE_S}"
    mixed = f"{labels}amix=inputs={len(tracks)}:normalize=0,{limiter}[mix]"
    graph = ";".join([*chains, mixed])
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph]
    # -t: audio longer than the picture is cut at the last frame.
    cmd += ["-map", "[mix]", "-c:a", "aac", "-b:a", "192k", "-t", f"{info['frames'] / rate:.6f}"]
    with cache.atomic_output(out) as tmp:
        result = run([*cmd, str(tmp)], timeout=1800.0)
        if not result.ok:
            raise KinetixError(f"audio mix failed: {result.error_line}")
    return out


def _segment_bytes(segments: list[str]) -> Iterator[bytes]:
    for segment in segments:
        with Path(segment).open("rb") as source:
            while chunk := source.read(_COPY_CHUNK):
                yield chunk


def _splice(edit: Path, plan: dict[str, Any], out: Path) -> None:
    """Segments -> one MP4. Video bytes are streamed into ffmpeg's stdin (no joined temp
    file); audio, if any, is the cached mix. Both streams are copied, never re-encoded."""
    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    info = plan["info"]
    # A raw H.264 stream carries no timestamps; -framerate tells the demuxer the grid.
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "h264"]
    cmd += ["-framerate", f"{info['fps'][0]}/{info['fps'][1]}", "-i", "pipe:0"]
    if plan["audio"]:
        cmd += [
            "-i",
            str(_audio_track(edit, plan["audio"], info)),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
        ]
    # Tag the colour the encoder reported writing (BT.709; limited range up to Chrome 157 and
    # from its software encoder, full range from Chrome 158's hardware one: measured black
    # Y=0, white Y=255, red Y=55). Untagged, each player guesses by resolution.
    # Explicit timestamps (ADR-098): -framerate only seeds the probe, so once Chrome 158
    # dropped VUI timing_info every packet after the ~50 probed ones got 1 tick (0.83 s
    # files). setts puts frame N at N/fps and gives every frame, the last too, its duration.
    num, den = info["fps"]
    full = bool(plan["full_range"])
    tags = [
        "-bsf:v",
        f"setts=ts=N*{den}/({num}*TB):duration={den}/({num}*TB),"
        "h264_metadata=colour_primaries=1:transfer_characteristics=1"
        f":matrix_coefficients=1:video_full_range_flag={int(full)}",
    ]
    tags += ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]
    tags += ["-color_range", "pc" if full else "tv"]
    with cache.atomic_output(out) as tmp_out:
        result = feed(
            [*cmd, "-c", "copy", *tags, "-movflags", "+faststart", str(tmp_out)],
            _segment_bytes(plan["segments"]),
        )
        if not result.ok:
            raise KinetixError(f"mux failed: {result.error_line}")


def written(out: Path) -> Path:
    """Where `finish` records what the MP4 at ``out`` must hold (frames, fps) once verified."""
    return cache.entry("exports", cache.key_of("written", str(out.resolve())), ".json")


def check_written(path: Path) -> None:
    """Hold an MP4 this engine exported to the export's own timing check (ms: the index
    only); any other video passes untouched (a VFR camera clip is not mistimed)."""
    record = written(path)
    if not record.is_file():
        return
    expected = json.loads(record.read_text(encoding="utf-8"))
    fps = Fraction(expected["fps"][0], expected["fps"][1])
    fix = f"export the edit again (the file changed since it was exported): {path}"
    mp4.check_grid(path, int(expected["frames"]), fps, fix=fix)


def finish(done: Rendered) -> Export:
    """Splice the rendered segments into the MP4 and hold it to its frame grid (count, every
    frame's slot, the last frame's duration: `mp4.check_grid`, raising BrokenTiming). Needs
    no browser: safe on any thread, alongside readers of the segments."""
    plan: dict[str, Any] = json.loads(done.saved)
    info = plan["info"]
    # Nothing re-rendered and out.mp4 is the very file the last export wrote and verified:
    # re-splicing a 5-minute export (300 segments) and re-counting its packets cost ~1.5 s
    # of every unchanged lint and review.
    fps = Fraction(info["fps"][0], info["fps"][1])
    if done.rendered or plan.get("out") != _out_state(done.out):
        _splice(done.edit, plan, done.out)
        mp4.check_grid(done.out, info["frames"], fps, fix="uv run kinetix doctor")
        memo = _memo(done.edit, done.out, done.bitrate)
        with cache.atomic_output(memo) as tmp:
            tmp.write_text(json.dumps(plan | {"out": _out_state(done.out)}), encoding="utf-8")
        # inspect_frames holds this file to the same check later (by its path).
        with cache.atomic_output(written(done.out)) as tmp:
            tmp.write_text(json.dumps({"frames": info["frames"], "fps": info["fps"]}), "utf-8")
    else:  # never reuse an out.mp4 unchecked: the index read costs milliseconds
        fix = f'delete "{done.out}" and export again'
        mp4.check_grid(done.out, info["frames"], fps, fix=fix)
    return Export(
        path=str(done.out.resolve()),
        frames=info["frames"],
        fps_num=info["fps"][0],
        fps_den=info["fps"][1],
        width=info["width"],
        height=info["height"],
        segments=len(plan["segments"]),
        segments_rendered=done.rendered,
        render_fps=round(done.render_fps, 1),
        encoder=done.encoder,
        browser=done.browser,
        audio_tracks=len(plan["audio"]),
        seconds=round(time.perf_counter() - done.started, 3),
        ms_per_frame=done.phases,
        notes=list(plan.get("notes", [])),
    )


def export(edit: Path, out: Path, *, bitrate: int = 12_000_000) -> Export:
    """Export the edit at ``edit`` to ``out`` (.mp4), re-rendering only dirty segments."""
    return finish(render(edit, out, bitrate=bitrate))


CANARY_FRAMES = 60  # 2 s at 30 fps: two segments, so the splice joins two IDR-led streams
_CANARY = """<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>
  const k = Kinetix.edit({{ size: [320, 180], fps: 30, frames: {frames} }});
  const wash = k.shader('uniform float seed; '
    + 'vec4 pixel(vec2 uv) {{ return vec4(fract(uv.x + seed), uv.y, 0.5, 1.0); }}');
  k.scene('canary', 0, {frames}, (s) => s.fill(wash, {{ seed: {seed} + s.frame / {frames} }}));
</script>"""


@dataclass(frozen=True, slots=True)
class Canary:
    frames: int
    seconds: float  # the export's length as its MP4 index says
    browser: str  # "chrome 158.0.8127.37": the build whose encoder was checked
    encoder: str  # prefer-hardware | prefer-software
    full_range: bool  # the YUV range the encoder reported writing
    took: float  # wall seconds


def canary() -> Canary:
    """A real 2 s export through the whole path: a fresh render (a new seed each run, so the
    encoder really runs), the splice and the timing check. Chrome updates itself and changed
    its encoder under us (158, V11-00): `doctor` and the MCP server's start run this so the
    next change is caught there, not in a user's file. Raises like `export`; leaves nothing
    behind (its segments, memo and record are deleted)."""
    import tempfile

    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="kinetix-canary-", ignore_cleanup_errors=True) as tmp:
        edit = Path(tmp) / "edit.html"
        seed = time.time_ns() % 1_000_003 / 1_000_003
        edit.write_text(_CANARY.format(frames=CANARY_FRAMES, seed=seed), encoding="utf-8")
        out = Path(tmp) / "canary.mp4"
        memo = _memo(edit, out, 1_000_000)
        done = render(edit, out, bitrate=1_000_000)
        try:
            made = finish(done)
            timing = mp4.video_timing(out)
        finally:
            for leftover in [*map(Path, done.plan.segments), memo, written(out)]:
                leftover.unlink(missing_ok=True)
    return Canary(
        frames=made.frames,
        seconds=round(timing.total / timing.timescale, 6),
        browser=made.browser,
        encoder=made.encoder,
        full_range=done.plan.full_range,
        took=round(time.perf_counter() - started, 3),
    )


def render_frame(edit: Path, frame: int) -> tuple[Path, dict[str, Any]]:
    """Render one frame of the edit to a PNG in the cache. Returns (png path, edit info)."""
    active = session.ACTIVE
    if active is not None and not active.on_thread():
        return active.run(render_frame, edit, frame)
    folder = cache.folder("frames")
    name = f"{cache.key_of('frame', str(edit), frame, time.time_ns())}.png"
    with opened(edit) as (page, _, info):
        if not 0 <= frame < info["frames"]:
            raise KinetixError(
                f"frame {frame} is outside 0..{info['frames'] - 1}", fix="use a frame in range"
            )
        _page_call(
            page,
            "job => window.__kinetix.savePng(job.frame, job.name)",
            {"frame": frame, "name": f"frames/{name}"},
        )
    return folder / name, info


def measure_type(
    edit: Path, frames: list[tuple[int, bool]], plates: str = ""
) -> list[dict[str, Any]]:
    """Type samples for lint (runtime `measureType`): each of ``frames`` (frame, want a
    plate; ascending) that draws an HTML layer, as {frame, coverage, text, plate, ratio,
    cells, plateFile}. ``plates``: a cache sub-folder (relative) receiving plate JPEGs."""
    active = session.ACTIVE
    if active is not None and not active.on_thread():
        return active.run(measure_type, edit, frames, plates)
    with opened(edit) as (page, _, _info):
        found: list[dict[str, Any]] = _page_call(
            page,
            "job => window.__kinetix.measureType(job.frames, job.plates)",
            {"frames": frames, "plates": plates},
        )
    return found


def _snap(page: Page, chosen: list[int], width: int) -> np.ndarray:
    """``chosen`` frames rendered in the page (runtime `snapshots`), scaled to ``width``.
    (n, h, w, 3) BGR in the order given; rendered ascending (rAF state only runs forward)."""
    import base64

    import cv2
    import numpy as np

    order = sorted(set(chosen))
    shots = _page_call(
        page,
        "job => window.__kinetix.snapshots(job.frames, job.width)",
        {"frames": order, "width": width},
    )
    images: dict[int, np.ndarray] = {}
    for f, text in zip(order, shots, strict=True):
        image = cv2.imdecode(np.frombuffer(base64.b64decode(text), np.uint8), 1)
        if image is None:
            raise KinetixError(f"the page returned an unreadable image for frame {f}")
        images[f] = np.asarray(image)
    return np.stack([images[f] for f in chosen])


def render_sheet(edit: Path, spec: str, columns: int) -> tuple[Path, list[int]]:
    """Render the frames ``spec`` names from one loaded page into a labelled grid
    (`sheet.build`), cached by the project's files. Returns (png path, frames)."""
    active = session.ACTIVE
    if active is not None and not active.on_thread():
        return active.run(render_sheet, edit, spec, columns)
    from kinetix import sheet

    key = cache.key_of("render-sheet", project.fingerprint(edit), project.runtime_hash())
    with opened(edit) as (page, _, info):
        chosen = sheet.parse_frames(spec, info["frames"])
        rate = info["fps"][0] / info["fps"][1]
        labels = [f"{f}  {f / rate:.2f}s" for f in chosen]
        path = sheet.build(
            key, chosen, labels, lambda: _snap(page, chosen, sheet.TILE_WIDTH), columns=columns
        )
    return path, chosen


def render_rows(pages: list[Path], spec: str, width: int) -> tuple[np.ndarray, list[int], float]:
    """The same frames of several pages of one edit (variants): one page load each.
    Returns (tiles row by row, frames, fps)."""
    active = session.ACTIVE
    if active is not None and not active.on_thread():
        return active.run(render_rows, pages, spec, width)
    import numpy as np

    from kinetix import sheet

    rows: list[np.ndarray] = []
    chosen: list[int] = []
    rate = 0.0
    for page_file in pages:
        with opened(page_file) as (page, _, info):
            chosen = sheet.parse_frames(spec, info["frames"])
            rate = info["fps"][0] / info["fps"][1]
            rows.append(_snap(page, chosen, width))
    return np.concatenate(rows), chosen, rate
