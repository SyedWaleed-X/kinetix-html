"""Spike: render an edit's segments in N tabs at once instead of one.

    uv run python bench/bench_parallel.py <edit folder> <seconds of the edit> [pages ...]

Every segment is an independent Annex B stream with its own encoder, so tabs can split the
segment list. Each run renders the first <seconds> of the edit into throwaway files and
reports frames/s for each page count. Nothing is written to the export cache.
"""

import os
import sys
import time
import uuid
from pathlib import Path

from playwright.sync_api import sync_playwright

from kinetix import cache, export, paths, project
from kinetix.browser import launch


def main() -> None:
    edit = project.locate(Path(sys.argv[1]))
    seconds = float(sys.argv[2])
    export.SEGMENT_SECONDS = float(os.environ.get("SEGMENT_SECONDS", export.SEGMENT_SECONDS))
    counts = [int(n) for n in sys.argv[3:]] or [1, 2, 3, 4]
    cache.folder("segments")
    with project.hosted(edit, sink=paths.cache_dir()) as server, sync_playwright() as pw:
        browser, _ = launch(pw)
        url = project.page_url(server, edit)
        pages = []
        for _ in range(max(counts)):
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.goto(url)
            info = page.evaluate(export._READY)
            pages.append(page)
        rate = info["fps"][0] / info["fps"][1]
        per = max(1, round(rate * export.SEGMENT_SECONDS))
        segments = pages[0].evaluate("n => window.__kinetix.plan(n)", per)["segments"]
        wanted = [s for s in segments if s["start"] < seconds * rate]
        frames = sum(s["end"] - s["start"] for s in wanted)
        for count in counts:
            run = uuid.uuid4().hex[:8]
            jobs = [
                {"start": s["start"], "end": s["end"], "name": f"segments/bench-{run}-{i}.h264"}
                for i, s in enumerate(wanted)
            ]
            # Contiguous chunks: a tab decodes neighbouring frames, which share proxy blocks.
            chunk = -(-len(jobs) // count)
            started = time.perf_counter()
            for page, i in zip(pages, range(count), strict=False):
                page.evaluate(
                    "j => { window.__run = window.__kinetix.exportSegments(j.jobs, j.options); }",
                    {"jobs": jobs[i * chunk : (i + 1) * chunk], "options": {"bitrate": 12_000_000}},
                )
            for page in pages[:count]:
                page.evaluate("() => window.__run")
            elapsed = time.perf_counter() - started
            for job in jobs:
                (paths.cache_dir() / job["name"]).unlink(missing_ok=True)
            rate = frames / elapsed
            print(f"{count} page(s): {rate:6.1f} fps  ({frames} frames, {elapsed:.1f} s)")
        browser.close()


if __name__ == "__main__":
    main()
