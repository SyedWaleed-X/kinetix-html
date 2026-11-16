"""An edit project: a folder with an `edit.html` written against the Kinetix runtime.

This module is the host side of that contract. It serves the folder on loopback, injects
the runtime at /kinetix.js, and answers the two things only Python can do for a page:
turn a clip path into an all-intra proxy (built on first request, cached after), and
stream an original media file for audio preview.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from kinetix import cache, media
from kinetix.errors import KinetixError
from kinetix.proxy import build_proxy
from kinetix.serve import LocalServer, Route, serve

RUNTIME_JS = Path(__file__).parent / "runtime" / "kinetix.js"
TEMPLATE_HTML = Path(__file__).parent / "runtime" / "template.html"
EDIT_FILE = "edit.html"
ASSET_MOUNT = "__assets"


def locate(path: Path) -> Path:
    """The edit.html for ``path`` (a project folder or the file itself)."""
    file = path / EDIT_FILE if path.is_dir() else path
    if not file.is_file():
        raise KinetixError(
            f"no edit at {path}", fix="create one with: uv run kinetix new-edit <folder>"
        )
    return file.resolve()


def runtime_hash() -> str:
    """Identity of the runtime. Part of every segment key: pixels made by an older runtime
    must never be reused after its code changes."""
    return hashlib.sha256(RUNTIME_JS.read_bytes()).hexdigest()[:16]


def fingerprint(edit: Path, *, exclude: Path | None = None) -> str:
    """Cheap identity of the project's files: (relative path, size, mtime) of everything.

    Two uses: skipping the browser entirely when nothing changed since the last export, and
    as the cache key for layers whose pixels the runtime cannot see into (other canvases).
    """
    root = edit.parent
    digest = hashlib.sha256()
    for file in sorted(p for p in root.rglob("*") if p.is_file()):
        if exclude is not None and file.resolve() == exclude.resolve():
            continue
        stat = file.stat()
        digest.update(
            f"{file.relative_to(root).as_posix()}|{stat.st_size}|{stat.st_mtime_ns}\n".encode()
        )
    return digest.hexdigest()[:24]


def _source(edit: Path, query: dict[str, str]) -> Path:
    name = query.get("src", "")
    # Paths in an edit are relative to its folder, so a project can be moved or shared.
    source = (edit.parent / name).resolve()
    if not name or not source.is_file():
        raise KinetixError(
            f"media file not found: {name!r} (looked at {source})",
            fix="use a path relative to the edit's folder",
        )
    return source


def asset_manifest(source: Path) -> dict[str, object]:
    """What the runtime needs to decode ``source`` frame by frame."""
    proxy = build_proxy(media.probe(source))
    stream = Path(proxy.path)
    return {
        "key": stream.stem,  # content key: changes exactly when footage or format changes
        "url": f"/{ASSET_MOUNT}/{stream.name}",
        "codec": proxy.codec,
        "width": proxy.width,
        "height": proxy.height,
        "fps": [proxy.fps_num, proxy.fps_den],
        "size": stream.stat().st_size,
        "offsets": json.loads(Path(proxy.index).read_text(encoding="utf-8")),
    }


@contextmanager
def hosted(edit: Path, *, sink: Path | None = None) -> Generator[LocalServer]:
    """Serve an edit project. Yields the server; the page is at ``server.url(EDIT_FILE)``."""

    def asset(query: dict[str, str]) -> Route:
        manifest = asset_manifest(_source(edit, query))
        return json.dumps(manifest, separators=(",", ":")).encode("utf-8"), "application/json"

    def original(query: dict[str, str]) -> Path:
        return _source(edit, query)

    runtime: Route = (RUNTIME_JS.read_bytes(), "text/javascript; charset=utf-8")
    with serve(
        root=edit.parent,
        routes={"/kinetix.js": runtime},
        mounts={ASSET_MOUNT: cache.folder("proxy")},
        handlers={"/__kinetix/asset": asset, "/__kinetix/media": original},
        sink=sink,
    ) as server:
        yield server


def page_url(server: LocalServer, edit: Path) -> str:
    return server.url(edit.name)


def create(folder: Path) -> Path:
    """Scaffold a new edit project and return its edit.html."""
    target = folder / EDIT_FILE
    if target.exists():
        raise KinetixError(f"{target} already exists", fix="pick an empty folder")
    folder.mkdir(parents=True, exist_ok=True)
    target.write_text(TEMPLATE_HTML.read_text(encoding="utf-8"), encoding="utf-8")
    return target.resolve()
