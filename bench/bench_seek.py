"""A3: what a proxy format costs the page: random seeks (scrubbing) and in-order renders.

Run: `uv run python bench/bench_seek.py <video> [edit folder]` (a scratch edit is written
into the folder, default bench/media/seek). Warm session; the proxy is built first.

Reports ms per random seek (200 frames, fixed seed: the scrub case), ms per in-order frame
(600 frames: the export/playback case) and the proxy's size.
"""

from __future__ import annotations

import json
import os
import random
import shutil
import sys
import time
from pathlib import Path

from kinetix import export, project, session

PAGE = """<!doctype html><meta charset="utf-8">
<script src="/kinetix.js"></script>
<script>
  const k = Kinetix.edit({ size: [1920, 1080], fps: FPS, frames: FRAMES });
  const clip = k.video('SRC');
  k.scene('a', 0, FRAMES, (s) => s.draw(clip, { start: 0 }));
</script>"""

# Timed from Python: inside the page performance.now() is the runtime's VIRTUAL clock (it
# owns time), so it reports video time, not wall time.
SEEK = """async (frames) => { for (const f of frames) await window.__kinetix.seekFrame(f); }"""


def main() -> None:
    video = Path(sys.argv[1]).resolve()
    folder = Path(sys.argv[2] if len(sys.argv) > 2 else "bench/media/seek").resolve()
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    from kinetix.media import probe

    info = probe(video)
    if info.video is None:
        raise SystemExit("not a video")
    frames = min(info.video.frames, 3000)
    src = Path(os.path.relpath(video, folder)).as_posix()
    page = PAGE.replace("SRC", src).replace("FRAMES", str(frames))
    page = page.replace("FPS", f"{info.video.fps_num / info.video.fps_den:.6f}")
    (folder / "edit.html").write_text(page, encoding="utf-8")
    edit = project.locate(folder)
    rng = random.Random(7)
    scrub = [rng.randrange(frames) for _ in range(200)]
    scrub = sorted(scrub[:100]) + scrub[100:]  # half forward jumps, half anywhere
    ordered = list(range(min(600, frames)))

    def measure() -> dict[str, float]:
        out = {}
        for name, seq in (("ordered", ordered), ("random", scrub)):
            # Random seeks go backwards: rAF-free edit, so seekFrame allows it.
            with export.opened(edit) as (pg, _, _):
                pg.evaluate(SEEK, seq[:5])  # first decode + texture setup, not the format
                t = time.perf_counter()
                pg.evaluate(SEEK, seq)
                ms = (time.perf_counter() - t) * 1000
            out[f"{name}_ms_per_frame"] = round(ms / len(seq), 2)
        return out

    with session.activated() as warm:
        t = time.perf_counter()
        manifest = project.asset_manifest(video, 1080)
        print(f"proxy ready in {time.perf_counter() - t:.1f} s", flush=True)
        runs = [warm.run(measure) for _ in range(3)]
    best = {k: min(r[k] for r in runs) for k in runs[0]}
    size, count = int(str(manifest["size"])), len(str(manifest["offsets"]).split(","))
    rate = info.video.fps_num / info.video.fps_den
    seconds = frames / rate
    best |= {"proxy_mbit_s": round(size * 8 / (count / rate) / 1e6, 1)}
    print(json.dumps(best | {"seconds_of_video": round(seconds, 1)}), flush=True)


if __name__ == "__main__":
    main()
