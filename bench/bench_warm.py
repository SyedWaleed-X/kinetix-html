"""Warm-browser spike: what does reusing a running Chrome save per export?

Run: `uv run python bench/bench_warm.py <edit folder>`. Prints one JSON object.

  cold        launch Chrome -> open edit -> ready -> plan (what every export does today)
  warm_attach attach to an already-running headless Chrome over its debugging port ->
              new tab -> open edit -> ready -> plan (what a separate CLI process could do)
Each row is the median of 3 runs, measured inside one Python process so interpreter and
import start-up are excluded (they are the same for both).
"""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from kinetix import project
from kinetix.browser import RENDER_ARGS, chromium_page

PLAN = """async () => {
  await window.__kinetix.ready;
  return window.__kinetix.plan(120).segments.length;
}"""


def chrome_executable() -> str:
    roots = [os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    for root in roots:
        candidate = Path(root) / "Google" / "Chrome" / "Application" / "chrome.exe"
        if root and candidate.is_file():
            return str(candidate)
    raise SystemExit("Chrome not found")


def main() -> None:
    edit = project.locate(Path(sys.argv[1]))
    report: dict[str, object] = {}
    with project.hosted(edit) as server:
        url = project.page_url(server, edit)

        cold: list[float] = []
        for _ in range(3):
            started = time.perf_counter()
            with chromium_page(url, width=1280, height=720) as (page, _):
                page.evaluate(PLAN)
            cold.append(time.perf_counter() - started)
        report["cold_s"] = round(statistics.median(cold), 3)

        with tempfile.TemporaryDirectory() as profile:
            started = time.perf_counter()
            chrome = subprocess.Popen(
                [
                    chrome_executable(),
                    "--headless=new",
                    "--remote-debugging-port=0",
                    f"--user-data-dir={profile}",
                    *RENDER_ARGS,
                    "about:blank",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            port_file = Path(profile) / "DevToolsActivePort"
            while not port_file.is_file() or not port_file.read_text().strip():
                time.sleep(0.02)
            port = int(port_file.read_text().split()[0])
            report["daemon_start_s"] = round(time.perf_counter() - started, 3)
            try:
                warm: list[float] = []
                for _ in range(3):
                    started = time.perf_counter()
                    with sync_playwright() as pw:
                        browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                        context = browser.contexts[0]
                        page = context.new_page()
                        page.goto(url)
                        page.evaluate(PLAN)
                        page.close()
                    warm.append(time.perf_counter() - started)
                report["warm_attach_s"] = round(statistics.median(warm), 3)
                report["warm_runs_s"] = [round(w, 3) for w in warm]
            finally:
                chrome.terminate()
                chrome.wait(timeout=10)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
