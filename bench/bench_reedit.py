"""Re-edit latency: one small change, re-exported, cold vs in a warm session.

Run: `uv run python bench/bench_reedit.py <edit folder> [segment seconds ...]`.

Each trial rewrites a value the edit uses only near its end (a fresh value every time, so
the dirty segment is never already cached), then exports. "cold" is a one-shot browser,
as the CLI does; "warm" reuses one `session.Session`, as `kinetix mcp` / `kinetix watch` do.
Python start-up is excluded from both. Also reports what each segment length costs in
file size (more segments = more IDR frames).
"""

from __future__ import annotations

import json
import re
import statistics
import sys
import time
from pathlib import Path

from kinetix import export, project, session

TRIALS = 4
# The wolf example's credit fade-out keyframe: only affects its last two seconds.
PATTERN = re.compile(r"\[2\d\d, 1\], \[264, 0, 'inCubic'\]")


def trial(edit: Path, value: int) -> export.Export:
    text = edit.read_text(encoding="utf-8")
    if not PATTERN.search(text):
        raise SystemExit("edit does not contain the expected keyframe pattern")
    edit.write_text(PATTERN.sub(f"[{value}, 1], [264, 0, 'inCubic']", text, count=1), "utf-8")
    try:
        return export.export(edit, edit.parent / "out.mp4")
    finally:
        edit.write_text(text, encoding="utf-8")


def main() -> None:
    edit = project.locate(Path(sys.argv[1]))
    lengths = [float(x) for x in sys.argv[2:]] or [export.SEGMENT_SECONDS]
    report: dict[str, object] = {}
    value = 200 + int(time.time()) % 30  # never reuse a value a previous run cached
    for seconds in lengths:
        export.SEGMENT_SECONDS = seconds
        row: dict[str, object] = {}
        cold = []
        for _ in range(TRIALS):
            value += 1
            cold.append(trial(edit, value))
        row["cold_s"] = round(statistics.median(r.seconds for r in cold), 3)
        with session.activated():
            warm = []
            for _ in range(TRIALS + 1):
                value += 1
                warm.append(trial(edit, value))
            warm = warm[1:]  # the first call starts the session's browser
        row["warm_s"] = round(statistics.median(r.seconds for r in warm), 3)
        row["segments_rendered"] = warm[-1].segments_rendered
        row["segments"] = warm[-1].segments
        row["mp4_mb"] = round(Path(warm[-1].path).stat().st_size / 1e6, 2)
        report[f"segment_{seconds:g}s"] = row
        print(seconds, row, file=sys.stderr, flush=True)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
