"""Spike for A1 `review`: where does a one-change look-and-judge cost go on a 5-min edit?

Run: `uv run python bench/review_spike.py bench/media/review5`

Warm session throughout. Measures, after one small change (a fresh value each run):
export (dirty segments), analyze(export) (eyes + ears on the new MP4), lint type samples,
and three ways to get N review frames: savePng per frame, one page call returning small
JPEGs, and ffmpeg seeking the export.
"""

from __future__ import annotations

import base64
import re
import sys
import time
from pathlib import Path

from kinetix import api, export, project, session, sheet
from kinetix.media import probe

PATTERN = re.compile(r"\[220, 1\], \[240, 0\]")
FRAMES = [10, 400, 1200, 2000, 2900, 3600, 3700, 4500, 5400, 6300, 7200, 7300, 8000, 8600,
          8900, 8999]  # fmt: skip

GRAB = """async (job) => {
  const out = [];
  const k = window.__kinetix;
  const canvas = document.querySelector('canvas');
  for (const f of job.frames) {
    await k.seekFrame(f);
    const size = { resizeWidth: job.w, resizeHeight: job.h, resizeQuality: 'medium' };
    const bitmap = await createImageBitmap(canvas, size);
    const small = new OffscreenCanvas(job.w, job.h);
    small.getContext('2d').drawImage(bitmap, 0, 0);
    const blob = await small.convertToBlob({ type: 'image/jpeg', quality: 0.85 });
    const bytes = new Uint8Array(await blob.arrayBuffer());
    let s = '';
    for (let i = 0; i < bytes.length; i += 0x8000) {
      s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    }
    out.push(btoa(s));
  }
  return out;
}"""


def timed(label: str, fn, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003, ANN201
    t = time.perf_counter()
    value = fn(*args, **kwargs)
    print(f"{label:<34} {time.perf_counter() - t:7.2f} s")
    return value


def grab(edit: Path) -> list[bytes]:
    with export.opened(edit) as (page, _, _info):
        t = time.perf_counter()
        out = page.evaluate(GRAB, {"frames": FRAMES, "w": 480, "h": 270})
        print(f"  (in-page render+jpeg of {len(FRAMES)}: {time.perf_counter() - t:.2f} s)")
    return [base64.b64decode(s) for s in out]


def main() -> None:
    edit = project.locate(Path(sys.argv[1]))
    text = edit.read_text(encoding="utf-8")
    value = 200 + int(time.time()) % 19
    with session.activated() as warm:
        timed("export (seed / warm-up)", api.export, str(edit))
        timed("lint (seed)", api.lint_edit, str(edit))
        timed("lint unchanged", api.lint_edit, str(edit))
        edit.write_text(PATTERN.sub(f"[{value}, 1], [240, 0]", text, count=1), "utf-8")
        try:
            made = timed("export after one change", api.export, str(edit))
            print(f"  segments rendered {made.segments_rendered}/{made.segments}")
            timed("analyze(export)", api.analyze, made.path)
            # (type samples were timed here: 2.44 s; now cached per segment, see bench_review.py)
            timed("lint after change (all cached)", api.lint_edit, str(edit))
            for _ in range(2):
                each = lambda: [api.render_frame(str(edit), f) for f in FRAMES]  # noqa: E731
                timed(f"savePng x{len(FRAMES)}", each)
                jpegs = timed(f"one page call x{len(FRAMES)}", warm.run, grab, edit)
            print(f"  jpeg bytes {sum(map(len, jpegs)) // 1024} KB")
            video = probe(Path(made.path)).video
            if video is None:
                raise SystemExit("the export has no video stream")
            timed(
                f"seek export x{len(FRAMES)}",
                sheet.seek_tiles,
                Path(made.path),
                video.fps,
                (video.width, video.height),
                FRAMES,
                480,
            )
        finally:
            edit.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
