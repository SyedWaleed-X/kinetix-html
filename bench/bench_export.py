"""Export-path benchmark: how fast can a 1080p frame leave headless Chrome?

Run: `uv run python bench/bench_export.py [--frames 600]`. Prints one JSON object.

Compares, on the same full-screen WebGL2 shader at 1920x1080:
  webcodecs_hw / webcodecs_sw  canvas -> VideoFrame -> H.264 inside the page (export path A)
  readpixels                   canvas -> RGBA readback (the floor of export path B)
  cdp_screenshot_jpeg / _png   one CDP screenshot per frame: the capture primitive that
                               general HTML-to-video renderers are built on
The screenshot rows measure that primitive only; they are NOT a benchmark of any product.
"""

from __future__ import annotations

import argparse
import base64
import json
import tempfile
import time
from pathlib import Path
from typing import Any, Literal

from playwright.sync_api import Page, sync_playwright

from kinetix.browser import CHANNELS, GPU_ARGS
from kinetix.proc import run, which
from kinetix.serve import serve

FPS = 60
BITRATE = 12_000_000


def _screenshots(page: Page, frames: int, image_type: Literal["jpeg", "png"]) -> dict[str, float]:
    started = time.perf_counter()
    for frame in range(frames):
        page.evaluate("f => window.spike.drawOnly(f)", frame)
        page.screenshot(type=image_type)
    seconds = time.perf_counter() - started
    return {"frames": frames, "ms": round(seconds * 1000, 1), "fps": round(frames / seconds, 1)}


def _decoded_frames(annexb_b64: str) -> int:
    """Count frames ffprobe can actually read back from the in-page encoder's output."""
    ffprobe = which("ffprobe")
    if not ffprobe:
        return -1
    with tempfile.TemporaryDirectory() as tmp:
        stream = Path(tmp) / "spike.h264"
        stream.write_bytes(base64.b64decode(annexb_b64))
        shown = ["-count_frames", "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0"]
        result = run([ffprobe, "-v", "error", "-select_streams", "v:0", *shown, str(stream)])
    return int(result.stdout.strip() or -1) if result.ok else -1


def _rounded(result: dict[str, Any]) -> dict[str, Any]:
    return {
        k: round(v, 1) if isinstance(v, float) else v for k, v in result.items() if k != "annexb"
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", type=int, default=600)
    frames = parser.parse_args().frames
    report: dict[str, Any] = {"size": "1920x1080", "frames": frames}
    with serve(root=Path(__file__).parent) as server, sync_playwright() as pw:
        channel = next(c for c in CHANNELS if c)  # system Chrome: it ships the H.264 encoder
        browser = pw.chromium.launch(channel=channel, headless=True, args=list(GPU_ARGS))
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(server.url("export_spike.html"))
        report["browser"] = f"{channel} {browser.version}"
        report["renderer"] = page.evaluate("window.spike.renderer()")
        for label, acceleration in (
            ("webcodecs_hw", "prefer-hardware"),
            ("webcodecs_sw", "prefer-software"),
        ):
            options = {
                "frames": frames,
                "fps": FPS,
                "hardwareAcceleration": acceleration,
                "bitrate": BITRATE,
                "keep": label == "webcodecs_hw",
            }
            result = page.evaluate("o => window.spike.encode(o)", options)
            if result.get("annexb"):
                result["ffprobe_decoded_frames"] = _decoded_frames(result["annexb"])
            report[label] = _rounded(result)
        report["readpixels"] = _rounded(
            page.evaluate("o => window.spike.readback(o)", {"frames": frames})
        )
        slow_frames = min(frames, 60)  # screenshots are slow enough that 60 frames is plenty
        report["cdp_screenshot_jpeg"] = _screenshots(page, slow_frames, "jpeg")
        report["cdp_screenshot_png"] = _screenshots(page, slow_frames, "png")
        browser.close()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
