"""V11-14 known answer at full size: kill a patching process 200 times (TerminateProcess /
SIGKILL), mid-patch, and check after every kill that timeline.json is readable and, once
recovered, holds exactly the log's patches in order.

Run: `uv run python bench/v11_14_chaos.py <scratch folder> [kills]` (default 200)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
from kinetix import timeline
from test_one_writer import _folder, chaos  # ty: ignore[import-not-found] - tests/ is on sys.path above

if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    kills = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    started = time.perf_counter()
    chaos(_folder(folder, {"items": []}), kills)
    patches = sum(e.kind == "patch" for e in timeline.log(folder))
    print(f"{kills} kills: always readable, file == log ({patches} patches), "
          f"{time.perf_counter() - started:.1f} s")  # fmt: skip
