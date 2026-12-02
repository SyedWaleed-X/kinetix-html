"""Spike for V11-12: the price of recording (path -> sha256) of every byte a page load fetched.

Run (KINETIX_HOME = a scratch home): uv run python bench/v11_12_spike.py <edit folder> ...
Per edit, on a fresh tab after one warm-up load: what the load fetched by Sec-Fetch-Dest, what
hashing it costs (proxy ranges excluded: a clip is named by its content key already), the plan's
cost, how many segments draw a canvas, and whether cold and warm plans agree.
"""

from __future__ import annotations

import hashlib
import sys
import time
from collections import Counter
from collections.abc import Mapping
from http import HTTPStatus
from pathlib import Path

from kinetix import export, project, serve, session

seen: dict[str, tuple[str, int, float, Path | None]] = {}
real_head, real_file = serve._Handler._head, serve._Handler._send_file


def send_file(
    self: serve._Handler, file: Path, *, send_body: bool, data: bytes | None = None
) -> None:
    dest = self.headers.get("Sec-Fetch-Dest", "?")
    if not self.path.startswith("/__assets") and self.path not in seen:
        t = time.perf_counter()
        hashlib.sha256(file.read_bytes()).hexdigest()
        seen[self.path] = (dest, file.stat().st_size, time.perf_counter() - t, file)
    real_file(self, file, send_body=send_body, data=data)


def head(
    self: serve._Handler,
    status: HTTPStatus,
    ctype: str,
    length: int | None,
    extra: Mapping[str, str],
) -> None:
    if not self.path.startswith("/__assets") and self.path not in seen:
        seen[self.path] = (self.headers.get("Sec-Fetch-Dest", "?"), length or 0, 0.0, None)
    real_head(self, status, ctype, length, extra)


serve._Handler._send_file = send_file  # type: ignore[method-assign]
serve._Handler._head = head  # type: ignore[method-assign]
COUNT = """n => { const p = window.__kinetix.plan(n); return p.segments.map(s => s.hash); }"""

with session.activated() as live:
    for name in sys.argv[1:]:
        edit = project.locate(Path(name))

        def look(edit: Path = edit) -> None:
            with export.opened(edit):
                pass
            seen.clear()
            t = time.perf_counter()
            with export.opened(edit) as (page, _, info):
                loaded = time.perf_counter() - t
                n = round(info["fps"][0] / info["fps"][1])
                times, plans = [], []
                for _ in range(3):
                    t = time.perf_counter()
                    plans.append(page.evaluate(COUNT, n))
                    times.append(round(time.perf_counter() - t, 3))
                kinds = page.evaluate("n => window.__kinetix.plan(n).segments", n)
            drawn = {k: sum(s[k] for s in kinds) for k in ("html", "code", "all")}
            differ = [i for i, (a, b) in enumerate(zip(plans[0], plans[1], strict=True)) if a != b]
            by = Counter[str]()
            size = Counter[str]()
            for dest, length, _, file in seen.values():
                by[dest + ("" if file else " (made)")] += 1
                size[dest + ("" if file else " (made)")] += length
            cost = sum(c for _, _, c, _ in seen.values())
            t = time.perf_counter()
            project.fingerprint(edit)
            stat_cost = time.perf_counter() - t
            print(f"== {edit.parent.name}: load {loaded:.2f} s, {info['frames']} frames")
            for k in by:
                print(f"   {k:20} {by[k]:3} files {size[k] / 1e6:8.2f} MB")
            print(f"   hashing {1000 * cost:.1f} ms; fingerprint (stat) {1000 * stat_cost:.1f} ms")
            print(f"   plan cold/warm/warm {times} s; segments {len(kinds)} {drawn},"
                  f" cold != warm at {differ}", flush=True)  # fmt: skip

        live.run(look)
