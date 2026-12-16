"""Edit data and the ops that change it: JSON Patch (RFC 6902 subset) with undo history.

An edit stays code, but its *data* (cut list, speed stops, title, look values) lives in a
JSON file next to edit.html (`timeline.json` for drafts), loaded by the page through
`/__kinetix/json`. Agents and the Studio change that data with the same small ops instead
of rewriting files: `{"op": "replace", "path": "/cuts/7/speed/0/1", "value": 0.3}`.

Selectors (B2, ADR-058): one path token may be a selector in brackets where the path
reaches an array, and the op applies to every item it selects, as one patch:
`{"op": "replace", "path": "/cuts/[drops]/whip", "value": 0}`. RFC 6901 array tokens are
digits or "-", so a bracketed token can never be read as an index. Selectors join with
commas: `3`, `2-5`, `all`, `every:N` (items 0, N, 2N, ...), and on cuts `drops`,
`section:NAME`, `clip:NAME` and `beats:N` (cuts starting on every Nth beat of the music, the
first beat being 0). The log records the concrete ops, so history and undo never see one.

Ops: add, remove, replace, test (RFC 6902: `test` makes a patch fail when the data is not
what the writer saw, so two writers never silently overwrite each other). A replace must
keep the JSON type of what it replaces (a number stays a number; null <-> number is
allowed for optional values), which catches "0.3" strings and paths that point at the
wrong thing. A patch applies all ops or none.

History: one locked, revisioned, authored log per edit (`<edit>/.kinetix/history/log.jsonl`,
snapshots beside it, content-addressed): "one writer" below. `.kinetix/` is not part of the
render fingerprint: history never dirties an export.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import sys
import threading
import time
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import IO, Any

from kinetix.errors import KinetixError

DATA_FILE = "timeline.json"  # an edit's data
NOTES_FILE = "directives.json"  # the Studio's notes for the agent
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


_SELECTOR = re.compile(r"^\[(.*)\]$")
_RANGE = re.compile(r"^(\d+)(?:-(\d+))?$")
SELECT_FIX = (
    "a selector is [3], [2-5], [1,4,7-9], [all], [every:4], and on cuts [drops], "
    "[section:run], [clip:wolf.mp4], [beats:4]; join them with commas"
)
EDIT_FPS = 60  # the frame grid cut times live on


def select(items: list[Json], spec: str, beats_s: Callable[[], list[float]]) -> list[int]:
    """Indices of ``items`` a selector names, ascending. ``beats_s`` is called only for a
    `beats:N` part (it reads the music analysis)."""
    chosen: set[int] = set()
    for part in (p.strip() for p in spec.split(",")):
        found = _RANGE.match(part)
        if found:
            first = int(found[1])
            last = int(found[2]) if found[2] else first
            if not first <= last < len(items):
                raise KinetixError(
                    f"[{part}] is outside 0..{len(items) - 1}", fix="select items that exist"
                )
            chosen.update(range(first, last + 1))
        elif part == "all":
            chosen.update(range(len(items)))
        elif part.startswith("every:") and part[6:].isdigit() and int(part[6:]) > 0:
            chosen.update(range(0, len(items), int(part[6:])))
        elif part == "drops":
            chosen.update(i for i, item in enumerate(items) if _field(item, "drop") is True)
        elif part.startswith(("section:", "clip:")):
            key, _, want = part.partition(":")
            chosen.update(i for i, item in enumerate(items) if _field(item, key) == want)
        elif part.startswith("beats:") and part[6:].isdigit() and int(part[6:]) > 0:
            step = int(part[6:])
            grid = {round(b * EDIT_FPS) for b in beats_s()[::step]}
            for i, item in enumerate(items):
                at = _field(item, "at")
                if isinstance(at, int | float) and any(
                    round(at * EDIT_FPS) + d in grid for d in (-1, 0, 1)
                ):
                    chosen.add(i)
        else:
            raise KinetixError(f"unknown selector part {part!r}", fix=SELECT_FIX)
    return sorted(chosen)


def _field(item: Json, key: str) -> Json:
    return item.get(key) if isinstance(item, dict) else None


def expand(
    doc: Json, ops: list[dict[str, Json]], beats_s: Callable[[], list[float]]
) -> list[dict[str, Json]]:
    """Ops with a [selector] token -> one concrete op per selected item. Removes run from
    the last item back, so the indices they name stay valid while they apply."""
    out: list[dict[str, Json]] = []
    for op in ops:
        pointer = op.get("path") if isinstance(op, dict) else None
        if not isinstance(pointer, str):
            out.append(op)  # apply() names the bad op
            continue
        parts = tokens(pointer)
        marked = [(n, found[1]) for n, t in enumerate(parts) if (found := _SELECTOR.match(t))]
        if not marked:
            out.append(op)
            continue
        if len(marked) > 1:
            raise KinetixError(f"{pointer}: one [selector] per path", fix="split the op in two")
        at, spec = marked[0]
        if op.get("op") == "add" and at == len(parts) - 1:
            raise KinetixError(
                f"{pointer}: add with a selector needs a key after it (/cuts/[drops]/note)",
                fix="add to one index or '-', or add a key inside each selected item",
            )
        prefix, rest = _pointer(parts[:at]), _pointer(parts[at + 1 :])
        container = get(doc, prefix)
        if not isinstance(container, list):
            raise KinetixError(f"{prefix or '/'} is not an array: nothing to select", fix=FIX)
        chosen = select(container, spec, beats_s)
        if not chosen:
            raise KinetixError(f"{pointer}: [{spec}] selects nothing", fix=SELECT_FIX)
        if op.get("op") == "remove":
            chosen = chosen[::-1]
        out += [{**op, "path": f"{prefix}/{i}{rest}"} for i in chosen]
    return out


def cut_id_ops(after: Json) -> list[dict[str, Json]]:
    """Ops giving every cut of ``after`` (the data once a patch applies) a stable id. An
    index names a cut only until the list changes: ten quick deletes by index from a
    Studio model one change old deleted one cut (F-51). Random, never counted up: "the
    highest + 1" handed a deleted cut's id to a new one, so a stale name hit another cut."""
    cuts = after.get("cuts") if isinstance(after, dict) else None
    if not isinstance(cuts, list):
        return []
    return [
        {"op": "add", "path": f"/cuts/{i}/id", "value": f"c{uuid.uuid4().hex[:8]}"}
        for i, cut in enumerate(cuts)
        if isinstance(cut, dict) and not cut.get("id")
    ]


def uses_ids(doc: Json) -> bool:
    """Data whose cuts carry ids (drafts are born with them; the Studio adds them on open)."""
    cuts = doc.get("cuts") if isinstance(doc, dict) else None
    return isinstance(cuts, list) and any(isinstance(c, dict) and c.get("id") for c in cuts)


def cut_index(doc: Json, cut: Json) -> int:
    """A cut named by its id ("c12") or, from older callers, its index: its index now."""
    cuts = doc.get("cuts") if isinstance(doc, dict) else None
    if not isinstance(cuts, list):
        raise KinetixError("this data has no /cuts", fix="name a cut of timeline.json")
    if isinstance(cut, str) and not cut.isdigit():
        for i, item in enumerate(cuts):
            if isinstance(item, dict) and item.get("id") == cut:
                return i
        raise KinetixError(
            f"cut {cut} is gone: the timeline changed since it was read",
            fix="read the timeline again (the Studio reloads by itself)",
        )
    i = int(cut)
    if not 0 <= i < len(cuts):
        raise KinetixError(f"no cut #{i} (0..{len(cuts) - 1})", fix="name a cut that exists")
    return i


def _pointer(parts: list[str]) -> str:
    return "".join("/" + t.replace("~", "~0").replace("/", "~1") for t in parts)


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


# --- files and history: one writer (V11-14, ADR-106) --------------------------------------
#
# The log is the truth. Every change to a data file happens under an inter-process lock:
# recover (cut a torn last line; roll a file that lags the log forward), apply, append ONE
# fsynced log line holding the concrete ops and their inverse, then replace the file
# atomically. A writer killed at any instant leaves a readable file and loses at most the
# change it was making. Undo is a cursor over the log, per author: it applies the inverse of
# that author's latest change still in effect, and refuses (naming the pointers and who
# changed them) when a later change touched the same data. Before V11-14 two processes
# patching at once kept 50 of 100 changes, and undo searched by content, so 0 -> 1 -> 2 -> 1
# undid as 2, 1, 2, 1, ... forever (F-10, F-11).

LOCK_WAIT_S = 10.0  # a writer holds the lock for milliseconds; longer means a hung process
_REPLACE_ATTEMPTS = 50  # Windows: a reader holding the file blocks a replace for ~ms
_REPLACE_WAIT_S = 0.01
AUTHORS = ("agent", "you")  # "you": a person in the Studio (ghost diffs, V13-09)


def dumps(doc: Json) -> str:
    """The one way edit data is written: readable, stable, LF (diffs stay small)."""
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def history_dir(edit_dir: Path) -> Path:
    return edit_dir / HIDDEN / "history"


def durable(path: Path, data: bytes) -> None:
    """``data`` at ``path``, all or nothing: a unique temp, fsync, replace (retried while a
    reader holds the target on Windows). No kill or race leaves a torn file, and two writers
    never share a temp (the fixed `.timeline.json.tmp` raised PermissionError, F-10)."""
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:12]}.tmp")
    try:
        with tmp.open("wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        for attempt in range(_REPLACE_ATTEMPTS):
            try:
                tmp.replace(path)
                return
            except PermissionError as exc:
                if attempt == _REPLACE_ATTEMPTS - 1:
                    raise KinetixError(
                        f"{path} is held open by another program ({exc.strerror})",
                        fix=f"close {path.name} in the program holding it, then try again",
                    ) from exc
                time.sleep(_REPLACE_WAIT_S)
    finally:
        tmp.unlink(missing_ok=True)


def _snapshot(edit_dir: Path, text: str) -> str:
    key = digest(text)
    target = history_dir(edit_dir) / f"{key}.json"
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        durable(target, text.encode("utf-8"))
    return key


_thread_locks: dict[str, threading.RLock] = {}
_thread_guard = threading.Lock()
_held = threading.local()  # folders this thread holds: a caller may read, then append


def _thread_lock(folder: Path) -> threading.RLock:
    # An OS file lock is per process on POSIX: two threads of one process would both "hold" it.
    with _thread_guard:
        return _thread_locks.setdefault(str(folder.resolve()), threading.RLock())


def _try_lock(handle: IO[bytes]) -> bool:
    if sys.platform == "win32":
        import msvcrt

        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock(handle: IO[bytes]) -> None:
    if sys.platform == "win32":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def locked(edit_dir: Path) -> Generator[None]:
    """The edit's one-writer lock, across processes (an OS lock on `.kinetix/history/lock`,
    dropped by the OS when its holder dies, kill -9 included) and threads."""
    folder = history_dir(edit_dir)
    folder.mkdir(parents=True, exist_ok=True)
    held: set[str] = _held.__dict__.setdefault("folders", set())
    if str(folder) in held:  # re-entered by the same thread: it already holds both locks
        yield
        return
    with _thread_lock(folder), (folder / "lock").open("a+b") as handle:
        deadline = time.monotonic() + LOCK_WAIT_S
        while not _try_lock(handle):
            if time.monotonic() > deadline:
                raise KinetixError(
                    f"another process has held {folder / 'lock'} for {LOCK_WAIT_S:.0f} s",
                    fix="stop the hung kinetix process (a Studio, watch or MCP server)",
                )
            time.sleep(0.002)
        held.add(str(folder))
        try:
            yield
        finally:
            held.discard(str(folder))
            _unlock(handle)


@dataclass(frozen=True, slots=True)
class Entry:
    rev: int  # 1, 2, ... per edit folder: the log line's number
    kind: str  # "patch" | "undo" | "redo" | "hand" (a change made outside kinetix)
    file: str  # relative to the edit folder
    before: str  # content key
    after: str
    ops: list[dict[str, Json]]  # the concrete ops applied
    inverse: list[dict[str, Json]]  # ops that take `after` back to `before`
    at: float  # unix seconds
    author: str = "agent"
    target: int = 0  # undo: the rev it reverses; redo: the undo it reverses


def log(edit_dir: Path) -> list[Entry]:
    """Every logged change, oldest first. A torn last line (a writer killed mid-append) is
    not a change: it is skipped here and cut off by the next writer."""
    path = history_dir(edit_dir) / "log.jsonl"
    if not path.is_file():
        return []
    entries: list[Entry] = []
    for line in read_bytes(path).decode("utf-8", errors="replace").split("\n"):
        if not line.strip():
            continue
        try:
            fields: dict[str, Any] = {"rev": 0, "inverse": [], **json.loads(line)}
            entries.append(Entry(**fields))
        except (json.JSONDecodeError, TypeError):
            break  # only the last line can be torn: nothing after it was written
    # A log from before V11-14 has no revisions (and no inverses: its patches cannot be
    # undone by ops; they read as changes made by hand would).
    return [e if e.rev else replace(e, rev=n) for n, e in enumerate(entries, 1)]


def _cut_torn_tail(edit_dir: Path) -> None:
    path = history_dir(edit_dir) / "log.jsonl"
    if not path.is_file():
        return
    data = read_bytes(path)
    keep = data[: data.rfind(b"\n") + 1]
    if keep != data:
        with path.open("r+b") as handle:
            handle.truncate(len(keep))
            os.fsync(handle.fileno())


def _append(edit_dir: Path, entry: Entry) -> None:
    path = history_dir(edit_dir) / "log.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ("rev", "kind", "file", "before", "after", "ops", "inverse", "at", "author", "target")
    line = json.dumps({f: getattr(entry, f) for f in fields}, ensure_ascii=False)
    with path.open("ab") as out:
        out.write((line + "\n").encode("utf-8"))
        out.flush()
        os.fsync(out.fileno())


def read_bytes(path: Path) -> bytes:
    """A file's bytes, waiting out the moment Windows refuses to open a file that is being
    replaced or scanned (200 kills of a writer showed a reader one PermissionError)."""
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            return path.read_bytes()
        except PermissionError as exc:
            if attempt == _REPLACE_ATTEMPTS - 1:
                raise KinetixError(
                    f"{path} stayed locked for {_REPLACE_ATTEMPTS * _REPLACE_WAIT_S:.1f} s "
                    f"({exc.strerror})",
                    fix=f"close {path.name} in the program holding it",
                ) from exc
            time.sleep(_REPLACE_WAIT_S)
    raise AssertionError("unreachable: the loop returns or raises")


def read(file: Path) -> tuple[Json, str]:
    if not file.is_file():
        raise KinetixError(
            f"no data file {file.name} in {file.parent}",
            fix="drafts write timeline.json; or pass file= the JSON your edit reads",
        )
    text = read_bytes(file).decode("utf-8")
    try:
        return json.loads(text), text
    except json.JSONDecodeError as exc:
        raise KinetixError(
            f"{file.name} is not valid JSON: {exc}", fix="undo the last change"
        ) from exc


def recover(file: Path) -> list[Entry]:
    """Bring ``file`` and its log into step (writers call it under `locked`): cut a torn log
    line; roll the file forward when a writer died between its log line and the file; log a
    change made outside kinetix as kind "hand" (no undo reaches back across it). Returns
    the log."""
    edit_dir = file.parent
    _cut_torn_tail(edit_dir)
    entries = log(edit_dir)
    mine = [e for e in entries if e.file == file.name]
    _, text = read(file)
    now = digest(text)
    if not mine or mine[-1].after == now:
        return entries
    last = mine[-1]
    ahead = history_dir(edit_dir) / f"{last.after}.json"
    if now == last.before and ahead.is_file():
        durable(file, read_bytes(ahead))  # the log line landed, the file did not
        return entries
    _snapshot(edit_dir, text)
    hand = Entry(len(entries) + 1, "hand", file.name, last.after, now, [], [], time.time(), "you")
    _append(edit_dir, hand)
    return [*entries, hand]


def _touched(op: dict[str, Json]) -> list[str]:
    """What an op reads or changes, as tokens. An add or remove in an array shifts the
    indices of everything after it, so it touches the whole array."""
    parts = tokens(str(op.get("path", "")))
    if op.get("op") in ("add", "remove") and parts and (parts[-1].isdigit() or parts[-1] == "-"):
        return parts[:-1]
    return parts


def _overlap(a: list[str], b: list[str]) -> bool:
    shorter = min(len(a), len(b))
    return a[:shorter] == b[:shorter]


def _clashes(ops: list[dict[str, Json]], later: list[Entry]) -> list[tuple[str, Entry]]:
    found: list[tuple[str, Entry]] = []
    for entry in later:
        if entry.kind == "hand" or (entry.kind == "patch" and not entry.inverse and entry.ops):
            found.append(("/ (changed outside this log's ops)", entry))
            continue
        theirs = [_touched(o) for o in entry.ops]
        for op in ops:
            if any(_overlap(_touched(op), t) for t in theirs):
                found.append((str(op.get("path")), entry))
                break
    return found


def _conflict(what: str, clashes: list[tuple[str, Entry]]) -> KinetixError:
    named = "; ".join(f"{p} (rev {e.rev}, {e.author})" for p, e in clashes[:4])
    return KinetixError(
        f"{what}: a later change touched the same data: {named}",
        fix="read the file again and build the change on what is there now",
    )


def apply_inverse(doc: Json, ops: list[dict[str, Json]]) -> tuple[Json, list[dict[str, Json]]]:
    """`apply`, plus the ops that undo it, computed op by op on the changing document."""
    if not isinstance(ops, list) or not all(isinstance(op, dict) for op in ops):
        raise KinetixError("ops must be a JSON list of objects", fix=FIX)
    out = copy.deepcopy(doc)
    undo: list[dict[str, Json]] = []
    for n, op in enumerate(ops):
        try:
            back = _inverse_one(out, op)
            _apply_one(out, op)
        except KinetixError as exc:
            where = f"op {n} ({op.get('op')} {op.get('path')})"
            raise KinetixError(f"{where}: {exc}", fix=exc.fix) from exc
        undo = back + undo
    return out, undo


def _inverse_one(doc: Json, op: dict[str, Json]) -> list[dict[str, Json]]:
    name, pointer = op.get("op"), op.get("path")
    if name not in ("add", "remove", "replace") or not isinstance(pointer, str):
        return []  # test (or a bad op, which _apply_one names)
    if name == "replace":
        return [{"op": "replace", "path": pointer, "value": copy.deepcopy(get(doc, pointer))}]
    if name == "remove":
        return [{"op": "add", "path": pointer, "value": copy.deepcopy(get(doc, pointer))}]
    parent, last = _parent(doc, pointer)
    if isinstance(parent, list):
        index = len(parent) if last == "-" else int(last)
        return [{"op": "remove", "path": _pointer([*tokens(pointer)[:-1], str(index)])}]
    if isinstance(parent, dict) and last in parent:  # an add over a key replaces it
        return [{"op": "replace", "path": pointer, "value": copy.deepcopy(parent[last])}]
    return [{"op": "remove", "path": pointer}]


@dataclass(frozen=True, slots=True)
class Written:
    rev: int  # the log's head after this call (unchanged when nothing changed)
    before: str  # content keys
    after: str
    changed: bool


def head_rev(edit_dir: Path) -> int:
    entries = log(edit_dir)
    return entries[-1].rev if entries else 0


def append(
    file: Path, ops: list[dict[str, Json]], *, author: str = "agent", base_rev: int = -1
) -> Written:
    """Apply ``ops`` to ``file`` as ONE logged change. ``base_rev``: the revision the ops
    were built on (-1: whatever is current). Changes logged since then are rebased over
    when no pointer overlaps; else a conflict names them (pointer, rev, author)."""
    if author not in AUTHORS:
        raise KinetixError(f"unknown author {author!r}", fix=f"one of {', '.join(AUTHORS)}")
    with locked(file.parent):
        entries = recover(file)
        head = entries[-1].rev if entries else 0
        if 0 <= base_rev < head:
            later = [e for e in entries if e.rev > base_rev and e.file == file.name]
            if clashes := _clashes(ops, later):
                raise _conflict(f"built on rev {base_rev}, now rev {head}", clashes)
        doc, before_text = read(file)
        new, inverse = apply_inverse(doc, ops)
        return _commit(file, before_text, dumps(new), (ops, inverse), ("patch", author, 0), head)


def _commit(
    file: Path,
    before_text: str,
    after_text: str,
    change: tuple[list[dict[str, Json]], list[dict[str, Json]]],
    who: tuple[str, str, int],
    head: int,
) -> Written:
    """Log first, then the file: a kill between the two is rolled forward by `recover`."""
    edit_dir = file.parent
    before, after = _snapshot(edit_dir, before_text), _snapshot(edit_dir, after_text)
    if after == before and who[0] == "patch":
        return Written(head, before, after, False)  # a no-op is not a change
    kind, author, target = who
    entry = Entry(head + 1, kind, file.name, before, after, change[0], change[1], time.time(),
                  author, target)  # fmt: skip
    _append(edit_dir, entry)
    durable(file, after_text.encode("utf-8"))
    return Written(entry.rev, before, after, True)


def _in_effect(entries: list[Entry]) -> dict[int, bool]:
    """rev -> still in the file, for every patch and redo (an undo takes one out)."""
    live: dict[int, bool] = {}
    for e in entries:
        if e.kind in ("patch", "redo"):
            live[e.rev] = True
        elif e.kind == "undo":
            live[e.target] = False
    return live


def _since(mine: list[Entry], ref: int, live: dict[int, bool]) -> list[Entry]:
    """Changes after rev ``ref`` still in the file. A redo of an undo that itself came after
    ``ref`` but reversed something from before it cancels out with that undo: 0 -> 1 -> 2,
    undo, undo, redo leaves the file as it was after the first undo."""
    by_rev = {e.rev: e for e in mine}
    out: list[Entry] = []
    for e in mine:
        if e.rev <= ref or not (live.get(e.rev) or e.kind == "hand"):
            continue
        undone = by_rev.get(e.target) if e.kind == "redo" else None
        if undone is not None and undone.rev > ref and undone.target < ref:
            continue
        out.append(e)
    return out


def _redoable(mine: list[Entry], author: str) -> Entry | None:
    """The author's latest undo not yet redone, unless a new change of theirs came after."""
    redone = {e.target for e in mine if e.kind == "redo"}
    for e in reversed(mine):
        if e.author != author:
            continue
        if e.kind == "patch":
            return None  # a new change drops the redo branch, as in any editor
        if e.kind == "undo" and e.rev not in redone:
            return e
    return None


def step_back(file: Path, *, redo: bool, author: str = "agent") -> Written | None:
    """Undo ``author``'s latest change to ``file`` still in effect; redo=True re-applies
    their latest undone one. Applies ops, so other authors' later changes stay; a later
    change to the same data is a conflict naming it. None: nothing to undo/redo."""
    with locked(file.parent):
        entries = recover(file)
        head = entries[-1].rev if entries else 0
        mine = [e for e in entries if e.file == file.name]
        live = _in_effect(mine)
        if redo:
            target = _redoable(mine, author)
        else:
            target = next(
                (e for e in reversed(mine)
                 if e.author == author and e.kind in ("patch", "redo") and live.get(e.rev)),
                None,
            )  # fmt: skip
        if target is None or (not redo and not target.inverse and target.ops):
            return None  # nothing, or a pre-V11-14 patch with no inverse
        ops = target.inverse
        later = _since(mine, target.rev, live)
        if clashes := _clashes(ops, later):
            raise _conflict("redo" if redo else "undo", clashes)
        doc, before_text = read(file)
        new, inverse = apply_inverse(doc, ops)
        kind = "redo" if redo else "undo"
        return _commit(file, before_text, dumps(new), (ops, inverse), (kind, author, target.rev),
                       head)  # fmt: skip
