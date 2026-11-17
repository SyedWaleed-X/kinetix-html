"""The data loop end to end, warm: draft -> review -> patch -> review -> undo -> variants.

Run: `uv run python bench/bench_patch.py <clips folder> <new edit folder>`
(e.g. examples/montage/clips bench/media/patch-a2; the edit folder must not exist).
Prints each step's wall time and what it reported.
"""

from __future__ import annotations

import json
import sys
import time

from kinetix import api, session


def timed(label: str, fn, *args, **kwargs):  # noqa: ANN001, ANN002, ANN003, ANN201
    t = time.perf_counter()
    value = fn(*args, **kwargs)
    print(f"{label:<28} {time.perf_counter() - t:6.2f} s", flush=True)
    return value


def main() -> None:
    clips, edit = sys.argv[1], sys.argv[2]
    with session.activated():
        timed("draft", api.draft, clips, out=edit)
        first = timed("review (cold export)", api.review, edit)
        print(f"  score {first.score}", flush=True)
        title = json.dumps([{"op": "replace", "path": "/title", "value": "MOVES"}])
        done = timed("patch title", api.patch, edit, title)
        print(f"  {done.paths} changed={done.changed}", flush=True)
        second = timed("review after patch", api.review, edit)
        print(f"  changed_s {second.changed_s} score {second.score}", flush=True)
        timed("undo", api.undo, edit)
        back = timed("review after undo", api.review, edit)
        print(f"  changed_s {back.changed_s} (segments come back from cache)", flush=True)
        timed("redo", api.undo, edit, redo=True)
        grid = timed("variants /look/grain x3", api.variants, edit, "/look/grain",
                     "[0.0, 0.04, 0.16]", "100,400")  # fmt: skip
        print(f"  {grid.sheet}", flush=True)


if __name__ == "__main__":
    main()
