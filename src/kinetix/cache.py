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
import sys
import threading
import time
import uuid
from collections.abc import Generator
from contextlib import contextmanager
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


def _memo_path() -> Path:
    return paths.cache_dir() / "index" / "sha256.json"


def _load_memo() -> dict[str, str]:
    memo = _memo_path()
    if not memo.is_file():
        return {}
    with memo.open(encoding="utf-8") as handle:
        loaded = json.load(handle)
    return {str(k): str(v) for k, v in loaded.items()}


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
    resolved = path.resolve()
    state = "|".join(map(str, (resolved, *file_state(resolved))))
    with lock("sha256-memo"):
        known = _load_memo().get(state)
    if known:
        return known
    with resolved.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    with lock("sha256-memo"):  # re-read inside the lock: another thread may have added keys
        memo = _load_memo()
        memo[state] = digest
        with atomic_output(_memo_path()) as tmp:
            tmp.write_text(json.dumps(memo, indent=0), encoding="utf-8")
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
