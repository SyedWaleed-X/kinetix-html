"""Record the README's Studio walkthrough: O click-to-roto, E speed curve
and effect stack, A apply to many cuts. Chrome's DevTools screencast streams the page's
frames (no Playwright ffmpeg download); ffmpeg turns them into an animated WebP for
docs/media/ (GitHub autoplays it inline).

    uv run python bench/demo_capture.py <edit folder> [out.webp]

The edit is any draft (it needs timeline.json) of footage you may publish; the README's is a
draft of ../wolf.mp4 with a CC0 track.
Starts `kinetix studio` on the edit itself.
"""

from __future__ import annotations

import base64
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import CDPSession, Page, ViewportSize, sync_playwright

SIZE: ViewportSize = {"width": 1440, "height": 810}


def served(args: list[str]) -> tuple[subprocess.Popen[str], str]:
    """Start `kinetix studio ... --no-browser` and return it with the URL it prints."""
    proc = subprocess.Popen(
        ["uv", "run", "kinetix", "studio", *args, "--no-browser"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    deadline = time.time() + 120
    while proc.stdout is not None and time.time() < deadline:
        line = proc.stdout.readline()
        found = re.search(r"https?://127\.0\.0\.1:\d+\S*", line)
        if found:
            # Keep reading its log: a full pipe would block the server mid-walkthrough.
            threading.Thread(target=proc.stdout.read, daemon=True).start()
            return proc, found.group(0)
    proc.kill()
    raise SystemExit("kinetix studio printed no URL in 120 s")


def warm(page: Page) -> None:
    """Load the player and SAM2 (O once, ~6 s the first time) before recording, so the
    recording shows a click's real response time with the model loaded (30-82 ms)."""
    page.wait_for_timeout(3000)
    page.keyboard.press("KeyO")
    page.wait_for_function("document.getElementById('roto-img').naturalWidth > 0", timeout=60000)
    page.wait_for_timeout(500)
    box = page.locator("#roto").bounding_box()
    if box:  # the first click loads the predictor
        page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5)
        page.wait_for_timeout(4000)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)


def walkthrough(page: Page) -> None:
    page.wait_for_timeout(1200)
    # O: click the subject on the shot's first frame; SAM2 answers with its mask.
    page.keyboard.press("KeyO")
    page.wait_for_function("document.getElementById('roto-img').naturalWidth > 0", timeout=60000)
    page.wait_for_timeout(900)
    box = page.locator("#roto").bounding_box()
    if box:
        page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.48)
        page.wait_for_timeout(1500)
        page.mouse.click(box["x"] + box["width"] * 0.62, box["y"] + box["height"] * 0.47)
        page.wait_for_timeout(2200)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    # E: the shot's speed curve (drag stops and bezier handles) and its effect stack.
    page.keyboard.press("KeyE")
    page.wait_for_timeout(2600)
    page.keyboard.press("KeyE")
    page.wait_for_timeout(400)
    # Play across the drops, where the hits land.
    for _ in range(5):
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(250)
    page.keyboard.press("Space")
    page.wait_for_timeout(4200)
    page.keyboard.press("Space")
    page.wait_for_timeout(500)
    # A: one change to many cuts at once, by selector.
    page.keyboard.press("KeyA")
    page.wait_for_timeout(600)
    page.keyboard.type("/cuts/[drops]/whip", delay=55)
    page.wait_for_timeout(1800)
    page.keyboard.press("Escape")
    page.wait_for_timeout(600)


def screencast(page: Page, folder: Path) -> tuple[CDPSession, list[tuple[float, Path]]]:
    """Stream the page's frames into folder as JPEGs with their capture times."""
    cdp = page.context.new_cdp_session(page)
    frames: list[tuple[float, Path]] = []

    def got(event: dict) -> None:
        path = folder / f"{len(frames):05d}.jpg"
        path.write_bytes(base64.b64decode(event["data"]))
        frames.append((event["metadata"]["timestamp"], path))
        cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})

    cdp.on("Page.screencastFrame", got)
    cdp.send(
        "Page.startScreencast",
        {
            "format": "jpeg",
            "quality": 90,
            **{"maxWidth": SIZE["width"], "maxHeight": SIZE["height"]},
        },
    )
    return cdp, frames


FPS = 12  # a GUI reads fine at 12 fps and the file stays a few MB


def assemble(frames: list[tuple[float, Path]], folder: Path, out: Path) -> None:
    """Frames arrive only when the page changes: at each 1/12 s tick show the latest frame
    captured by then (ffmpeg's concat demuxer ignored per-image durations: 28 s came out 6 s)."""
    ticks = folder / "ticks"
    ticks.mkdir()
    first, last = frames[0][0], frames[-1][0]
    shown = 0
    for n in range(int((last - first) * FPS) + FPS):  # + 1 s on the final frame
        while shown + 1 < len(frames) and frames[shown + 1][0] - first <= n / FPS:
            shown += 1
        shutil.copyfile(frames[shown][1], ticks / f"{n:05d}.jpg")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise SystemExit("ffmpeg is not on PATH")
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-y",
            "-framerate",
            str(FPS),
            "-i",
            str(ticks / "%05d.jpg"),
            "-vf",
            "scale=960:-2:flags=lanczos",
            "-c:v",
            "libwebp_anim",
            "-lossless",
            "0",
            "-q:v",
            "62",
            "-loop",
            "0",
            str(out),
        ],
        check=True,
    )


def main() -> None:
    edit = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/media/studio.webp").resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="kx-demo-"))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        context = browser.new_context(viewport=SIZE)
        page = context.new_page()
        studio, url = served([str(edit)])
        try:
            page.goto(url)
            warm(page)
            cdp, frames = screencast(page, work)
            walkthrough(page)
            cdp.send("Page.stopScreencast")
        finally:
            context.close()
            browser.close()
            studio.terminate()
            studio.wait()
    assemble(frames, work, out)
    shutil.rmtree(work, ignore_errors=True)
    seconds = frames[-1][0] - frames[0][0]
    print(out, f"{out.stat().st_size / 1e6:.2f} MB, {len(frames)} frames over {seconds:.1f} s")


if __name__ == "__main__":
    main()
