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
import random
import time
from collections.abc import Generator, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING, Any

from kinetix import artefact, cache, mp4, paths, project, session, sfx
from kinetix import proxy as proxy_pass
from kinetix.errors import KinetixError
from kinetix.media import FFMPEG_FIX
from kinetix.proc import feed, require, run, run_bytes

if TYPE_CHECKING:  # playwright costs ~0.3 s to import: only pay for it when a page opens
    import numpy as np
    from playwright.sync_api import Page

    from kinetix.serve import LocalServer

# Measured (bench/bench_reedit.py, wolf edit, one keyframe changed): 1 s segments re-export
# in 0.83 s warm vs 2.0 s for 2 s segments, for +6% file size (one more IDR per second);
# 0.5 s is slower again (more encoder start-ups). An edit dirties whole segments, so this
# is the granularity of every re-edit.
SEGMENT_SECONDS: float = 1.0
# Frames of an export drawn a second time, in the other order, to prove its scenes are functions
# of their frame (F-08). Chosen at random among the frames just rendered.
PROBE_FRAMES = 3
_COPY_CHUNK = 1 << 20
# A module may await something (a texture, a model) before Kinetix.edit(); the page counts as
# loaded without it. Waited for, with a deadline, unless the script already failed. Then the
# page's own readiness (its k.data, k.video, fonts) is only WATCHED here: the wait is Python's,
# with READY_S as its deadline (F-16: a k.data request that never answered held the one
# browser thread forever, and every later render and MCP call queued behind it).
_READY = """async () => {
  const module = document.querySelector('script[type=module]');
  const waiting = () => module && !window.__kinetix && !(window.__kinetixErrors || []).length;
  for (let i = 0; i < 500 && waiting(); i++) {
    await new Promise((done) => setTimeout(done, 20));
  }
  if (!window.__kinetix) throw new Error('edit.html never called Kinetix.edit()');
  window.__kinetix.driven = true;
  window.__kxReady = undefined;
  window.__kinetix.ready.then(() => { window.__kxReady = true; },
    (error) => { window.__kxReady = String(error && error.message || error); });
}"""
READY_S = 180.0  # a 20-minute clip's first proxy build is ~51 s of it: generous, not endless
PROXY_WAIT_S = 1200.0  # more, only while a proxy is visibly being built


def _ready(page: Page) -> dict[str, Any]:
    """Wait for the edit to be ready, at most READY_S; its info, or a KinetixError."""
    _page_call(page, _READY)
    started = time.monotonic()
    while (state := page.evaluate("() => window.__kxReady")) is None:
        waited = time.monotonic() - started
        building = list(proxy_pass.BUILDING.values())
        # A proxy build is progress, not a stall: wait for it, up to PROXY_WAIT_S more.
        if waited > READY_S and (not building or waited > READY_S + PROXY_WAIT_S):
            if building:
                raise KinetixError(
                    f"edit.html was not ready after {waited:.0f} s: still building "
                    f"{', '.join(building)}",
                    fix="cut the range the edit uses into its own file first "
                    "(ffmpeg -ss <start> -to <end> -i long.mp4 -c copy clips/part.mp4)",
                )
            raise KinetixError(
                f"edit.html was not ready after {READY_S:.0f} s: a k.data, k.video or font "
                "request never answered",
                fix="check the paths the edit loads (a file on a slow or offline drive?)",
            )
        page.wait_for_timeout(20)
    if state is not True:
        raise _failed(str(state).removeprefix("Error: "))
    return _page_call(page, "() => window.__kinetix.info")


@dataclass(frozen=True, slots=True)
class RenderPhases:
    """Milliseconds per rendered frame in each phase (all 0 when nothing was rendered)."""

    record: float  # running scene callbacks, the clock, animation seeking
    video: float  # waiting for video frames to decode + uploading them, and canvas/k.world paints
    dom: float  # snapshotting changed HTML layers
    draw: float  # issuing the WebGL draws
    capture: float  # canvas -> VideoFrame -> encoder.encode
    wait: float  # blocked on the encoder (backpressure)
    probe: float  # drawing a few frames a second time (`PROBE_FRAMES`)


NO_PHASES = RenderPhases(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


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
    compile_ms: float  # waiting for shaders before they were first needed (0 from cache)
    ms_per_frame: RenderPhases  # where render time went: the first place to look when slow
    notes: list[str]  # measured performance advice for this edit ([] when nothing to say)
    flaws: list[artefact.Flaw]  # what the delivered file itself got wrong ([] when whole)


IMPURE = "is not a function of its frame"  # the runtime's words for a scene that keeps state
GPU_RESET = "the GPU was reset"  # the runtime's words for a lost WebGL context


def _page_call(page: Page, script: str, argument: object = None) -> Any:  # noqa: ANN401
    # Any is honest here: the value is whatever JSON the page script returned.
    """Run page code; an error thrown in the edit becomes a KinetixError with its message."""
    from playwright.sync_api import Error as PlaywrightError

    try:
        return page.evaluate(script, argument)
    except PlaywrightError as exc:
        message = str(exc).splitlines()[0].removeprefix("Page.evaluate: ").removeprefix("Error: ")
        raise _failed(message) from exc


def _failed(message: str) -> KinetixError:
    # The runtime's watchdog (V11-00): a stall is the browser's or the GPU's, not the edit's.
    machine = message.startswith("export stalled") or GPU_RESET in message
    fix = "uv run kinetix doctor" if machine else "fix edit.html and run again"
    if IMPURE in message:
        fix = "draw from s.frame alone: nothing counted up or left on a canvas between calls"
    return KinetixError(f"edit failed: {message}", fix=fix)


@contextmanager
def served(edit: Path) -> Generator[tuple[Page, str, dict[str, Any], LocalServer]]:
    """`opened`, plus the server: its record is what this page load fetched."""
    active = session.ACTIVE
    if active is not None and active.on_thread():
        with active.page(edit) as (page, server):
            try:
                info = _ready(page)
            except KinetixError:
                active.recycle(edit)  # a tab stuck waiting is closed, never reused
                raise
            yield page, active.browser_name, info, server
        return
    from kinetix.browser import chromium_page

    # The viewport does not affect output: the canvas keeps its true pixel size and is only
    # visually scaled, and VideoFrame reads the backing store.
    with (
        project.hosted(edit, sink=paths.cache_dir()) as server,
        chromium_page(project.page_url(server, edit), width=1280, height=720) as (page, name),
    ):
        yield page, name, _ready(page), server


@contextmanager
def opened(edit: Path) -> Generator[tuple[Page, str, dict[str, Any]]]:
    """Open an edit headless and wait until it is ready, in the warm session if one is
    active (and we are on its thread), else in a one-shot browser.

    Yields (page, browser name, info) where info is {width, height, fps, frames, htmlMode}.
    The page may upload to `/__sink/<folder>/<file>` for any folder of the cache.
    """
    with served(edit) as (page, name, info, _server):
        yield page, name, info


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
    tracks: list[dict[str, Any]]  # the edit's k.audio calls: src, at, gain, from, length


def _memo(stamp: str, bitrate: int) -> Path:
    # 4: memos from before the closure (V11-12), the artefact check (V11-11) or the timing
    # check (ADR-098) are never trusted again.
    key = cache.key_of("export", 4, stamp, project.runtime_hash(), bitrate)
    return cache.entry("exports", key, ".json")


def _segment_frames(info: dict[str, Any]) -> int:
    return max(1, round(info["fps"][0] / info["fps"][1] * SEGMENT_SECONDS))


@dataclass(frozen=True, slots=True)
class Rendered:
    """Every segment of an export is on disk; the MP4 is not spliced yet (`finish`)."""

    plan: Plan
    edit: Path
    out: Path
    memo: Path  # where the plan is remembered: named by the files as they were BEFORE the page
    # loaded (F-09: stamped again after the mux, the old picture was filed under new files)
    saved: str  # the plan as the export memo holds it (JSON): what `finish` splices
    rendered: int  # segments rendered by this call
    encoder: str
    browser: str
    render_fps: float
    compile_ms: float
    phases: RenderPhases
    watching: Future[None] | None
    started: float  # perf_counter at the start of the export


def render(edit: Path, out: Path, *, bitrate: int = 0) -> Rendered:
    """Render the edit's dirty segments (and its audio mix) without splicing the MP4.
    Readers of the picture (review, lint) start on the segments while `finish` muxes."""
    active = session.ACTIVE
    if active is not None and not active.on_thread():
        return active.run(render, edit, out, bitrate=bitrate)
    started = time.perf_counter()
    plan, rendered, ran, memo = _plan(edit, out, bitrate)
    info = plan["info"]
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
            tracks=list(plan["audio"]),
        ),
        edit=edit,
        out=out,
        memo=memo,
        saved=json.dumps(plan),
        rendered=rendered,
        encoder=ran.encoder,
        browser=ran.browser,
        render_fps=ran.render_fps,
        compile_ms=ran.compile_ms,
        phases=ran.phases,
        watching=ran.watching,
        started=started,
    )


def _out_state(out: Path) -> list[object]:
    return [str(out.resolve()), *(cache.file_state(out) if out.is_file() else ())]


def _file_states(edit: Path, sources: list[str]) -> list[list[object]]:
    """(path, `cache.file_state`) of media an edit uses. Media may live outside the project
    folder, where the project fingerprint cannot see it change."""
    states: list[list[object]] = []
    for name in sorted(set(sources)):
        file = (edit.parent / name).resolve()
        states.append([str(file), *(cache.file_state(file) if file.is_file() else ())])
    return states


def _plan(edit: Path, out: Path, bitrate: int) -> tuple[dict[str, Any], int, _Pass, Path]:
    """Decide which segment files make up the export, rendering the missing ones.

    Returns (what the export memo holds, segments rendered, the pass that finished, the memo).
    Reuses the previous plan untouched when no file of the project changed.
    """
    runtime = project.runtime_hash()
    memo = _memo(project.fingerprint(edit, exclude=out), bitrate)
    earlier_notes: list[str] = []
    if memo.is_file():
        saved: dict[str, Any] = json.loads(memo.read_text(encoding="utf-8"))
        earlier_notes = list(saved.get("notes", []))
        unchanged = saved["media"] == _file_states(edit, saved["sources"])
        if unchanged and all(Path(p).is_file() for p in saved["segments"]):
            for used in [memo, *map(Path, saved["segments"])]:
                cache.used(used)  # the current export: the last thing `cache --prune` drops
            return saved, 0, _Pass(saved, 0, "", "none"), memo
    made = _render_missing(edit, out, runtime, bitrate)
    resumed: list[str] = []
    rendered = made.jobs
    if made.lost:
        # Once, in a fresh page of a fresh browser: the finished segments are in the cache, so
        # only the rest renders. A second reset is the machine's problem, not bad luck.
        resumed = [f"{made.lost}; resumed from the last finished segment in a fresh browser"]
        if session.ACTIVE is not None:
            session.ACTIVE.restart()
        made = _render_missing(edit, out, runtime, bitrate)
        if made.lost:
            if session.ACTIVE is not None:
                session.ACTIVE.restart()
            raise KinetixError(f"{made.lost}, twice", fix="uv run kinetix doctor")
    plan = {
        **made.plan,
        # Advice comes from rendering; an all-cached export keeps what the last render said.
        "notes": [*resumed, *made.hints] if rendered else earlier_notes,
    }
    with cache.atomic_output(memo) as tmp:
        tmp.write_text(json.dumps(plan), encoding="utf-8")
    for used in plan["segments"]:
        cache.used(Path(used))  # reused ones too: in use now, whatever their age
    return plan, rendered, made, memo


@dataclass(frozen=True, slots=True)
class _Pass:
    """One page's attempt at an export's missing segments."""

    plan: dict[str, Any]  # what the export memo holds; complete only when not ``lost``
    jobs: int  # segments that were missing
    lost: str  # the GPU reset that ended the attempt early ("" = it finished)
    browser: str
    encoder: str = "cached"
    render_fps: float = 0.0
    compile_ms: float = 0.0
    phases: RenderPhases = NO_PHASES
    hints: tuple[str, ...] = ()
    watching: Future[None] | None = None  # `artefact.follow`, finishing in the background


def _probe_frames(jobs: list[dict[str, Any]]) -> list[int]:
    rendered = [f for job in jobs for f in range(job["start"], job["end"])]
    chance = random.SystemRandom()  # never the same frames: what one export misses the next finds
    return sorted(chance.sample(rendered, min(PROBE_FRAMES, len(rendered))))


def _forget(jobs: list[dict[str, Any]]) -> None:
    for job in jobs:
        (cache.folder("segments") / Path(job["name"]).name).unlink(missing_ok=True)


def _late(edit: Path) -> Path:
    return cache.entry("exports", cache.key_of("late", str(edit)), ".json")


# Bits per pixel per frame when no bitrate is asked for: 1080p60 = 25 Mbps, 1080p30 = 12. A
# fixed 12 Mbps showed macroblocks on a dark 1080p60 ad for 5 frames after a cut; on that film
# the worst frame's SSIM error was 0.021 at 12 Mbps, 0.009 at 25, 0.007 at 32 (2026-12-15).
AUTO_BPP = 0.2


def auto_bitrate(width: int, height: int, fps: float) -> int:
    """The default H.264 bitrate for a picture size and frame rate (bits/s)."""
    return round(width * height * fps * AUTO_BPP)


def _render_missing(edit: Path, out: Path, runtime: str, bitrate: int) -> _Pass:
    cache.folder("segments")  # the page uploads into it by name
    late_memo = _late(edit)
    late = json.loads(late_memo.read_text(encoding="utf-8")) if late_memo.is_file() else []
    with served(edit) as (page, browser, info, server):
        described = _page_call(page, "n => window.__kinetix.plan(n)", _segment_frames(info))
        closure = project.closure(edit, server, described, late, out)
        planned = set(server.record.files)
        rate = info["fps"][0] / info["fps"][1]
        bitrate = bitrate or auto_bitrate(info["width"], info["height"], rate)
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
            parts = (*parts, *closure.bind(segment, server))
            path = cache.entry("segments", cache.key_of("segment", *parts), ".h264")
            paths.append(str(path))
            # Without the encoder's colour report a segment cannot be tagged: render it again.
            if not path.is_file() or not made_by.is_file():
                name = f"segments/{path.name}"
                jobs.append({"start": segment["start"], "end": segment["end"], "name": name})
        ran: dict[str, Any] = {}
        if jobs:
            coming = [
                (
                    cache.folder("segments") / Path(job["name"]).name,
                    int(job["end"]) - int(job["start"]),
                )
                for job in jobs
            ]
            done = Event()
            # Not waited for here: `finish` takes over while the mux runs.
            pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="kinetix-watch")
            watching = pool.submit(artefact.follow, coming, (size[0], size[1]), done)
            pool.shutdown(wait=False)
            try:
                report = _page_call(
                    page,
                    "job => window.__kinetix.exportSegments(job.jobs, job.options)",
                    {
                        "jobs": jobs,
                        "options": {
                            "bitrate": bitrate,
                            "config": config,
                            "probe": _probe_frames(jobs),
                        },
                    },
                )
            except KinetixError as exc:
                if IMPURE in str(exc):  # its segments hold whatever the scene felt like
                    done.set()
                    watching.exception()  # it reads them: Windows deletes no open file
                    _forget(jobs)
                raise
            finally:
                done.set()
            if report.get("colorSpace"):
                with cache.atomic_output(made_by) as tmp:
                    tmp.write_text(json.dumps(report["colorSpace"]), encoding="utf-8")
            if report.get("lost"):
                return _Pass({}, len(jobs), str(report["lost"]["message"]), browser)
            if not report.get("colorSpace"):
                raise KinetixError(
                    f"{browser}'s encoder did not report the colour space it wrote",
                    fix="uv run kinetix doctor",
                )
            frames = sum(job["end"] - job["start"] for job in jobs)
            spent = {k: float(v) for k, v in report["phases"].items()}
            ran = {
                "watching": watching,
                "compile_ms": round(spent.pop("compile"), 1),
                "encoder": str(report["hardwareAcceleration"]),
                "render_fps": frames / (float(report["ms"]) / 1000),
                "phases": RenderPhases(**{k: round(v / frames, 4) for k, v in spent.items()}),
                "hints": tuple(str(hint) for hint in report["hints"]),
            }
        assets = _page_call(page, "() => window.__kinetix.mediaSources()")
        # Fetched only once frames were drawn: no segment above could be bound to it, the next
        # plan is (it knows the path from here).
        after = [p for p in server.record.files if p not in planned and not p.startswith("/__")]
        if set(after) - set(late):
            with cache.atomic_output(late_memo) as tmp:
                tmp.write_text(json.dumps(sorted({*late, *after})), encoding="utf-8")
        changed = list(server.record.changed)
    if changed:  # frames drawn before and after it hold different bytes
        if ran:
            ran["watching"].exception()  # it reads them: Windows deletes no open file
        _forget(jobs)
        raise KinetixError(f"{changed[0]} changed while the edit was rendering", fix="export again")
    absent = [Path(p).name for p in paths if not Path(p).is_file()]
    if absent:
        raise KinetixError(f"browser reported success but segments are missing: {absent[:3]}")
    plan = {
        "info": info,
        "segments": paths,
        "audio": described["audio"],
        "black": described["black"],
        "moved": described["moved"],
        "sources": assets,
        "media": _file_states(edit, assets),
        "full_range": bool(json.loads(made_by.read_text(encoding="utf-8")).get("fullRange")),
    }
    return _Pass(plan, len(jobs), "", browser, **ran)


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


MIX_VERSION = 4  # audio cache key: 2 = limiter after amix, 3 = edge fades, 4 = -1.5 dBFS
# A cut into a waveform mid-cycle is a click: a 440 Hz sine cut in and out at arbitrary
# phases stepped 9-10x its own steepest slope (bench/click_spike.py). 10 ms is below what
# reads as a fade and long enough to round off any audible frequency's step.
EDGE_FADE_S = 0.01
# -1.5 dBFS sample peak: AAC overshoots its input by up to ~0.5 dB between samples, so the
# delivered file stays <= -1 dBTP (streaming spec; edit_meter's true_peak rule). At -0.4 every
# loud mix shipped at -0.4..-0.6 dBTP whatever its gains (cold explainer and fight, 2026-12-14).
LIMIT = 0.84


def _audio_track(edit: Path, tracks: list[dict[str, Any]], info: dict[str, Any]) -> Path:
    """The edit's audio mixed to one AAC file, cached by everything that determines it.

    Re-encoding the mix on every export cost ~0.45 s for 10 s of audio and grows with the
    video's length; a picture-only edit should not pay for audio that did not change.
    """
    rate = info["fps"][0] / info["fps"][1]
    # `sfx:` names are synthesised effects (C2), cached WAVs by name; the rest are files.
    sources = [
        sfx.path(track["src"], edit.parent)
        if sfx.is_sfx(track["src"])
        else (edit.parent / track["src"]).resolve()
        for track in tracks
    ]
    missing = [t["src"] for t, s in zip(tracks, sources, strict=True) if not s.is_file()]
    if missing:
        raise KinetixError(
            f"audio file not found: {missing[0]}", fix="path is relative to the edit"
        )
    states = [[str(s), *cache.file_state(s)] for s in sources]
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


def _flaws(done: Rendered, plan: dict[str, Any], made_of: artefact.Source) -> list[artefact.Flaw]:
    """What is wrong with the delivered file. A suspicious stretch is proven by rendering a
    few of its frames again: what the edit itself draws black or still is not a flaw."""

    def redraw(frames: list[int]) -> np.ndarray:
        active = session.ACTIVE
        if active is not None and not active.on_thread():
            return active.run(redraw, frames)
        with opened(done.edit) as (page, _, _info):
            return _snap(page, frames, artefact.WIDTH)

    return artefact.check(
        done.out,
        made_of=made_of,
        frames=done.plan.frames,
        fps=done.plan.fps,
        size=(done.plan.width, done.plan.height),
        black=plan["black"],
        moved=plan["moved"],
        audio=bool(plan["audio"]),
        redraw=redraw,
    )


def finish(done: Rendered) -> Export:
    """Splice the rendered segments into the MP4 and hold it to its frame grid (count, every
    frame's slot, the last frame's duration: `mp4.check_grid`, raising BrokenTiming), then
    decode what was delivered and look for black, frozen or dead parts (`artefact.check`,
    raising BrokenPicture). Safe on any thread, alongside readers of the segments: a browser
    is only needed to prove a suspicious stretch (is the edit itself black there?)."""
    plan: dict[str, Any] = json.loads(done.saved)
    info = plan["info"]
    # Nothing re-rendered and out.mp4 is the very file the last export wrote and verified:
    # re-splicing a 5-minute export (300 segments) and re-counting its packets cost ~1.5 s
    # of every unchanged lint and review.
    fps = Fraction(info["fps"][0], info["fps"][1])
    if done.rendered or plan.get("out") != _out_state(done.out):
        per = done.plan.segment_frames
        parts = [
            (Path(segment), min(per, done.plan.frames - i * per))
            for i, segment in enumerate(done.plan.segments)
        ]
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="kinetix-check") as pool:
            watching = pool.submit(
                artefact.source,
                parts,
                (done.plan.width, done.plan.height),
                Path(done.plan.audio) if done.plan.audio else None,
                done.watching,
            )
            _splice(done.edit, plan, done.out)
            mp4.check_grid(done.out, info["frames"], fps, fix="uv run kinetix doctor")
            flaws = _flaws(done, plan, watching.result())
        plan |= {"out": _out_state(done.out), "flaws": [asdict(flaw) for flaw in flaws]}
        with cache.atomic_output(done.memo) as tmp:
            tmp.write_text(json.dumps(plan), encoding="utf-8")
        # inspect_frames holds this file to the same check later (by its path).
        with cache.atomic_output(written(done.out)) as tmp:
            tmp.write_text(json.dumps({"frames": info["frames"], "fps": info["fps"]}), "utf-8")
    else:  # never reuse an out.mp4 unchecked: the index read costs milliseconds
        fix = f'delete "{done.out}" and export again'
        mp4.check_grid(done.out, info["frames"], fps, fix=fix)
    # The same bytes have the same flaws: an unchanged broken file stays broken.
    flaws = [artefact.Flaw(**flaw) for flaw in plan["flaws"]]
    if any(flaw.broken for flaw in flaws):
        raise artefact.BrokenPicture(done.out, flaws, fps)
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
        compile_ms=done.compile_ms,
        ms_per_frame=done.phases,
        notes=list(plan.get("notes", [])),
        flaws=flaws,
    )


def export(edit: Path, out: Path, *, bitrate: int = 0) -> Export:
    """Export the edit at ``edit`` to ``out`` (.mp4), re-rendering only dirty segments."""
    with session.ensured():
        return finish(render(edit, out, bitrate=bitrate))


CANARY_FRAMES = 60  # 2 s at 30 fps: two segments, so the splice joins two IDR-led streams
# Over a moving wash (so the encoder really runs), eight 80x90 tiles on (60, 120, 180), each
# holding a layer whose composite is worked out by hand: the four blends and the DOM path of a
# half-transparent (200, 100, 40), opacity 0.5, a 45 degree bar, a contained square.
_CANARY = """<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><body><script>
  const k = Kinetix.edit({{ size: [320, 240], fps: 30, frames: {frames} }});
  const wash = k.shader('uniform float seed; '
    + 'vec4 pixel(vec2 uv) {{ return vec4(fract(uv.x + seed), uv.y, 0.5, 1.0); }}');
  const flat = k.shader('vec4 pixel(vec2 uv) {{ return uv.y < 0.25 ? vec4(0.0)'
    + ' : vec4(60.0, 120.0, 180.0, 255.0) / 255.0; }}');
  const canvas = (fill, w, h) => {{
    const c = document.createElement('canvas'); c.width = w; c.height = h;
    const x = c.getContext('2d'); x.fillStyle = fill; x.fillRect(0, 0, w, h); return k.canvas(c);
  }};
  const half = canvas('rgba(200,100,40,.5)', 60, 60), solid = canvas('#c86428', 60, 60);
  const bar = canvas('#fff', 60, 16), square = canvas('#fff', 60, 60);
  const el = document.createElement('div');
  el.style.cssText = 'width:60px;height:60px;background:rgba(200,100,40,.5)';
  document.body.append(el);
  const dom = k.html(el);
  const at = (i) => ({{ x: 40 + 80 * (i % 4), y: 105 + 90 * Math.floor(i / 4), w: 60, h: 60 }});
  k.scene('canary', 0, {frames}, (s) => {{
    s.fill(wash, {{ seed: {seed} + s.frame / {frames} }});
    s.fill(flat);
    ['normal', 'add', 'screen', 'multiply'].forEach((blend, i) => {{
      s.draw(half, {{ ...at(i), blend, key: 0 }});
    }});
    s.draw(dom, at(4));
    s.draw(solid, {{ ...at(5), opacity: 0.5, key: 0 }});
    s.draw(bar, {{ ...at(6), h: 16, rotation: 45, key: 0 }});
    s.draw(square, {{ ...at(7), h: 30, fit: 'contain', key: 0 }});
  }});
</script>"""
_BACKDROP = (60, 120, 180)
_SWATCHES: tuple[tuple[str, int, int, tuple[int, int, int]], ...] = (
    ("blend normal", 40, 105, (130, 110, 110)),
    ("blend add", 120, 105, (160, 170, 200)),
    ("blend screen", 200, 105, (136, 146, 186)),
    ("blend multiply", 280, 105, (53, 83, 104)),
    ("translucent DOM", 40, 195, (130, 110, 110)),
    ("opacity 0.5", 120, 195, (130, 110, 110)),
    ("rotation 45 (on the bar)", 213, 208, (255, 255, 255)),
    ("rotation 45 (off the bar)", 213, 182, _BACKDROP),
    ("fit contain (inside)", 280, 195, (255, 255, 255)),
    ("fit contain (beside)", 258, 195, _BACKDROP),
)
_SWATCH_TOLERANCE = 6  # 8-bit YUV, 4:2:0 and the codec; the formulas it guards err by 20+


def _check_swatches(out: Path, size: tuple[int, int]) -> None:
    """Known pixels of the canary, read from its MP4."""
    import numpy as np

    ffmpeg = require("ffmpeg", fix=FFMPEG_FIX)
    cmd = [ffmpeg, "-v", "error", "-i", str(out), "-vf", "select=eq(n\\,30)"]
    raw = run_bytes([*cmd, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"])
    image = np.frombuffer(raw, np.uint8).reshape(size[1], size[0], 3)
    for name, x, y, want in _SWATCHES:
        got = image[y - 2 : y + 2, x - 2 : x + 2].reshape(-1, 3).mean(axis=0)
        if np.abs(got - want).max() > _SWATCH_TOLERANCE:
            shown = tuple(round(float(v)) for v in got)
            raise KinetixError(
                f"export canary: {name} came out {shown}, must be {want}",
                fix="update Chrome and the GPU driver, then: uv run kinetix doctor",
            )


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
    encoder really runs), the splice, the timing and artefact checks, and known pixels of
    every compositing rule. Chrome updates itself and changed
    its encoder under us (158, V11-00): `doctor` and the MCP server's start run this so the
    next change is caught there, not in a user's file. Raises like `export`; leaves nothing
    behind (its segments, memo and record are deleted)."""
    import tempfile

    started = time.perf_counter()
    bitrate = 4_000_000
    with tempfile.TemporaryDirectory(prefix="kinetix-canary-", ignore_cleanup_errors=True) as tmp:
        edit = Path(tmp) / "edit.html"
        seed = time.time_ns() % 1_000_003 / 1_000_003
        edit.write_text(_CANARY.format(frames=CANARY_FRAMES, seed=seed), encoding="utf-8")
        out = Path(tmp) / "canary.mp4"
        done = render(edit, out, bitrate=bitrate)
        segments = [Path(segment) for segment in done.plan.segments]
        try:
            made = finish(done)
            _check_swatches(out, (made.width, made.height))
            timing = mp4.video_timing(out)
        finally:
            looks = [artefact.look_path(segment) for segment in segments]
            for leftover in [*segments, *looks, done.memo, written(out)]:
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

    stamp = project.fingerprint(edit)
    with served(edit) as (page, _, info, server):
        fetched = {path: got.sha256 for path, got in server.record.files.items()}
        media = _file_states(edit, _page_call(page, "() => window.__kinetix.mediaSources()"))
        key = cache.key_of("render-sheet", stamp, fetched, media, project.runtime_hash())
        chosen = sheet.parse_frames(spec, info["frames"])
        rate = info["fps"][0] / info["fps"][1]
        labels = [f"{f}  {f / rate:.2f}s" for f in chosen]
        path = sheet.build(
            key, chosen, labels, lambda width: _snap(page, chosen, width), columns=columns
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
