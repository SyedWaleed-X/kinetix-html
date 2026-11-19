"""B4 spike: what an effect stack costs, and that switching it off re-renders nothing.

Run: `uv run python bench/fx_spike.py <draft folder>` (a draft made by `kinetix draft`; it is
copied next to itself as <name>-fx, so its relative clip paths still resolve). Prints JSON.

Rows: the same 60 s draft exported with no stack, one colour effect (kx_contrast) on every
cut, and three effects (zoomblur -> grade -> grain) on every cut; then the stack switched off
(must re-render 0 segments: off effects add no draw commands), then one cut's effect changed
(must re-render only that cut's segments). render_fps counts dirty segments only.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from kinetix import api, director

STACKS: dict[str, list[dict[str, object]]] = {
    "none": [],
    "contrast": [{"fx": "kx_contrast", "on": True, "amount": 0.3}],
    "three": [
        {"fx": "kx_zoomblur", "on": True, "amount": 0.08},
        {"fx": "kx_grade", "on": True, "saturation": 1.2},
        {"fx": "kx_grain", "on": True, "amount": 0.05},
    ],
}


def run(edit: Path) -> dict[str, float | int]:
    done = api.export(str(edit))
    return {"segments_rendered": done.segments_rendered, "render_fps": done.render_fps,
            "seconds": done.seconds}  # fmt: skip


def main() -> None:
    source = Path(sys.argv[1]).resolve()
    work = source.with_name(source.name + "-fx")
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(source, work, ignore=shutil.ignore_patterns(".kinetix", "out.mp4"))
    (work / "edit.html").write_bytes(director.DRAFT_HTML.read_bytes())
    data = work / "timeline.json"
    base = json.loads(data.read_text(encoding="utf-8"))
    rows: dict[str, object] = {}

    def write(stack: list[dict[str, object]]) -> None:
        doc = json.loads(json.dumps(base))
        for cut in doc["cuts"]:
            cut["fx"] = json.loads(json.dumps(stack))
        data.write_bytes(json.dumps(doc, indent=1).encode())

    for name, stack in STACKS.items():
        write(stack)
        rows[name] = run(work)
    off: list[dict[str, object]] = [{**e, "on": False} for e in STACKS["three"]]
    write(off)
    rows["three_off (cached none)"] = run(work)
    write(STACKS["three"])
    doc = json.loads(data.read_text(encoding="utf-8"))
    doc["cuts"][5]["fx"][2]["amount"] = 0.09
    data.write_bytes(json.dumps(doc, indent=1).encode())
    rows["one cut changed"] = run(work)
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
