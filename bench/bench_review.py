"""The look-and-fix loop: `review` after one small change, warm (PLAN A1 budget < 3 s).

Run: `uv run python bench/bench_review.py bench/media/review5`
(review5 = the 20-minute bench edit cut to 5 minutes: FRAMES = 9000.)

Each trial rewrites a chapter-card keyframe to a fresh value (so its segments are never
cached), then reviews. Also times `lint_edit` and an unchanged review. Restores the file.
"""

from __future__ import annotations

import re
import statistics
import sys
import time
from pathlib import Path

from kinetix import api, project, session

PATTERN = re.compile(rb"\[2\d\d, 1\], \[240, 0\]")
TRIALS = 6


def timed(label: str, fn, *args):  # noqa: ANN001, ANN002, ANN201
    t = time.perf_counter()
    value = fn(*args)
    print(f"{label:<30} {time.perf_counter() - t:6.2f} s", flush=True)
    return value


def main() -> None:
    edit = project.locate(Path(sys.argv[1]))
    original = edit.read_bytes()
    if not PATTERN.search(original):
        raise SystemExit("edit does not contain the chapter keyframe [2xx, 1], [240, 0]")
    # 200-235: a hold past 239 never shows (the card is drawn below local frame 240).
    value = 200 + int(time.time()) % 30
    try:
        with session.activated():
            timed("review (seed)", api.review, str(edit))
            timed("review unchanged", api.review, str(edit))
            timed("lint unchanged", api.lint_edit, str(edit))
            times = []
            for _ in range(TRIALS):
                value += 1
                edit.write_bytes(PATTERN.sub(f"[{value}, 1], [240, 0]".encode(), original, 1))
                started = time.perf_counter()
                result = timed(f"review after change ({value})", api.review, str(edit))
                times.append(time.perf_counter() - started)
                print(f"  changed_s {result.changed_s[:4]}  score {result.score}", flush=True)
            print(f"median one-change review: {statistics.median(times):.2f} s", flush=True)
    finally:
        edit.write_bytes(original)


if __name__ == "__main__":
    main()
