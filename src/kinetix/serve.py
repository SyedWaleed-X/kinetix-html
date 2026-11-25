"""Tiny loopback HTTP server for edit.html, proxies and the export harness.

Why not file://: WebCodecs, SharedArrayBuffer and fetch() of sibling assets all need a
secure context. http://127.0.0.1 is one; file:// is not reliable. The server binds to
loopback only, serves byte ranges (video seeking) and sends COOP/COEP so pages are
cross-origin isolated. With a ``sink`` directory it also accepts `PUT /__sink/<name>`,
which is how the export page hands encoded segments back to Python. ``handlers`` are
small GET endpoints (path -> function of the query) for things only Python can do, such
as building a video proxy the moment an edit asks for it.
"""

from __future__ import annotations

import functools
import hashlib
import io
import mimetypes
import re
import socket
import sys
import threading
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast
from urllib.parse import parse_qs, quote, unquote, urlsplit

from kinetix import cache
from kinetix.errors import KinetixError

LOOPBACK = "127.0.0.1"
_RANGE = re.compile(r"bytes=(\d*)-(\d*)$")
_CHUNK = 1 << 16
SINK_PREFIX = "/__sink/"
# A file name, optionally inside ONE existing sub-folder of the sink ("segments/x.h264"):
# no "..", no absolute paths, no deeper nesting.
_SINK_NAME = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9_-]*/)?[A-Za-z0-9][A-Za-z0-9._-]*$")

Route = tuple[bytes, str]  # (body, content-type)
# A handler answers GET <path>?<query>. It returns a body, or a file to stream (with
# Range support). Raising KinetixError becomes a 400 whose body is the message + fix.
Handler = Callable[[dict[str, str]], Route | Path]
# A post handler answers POST <path>?<query> with the request body (the Studio's edits).
PostHandler = Callable[[dict[str, str], bytes], Route]
_MAX_POST = 1 << 20  # edits are a few hundred bytes of JSON


def parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    """Resolve a single `Range: bytes=a-b` header to an inclusive (start, end), or None."""
    match = _RANGE.match(header.strip()) if header else None
    if not match or size == 0:
        return None
    first, last = match.groups()
    if not first and not last:
        return None
    if not first:  # suffix form: last N bytes
        start, end = max(size - int(last), 0), size - 1
    else:
        start, end = int(first), min(int(last), size - 1) if last else size - 1
    return (start, end) if start <= end < size else None


# A file up to this size is read once, and those very bytes are hashed, kept and sent: what the
# page got is what is recorded, whatever happens to the file meanwhile.
_WHOLE = 8 << 20
# What a page loads to be looked at by nothing but the ear (a preview's audio): not identity.
_UNSEEN = frozenset({"audio", "track"})


@dataclass(frozen=True, slots=True)
class Fetched:
    """One file a page load fetched."""

    dest: str  # Sec-Fetch-Dest: document, script, style, image, font, empty (fetch), ...
    sha256: str  # of the bytes sent
    file: Path | None  # None: made by a handler
    text: bytes  # a document's, script's or stylesheet's bytes (b"" for anything else)


@functools.lru_cache(maxsize=512)
def _sha_of(file: Path, _state: tuple[int, int, int]) -> str:
    return cache.file_sha256(file)


@dataclass(slots=True)
class Record:
    """What the page now loaded fetched (`clear` it before a navigation)."""

    files: dict[str, Fetched] = field(default_factory=dict)  # unquoted URL path -> what it was
    changed: list[str] = field(default_factory=list)  # paths that came out two ways in one load

    def clear(self) -> None:
        self.files.clear()
        self.changed.clear()

    def add(self, path: str, what: Fetched) -> None:
        before = self.files.setdefault(path, what)
        if before.sha256 != what.sha256 and path not in self.changed:
            self.changed.append(path)


SHUTDOWN_POLL_S = 0.05  # how long closing a server may wait for its loop


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        routes: Mapping[str, Route],
        root: Path | None,
        sink: Path | None,
        mounts: Mapping[str, Path],
        handlers: Mapping[str, Handler],
        posts: Mapping[str, PostHandler],
    ) -> None:
        super().__init__((LOOPBACK, 0), _Handler)
        self.routes = dict(routes)
        self.handlers = dict(handlers)
        self.posts = dict(posts)
        self.root = root.resolve() if root else None
        self.sink = sink.resolve() if sink else None
        self.mounts = {f"/{name.strip('/')}/": folder.resolve() for name, folder in mounts.items()}
        self.record = Record()

    def find(self, url_path: str) -> Path | None:
        """The file an (unquoted) URL path names: the edit's own first, then a mount's. An
        edit with its own `lib/` or `fonts/` folder was shadowed by ours (F-38)."""
        places = [(self.root, url_path.lstrip("/"))]
        for prefix, folder in self.mounts.items():
            if url_path.startswith(prefix):
                places.append((folder, url_path[len(prefix) :]))
        for root, relative in places:
            if root is None:
                continue
            target = (root / relative).resolve()
            inside = target == root or root in target.parents  # blocks ../ traversal
            if inside and target.is_file():
                return target
        return None

    def handle_error(
        self, request: socket.socket | tuple[bytes, socket.socket], client_address: object
    ) -> None:
        # Chrome drops idle keep-alive connections when a page closes: the next readline
        # raises ConnectionAbortedError, which socketserver printed as a traceback after
        # every CLI render. Routine, like an aborted Range write; anything else still prints.
        if isinstance(
            sys.exc_info()[1], ConnectionAbortedError | ConnectionResetError | BrokenPipeError
        ):
            return
        super().handle_error(request, client_address)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:
        return  # quiet by design; failures surface as HTTP status codes to the caller

    @property
    def _app(self) -> _Server:
        return cast(_Server, self.server)

    def do_GET(self) -> None:
        self._respond(send_body=True)

    def do_HEAD(self) -> None:
        self._respond(send_body=False)

    def do_POST(self) -> None:
        split = urlsplit(self.path)
        handler = self._app.posts.get(unquote(split.path))
        length = int(self.headers.get("Content-Length") or 0)
        if handler is None or not 0 <= length <= _MAX_POST:
            self._send_text(HTTPStatus.NOT_FOUND, "not found", send_body=True)
            return
        # A web page on any other origin can POST to a loopback port (no CORS preflight for
        # text/plain). Our pages are served by this server: a foreign Origin is refused, so a
        # website can never draft, export or patch through a Studio left open. Tools without
        # an Origin header (urllib, curl, tests) are local processes, already trusted.
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{LOOPBACK}:{self._app.server_port}":
            self._send_text(HTTPStatus.FORBIDDEN, "foreign origin", send_body=True)
            return
        body = self.rfile.read(length)
        query = {k: v[-1] for k, v in parse_qs(split.query).items()}
        try:
            payload, ctype = handler(query, body)
        except KinetixError as exc:
            message = f"{exc} (fix: {exc.fix})" if exc.fix else str(exc)
            self._send_text(HTTPStatus.BAD_REQUEST, message, send_body=True)
            return
        except OSError as exc:  # a dropped connection reads as "failed to fetch" in the page
            self._send_text(
                HTTPStatus.INTERNAL_SERVER_ERROR, f"{type(exc).__name__}: {exc}", send_body=True
            )
            return
        self._head(HTTPStatus.OK, ctype, len(payload), {})
        self.wfile.write(payload)

    def do_PUT(self) -> None:
        url_path = unquote(urlsplit(self.path).path)
        name = url_path.removeprefix(SINK_PREFIX)
        sink = self._app.sink
        length = int(self.headers.get("Content-Length") or -1)
        valid = sink is not None and url_path.startswith(SINK_PREFIX) and _SINK_NAME.match(name)
        if not valid or sink is None or not (sink / name).parent.is_dir():
            self._head(HTTPStatus.NOT_FOUND, "text/plain", 0, {})
            return
        if length < 0:
            self._head(HTTPStatus.LENGTH_REQUIRED, "text/plain", 0, {})
            return
        # Write-then-rename: a reader must never see a partially received segment under
        # its final name, because a present file is trusted as a finished cache entry.
        partial = sink / f"{name}.part"
        with partial.open("wb") as out:
            remaining = length
            while remaining > 0:
                chunk = self.rfile.read(min(_CHUNK, remaining))
                if not chunk:
                    break
                out.write(chunk)
                remaining -= len(chunk)
        if remaining:
            partial.unlink(missing_ok=True)
            self._head(HTTPStatus.BAD_REQUEST, "text/plain", 0, {})
            return
        partial.replace(sink / name)
        self._head(HTTPStatus.NO_CONTENT, "text/plain", 0, {})

    def _head(self, status: HTTPStatus, ctype: str, length: int, extra: Mapping[str, str]) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        for key, value in extra.items():
            self.send_header(key, value)
        self.end_headers()

    def _respond(self, *, send_body: bool) -> None:
        url_path = unquote(urlsplit(self.path).path)
        route = self._app.routes.get(url_path)
        if route is not None:
            body, ctype = route
            self._head(HTTPStatus.OK, ctype, len(body), {})
            if send_body:
                self.wfile.write(body)
            return
        handler = self._app.handlers.get(url_path)
        if handler is not None:
            query = {k: v[-1] for k, v in parse_qs(urlsplit(self.path).query).items()}
            try:
                answer = handler(query)
            except KinetixError as exc:
                message = f"{exc} (fix: {exc.fix})" if exc.fix else str(exc)
                self._send_text(HTTPStatus.BAD_REQUEST, message, send_body=send_body)
                return
            except OSError as exc:
                # Without this the connection just drops and the page sees "failed to fetch".
                text = f"{type(exc).__name__}: {exc}"
                self._send_text(HTTPStatus.INTERNAL_SERVER_ERROR, text, send_body=send_body)
                return
            if isinstance(answer, Path):
                self._send_file(answer, send_body=send_body)
            else:
                body, ctype = answer
                # A script we make is data (timeline.json); the runtime is in every key already.
                made = self.headers.get("Sec-Fetch-Dest") == "script" and url_path != "/kinetix.js"
                if made:  # data made into a script
                    sha = hashlib.sha256(body).hexdigest()
                    self._app.record.add(unquote(self.path), Fetched("script", sha, None, b""))
                self._head(HTTPStatus.OK, ctype, len(body), {})
                if send_body:
                    self.wfile.write(body)
            return
        file = self._app.find(url_path)
        if file is None:
            self._send_text(HTTPStatus.NOT_FOUND, "not found", send_body=send_body)
            return
        self._send_file(file, send_body=send_body, data=self._note(url_path, file))

    def _note(self, url_path: str, file: Path) -> bytes | None:
        """Record the file this page load is about to get; its bytes if they were read whole."""
        dest = self.headers.get("Sec-Fetch-Dest", "empty")
        # A mount with a name of ours ("__assets") holds files named by their content.
        if self.command != "GET" or url_path.startswith("/__") or dest in _UNSEEN:
            return None
        root = self._app.root
        own = root is not None and root in file.parents
        # The edit's own files are read and hashed as sent; a mount's (fonts, libraries) are
        # pinned: one hash per file state (6 MB of typefaces on every load otherwise).
        data = file.read_bytes() if own and file.stat().st_size <= _WHOLE else None
        sha = (
            _sha_of(file, cache.file_state(file))
            if data is None
            else hashlib.sha256(data).hexdigest()
        )
        text = data if data is not None and dest in ("document", "script", "style") else b""
        self._app.record.add(url_path, Fetched(dest, sha, file, text))
        return data

    def _send_text(self, status: HTTPStatus, text: str, *, send_body: bool) -> None:
        body = text.encode("utf-8")
        self._head(status, "text/plain; charset=utf-8", len(body), {})
        if send_body:
            self.wfile.write(body)

    def _send_file(self, file: Path, *, send_body: bool, data: bytes | None = None) -> None:
        size = file.stat().st_size if data is None else len(data)
        ctype = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        span = parse_range(self.headers.get("Range"), size)
        start, end = span if span else (0, size - 1)
        length = end - start + 1 if size else 0
        if span:
            content_range = {"Content-Range": f"bytes {start}-{end}/{size}"}
            self._head(HTTPStatus.PARTIAL_CONTENT, ctype, length, content_range)
        else:
            self._head(HTTPStatus.OK, ctype, length, {})
        if not send_body:
            return
        with file.open("rb") if data is None else io.BytesIO(data) as handle:
            handle.seek(start)
            remaining = length
            while remaining > 0:
                chunk = handle.read(min(_CHUNK, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                    # The page dropped a Range request it no longer needs (a seek, a closed
                    # tab): routine, not an error worth a traceback in the user's terminal.
                    return
                remaining -= len(chunk)


@dataclass(frozen=True, slots=True)
class LocalServer:
    port: int
    record: Record  # what the page it serves fetched
    find: Callable[[str], Path | None]  # the file an unquoted URL path names

    @property
    def origin(self) -> str:
        return f"http://{LOOPBACK}:{self.port}"

    def url(self, path: str = "/") -> str:
        return f"{self.origin}/{path.lstrip('/')}"

    def page(self, name: str) -> str:
        """The URL of a file by its name: `take #2.html` is not a path and a fragment (F-37)."""
        return self.url(quote(name))


@contextmanager
def serve(
    *,
    routes: Mapping[str, Route] | None = None,
    root: Path | None = None,
    sink: Path | None = None,
    mounts: Mapping[str, Path] | None = None,
    handlers: Mapping[str, Handler] | None = None,
    posts: Mapping[str, PostHandler] | None = None,
) -> Generator[LocalServer]:
    """Serve ``routes`` and/or files under ``root`` on an ephemeral loopback port.

    ``sink``: directory that receives `PUT /__sink/<name>` uploads (must already exist).
    ``mounts``: URL prefix -> directory, e.g. {"assets": proxy_dir} serves /assets/<file>.
    ``handlers``: exact path -> function(query) for dynamic GET endpoints.
    ``posts``: exact path -> function(query, body) for POST endpoints (Studio edits).
    """
    server = _Server(routes or {}, root, sink, mounts or {}, handlers or {}, posts or {})
    # shutdown() waits for serve_forever's next poll: at the default 0.5 s every closed tab
    # (a session keeps 4, so each new edit closes one) cost ~0.25 s on average, measured
    # 290 -> 513-800 ms per look at a fresh edit (bench/bench_look.py). An idle wake-up
    # every 50 ms is a select() call: nothing next to that.
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": SHUTDOWN_POLL_S},
        name="kinetix-serve", daemon=True,
    )  # fmt: skip
    thread.start()
    try:
        yield LocalServer(server.server_address[1], server.record, server.find)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
