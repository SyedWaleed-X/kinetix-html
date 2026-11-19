"""Where a small warm export's time goes (the suite's 1-3 s tests are mostly these).

Run: `uv run python bench/bench_small_export.py`. In one warm session, exports the
new_edit scaffold (300 frames, 1080p) several times at fresh bitrates (every segment
renders) and once unchanged, timing each phase of export.render / export.finish. JSON out.
"""

from __future__ import annotations

import json
import random
import tempfile
import time
from pathlib import Path

from kinetix import api, project, session
from kinetix import export as export_pass


def main() -> None:
    rows: list[dict[str, object]] = []
    with tempfile.TemporaryDirectory() as tmp, session.activated():
        api.new_edit(str(Path(tmp) / "e"))
        edit = project.locate(Path(tmp) / "e")
        out = edit.parent / "out.mp4"
        api.export(str(edit.parent), bitrate_mbps=3.0)  # warm the browser and the tab
        for rate in [4 + random.random() for _ in range(3)] + [3.0]:
            t0 = time.perf_counter()
            done = export_pass.render(edit, out, bitrate=round(rate * 1e6))
            t1 = time.perf_counter()
            made = export_pass.finish(done)
            t2 = time.perf_counter()
            rows.append({"rendered": done.rendered, "render_s": round(t1 - t0, 3),
                         "finish_s": round(t2 - t1, 3), "fps": made.render_fps,
                         "ms_per_frame": made.ms_per_frame})  # fmt: skip
    print(json.dumps(rows, indent=1, default=str))


if __name__ == "__main__":
    main()
