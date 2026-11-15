"""Video-layer benchmark: Range-fetched all-intra Annex B + WebCodecs vs a <video> element.

Run: `uv run python bench/bench_video.py <clip>`. Prints one JSON object.

Builds the scrub proxy for the clip, rewraps it as a raw Annex B stream with a frame
byte-offset index, then measures in headless Chrome:
  random_seeks_hw / _sw   one Range request + one decode per arbitrary frame (scrubbing)
  sequential_decode       in-order decode + draw at 1080p (preview playback ceiling)
  sequential_full_loop    decode + draw + re-encode at 1080p (what a video layer costs export)
  video_tag_seeks         the same random frames via <video>.currentTime on the same proxy
"""

from __future__ import annotations

import json
import random
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError

from kinetix import media
from kinetix.browser import chromium_page
from kinetix.proc import require, run
from kinetix.proxy import build_proxy
from kinetix.serve import serve

SEEKS = 60
STEP_TIMEOUT_S = 40


def _rounded(result: dict[str, Any]) -> dict[str, Any]:
    return {k: round(v, 1) if isinstance(v, float) else v for k, v in result.items()}


def main() -> None:
    clip = Path(sys.argv[1])
    proxy = build_proxy(media.probe(clip))
    ffmpeg, ffprobe = require("ffmpeg", fix=""), require("ffprobe", fix="")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        shutil.copyfile(Path(__file__).with_name("video_spike.html"), folder / "video_spike.html")
        shutil.copyfile(proxy.path, folder / "wolf.mp4")
        stream = folder / "wolf.h264"
        rewrap = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", proxy.path]
        # dump_extra repeats SPS/PPS on every keyframe (= every frame): without it only frame 0
        # carries them and a decoder handed frame k alone has nothing to configure itself with.
        filters = "h264_mp4toannexb,dump_extra=freq=keyframe"
        run([*rewrap, "-c:v", "copy", "-bsf:v", filters, "-an", "-f", "h264", str(stream)])
        shown = ["-show_entries", "packet=pos", "-of", "csv=p=0"]
        listing = run([ffprobe, "-v", "error", "-f", "h264", *shown, str(stream)], timeout=120.0)
        positions = [int(line) for line in listing.stdout.split()]
        # Main profile, level 3.1 is what the proxy encoder emits at 720p.
        index = {"codec": "avc1.4D401F", "positions": positions, "size": stream.stat().st_size}
        (folder / "wolf.json").write_text(json.dumps(index), encoding="utf-8")

        frames = random.Random(7).sample(range(len(positions)), min(SEEKS, len(positions)))
        report: dict[str, Any] = {
            "clip": clip.name,
            "proxy": f"{proxy.width}x{proxy.height} all-intra, {len(positions)} frames",
            "proxy_mbps": round(
                stream.stat().st_size * 8 / (proxy.frames / (proxy.fps_num / proxy.fps_den)) / 1e6,
                1,
            ),
        }
        with (
            serve(root=folder) as server,
            chromium_page(server.url("video_spike.html"), width=1920, height=1080) as (
                page,
                channel,
            ),
        ):
            report["browser"] = channel
            page.evaluate("() => window.spike.init()")

            def measure(label: str, method: str, options: dict[str, Any]) -> None:
                # A decoder that never calls back would hang the whole run; race a timeout so
                # one stuck path is reported and the others still get measured.
                script = (
                    f"o => Promise.race([window.spike.{method}(o), new Promise((_, reject) => "
                    f"setTimeout(() => reject(new Error('no result after {STEP_TIMEOUT_S}s')), "
                    f"{STEP_TIMEOUT_S * 1000}))])"
                )
                try:
                    report[label] = _rounded(page.evaluate(script, options))
                except PlaywrightError as exc:
                    report[label] = {"error": str(exc).splitlines()[0]}
                print(label, report[label], file=sys.stderr, flush=True)

            for label, mode in (
                ("random_seeks_hw", "prefer-hardware"),
                ("random_seeks_sw", "prefer-software"),
            ):
                measure(label, "randomSeeks", {"frames": frames, "hardwareAcceleration": mode})
            for label, encode in (("sequential_decode", False), ("sequential_full_loop", True)):
                options = {"loops": 4, "hardwareAcceleration": "prefer-hardware", "encode": encode}
                measure(label, "sequential", options)
            fps = proxy.fps_num / proxy.fps_den
            measure("video_tag_seeks", "videoTagSeeks", {"frames": frames, "fps": fps})
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
