"""Where a draft's time goes, pass by pass (A9).

Run: `uv run python bench/bench_draft.py <clips folder> <scratch dir>`
Copies the clips with a fresh metadata tag (new content hashes: nothing cached), then
drafts three times: fully cold (ingest included); ingest warm but the draft's own passes
cold (a second tagged copy, ingested first: whisper, faces, flow and palette see new
content); and everything warm. Prints each wrapped pass's summed wall time (passes that
overlap in threads each report their own wall time, so the sum can exceed the total).
"""

from __future__ import annotations

import shutil
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from kinetix import api, director, draft, ears, flow, inventory, media, proc, session, vendor

SPENT: dict[str, float] = defaultdict(float)


def wrap(owner: Any, name: str, label: str) -> None:  # noqa: ANN401
    original: Callable[..., Any] = getattr(owner, name)

    def timed(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        t = time.perf_counter()
        try:
            return original(*args)
        finally:
            SPENT[label] += time.perf_counter() - t

    setattr(owner, name, timed)


def fresh_copy(clips: Path, out: Path, tag: str) -> None:
    out.mkdir(parents=True)
    ffmpeg = proc.require("ffmpeg", fix="install ffmpeg")
    for file in sorted(clips.iterdir()):
        if file.suffix.lower() in inventory.VIDEO_SUFFIXES | inventory.AUDIO_SUFFIXES:
            proc.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(file),
                      "-map", "0", "-c", "copy", "-metadata", f"comment={tag}",
                      str(out / file.name)])  # fmt: skip


def report(title: str, total: float) -> None:
    print(f"\n{title}: {total:.2f} s")
    for label, seconds in sorted(SPENT.items(), key=lambda kv: -kv[1]):
        print(f"  {label:<22} {seconds:6.2f} s")
    SPENT.clear()


def main() -> None:
    clips, scratch = Path(sys.argv[1]), Path(sys.argv[2])
    shutil.rmtree(scratch, ignore_errors=True)
    stamp = str(time.time_ns())
    wrap(inventory, "ingest", "ingest")
    wrap(draft, "_voice", "voice (whisper)")
    wrap(draft, "_faces_under_title", "faces under title")
    wrap(draft, "_draft_flows", "flow (+copy)")
    wrap(flow, "flow_ranges", "flow")
    wrap(draft, "palette", "palette")
    wrap(vendor, "ensure_assets", "ensure_assets")
    wrap(director, "plan", "plan")
    wrap(media, "probe", "probe (inside others)")
    with session.activated():
        cold = scratch / "cold"
        fresh_copy(clips, cold / "clips", f"cold-{stamp}")
        t = time.perf_counter()
        api.draft(str(cold / "clips"))
        report("draft, everything cold", time.perf_counter() - t)

        warm = scratch / "warm"
        fresh_copy(clips, warm / "clips", f"warm-{stamp}")
        inventory.ingest(str(warm / "clips"))
        SPENT.clear()
        t = time.perf_counter()
        api.draft(str(warm / "clips"))
        report("draft, ingest warm, passes cold", time.perf_counter() - t)

        t = time.perf_counter()
        api.draft(str(warm / "clips"), out=str(warm / "again"))
        report("draft, all warm", time.perf_counter() - t)
    print(f"\nwhisper on GPU: {not ears.whisper_off_gpu()}")


if __name__ == "__main__":
    main()
