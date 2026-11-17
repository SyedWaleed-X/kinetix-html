"""Spike: the encode floor. Render an edit's first N seconds with each WebCodecs latencyMode
and report fps, the per-phase split and bytes written (same bitrate => similar quality).

    uv run python bench/bench_encode.py <edit folder> <seconds> [quality realtime]
"""

import sys
import uuid
from pathlib import Path

from playwright.sync_api import sync_playwright

from kinetix import cache, export, paths, project
from kinetix.browser import launch


def main() -> None:
    edit = project.locate(Path(sys.argv[1]))
    seconds = float(sys.argv[2])
    modes = sys.argv[3:] or ["quality", "quality", "quality"]  # repeats: GPU boost clocks are noisy
    cache.folder("segments")
    with project.hosted(edit, sink=paths.cache_dir()) as server, sync_playwright() as pw:
        browser, _ = launch(pw)
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.goto(project.page_url(server, edit))
        info = page.evaluate(export._READY)
        rate = info["fps"][0] / info["fps"][1]
        per = max(1, round(rate * export.SEGMENT_SECONDS))
        segments = page.evaluate("n => window.__kinetix.plan(n)", per)["segments"]
        wanted = [s for s in segments if s["start"] < seconds * rate]
        frames = sum(s["end"] - s["start"] for s in wanted)
        for mode in modes:
            run = uuid.uuid4().hex[:8]
            jobs = [
                {"start": s["start"], "end": s["end"], "name": f"segments/enc-{run}-{i}.h264"}
                for i, s in enumerate(wanted)
            ]
            options = {"bitrate": 12_000_000, "latencyMode": mode}
            report = page.evaluate(
                "j => window.__kinetix.exportSegments(j.jobs, j.options)",
                {"jobs": jobs, "options": options},
            )
            size = sum((paths.cache_dir() / j["name"]).stat().st_size for j in jobs)
            for job in jobs:
                (paths.cache_dir() / job["name"]).unlink(missing_ok=True)
            phases = " ".join(f"{k}={v / frames:.2f}" for k, v in report["phases"].items())
            fps = frames / (report["ms"] / 1000)
            print(f"{mode:9s} {fps:6.1f} fps  {size / 1e6:6.1f} MB  ms/frame: {phases}")
        browser.close()


if __name__ == "__main__":
    main()
