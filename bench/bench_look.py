"""What one warm look at an edit costs (`render_frames` of one frame), phase by phase.

Run: `uv run python bench/bench_look.py`. In one warm session (browser already up):
  - same: the same edit looked at again (its tab is open): navigate + ready + PNG;
  - fresh: a new edit folder each time (what an agent's new draft, and every test, pays):
    a new tab and loopback server first.
JSON out (milliseconds).
"""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

from kinetix import api, session


def timed(folder: Path, frame: int) -> float:
    t0 = time.perf_counter()
    api.render_frames(str(folder), str(frame))
    return round((time.perf_counter() - t0) * 1e3, 1)


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp, session.activated():
        root = Path(tmp)
        api.new_edit(str(root / "warm"))
        timed(root / "warm", 25)  # browser up
        same = [timed(root / "warm", f) for f in (25, 40, 60, 80)]
        fresh = []
        for n in range(6):
            api.new_edit(str(root / f"e{n}"))
            fresh.append(timed(root / f"e{n}", 25))
    print(json.dumps({"same": same, "fresh": fresh}, indent=1))


if __name__ == "__main__":
    main()
