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
from collections.abc import Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict
from urllib.parse import unquote

from kinetix import cache, codeprint, media, sfx, vendor
from kinetix.errors import KinetixError
from kinetix.proxy import build_proxy
from kinetix.serve import Fetched, Handler, LocalServer, PostHandler, Route, serve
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


def runtime_source(named: Iterable[str] = ()) -> bytes:
    """What the page loads as /kinetix.js: the runtime, the GLSL toolkit, the typefaces."""
    library = json.dumps(glsl_library(), separators=(",", ":")).replace("</", "<\\/")
    faces = json.dumps(font_faces(), separators=(",", ":")).replace("</", "<\\/")
    families = json.dumps(sorted(set(named)))
    declare = f"window.Kinetix.declareFonts({faces}, {families});"
    return RUNTIME_JS.read_bytes() + (f"\nwindow.Kinetix.glsl = {library};\n{declare}\n").encode()


def runtime_hash() -> str:
    """Identity of the runtime + toolkit. Part of every segment key: pixels made by older
    runtime code must never be reused after it changes. (Snippet text a shader actually uses
    is also inside that shader's command hash, so this is belt and braces.)"""
    return hashlib.sha256(runtime_source()).hexdigest()[:16]


def _files(edit: Path, exclude: Path | None) -> list[Path]:
    root = edit.parent
    skip = exclude.resolve() if exclude is not None else None
    return [
        file
        for file in sorted(root.rglob("*"))
        # .kinetix* (edit history, variant pages) never changes what edit.html draws.
        if not file.relative_to(root).parts[0].startswith(HIDDEN)
        and file.is_file()
        and not (skip is not None and file.name == skip.name and file.resolve() == skip)
    ]


def _states(edit: Path, files: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    for file in files:
        state = "|".join(map(str, cache.file_state(file)))
        digest.update(f"{file.relative_to(edit.parent).as_posix()}|{state}\n".encode())
    return digest.hexdigest()[:24]


def fingerprint(edit: Path, *, exclude: Path | None = None) -> str:
    """Cheap identity of the project's files: (relative path, `cache.file_state`) of everything.
    Skips the browser entirely when nothing changed since the last export."""
    return _states(edit, _files(edit, exclude))


class Planned(TypedDict):
    """One segment as the runtime plans it: what its commands do not spell out."""

    start: int
    end: int
    hash: str
    paths: list[str]  # URL paths of the files its DOM layers can see
    html: bool  # draws a DOM layer
    code: bool  # draws a keyed canvas
    all: bool  # draws what only the whole edit explains (unkeyed canvas, rAF code)


class PlannedEdit(TypedDict):
    """The part of the runtime's plan a closure needs."""

    segments: list[Planned]
    data: list[str]  # k.data files
    faces: list[str]  # files the @font-face rules name


@dataclass(frozen=True, slots=True)
class Closure:
    """Every byte one page load could show, by content (V11-12). A segment is bound to the part
    of it the segment can see: `bind`."""

    files: dict[str, str]  # URL path -> sha256, as served
    code: str  # the scripts and what they load (textures, models): what a keyed canvas can see
    everything: str  # the whole edit: what an unkeyed canvas or rAF code can see
    fonts: list[str]  # typefaces no @font-face rule names (made by code): any type can see them

    def bind(self, segment: Planned, server: LocalServer) -> list[object]:
        """What to add to a planned segment's identity (runtime `plan`)."""
        seen = {*segment["paths"], *(self.fonts if segment["html"] else [])}
        bound: list[object] = [[p, self._sha(p, server)] for p in sorted(seen)]
        if segment["all"]:
            return [*bound, self.everything]
        return [*bound, self.code] if segment["code"] else bound

    def _sha(self, path: str, server: LocalServer) -> str:
        path = unquote(path)
        if path in self.files:
            return self.files[path]
        file = server.find(path)  # named by the picture, not fetched yet
        return cache.file_sha256(file) if file else "absent"


def closure(
    edit: Path, server: LocalServer, plan: PlannedEdit, late: list[str], out: Path
) -> Closure:
    """The closure of the page now loaded. ``plan``: the runtime's (its `data` files and @font-face
    `faces`); ``late``: paths an earlier export saw fetched only while rendering."""
    record = dict(server.record.files)
    for path in late:
        file = server.find(path)
        if path not in record and file:
            record[path] = Fetched("empty", cache.file_sha256(file), file, b"")
    data = set(map(unquote, plan["data"]))
    code: list[object] = []
    rest: list[object] = []
    for path, got in sorted(record.items()):
        text = got.text.decode("utf-8", "replace")
        # A pinned library is its bytes; only the author's own files are read for comments.
        own = bool(text) and got.file is not None and edit.parent in got.file.parents
        if got.dest == "document":
            code.append(codeprint.page_scripts(text))
            rest.append(codeprint.page(text))
        elif got.file is None or path in data:
            # Data the author hands to the page (timeline.json, k.data): a keyed canvas names
            # what it takes from them in its key, or every patch would re-render it all.
            rest.append([path, got.sha256])
        elif got.dest == "style":
            rest.append([path, codeprint.style(text) if own else got.sha256])
        elif not _pinned(got.file):  # the typefaces (by sha256)
            script = own and got.dest == "script"
            code.append([path, codeprint.script(text) if script else got.sha256])
    unfetched: list[Path] = []
    if any(segment["all"] for segment in plan["segments"]):  # a folder walk (~35 ms, 160 files)
        fetched = {got.file for got in record.values()}
        unfetched = [f for f in _files(edit, out) if f.resolve() not in fetched]
    named = set(map(unquote, plan["faces"]))
    return Closure(
        files={path: got.sha256 for path, got in record.items()},
        code=cache.key_of(code),
        everything=cache.key_of(code, rest, _states(edit, unfetched)),
        fonts=sorted(
            path
            for path, got in record.items()
            if got.dest == "font" and path not in named and not _pinned(got.file)
        ),
    )


def _pinned(file: Path | None) -> bool:
    return file is not None and vendor.fonts_dir().resolve() in file.parents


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

    def runtime(_query: dict[str, str]) -> Route:
        texts = [edit, *edit.parent.glob("*.css"), *edit.parent.glob("*.js")]
        text = "".join(f.read_text(encoding="utf-8", errors="replace") for f in texts)
        named = [f["family"] for f in font_faces() if f["family"] in text]
        return runtime_source(named), "text/javascript; charset=utf-8"

    with serve(
        root=edit.parent,
        # /lib/<file>: the pinned web libraries (vendor.toml [libs]), offline and cached.
        mounts={
            ASSET_MOUNT: cache.folder("proxy"),
            "lib": vendor.libs_dir(),
            "fonts": vendor.fonts_dir(),
        },
        handlers={
            "/kinetix.js": runtime,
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
    return server.page(edit.name)


def create(folder: Path) -> Path:
    """Scaffold a new edit project and return its edit.html."""
    target = folder / EDIT_FILE
    if target.exists():
        raise KinetixError(f"{target} already exists", fix="pick an empty folder")
    folder.mkdir(parents=True, exist_ok=True)
    target.write_text(TEMPLATE_HTML.read_text(encoding="utf-8"), encoding="utf-8")
    return target.resolve()
