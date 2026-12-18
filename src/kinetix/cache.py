"""Content-addressed cache for derived assets (proxies, analysis, mattes, segments).

An entry's name is a hash of everything that determines its bytes: the source's content
hash plus the parameters and version of the pass that made it. So a hit is always valid,
nothing is ever invalidated or edited in place, and a repeat call costs one stat().
"""

from __future__ import annotations

import ctypes
import functools
import hashlib
import json
import os
import re
import sys
import threading
import time
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kinetix import paths
from kinetix.errors import KinetixError

_KEY_HEX = 32  # 128 bits: collision-free for any real library, still readable in a path
# Windows refuses to replace a file another thread or process has open for reading (a
# sharing violation that clears in milliseconds). Bounded retry, then the real error.
_REPLACE_ATTEMPTS = 10
_REPLACE_WAIT_S = 0.02
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


@contextmanager
def lock(key: str) -> Generator[None]:
    """Serialise work on one cache key within this process.

    The page fetches several assets at once and the server answers on parallel threads;
    without this, two requests for the same clip would both build its proxy.
    """
    with _locks_guard:
        guard = _locks.setdefault(key, threading.Lock())
    with guard:
        yield


_HEX64 = frozenset("0123456789abcdef")


def memo_entry(path: Path) -> Path:
    """Where the hash of ``path`` in its current `file_state` is kept: one small file per
    state (V11-14). One shared sha256.json lost 130 of 200 entries to 5 processes writing it
    at once, and one torn write of it broke every later probe (F-17)."""
    resolved = path.resolve()
    state = "|".join(map(str, (resolved, *file_state(resolved))))
    name = hashlib.sha256(state.encode("utf-8")).hexdigest()[:_KEY_HEX]
    return paths.cache_dir() / "index" / "sha256" / name[:2] / f"{name}.txt"


def memo_of(path: Path) -> str | None:
    """The kept hash of ``path`` as it is now; None when there is none or it is not a hash
    (a torn or foreign file is a miss, never an error)."""
    entry = memo_entry(path)
    try:
        text = entry.read_text(encoding="ascii").strip()
    except (FileNotFoundError, UnicodeDecodeError):
        return None
    return text if len(text) == 64 and set(text) <= _HEX64 else None


def _change_time(path: Path) -> int:
    """When the file system last saw the file change: unlike mtime, programs do not set it,
    so a swap that keeps size and mtime (a copy "with times", a touch back) still shows.
    POSIX calls it ctime; on Windows st_ctime is the creation time and NTFS's ChangeTime
    (FILE_BASIC_INFO) is asked for directly (~19 us)."""
    if sys.platform != "win32":
        return path.stat().st_ctime_ns
    kernel32 = _kernel32()
    read_attributes, share_all, open_existing, backup = 0x80, 7, 3, 0x02000000
    handle = kernel32.CreateFileW(
        str(path), read_attributes, share_all, None, open_existing, backup, None
    )
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        times = (ctypes.c_int64 * 5)()  # created, accessed, written, changed, attributes
        if not kernel32.GetFileInformationByHandleEx(handle, 0, times, ctypes.sizeof(times)):
            raise ctypes.WinError(ctypes.get_last_error())
        return times[3]
    finally:
        kernel32.CloseHandle(handle)


@functools.cache
def _kernel32() -> Any:  # noqa: ANN401 (ctypes: a library handle has no type)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CreateFileW.argtypes = (
        [ctypes.c_wchar_p] + [ctypes.c_uint32] * 2 + [ctypes.c_void_p]
        + [ctypes.c_uint32] * 2 + [ctypes.c_void_p]
    )  # fmt: skip
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.GetFileInformationByHandleEx.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32,
    ]  # fmt: skip
    return kernel32


def file_state(path: Path) -> tuple[int, int, int]:
    """(size, mtime, change time) of a file: equal means the same bytes."""
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, _change_time(path)


def file_sha256(path: Path) -> str:
    """Full content hash of ``path``, computed once per `file_state`.

    The memo is a shortcut to the real hash, never a substitute for it: any change in size,
    mtime or change time misses the memo and the file is read again (ADR-016).
    """
    known = memo_of(path)
    if known:
        return known
    with path.resolve().open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    entry = memo_entry(path)
    try:
        with atomic_output(entry) as tmp:
            tmp.write_text(digest, encoding="ascii")
    except KinetixError:
        # Another process holds the entry it is writing: the same 64 characters, since the
        # name is the file's state. Keeping that one is the same as keeping ours.
        if memo_of(path) != digest:
            raise
    return digest


def key_of(*parts: object) -> str:
    """Stable key for a derived asset, from the inputs that determine it."""
    canonical = json.dumps(parts, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:_KEY_HEX]


def folder(kind: str) -> Path:
    """The directory holding one kind of entry, created on demand."""
    path = paths.cache_dir() / kind
    path.mkdir(parents=True, exist_ok=True)
    return path


def entry(kind: str, key: str, suffix: str) -> Path:
    """Path of a cache entry, e.g. ``entry("proxy", key, ".mp4")``. Does not create it."""
    return paths.cache_dir() / kind / f"{key}{suffix}"


@contextmanager
def atomic_output(final: Path) -> Generator[Path]:
    """Write to a sibling temp path; rename over ``final`` only if the block succeeds.

    A present file is trusted as a cache hit, so a killed encode must never leave a
    half-written file under a valid key. The temp keeps the real suffix because ffmpeg
    picks its muxer from the extension.
    """
    final.parent.mkdir(parents=True, exist_ok=True)
    # Unique per call, not per process: parallel request threads write the same entries.
    tmp = final.with_name(f".{final.stem}.{uuid.uuid4().hex[:12]}.tmp{final.suffix}")
    try:
        yield tmp
        for attempt in range(_REPLACE_ATTEMPTS):
            try:
                tmp.replace(final)
                break
            except PermissionError as exc:
                if attempt == _REPLACE_ATTEMPTS - 1:
                    # Name the file: a raw "[WinError 5] Access is denied" after a whole
                    # render told nobody that a player was holding out.mp4 open.
                    raise KinetixError(
                        f"{final} is locked: another program has it open ({exc.strerror})",
                        fix=f"close {final.name} in the program holding it, or write to a new path",
                    ) from exc
                time.sleep(_REPLACE_WAIT_S)
    finally:
        tmp.unlink(missing_ok=True)


def read_json(path: Path) -> Any:  # noqa: ANN401 (whatever JSON the entry holds)
    return json.loads(path.read_bytes())


def write_json(path: Path, value: object) -> None:
    """``value`` at ``path``, all or nothing."""
    with atomic_output(path) as tmp:
        tmp.write_bytes(json.dumps(value, separators=(",", ":")).encode("utf-8"))


def copied(path: str, out: str) -> str:
    """A cached file copied to ``out`` (an edit's folder); its new absolute path."""
    target = Path(out)
    with atomic_output(target) as tmp:
        tmp.write_bytes(Path(path).read_bytes())
    return str(target.resolve())


# --- budget: `kinetix cache` (V11-14, F-18: 22 GB here, 14.4 GB of it orphaned segments) ---

_UNITS = {"": 1, "B": 1, "KB": 1 << 10, "MB": 1 << 20, "GB": 1 << 30, "TB": 1 << 40}
FRESH_S = 120.0  # a file written this recently may belong to a run in progress: never pruned


_SIZE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([KMGT]?B?)\s*$", re.IGNORECASE)


def parse_size(text: str) -> int:
    """'10GB', '500 MB', '2.5gb', '0' -> bytes."""
    found = _SIZE.match(text)
    if not found:
        raise KinetixError(f"not a size: {text!r}", fix="e.g. --prune 10GB or 500MB")
    unit = found[2].upper()
    unit = unit if unit.endswith("B") or not unit else unit + "B"
    return int(float(found[1]) * _UNITS[unit])


def used(path: Path) -> None:
    """Mark a cache entry as just used: prune removes the least recently used first. (Access
    times are off on most Windows volumes, so use is written as the mtime.)"""
    try:
        os.utime(path)
    except FileNotFoundError:
        return  # pruned between the check and here: the next run rebuilds it


def protected() -> set[Path]:
    """The segments of the current export of every output: the newest export memo per out
    path names them. Pruning those would make the next one-change re-export a full one. And
    numba's compiled files (1 MB), which are only safe whole (`ears._librosa`)."""
    newest: dict[str, tuple[float, list[str]]] = {}
    for memo in (paths.cache_dir() / "exports").glob("*.json"):
        try:
            saved = json.loads(memo.read_bytes())
            out = str(saved["out"][0]) if saved.get("out") else memo.name
            when = memo.stat().st_mtime
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            continue  # a torn or foreign memo protects nothing (and is itself prunable)
        if when >= newest.get(out, (-1.0, []))[0]:
            newest[out] = (when, [str(s) for s in saved.get("segments", [])])
    compiled = (f.resolve() for f in (paths.cache_dir() / "numba").rglob("*") if f.is_file())
    return {Path(s).resolve() for _, segments in newest.values() for s in segments}.union(compiled)


@dataclass(frozen=True, slots=True)
class Usage:
    kind: str  # the cache folder: segments, proxy, analysis, ...
    files: int
    mb: float


def usage() -> list[Usage]:
    """Size per kind, biggest first."""
    root = paths.cache_dir()
    sizes: dict[str, list[int]] = {}
    for file in root.rglob("*"):
        if file.is_file():
            kind = file.relative_to(root).parts[0] if len(file.relative_to(root).parts) > 1 else "."
            sizes.setdefault(kind, []).append(file.stat().st_size)
    rows = [Usage(k, len(v), round(sum(v) / 2**20, 1)) for k, v in sizes.items()]
    return sorted(rows, key=lambda u: u.mb, reverse=True)


def prune(budget: int) -> tuple[int, int, int]:
    """Delete least recently used entries until the cache holds at most ``budget`` bytes.
    Never the current export's segments, nor anything written in the last FRESH_S. Returns
    (files deleted, bytes freed, bytes kept)."""
    keep = protected()
    files = [f for f in paths.cache_dir().rglob("*") if f.is_file()]
    stats = {f: f.stat() for f in files}
    total = sum(s.st_size for s in stats.values())
    now = time.time()
    candidates = sorted(
        (f for f in files if f.resolve() not in keep and now - stats[f].st_mtime > FRESH_S),
        key=lambda f: max(stats[f].st_mtime, stats[f].st_atime),
    )
    deleted = freed = 0
    for f in candidates:
        if total - freed <= budget:
            break
        try:
            f.unlink()
        except FileNotFoundError:
            continue
        except PermissionError:
            continue  # open in another process right now: it is in use, so not least used
        deleted += 1
        freed += stats[f].st_size
    return deleted, freed, total - freed


@dataclass(frozen=True, slots=True)
class CacheReport:
    folder: str
    mb: float  # the whole cache now
    kinds: list[Usage]  # biggest first
    deleted: int  # files pruned by this call (0 without prune)
    freed_mb: float
    kept_segments: int  # segments of current exports that prune never touches


def report(budget: str = "") -> CacheReport:
    """The cache's size per kind, after pruning it to ``budget`` ("10GB") when one is given."""
    deleted, freed, _ = prune(parse_size(budget)) if budget else (0, 0, 0)
    kinds = usage()
    return CacheReport(
        folder=str(paths.cache_dir()),
        mb=round(sum(k.mb for k in kinds), 1),
        kinds=kinds[:12],
        deleted=deleted,
        freed_mb=round(freed / 2**20, 1),
        kept_segments=len(protected()),
    )
