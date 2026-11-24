"""Chromium discovery + a live capability probe (WebGL2, WebCodecs H.264, secure context).

System Chrome/Edge are preferred over Playwright's bundled Chromium: only the branded
builds ship the proprietary H.264 encoder that WebCodecs export needs.
"""

from __future__ import annotations

import os
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from kinetix.errors import KinetixError, page_start_error
from kinetix.serve import serve

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Page, Playwright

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


def launch(pw: Playwright) -> tuple[Browser, str]:
    """Launch the first available Chromium (system Chrome/Edge first), headless, tuned for
    rendering. Returns (browser, "channel version"): the build is part of every segment's
    cache key and of every export reply, because Chrome updates silently and its encoder
    changed under us (158: no VUI timing, full-range colour; ADR-098)."""
    from playwright.sync_api import Error as PlaywrightError

    failures: list[str] = []
    for channel in CHANNELS:
        label = channel or "chromium"
        try:
            browser = pw.chromium.launch(channel=channel, headless=True, args=render_args())
            return browser, f"{label} {browser.version}"
        except PlaywrightError as exc:
            failures.append(f"{label}: {str(exc).splitlines()[0]}")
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

    with sync_playwright() as pw:
        browser, label = launch(pw)
        try:
            page = browser.new_page(viewport={"width": width, "height": height})
            page.on("pageerror", record_error)
            page.goto(url)
            if page_errors:
                raise page_start_error(page_errors[0])
            yield page, label
        finally:
            browser.close()
