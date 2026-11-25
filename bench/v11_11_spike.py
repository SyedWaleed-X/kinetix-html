"""Spike for V11-11: what a kept Chrome profile and parallel compile buy (F-03, ADR-103).

Run (KINETIX_HOME set to a scratch home whose proxies are warm):
  uv run python bench/v11_11_spike.py <edit> [frames]
Each row is a fresh browser process rendering the same first N frames with today's runtime:
throwaway profile; kept profile run 1..3; the same with everything but the GPU caches deleted
between runs (what ships: no cookies, storage or HTTP cache can leak into a render); and the
same when COMPLETION_STATUS_KHR is polled until a program is done (not cached).
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from kinetix import paths, project
from kinetix.browser import render_args

KEEP = {"GPUCache", "ShaderCache", "GrShaderCache", "GraphiteDawnCache", "DawnGraphiteCache",
        "DawnWebGPUCache"}  # fmt: skip
# Counts and times every program the runtime links (status reads are where it blocks).
HOOK = """(() => {
  const P = WebGL2RenderingContext.prototype;
  const clock = performance.now.bind(performance);
  window.__link = { n: 0, ms: 0, worst: 0, parallel: false };
  for (const name of ['getProgramParameter', 'getShaderParameter']) {
    const real = P[name];
    P[name] = function (...a) {
      const t = clock(); const r = real.apply(this, a); const d = clock() - t;
      window.__link.ms += d; window.__link.worst = Math.max(window.__link.worst, d);
      if (name === 'getProgramParameter') window.__link.n++;
      return r;
    };
  }
})();"""


POLL = (
    HOOK
    + """(() => {
  const P = WebGL2RenderingContext.prototype, link = P.linkProgram, read = P.getProgramParameter;
  P.linkProgram = function (p) {
    this.getExtension('KHR_parallel_shader_compile');
    link.call(this, p);
    while (!read.call(this, p, 0x91B1) && !this.isContextLost());
  };
})();"""
)


def prune(profile: Path) -> None:
    for item in list(profile.iterdir()):
        if item.name in KEEP:
            continue
        if item.name == "Default" and item.is_dir():
            for sub in list(item.iterdir()):
                if sub.name not in KEEP:
                    shutil.rmtree(sub) if sub.is_dir() else sub.unlink()
            continue
        shutil.rmtree(item) if item.is_dir() else item.unlink()


def size(profile: Path) -> str:
    total = {k: sum(f.stat().st_size for d in profile.rglob(k) for f in d.rglob("*") if f.is_file())
             for k in KEEP}  # fmt: skip
    return " ".join(f"{k}={v / 1e6:.1f}MB" for k, v in total.items() if v)


def run(edit: Path, frames: int, profile: Path | None, hook: str = HOOK) -> str:
    with project.hosted(edit, sink=paths.cache_dir()) as server, sync_playwright() as pw:
        t0 = time.perf_counter()
        args = render_args()
        if profile is None:
            browser = pw.chromium.launch(channel="chrome", headless=True, args=args)
            page, close = browser.new_page(), browser.close
        else:
            context = pw.chromium.launch_persistent_context(
                str(profile), channel="chrome", headless=True, args=args)  # fmt: skip
            page, close = context.new_page(), context.close
        page.add_init_script(hook)
        up = time.perf_counter()
        page.goto(project.page_url(server, edit))
        page.evaluate("async () => { await window.__kinetix.ready; }")
        ready = time.perf_counter()
        got = page.evaluate(
            "async (n) => { const r = await window.__kinetix.exportSegments([{start: 0, end: n,"
            " name: 'segments/spike.h264'}], {bitrate: 16e6, stallMs: 180000});"
            " return { ms: r.ms, phases: r.phases, link: window.__link }; }",
            frames,
        )
        done = time.perf_counter()
        close()
        shut = time.perf_counter()
    link = got["link"]
    return (
        f"launch {up - t0:4.1f}  load {ready - up:4.1f}  render {got['ms'] / 1000:5.1f} s "
        f"(link {link['ms'] / 1000:5.1f} s over {link['n']} programs, worst "
        f"{link['worst']:.0f} ms, "
        f"draw {got['phases']['draw'] / 1000:.1f} wait {got['phases']['wait'] / 1000:.1f}) "
        f"close {shut - done:.1f}  total {shut - t0:5.1f} s"
    )


def main() -> None:
    edit = project.locate(Path(sys.argv[1]))
    frames = int(sys.argv[2]) if len(sys.argv) > 2 else 150
    (paths.cache_dir() / "segments").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=paths.project_root()) as tmp:
        print("throwaway      ", run(edit, frames, None), flush=True)
        kept = Path(tmp) / "kept"
        for i in range(2):
            print(f"kept       #{i} ", run(edit, frames, kept), size(kept), flush=True)
        prune(kept)
        print("kept, pruned   ", run(edit, frames, kept), size(kept), flush=True)
        polled = Path(tmp) / "polled"
        for i in range(2):
            print(f"polled     #{i} ", run(edit, frames, polled, POLL), size(polled), flush=True)


if __name__ == "__main__":
    main()
