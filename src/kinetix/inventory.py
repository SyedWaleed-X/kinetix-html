"""`ingest` as the agent sees it: one row per clip, the full summary in a file (V11-08).

The full per-clip summary (`api.ingest`, which `draft` and the Studio read) cost ~600 chars a
clip, half of it two absolute cache paths: a 10-clip folder replied 6.1K, over the 4K reply
budget, and an agent's client cut it, losing clips (KX-COLD-20). Rows name their columns once,
sheets are file names in one folder, and the rows stop at a char budget, so the reply stays
bounded however many clips the folder holds (law 8). Everything else is in `details`.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from kinetix import api, cache

COLUMNS = (
    "name", "kind", "duration_s", "fps", "frames", "size", "shots", "tempo_bpm", "beats",
    "first_beat_s", "beat_period_s", "drops_s", "sheet",
)  # fmt: skip
ROWS_BUDGET = 3_000  # chars of rows; the rest of the reply is ~600 chars of paths and notes

type Cell = str | int | float | list[float] | None


@dataclass(frozen=True, slots=True)
class Inventory:
    folder: str
    details: str  # JSON: every clip in full (shot_starts, impacts, analysis path, ...)
    sheets: str  # the folder holding each row's contact sheet PNG
    columns: tuple[str, ...]
    rows: list[list[Cell]]
    seconds: float
    notes: list[str]


def _row(clip: api.ClipSummary, sheets: Path) -> list[Cell]:
    sheet = Path(clip.sheet) if clip.sheet else None
    shown = "" if sheet is None else sheet.name if sheet.parent == sheets else clip.sheet
    fps = round(clip.fps_num / clip.fps_den, 3) if clip.fps_num else 0
    size = f"{clip.width}x{clip.height}" if clip.width else ""
    return [clip.name, clip.kind, clip.duration_s, fps, clip.frames, size, clip.shot_count,
            clip.tempo_bpm, clip.beat_count, clip.first_beat_s, clip.beat_period_s,
            clip.drops_s, shown]  # fmt: skip


def rows_of(full: api.Ingest) -> Inventory:
    """The reply for a full ingest; writes the details file (cached by its content)."""
    blob = json.dumps(asdict(full), separators=(",", ":"))
    details = cache.entry("ingest", cache.key_of("ingest-details", blob), ".json")
    if not details.is_file():
        with cache.atomic_output(details) as tmp:
            tmp.write_text(blob, encoding="utf-8")
    sheets = cache.folder("sheets")
    rows: list[list[Cell]] = []
    used = 0
    for clip in full.clips:
        row = _row(clip, sheets)
        used += len(json.dumps(row, separators=(",", ":")))
        if used > ROWS_BUDGET:
            break
        rows.append(row)
    notes = list(full.notes)
    if len(rows) < len(full.clips):
        notes.append(f"rows {len(rows)} of {len(full.clips)}: every clip is in `details`")
    return Inventory(full.folder, str(details), str(sheets), COLUMNS, rows, full.seconds, notes)


def ingest(folder: str, words: bool = False) -> Inventory:
    """Start here with a folder of clips: probes, proxies and analyses every video and
    audio file (cached by content). Returns ONE ROW per clip, named by `columns`: duration,
    fps, size, shots, tempo, beats and drops (seconds), and its contact sheet PNG (a file in
    `sheets`: look at it). Shot starts, impacts and the full analysis paths are in the
    `details` JSON. Cost: cold ~1-8 s per short clip (~70 s for 20 minutes), cached ~50 ms.
    `name` is the k.video()/k.audio() path relative to the folder.
    """
    return rows_of(api.ingest(folder, words))
