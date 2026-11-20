"""An edit project: a folder with an `edit.html` written against the Kinetix runtime.

This module is the host side of that contract. It serves the folder on loopback, injects
the runtime at /kinetix.js, and answers the two things only Python can do for a page:
turn a clip path into an all-intra proxy (built on first request, cached after), and
stream an original media file for audio preview.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import TypedDict

from kinetix import cache, media, sfx, vendor
from kinetix.errors import KinetixError
from kinetix.proxy import build_proxy
from kinetix.serve import Handler, LocalServer, PostHandler, Route, serve
from kinetix.timeline import HIDDEN

RUNTIME_JS = Path(__file__).parent / "runtime" / "kinetix.js"
GLSL_DIR = Path(__file__).parent / "runtime" / "glsl"
# A library function is any top-level `<type> kx_name(` definition in a .glsl file.
_GLSL_DEF = re.compile(r"^\s*(?:float|vec[234]|int|bool|mat[234])\s+(kx_\w+)\s*\(", re.M)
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


class GlslFile(TypedDict):
    code: str
    needs: list[str]  # other toolkit files this one calls into


class GlslLibrary(TypedDict):
    files: dict[str, GlslFile]
    functions: dict[str, str]  # kx_* function name -> file that defines it


def glsl_library() -> GlslLibrary:
    """The GLSL toolkit as data for the page: {files: {name: {code, needs}}, functions: {fn: file}}.

    Shaders never import anything by hand: the runtime scans a shader for `kx_*` calls and
    prepends exactly the files that define them, plus their `// needs:` dependencies.
    """
    files: dict[str, GlslFile] = {}
    functions: dict[str, str] = {}
    for file in sorted(GLSL_DIR.glob("*.glsl")):
        code = file.read_text(encoding="utf-8")
        header = [line for line in code.splitlines() if line.startswith("// needs:")]
        needs = header[0].removeprefix("// needs:").split() if header else []
        files[file.stem] = GlslFile(code=code, needs=needs)
        for name in _GLSL_DEF.findall(code):
            if name in functions:
                where = f"{functions[name]} and {file.stem}"
                raise KinetixError(f"GLSL toolkit: {name} is defined in both {where}")
            functions[name] = file.stem
    return GlslLibrary(files=files, functions=functions)


def font_faces() -> list[dict[str, str]]:
    """The typefaces present on disk, as the runtime declares them (@font-face)."""
    return [
        {
            "family": font.family,
            "style": font.style,
            "weight": font.weight,
            "stretch": font.stretch,
            "src": f"/fonts/{font.asset.file}",
        }
        for font in vendor.present_fonts()
    ]


def runtime_source() -> bytes:
    """What the page loads as /kinetix.js: the runtime, the GLSL toolkit, the typefaces."""
    library = json.dumps(glsl_library(), separators=(",", ":")).replace("</", "<\\/")
    faces = json.dumps(font_faces(), separators=(",", ":")).replace("</", "<\\/")
    return (
        RUNTIME_JS.read_bytes()
        + (f"\nwindow.Kinetix.glsl = {library};\nwindow.Kinetix.declareFonts({faces});\n").encode()
    )


def runtime_hash() -> str:
    """Identity of the runtime + toolkit. Part of every segment key: pixels made by older
    runtime code must never be reused after it changes. (Snippet text a shader actually uses
    is also inside that shader's command hash, so this is belt and braces.)"""
    return hashlib.sha256(runtime_source()).hexdigest()[:16]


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
        # .kinetix* (edit history, variant pages) never changes what edit.html draws.
        if file.relative_to(root).parts[0].startswith(HIDDEN):
            continue
        stat = file.stat()
        digest.update(
            f"{file.relative_to(root).as_posix()}|{stat.st_size}|{stat.st_mtime_ns}\n".encode()
        )
    return digest.hexdigest()[:24]


def _source(edit: Path, query: dict[str, str]) -> Path:
    name = query.get("src", "")
    if sfx.is_sfx(name):  # a synthesised effect (C2): the same WAV the export mixes
        return sfx.path(name)
    # Paths in an edit are relative to its folder, so a project can be moved or shared.
    source = (edit.parent / name).resolve()
    if not name or not source.is_file():
        raise KinetixError(
            f"media file not found: {name!r} (looked at {source})",
            fix="use a path relative to the edit's folder",
        )
    return source


# Proxy heights an edit can ask for. An edit renders from frames at least as tall as its
# output (a 1080p export from the 720p analysis proxy was visibly soft), snapped to a few
# standard heights so odd edit sizes do not each build their own proxy, and never taller than
# the source. Edits at 720p and below share the analysis proxy.
PROXY_HEIGHTS = (720, 1080, 1440, 2160)


def proxy_height(edit_height: int) -> int:
    return next((h for h in PROXY_HEIGHTS if h >= edit_height), PROXY_HEIGHTS[-1])


def asset_manifest(source: Path, edit_height: int = 720) -> dict[str, object]:
    """What the runtime needs to decode ``source`` frame by frame, for an edit this tall."""
    info = media.probe(source)
    if info.video is None:
        raise KinetixError(f"{source.name} has no video stream", fix="pass a video file")
    proxy = build_proxy(info, height=proxy_height(edit_height))
    stream = Path(proxy.path)
    matrix, primaries, transfer, full = info.video.color
    return {
        # Content key: changes exactly when footage, format or colour reading changes (a
        # segment rendered under the old colour reading must not be reused).
        "key": f"{stream.stem}.{matrix}.{int(full)}",
        # The proxy keeps the source's YUV values, so the source's colour space decodes it.
        "colorSpace": {
            "matrix": matrix,
            "primaries": primaries,
            "transfer": transfer,
            "fullRange": full,
        },
        "url": f"/{ASSET_MOUNT}/{stream.name}",
        "codec": proxy.codec,
        "width": proxy.width,
        "height": proxy.height,
        "fps": [proxy.fps_num, proxy.fps_den],
        "size": stream.stat().st_size,
        # offsets: byte offset of each frame; keys: frames decoding can start at.
        **json.loads(Path(proxy.index).read_text(encoding="utf-8")),
    }


@contextmanager
def hosted(
    edit: Path,
    *,
    sink: Path | None = None,
    handlers: Mapping[str, Handler] | None = None,
    posts: Mapping[str, PostHandler] | None = None,
) -> Generator[LocalServer]:
    """Serve an edit project. Yields the server; the page is at ``server.url(EDIT_FILE)``.
    ``handlers`` / ``posts``: more endpoints next to the edit (the Studio's)."""

    def asset(query: dict[str, str]) -> Route:
        height = query.get("height", "")
        manifest = asset_manifest(_source(edit, query), int(height) if height.isdigit() else 720)
        return json.dumps(manifest, separators=(",", ":")).encode("utf-8"), "application/json"

    def original(query: dict[str, str]) -> Path:
        return _source(edit, query)

    def data_script(query: dict[str, str]) -> Route:
        return json_script(edit, query.get("src", ""), query.get("as", ""))

    runtime: Route = (runtime_source(), "text/javascript; charset=utf-8")
    with serve(
        root=edit.parent,
        routes={"/kinetix.js": runtime},
        # /lib/<file>: the pinned web libraries (vendor.toml [libs]), offline and cached.
        mounts={
            ASSET_MOUNT: cache.folder("proxy"),
            "lib": vendor.libs_dir(),
            "fonts": vendor.fonts_dir(),
        },
        handlers={
            "/__kinetix/asset": asset,
            "/__kinetix/media": original,
            "/__kinetix/json": data_script,
            **(handlers or {}),
        },
        posts=posts,
        sink=sink,
    ) as server:
        yield server


_IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*$")


def json_script(edit: Path, src: str, name: str) -> Route:
    """A JSON file of the edit as a classic script: `window[name] = <json>;`. Loaded with
    `<script src="/__kinetix/json?src=timeline.json&as=TIMELINE">`, the data exists before
    the next script runs, so it can size the edit (`K.edit({frames: TIMELINE.frames})`);
    `k.data` only resolves before frame 0. Re-read on every load: patches show at once."""
    if not _IDENTIFIER.match(name):
        raise KinetixError(f"as={name!r} is not a JS identifier", fix="e.g. as=TIMELINE")
    file = (edit.parent / src).resolve()
    if not src or edit.parent.resolve() not in file.parents or not file.is_file():
        raise KinetixError(f"data file not found: {src!r}", fix="a path relative to edit.html")
    text = file.read_bytes().decode("utf-8")
    try:
        json.loads(text)
    except json.JSONDecodeError as exc:
        fix = f'uv run kinetix undo "{edit.parent}"'
        raise KinetixError(f"{src} is not valid JSON: {exc}", fix=fix) from exc
    body = f"window.{name} = {text};\n"  # an external script: no "</script>" hazard
    return body.encode("utf-8"), "text/javascript; charset=utf-8"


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
