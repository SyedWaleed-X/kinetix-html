"""HTML-in-Canvas benchmark: can live DOM be a WebGL texture, fast and frame-exact?

Run: `uv run python bench/bench_html.py`. Prints one JSON object.

For each browser configuration it measures, at 1920x1080 in headless Chrome:
  upload_cost      one `texElementSubImage2D` of a styled 1200x420 element
  static_dom       DOM snapshotted once, motion + custom shader in WebGL, with/without encode
  dynamic_dom      DOM changed every frame (text, SVG path, CSS), re-snapshotted each frame
  determinism      does the snapshot equal the DOM state set for that exact frame?
  foreign_object   the pre-HTML-in-Canvas fallback (SVG foreignObject -> image -> texture)
Configurations: default flags, then with the frame-rate limiter and vsync disabled, because
a DOM snapshot only updates once per browser rendering update.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, Playwright, sync_playwright

from kinetix.browser import GPU_ARGS
from kinetix.serve import serve

STEP_TIMEOUT_S = 60
UNTHROTTLED = ("--disable-frame-rate-limit", "--disable-gpu-vsync")
FEATURES = """() => ({
  version: navigator.userAgent.match(/Chrome.[0-9.]+/)[0],
  texElementSubImage2D: 'texElementSubImage2D' in WebGL2RenderingContext.prototype,
  drawElementImage: 'drawElementImage' in CanvasRenderingContext2D.prototype,
  requestPaint: 'requestPaint' in HTMLCanvasElement.prototype,
})"""


def _rounded(result: dict[str, Any]) -> dict[str, Any]:
    return {k: round(v, 2) if isinstance(v, float) else v for k, v in result.items()}


def _measure(page: Page, method: str, options: dict[str, Any]) -> dict[str, Any]:
    # Race a timeout: a paint event that never fires must be reported, not hang the run.
    script = (
        f"o => Promise.race([window.spike.{method}(o), new Promise((_, reject) => "
        f"setTimeout(() => reject(new Error('no result after {STEP_TIMEOUT_S}s')), "
        f"{STEP_TIMEOUT_S * 1000}))])"
    )
    try:
        return _rounded(page.evaluate(script, options))
    except PlaywrightError as exc:
        return {"error": str(exc).splitlines()[0]}


def _run(pw: Playwright, url: str, extra_args: tuple[str, ...]) -> dict[str, Any]:
    browser = pw.chromium.launch(channel="chrome", headless=True, args=[*GPU_ARGS, *extra_args])
    page = browser.new_page(viewport={"width": 1920, "height": 1080})
    page.goto(url)
    report: dict[str, Any] = {"features": page.evaluate(FEATURES)}
    steps: tuple[tuple[str, str, dict[str, Any]], ...] = (
        ("upload_cost", "uploadCost", {"uploads": 200}),
        ("static_dom", "staticDom", {"frames": 600, "encode": False}),
        ("static_dom_encode", "staticDom", {"frames": 600, "encode": True}),
        ("dynamic_dom", "dynamicDom", {"frames": 300, "encode": False}),
        ("dynamic_dom_encode", "dynamicDom", {"frames": 300, "encode": True}),
        ("determinism", "determinism", {"frames": list(range(0, 600, 3))}),
        ("foreign_object", "foreignObjectFallback", {"frames": 60}),
    )
    for label, method, options in steps:
        report[label] = _measure(page, method, options)
        print(extra_args or "default", label, report[label], file=sys.stderr, flush=True)
    browser.close()
    return report


def main() -> None:
    with serve(root=Path(__file__).parent) as server, sync_playwright() as pw:
        url = server.url("html_spike.html")
        report = {"default_flags": _run(pw, url, ()), "unthrottled": _run(pw, url, UNTHROTTLED)}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
