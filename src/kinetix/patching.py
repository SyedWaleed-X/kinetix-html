"""Changing an edit's data instead of its files: `patch` it, step back with `undo`, or compare
values side by side (`variants`) before choosing one."""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

from kinetix import cache, export, project, reframe, sheet, timeline
from kinetix.errors import KinetixError
from kinetix.inventory import timeline_beats
from kinetix.timeline import DATA_FILE

PATCH_PATHS = 40  # paths listed in a patch reply; `ops` counts them all


MAX_VARIANTS = 4


@dataclass(frozen=True, slots=True)
class Patched:
    file: str  # the data file that changed
    rev: int  # the edit's log revision after this patch: pass it as base_rev next time
    ops: int  # concrete ops applied (a [selector] op counts once per item it selected)
    paths: list[str]  # the JSON pointers they touched, in order (first 40)
    before: str  # content keys: `undo` returns to `before`
    after: str
    changed: bool  # False: the ops left the data as it was (nothing logged)
    seconds: float


def _data_file(edit: str, file: str) -> Path:
    source = project.locate(Path(edit))
    target = (source.parent / file).resolve()
    if source.parent not in target.parents:
        raise KinetixError(f"{file} is outside the edit folder", fix="a path relative to edit.html")
    return target


def patch(
    edit: str, ops: str, file: str = DATA_FILE, author: str = "agent", base_rev: int = -1
) -> Patched:
    """See `api.patch`."""
    started = time.perf_counter()
    target = _data_file(edit, file)
    # One lock from the read to the write: selectors and crops are expanded against the
    # data the change lands on, never a copy another writer has moved since (F-10).
    with timeline.locked(target.parent):
        timeline.recover(target)
        doc, _ = timeline.read(target)
        concrete = timeline.expand(
            doc, timeline.parse_ops(ops), lambda: timeline_beats(doc, target)
        )
        if file == DATA_FILE:
            concrete += reframe.recrop_ops(target.parent, doc, concrete)
            if timeline.uses_ids(doc):  # a cut a patch adds gets its id in the same change
                concrete += timeline.cut_id_ops(timeline.apply(doc, concrete))
        done = timeline.append(target, concrete, author=author, base_rev=base_rev)
    return Patched(
        file=str(target),
        rev=done.rev,
        ops=len(concrete),
        paths=[str(op.get("path")) for op in concrete[:PATCH_PATHS]],
        before=done.before,
        after=done.after,
        changed=done.changed,
        seconds=round(time.perf_counter() - started, 4),
    )


@dataclass(frozen=True, slots=True)
class Undone:
    file: str
    done: bool  # False: nothing to undo (or redo)
    restored: str  # content key now in the file
    previous: str  # content key it had ("" when nothing was done)
    rev: int  # the log's revision now


def undo(edit: str, file: str = DATA_FILE, redo: bool = False, author: str = "agent") -> Undone:
    """See `api.undo`."""
    target = _data_file(edit, file)
    moved = timeline.step_back(target, redo=redo, author=author)
    if moved is None:
        _, text = timeline.read(target)
        rev = timeline.head_rev(target.parent)
        return Undone(str(target), False, timeline.digest(text), "", rev)
    return Undone(str(target), True, moved.after, moved.before, moved.rev)


@dataclass(frozen=True, slots=True)
class Variants:
    sheet: str  # PNG: one row per value (labelled), one column per frame
    values: list[str]  # as JSON, in row order
    frames: list[int]
    seconds: float


def _variant_page(source: Path, file: str, data_path: str) -> str:
    """edit.html with every reference to the data file pointed at a variant of it."""
    html_text = source.read_text(encoding="utf-8")
    name = re.escape(file)
    swapped, count = re.subn(rf"(?<![\w./-]){name}(?![\w])", data_path, html_text)
    if not count:
        raise KinetixError(
            f"{source.name} never reads {file}, so its variants would all look the same",
            fix=f'load it: <script src="/__kinetix/json?src={file}&as=TIMELINE"></script>',
        )
    return swapped


def variants(edit: str, path: str, values: str, frames: str, file: str = DATA_FILE) -> Variants:
    """See `api.variants`: one hidden page per value, deleted after."""
    started = time.perf_counter()
    source = project.locate(Path(edit))
    target = _data_file(edit, file)
    try:
        chosen_values = json.loads(values)
    except json.JSONDecodeError as exc:
        raise KinetixError(f"values is not JSON: {exc}", fix='e.g. "[0.02, 0.06, 0.12]"') from exc
    if not isinstance(chosen_values, list):
        raise KinetixError("values must be a JSON list", fix='e.g. "[0.02, 0.06, 0.12]"')
    if not 1 <= len(chosen_values) <= MAX_VARIANTS:
        raise KinetixError(
            f"{len(chosen_values)} values: 1-{MAX_VARIANTS} side by side read best",
            fix="split them over two calls",
        )
    doc, _ = timeline.read(target)
    hidden = source.parent / timeline.HIDDEN / "variants"
    hidden.mkdir(parents=True, exist_ok=True)
    pages: list[Path] = []
    try:
        for value in chosen_values:
            text = timeline.dumps(
                timeline.apply(doc, [{"op": "replace", "path": path, "value": value}])
            )
            key = timeline.digest(text)
            (hidden / f"{key}.json").write_bytes(text.encode("utf-8"))
            relative = f"{timeline.HIDDEN}/variants/{key}.json"
            # A sibling of edit.html, so its relative media paths still resolve.
            page = source.parent / f"{timeline.HIDDEN}-variant-{key}.html"
            page.write_bytes(_variant_page(source, file, relative).encode("utf-8"))
            pages.append(page)
        count = len(sheet.parse_frames(frames, 1 << 30))
        if count * len(pages) > sheet.MAX_TILES:
            raise KinetixError(
                f"{len(pages)} values x {count} frames > {sheet.MAX_TILES} tiles",
                fix="fewer frames per variant",
            )
        # Tiles as wide as the sheet allows (texture, grain and type need pixels).
        width = sheet.fit(count, widest=800)
        tiles, chosen, rate = export.render_rows(pages, frames, width)
    finally:
        for page in pages:
            page.unlink(missing_ok=True)
    shown = [json.dumps(v) for v in chosen_values]
    labels = [f"{v[:24]}  {f}  {f / rate:.2f}s" for v in shown for f in chosen]
    # Keyed by the pictures themselves: everything that can change one is in it (F-43: the same
    # values in a changed edit.html came back as the old sheet).
    shot = hashlib.sha256(tiles.tobytes()).hexdigest()
    key = cache.key_of("variants", [p.name for p in pages], chosen, shot)
    grid = sheet.build(
        key, chosen * len(pages), labels, lambda _w: tiles, columns=len(chosen), widest=width
    )
    return Variants(
        sheet=str(grid),
        values=shown,
        frames=chosen,
        seconds=round(time.perf_counter() - started, 3),
    )
