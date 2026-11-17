"""Edit data and the ops that change it: JSON Patch (RFC 6902 subset) with undo history.

An edit stays code, but its *data* (cut list, speed stops, title, look values) lives in a
JSON file next to edit.html (`timeline.json` for drafts), loaded by the page through
`/__kinetix/json`. Agents and the Studio change that data with the same small ops instead
of rewriting files: `{"op": "replace", "path": "/cuts/7/speed/0/1", "value": 0.3}`.

Ops: add, remove, replace, test (RFC 6902: `test` makes a patch fail when the data is not
what the writer saw, so two writers never silently overwrite each other). A replace must
keep the JSON type of what it replaces (a number stays a number; null <-> number is
allowed for optional values), which catches "0.3" strings and paths that point at the
wrong thing. A patch applies all ops or none.

History: every patch stores the file's content before and after, content-addressed, in
`<edit>/.kinetix/history/`, and appends one line to `log.jsonl` there. Undo restores the
`before` of the latest patch whose `after` is the current content; redo reverses the latest
undo. `.kinetix/` is not part of the render fingerprint: history never dirties an export.
"""

from __future__ import annotations

import copy
import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kinetix.errors import KinetixError

HIDDEN = ".kinetix"  # per-edit state that never affects pixels (history, variant pages)
OPS = ("add", "remove", "replace", "test")
FIX = 'ops are a JSON list like [{"op": "replace", "path": "/cuts/0/at", "value": 1.5}]'

Json = Any  # a parsed JSON value: what json.loads returns (the honest type for user data)


def tokens(pointer: str) -> list[str]:
    """RFC 6901: "/cuts/0/at" -> ["cuts", "0", "at"]; "~1" is "/", "~0" is "~"."""
    if pointer == "":
        return []
    if not pointer.startswith("/"):
        raise KinetixError(f"path {pointer!r} must start with /", fix=FIX)
    return [t.replace("~1", "/").replace("~0", "~") for t in pointer[1:].split("/")]


def _index(container: list[Json], part: str, pointer: str, *, append: bool) -> int:
    if append and part == "-":
        return len(container)
    if not part.isdigit() or (len(part) > 1 and part[0] == "0"):
        raise KinetixError(f"{pointer}: {part!r} is not an array index", fix=FIX)
    i = int(part)
    if i > len(container) or (i == len(container) and not append):
        raise KinetixError(
            f"{pointer}: index {i} is past the end (length {len(container)})",
            fix="use an index in range, or '-' to append",
        )
    return i


def _parent(doc: Json, pointer: str) -> tuple[Json, str]:
    """The container holding the pointer's last token, and that token."""
    parts = tokens(pointer)
    if not parts:
        raise KinetixError("the whole document cannot be the target", fix=FIX)
    node = doc
    walked = ""
    for token in parts[:-1]:
        walked += "/" + token
        if isinstance(node, list):
            node = node[_index(node, token, walked, append=False)]
        elif isinstance(node, dict) and token in node:
            node = node[token]
        else:
            raise KinetixError(f"{walked} does not exist", fix=_keys_hint(node))
    if not isinstance(node, list | dict):
        raise KinetixError(f"{walked or '/'} is a value, not an object or array", fix=FIX)
    return node, parts[-1]


def _keys_hint(node: Json) -> str:
    if isinstance(node, dict):
        return "existing keys here: " + ", ".join(list(node)[:12])
    if isinstance(node, list):
        return f"this array has {len(node)} items (0..{len(node) - 1})"
    return FIX


def _kind(value: Json) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int | float):
        return "number"
    return {str: "string", list: "array", dict: "object", type(None): "null"}[type(value)]


def get(doc: Json, pointer: str) -> Json:
    node = doc
    walked = ""
    for token in tokens(pointer):
        walked += "/" + token
        if isinstance(node, list):
            node = node[_index(node, token, walked, append=False)]
        elif isinstance(node, dict) and token in node:
            node = node[token]
        else:
            raise KinetixError(f"{walked} does not exist", fix=_keys_hint(node))
    return node


def _apply_one(doc: Json, op: dict[str, Json]) -> None:
    name, pointer = op.get("op"), op.get("path")
    if name not in OPS or not isinstance(pointer, str):
        raise KinetixError(f"bad op {json.dumps(op)[:120]}", fix=f"op is one of {OPS}; " + FIX)
    if name in ("add", "replace", "test") and "value" not in op:
        raise KinetixError(f"{name} {pointer} has no value", fix=FIX)
    if name == "test":
        found = get(doc, pointer)
        if found != op["value"]:
            raise KinetixError(
                f"test failed at {pointer}: it is {json.dumps(found)[:80]}, "
                f"not {json.dumps(op['value'])[:80]} (the data changed since you read it)",
                fix="read the file again and rebuild the patch",
            )
        return
    parent, last = _parent(doc, pointer)
    if isinstance(parent, list):
        i = _index(parent, last, pointer, append=name == "add")
        if name == "add":
            parent.insert(i, op["value"])
        elif name == "remove":
            del parent[i]
        else:
            _check_type(parent[i], op["value"], pointer)
            parent[i] = op["value"]
        return
    if name in ("remove", "replace") and last not in parent:
        raise KinetixError(f"{pointer} does not exist", fix=_keys_hint(parent))
    if name == "remove":
        del parent[last]
    elif name == "replace":
        _check_type(parent[last], op["value"], pointer)
        parent[last] = op["value"]
    else:
        parent[last] = op["value"]


def _check_type(old: Json, new: Json, pointer: str) -> None:
    kinds = {_kind(old), _kind(new)}
    if len(kinds) == 1 or kinds == {"null", "number"}:
        return
    raise KinetixError(
        f"replace {pointer}: it holds a {_kind(old)}, the new value is a {_kind(new)}",
        fix=f"keep the type (it is now {json.dumps(old)[:60]}), or remove + add to change it",
    )


def apply(doc: Json, ops: list[dict[str, Json]]) -> Json:
    """All ops applied to a copy of ``doc``, or a KinetixError naming the first bad op."""
    if not isinstance(ops, list) or not all(isinstance(op, dict) for op in ops):
        raise KinetixError("ops must be a JSON list of objects", fix=FIX)
    out = copy.deepcopy(doc)
    for n, op in enumerate(ops):
        try:
            _apply_one(out, op)
        except KinetixError as exc:
            where = f"op {n} ({op.get('op')} {op.get('path')})"
            raise KinetixError(f"{where}: {exc}", fix=exc.fix) from exc
    return out


def parse_ops(text: str) -> list[dict[str, Json]]:
    try:
        ops = json.loads(text)
    except json.JSONDecodeError as exc:
        raise KinetixError(f"ops are not valid JSON: {exc}", fix=FIX) from exc
    if isinstance(ops, dict):
        ops = [ops]  # one op without the list: what a person (or a model) often sends
    if not isinstance(ops, list):
        raise KinetixError("ops must be a JSON list of objects", fix=FIX)
    return ops


# --- files and history ------------------------------------------------------------------


def dumps(doc: Json) -> str:
    """The one way edit data is written: readable, stable, LF (diffs stay small)."""
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def history_dir(edit_dir: Path) -> Path:
    return edit_dir / HIDDEN / "history"


def _snapshot(edit_dir: Path, text: str) -> str:
    key = digest(text)
    target = history_dir(edit_dir) / f"{key}.json"
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
    return key


@dataclass(frozen=True, slots=True)
class Entry:
    kind: str  # "patch" | "undo" | "redo"
    file: str  # relative to the edit folder
    before: str  # content key
    after: str
    ops: list[dict[str, Json]]
    at: float  # unix seconds


def log(edit_dir: Path) -> list[Entry]:
    path = history_dir(edit_dir) / "log.jsonl"
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [Entry(**json.loads(line)) for line in lines if line.strip()]


def _append(edit_dir: Path, entry: Entry) -> None:
    path = history_dir(edit_dir) / "log.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as out:
        line = json.dumps(
            {
                "kind": entry.kind,
                "file": entry.file,
                "before": entry.before,
                "after": entry.after,
                "ops": entry.ops,
                "at": entry.at,
            },
            ensure_ascii=False,
        )
        out.write((line + "\n").encode("utf-8"))


def _write(file: Path, text: str) -> None:
    # Bytes, not write_text: on Windows text mode would turn LF into CRLF.
    tmp = file.with_name(f".{file.name}.tmp")
    tmp.write_bytes(text.encode("utf-8"))
    tmp.replace(file)


def read(file: Path) -> tuple[Json, str]:
    if not file.is_file():
        raise KinetixError(
            f"no data file {file.name} in {file.parent}",
            fix="drafts write timeline.json; or pass file= the JSON your edit reads",
        )
    text = file.read_bytes().decode("utf-8")
    try:
        return json.loads(text), text
    except json.JSONDecodeError as exc:
        raise KinetixError(
            f"{file.name} is not valid JSON: {exc}", fix="undo the last change"
        ) from exc


def patch_file(file: Path, ops: list[dict[str, Json]]) -> tuple[str, str]:
    """Apply ops to ``file`` and record them. Returns (before key, after key)."""
    doc, before_text = read(file)
    after_text = dumps(apply(doc, ops))
    edit_dir = file.parent
    before = _snapshot(edit_dir, before_text)
    after = _snapshot(edit_dir, after_text)
    if after != before:
        _write(file, after_text)
        _append(edit_dir, Entry("patch", file.name, before, after, ops, time.time()))
    return before, after


def step_back(file: Path, *, redo: bool) -> tuple[str, str] | None:
    """Undo (or redo) the latest change to ``file``. Returns (from key, to key), or None
    when there is nothing to undo/redo. Content-addressed: a hand edit made after the last
    patch is snapshotted first, so undo never loses it without a way back."""
    edit_dir = file.parent
    _, text = read(file)
    current = _snapshot(edit_dir, text)
    entries = [e for e in log(edit_dir) if e.file == file.name]
    # Newest first: undo walks back over patches (and redos); redo walks back over undos.
    kinds = ("undo",) if redo else ("patch", "redo")
    target = next((e for e in reversed(entries) if e.after == current and e.kind in kinds), None)
    if target is None:
        return None
    restored = (history_dir(edit_dir) / f"{target.before}.json").read_bytes().decode("utf-8")
    _write(file, restored)
    _append(
        edit_dir,
        Entry("redo" if redo else "undo", file.name, current, target.before, [], time.time()),
    )
    return current, target.before
