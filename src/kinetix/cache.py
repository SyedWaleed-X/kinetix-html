"""Content-addressed cache for derived assets (proxies, analysis, mattes, segments).

An entry's name is a hash of everything that determines its bytes: the source's content
hash plus the parameters and version of the pass that made it. So a hit is always valid,
nothing is ever invalidated or edited in place, and a repeat call costs one stat().
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from kinetix import paths

_KEY_HEX = 32  # 128 bits: collision-free for any real library, still readable in a path


def _memo_path() -> Path:
    return paths.cache_dir() / "index" / "sha256.json"


def _load_memo() -> dict[str, str]:
    memo = _memo_path()
    if not memo.is_file():
        return {}
    with memo.open(encoding="utf-8") as handle:
        loaded = json.load(handle)
    return {str(k): str(v) for k, v in loaded.items()}


def file_sha256(path: Path) -> str:
    """Full content hash of ``path``, computed once per (path, size, mtime) state.

    The memo is a shortcut to the real hash, never a substitute for it: any change in size
    or mtime misses the memo and the file is read again (ADR-016).
    """
    resolved = path.resolve()
    stat = resolved.stat()
    state = f"{resolved}|{stat.st_size}|{stat.st_mtime_ns}"
    memo = _load_memo()
    known = memo.get(state)
    if known:
        return known
    with resolved.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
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
    tmp = final.with_name(f".{final.stem}.{os.getpid()}.tmp{final.suffix}")
    try:
        yield tmp
        tmp.replace(final)
    finally:
        tmp.unlink(missing_ok=True)
