"""Chromium discovery + a live capability probe (WebGL2, WebCodecs H.264, secure context).

System Chrome/Edge are preferred over Playwright's bundled Chromium: only the branded
builds ship the proprietary H.264 encoder that WebCodecs export needs.
"""

from __future__ import annotations

import os
import shutil
import sys
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from kinetix import cache
from kinetix.errors import KinetixError, page_start_error
from kinetix.serve import serve

if TYPE_CHECKING:
    from playwright.sync_api import BrowserContext, Page, Playwright

# None = Playwright's bundled Chromium (last resort: no H.264 WebCodecs encoder).
CHANNELS: tuple[str | None, ...] = ("chrome", "msedge", None)
GPU_ARGS = ("--enable-gpu", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader")
# A DOM snapshot (HTML-in-Canvas) only updates once per browser rendering update, and
# rendering updates are paced to 60 Hz. Unpaced, a DOM layer that changes every frame
# exports at 200 fps instead of 59 (bench/bench_html.py).
RENDER_ARGS = (*GPU_ARGS, "--disable-frame-rate-limit", "--disable-gpu-vsync")
SOFTWARE_RENDERERS = ("swiftshader", "llvmpipe", "software", "basic render")
# Extra Chrome flags, space-separated. The escape hatch for a GPU driver that crashes Chrome
# (KINETIX_BROWSER_ARGS=--disable-gpu renders on SwiftShader) and how the no-GPU path is
# tested on a machine that has one.
ENV_BROWSER_ARGS = "KINETIX_BROWSER_ARGS"


# A page load is slow, not stuck, while other renders hold the GPU: it passed Playwright's 30 s
# default in a cold agent's run and twice in the test suite at -n 3 (2026-12-15).
LOAD_MS = 120_000


def render_args() -> list[str]:
    return [*RENDER_ARGS, *os.environ.get(ENV_BROWSER_ARGS, "").split()]


_PROBE_HTML = b"<!doctype html><meta charset=utf-8><title>kinetix probe</title><canvas></canvas>"
_PROBE_JS = """
async () => {
  const gl = document.querySelector('canvas').getContext('webgl2');
  let renderer = null;
  if (gl) {
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    renderer = gl.getParameter(ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER);
  }
  const hasCodecs = 'VideoEncoder' in window;
  const cfg = { codec: 'avc1.64002A', width: 1920, height: 1080, framerate: 60, bitrate: 12e6 };
  const can = async (hardwareAcceleration) => {
    if (!hasCodecs) return false;
    try {
      return (await VideoEncoder.isConfigSupported({ ...cfg, hardwareAcceleration })).supported;
    } catch { return false; }
  };
  return {
    secure: window.isSecureContext,
    isolated: window.crossOriginIsolated,
    webgl2: !!gl,
    renderer,
    webcodecs: hasCodecs,
    h264Hardware: await can('prefer-hardware'),
    h264Software: await can('prefer-software'),
    userAgent: navigator.userAgent,
  };
}
"""


@dataclass(frozen=True, slots=True)
class BrowserReport:
    channel: str  # chrome | msedge | chromium
    version: str
    secure_context: bool
    cross_origin_isolated: bool
    webgl2: bool
    renderer: str
    webcodecs: bool
    h264_hardware: bool
    h264_software: bool

    @property
    def gpu_accelerated(self) -> bool:
        lowered = self.renderer.lower()
        return self.webgl2 and not any(tag in lowered for tag in SOFTWARE_RENDERERS)

    @property
    def export_ready(self) -> bool:
        encoder = self.h264_hardware or self.h264_software
        return self.secure_context and self.webgl2 and self.webcodecs and encoder


@dataclass(frozen=True, slots=True)
class BrowserProbe:
    report: BrowserReport | None
    errors: list[str] = field(default_factory=list)  # one line per channel that failed


def probe_browser(timeout_ms: int = 30_000) -> BrowserProbe:
    """Launch the best available Chromium headless against a loopback page and inspect it."""
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        return BrowserProbe(None, [f"playwright not importable: {exc}"])

    errors: list[str] = []
    with serve(routes={"/": (_PROBE_HTML, "text/html")}) as server, sync_playwright() as pw:
        for channel in CHANNELS:
            label = channel or "chromium"
            try:
                browser = pw.chromium.launch(channel=channel, headless=True, args=list(GPU_ARGS))
            except PlaywrightError as exc:
                errors.append(f"{label}: {str(exc).splitlines()[0]}")
                continue
            try:
                page = browser.new_page()
                page.goto(server.url("/"), timeout=timeout_ms)
                raw = page.evaluate(_PROBE_JS)
                report = BrowserReport(
                    channel=label,
                    version=browser.version,
                    secure_context=bool(raw["secure"]),
                    cross_origin_isolated=bool(raw["isolated"]),
                    webgl2=bool(raw["webgl2"]),
                    renderer=str(raw["renderer"] or "none"),
                    webcodecs=bool(raw["webcodecs"]),
                    h264_hardware=bool(raw["h264Hardware"]),
                    h264_software=bool(raw["h264Software"]),
                )
            except PlaywrightError as exc:
                errors.append(f"{label}: probe failed: {str(exc).splitlines()[0]}")
                continue
            finally:
                browser.close()
            # Keep looking only if this build cannot export; otherwise it is our pick.
            if report.export_ready or channel is None:
                return BrowserProbe(report, errors)
            errors.append(f"{label}: launched but lacks WebGL2/WebCodecs H.264")
    return BrowserProbe(None, errors)


# A profile admits one Chrome at a time, so each concurrent browser takes the first free slot
# under .kinetix-cache/browser/<n>/<channel>. Bounded: ~10 MB of shader caches per slot.
MAX_SLOTS = 16
# What survives from one browser to the next: compiled GPU programs, nothing else. No cookie,
# storage, HTTP cache or setting of an earlier edit can reach a render (purity), and it costs
# nothing: ae_showcase, 2,700 frames, 44.4 s on a kept profile and 44.8 s pruned to these
# (throwaway: 74.8 s; bench/v11_11_spike.py).
GPU_CACHES = frozenset(
    {
        *("GPUCache", "ShaderCache", "GrShaderCache", "GraphiteDawnCache"),
        *("DawnGraphiteCache", "DawnWebGPUCache"),
    }
)
# A Chrome that has just exited holds its files for a moment (Windows): wait, then look elsewhere.
_PRUNE_WAIT_S = 2.0


def _try_lock(handle: int) -> bool:
    """An OS lock on an open file: released by the OS when its process dies, however it dies."""
    try:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


@contextmanager
def profile_slot(*, skip: frozenset[int] = frozenset()) -> Generator[Path]:
    """The first profile folder no other process (or browser of this one) is using."""
    root = cache.folder("browser")
    for number in range(MAX_SLOTS):
        if number in skip:
            continue
        with (root / f"{number}.lock").open("a+b") as held:
            if not _try_lock(held.fileno()):
                continue
            yield root / str(number)
            return  # closing the file releases the lock
    raise KinetixError(
        f"all {MAX_SLOTS} browser profiles are in use", fix="close some running kinetix commands"
    )


def _prune(profile: Path) -> bool:
    """Delete everything in ``profile`` but its GPU caches. False: a process has it open (an
    orphaned Chrome still running on it)."""
    deadline = time.monotonic() + _PRUNE_WAIT_S
    while True:
        try:
            for top in [*profile.glob("*"), *(profile / "Default").glob("*")]:
                if top.name in GPU_CACHES or top.name == "Default":
                    continue
                if top.is_dir() and not top.is_symlink():
                    shutil.rmtree(top)
                else:
                    top.unlink()
        except FileNotFoundError:
            continue  # its owner, exiting, deleted it first
        except PermissionError:
            if time.monotonic() > deadline:
                return False
            time.sleep(0.05)
            continue
        return True


@contextmanager
def launched(pw: Playwright) -> Generator[tuple[BrowserContext, str]]:
    """The first available Chromium (system Chrome/Edge first), headless, tuned for rendering,
    on a kept profile (ADR-103). Yields (context, "channel version"): the build is part of
    every segment's cache key and of every export reply, because Chrome updates silently and
    its encoder changed under us (158: no VUI timing, full-range colour; ADR-098)."""
    from playwright.sync_api import Error as PlaywrightError

    failures: list[str] = []
    for channel in CHANNELS:
        label = channel or "chromium"
        busy: frozenset[int] = frozenset()
        while True:
            with profile_slot(skip=busy) as slot:
                profile = slot / label
                context: BrowserContext | None = None
                if not _prune(profile):
                    failures.append(f"{label}: profile {slot.name} is held by an orphaned browser")
                else:
                    try:
                        # Program caches only persist for a profile's own context, not for the
                        # incognito ones browser.new_context() makes.
                        context = pw.chromium.launch_persistent_context(
                            str(profile), channel=channel, headless=True, args=render_args()
                        )
                    except PlaywrightError as exc:
                        failures.append(f"{label}: {str(exc).splitlines()[0]}")
                if context is not None:
                    running = context.browser
                    if running is None:  # only connect_over_cdp contexts have none
                        raise KinetixError(f"{label} did not say which build it is")
                    try:
                        yield context, f"{label} {running.version}"
                    finally:
                        context.close()
                    return
                busy |= {int(slot.name)}
            # A missing browser fails on any profile; a locked profile only on that one.
            if not failures[-1].endswith(("orphaned browser", "has been closed")):
                break
            if len(busy) >= 3:
                break
    raise KinetixError(
        f"no Chromium could be launched ({'; '.join(failures)})",
        fix="install Google Chrome, or run: uv run playwright install chromium",
    )


@contextmanager
def chromium_page(url: str, *, width: int, height: int) -> Generator[tuple[Page, str]]:
    """Open ``url`` in a freshly launched headless Chromium. Yields (page, channel).

    Page-side JavaScript errors during load are raised as KinetixError instead of leaving the
    caller waiting on a promise that will never resolve.
    """
    from playwright.sync_api import sync_playwright

    page_errors: list[object] = []

    def record_error(error: object) -> None:  # Playwright cannot wrap a bare list.append
        page_errors.append(error)

    with sync_playwright() as pw, launched(pw) as (context, label):
        page = context.new_page()
        page.set_viewport_size({"width": width, "height": height})
        page.on("pageerror", record_error)
        page.goto(url, timeout=LOAD_MS)
        if page_errors:
            raise page_start_error(page_errors[0])
        yield page, label
