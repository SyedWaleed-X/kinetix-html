"""Tiny loopback HTTP server for edit.html, proxies and the export harness.

Why not file://: WebCodecs, SharedArrayBuffer and fetch() of sibling assets all need a
secure context. http://127.0.0.1 is one; file:// is not reliable. The server binds to
loopback only, serves byte ranges (video seeking) and sends COOP/COEP so pages are
cross-origin isolated. With a ``sink`` directory it also accepts `PUT /__sink/<name>`,
which is how the export page hands encoded segments back to Python. ``handlers`` are
small GET endpoints (path -> function of the query) for things only Python can do, such
as building a video proxy the moment an edit asks for it.

Loopback is a public address (law 9, ADR-111): any web page can make a browser send requests
here, and a DNS-rebound name reaches this port as its own origin. So every request passes one
gate before any route runs: the Host must name this server, a per-server 128-bit token must
come with it (the `kx` query or `X-Kinetix-Token` header, which set a SameSite=Strict HttpOnly
cookie for the page's own sub-requests), a write must carry the token explicitly and no foreign
Origin, and every refusal closes the connection (an unread body must never become the next
request). URL and media paths are checked as text before the file system sees them.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import hmac
import io
import mimetypes
import re
import secrets
import socket
import sys
import threading
from collections.abc import Callable, Generator, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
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
# What a page may upload, and nothing else: an export's segments, a rendered frame, lint's
# type plates (runtime: segment upload, savePng, measureType). A free name let any page rewrite
# the cache's own files, such as the memo of file identities `index/sha256.json` (F-15).
_SINK_NAME = re.compile(
    r"(?:segments/[\w-]{1,96}\.h264|frames/[\w-]{1,96}\.png|lint-plates/[\w-]{1,96}\.jpg)",
    re.ASCII,
)
MAX_SINK = 256 << 20  # one upload: a 1 s segment at 400 Mbps is 50 MB, a 4K PNG ~25 MB
TOKEN_QUERY = "kx"  # noqa: S105 (names, not secrets)
TOKEN_HEADER = "X-Kinetix-Token"  # noqa: S105
TOKEN_SLOT = "%%KX_TOKEN%%"  # noqa: S105 (becomes the token in pages and scripts we make)
CSP_SCRIPTS = "%%SCRIPTS%%"  # replaced by the hashes of a page's inline scripts
# Every socket read or write waits at most this long: a half-open socket (slowloris) or a
# silent keep-alive connection lets its thread go (F-15: 400 such sockets held 402 threads).
SOCKET_TIMEOUT_S = 15.0
# At most this many requests are served at once; the next connection is closed at once. A
# page opens 6 connections per host, the Studio's player 6 more.
MAX_THREADS = 64
_INLINE_SCRIPT = re.compile(rb"<script>(.*?)</script>", re.S)
# Windows names a file many ways besides its own: an 8.3 alias (EDIT~1.HTM), a trailing dot
# or space, a device (NUL, COM1). Each is refused as text, before any file system call.
_ALIAS = re.compile(r"~\d|[. ]$|^(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)", re.I)


# The hidden files we write and a page must load: a variant page and its data (api.variants).
# Every other dotfile stays refused (history, .git, .env).
_OURS = re.compile(
    r"\.kinetix-variant-[0-9a-f]{8,64}\.html|\.kinetix/variants/[0-9a-f]{8,64}\.json"
)


def clean_parts(name: str, *, parents: bool = False) -> list[str] | None:
    """The segments of a relative path, or None if it could name anything but a file under its
    folder: absolute, drive (`C:`), UNC (`//host`, `\\\\host`), ADS (`a::$DATA`), backslash,
    dotfile, alias. ``parents``: `..` segments allowed (a media path an edit declares).
    Pure text: a UNC path must never reach the file system (F-14: an SMB connect)."""
    if not name or "\\" in name or ":" in name or "\0" in name or name.startswith("/"):
        return None
    parts = name.split("/")
    if _OURS.fullmatch(name):
        return parts
    for part in parts:
        if part == ".." and parents:
            continue
        if not part or part.startswith(".") or _ALIAS.search(part):
            return None
    return parts


def inside(root: Path, parts: list[str]) -> Path | None:
    """The file ``parts`` names under ``root`` if, links followed, it is still under it."""
    target = root.joinpath(*parts).resolve()
    return target if root in target.parents and target.is_file() else None


Route = tuple[bytes, str]  # (body, content-type)
# A handler answers GET <path>?<query>. It returns a body, or a file to stream (with
# Range support). Raising KinetixError becomes a 400 whose body is the message + fix.
Handler = Callable[[dict[str, str]], Route | Path]
# A post handler answers POST <path>?<query> with the request body (the Studio's edits).
PostHandler = Callable[[dict[str, str], bytes], Route]
# A stream answers GET <path> with server-sent events: each item it yields is written and
# flushed as it comes (the Studio's /events, V11-14). It ends when the generator does.
Stream = Callable[[dict[str, str]], Iterator[bytes]]
MAX_STREAMS = 8  # open event streams per server: each holds a thread of MAX_THREADS
_MAX_POST = 1 << 20  # edits are a few hundred bytes of JSON


def _bad(exc: Exception) -> str:
    """A request a handler could not use, as a 400 the page can show (F-44: these dropped the
    socket). A KeyError's text is the missing field's name."""
    what = f"missing field {exc}" if isinstance(exc, KeyError) else f"{type(exc).__name__}: {exc}"
    return f"bad request: {what} (fix: send the fields this route takes)"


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
    # A page opens many connections at once; at the default backlog of 5 the rest wait out
    # TCP's SYN retries (1 s, 2 s, ...): 150 connections took 11.6 s under a loaded gate.
    request_queue_size = 128

    def __init__(
        self,
        routes: Mapping[str, Route],
        root: Path | None,
        sink: Path | None,
        mounts: Mapping[str, Path],
        handlers: Mapping[str, Handler],
        posts: Mapping[str, PostHandler],
        csp: str,
        streams: Mapping[str, Stream],
    ) -> None:
        super().__init__((LOOPBACK, 0), _Handler)
        self.routes = dict(routes)
        self.handlers = dict(handlers)
        self.posts = dict(posts)
        self.streams = dict(streams)
        self.stream_slots = threading.BoundedSemaphore(MAX_STREAMS)
        self.root = root.resolve() if root else None
        self.sink = sink.resolve() if sink else None
        self.mounts = {f"/{name.strip('/')}/": folder.resolve() for name, folder in mounts.items()}
        self.record = Record()
        self.csp = csp
        self.token = secrets.token_hex(16)  # 128 bits, this server's lifetime only
        port = self.server_address[1]
        self.cookie = f"kx{port}"  # cookies ignore ports: one name per server
        self.hosts = frozenset({f"{LOOPBACK}:{port}", f"localhost:{port}"})
        self.origins = frozenset(f"http://{host}" for host in self.hosts)
        self.slots = threading.BoundedSemaphore(MAX_THREADS)

    def table(self) -> tuple[tuple[str, str], ...]:
        """Every (method, path) this server answers: a route nobody listed cannot exist."""
        rows = [("GET", path) for path in [*self.routes, *self.handlers, *self.streams]]
        rows += [("POST", path) for path in self.posts]
        rows += [("GET", f"{prefix}<file>") for prefix in self.mounts]
        rows += [("GET", "/<file>")] if self.root else []
        return (*rows, *([("PUT", f"{SINK_PREFIX}<name>")] if self.sink else []))

    def find(self, url_path: str) -> Path | None:
        """The file an (unquoted) URL path names: the edit's own first, then a mount's. An
        edit with its own `lib/` or `fonts/` folder was shadowed by ours (F-38)."""
        places = [(self.root, url_path.removeprefix("/"))]
        for prefix, folder in self.mounts.items():
            if url_path.startswith(prefix):
                places.append((folder, url_path[len(prefix) :]))
        for root, relative in places:
            parts = clean_parts(relative)
            if root is None or parts is None:
                continue
            found = inside(root, parts)
            if found:
                return found
        return None

    def process_request(
        self, request: socket.socket | tuple[bytes, socket.socket], client_address: object
    ) -> None:
        if not self.slots.acquire(blocking=False):  # full: refuse rather than queue (F-15)
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(
        self, request: socket.socket | tuple[bytes, socket.socket], client_address: object
    ) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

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

    fresh_cookie = False  # this request proved the token explicitly: hand the page its cookie
    unread = 0  # body bytes of this request nobody has read yet

    def log_message(self, format: str, *args: object) -> None:
        return  # quiet by design; failures surface as HTTP status codes to the caller

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(SOCKET_TIMEOUT_S)  # read at connect time: tests shorten it

    @property
    def _app(self) -> _Server:
        return cast(_Server, self.server)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        self.close_connection = True  # a malformed or unknown request: its body is unread
        super().send_error(code, message, explain)

    def _length(self) -> int | None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        return length if length >= 0 else None

    def _admitted(self, *, write: bool) -> bool:
        """The gate every request passes before any route runs (ADR-111). Refuses (and closes
        the connection) unless the Host names this server and the token comes along: as the
        `kx` query or header, or (reads only) the cookie those set. A write also needs the
        token explicitly and no foreign Origin: a cookie is sent by the browser on its own."""
        app = self._app
        self.unread = self._length() or 0
        if (self.headers.get("Host") or "").lower() not in app.hosts:
            # DNS rebinding: a page on rebind.test:port is same-origin with this port.
            self._send_text(HTTPStatus.MISDIRECTED_REQUEST, "unknown Host", send_body=True)
            return False
        query = parse_qs(urlsplit(self.path).query).get(TOKEN_QUERY, [""])[-1]
        explicit = self.headers.get(TOKEN_HEADER) or query
        proved = hmac.compare_digest(explicit.encode(), app.token.encode())
        jar = SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie") or "")
        except CookieError:
            jar.clear()
        held = app.cookie in jar and hmac.compare_digest(
            jar[app.cookie].value.encode(), app.token.encode()
        )
        origin = self.headers.get("Origin")
        if write and origin is not None and origin not in app.origins:
            self._send_text(HTTPStatus.FORBIDDEN, "foreign origin", send_body=True)
            return False
        # Another port of this address is the same site: a page there (the Studio's player)
        # carries our cookie on its sub-requests. Only navigations may lean on the cookie.
        site = self.headers.get("Sec-Fetch-Site", "")
        sideways = site in ("same-site", "cross-site") and (
            self.headers.get("Sec-Fetch-Mode") != "navigate"
        )
        if not proved and (write or not held or sideways):
            self._send_text(HTTPStatus.UNAUTHORIZED, "token required", send_body=True)
            return False
        self.fresh_cookie = proved and not held
        return True

    def do_GET(self) -> None:
        if self._admitted(write=False):
            self._respond(send_body=True)

    def do_HEAD(self) -> None:
        if self._admitted(write=False):
            self._respond(send_body=False)

    def do_POST(self) -> None:
        if not self._admitted(write=True):
            return
        split = urlsplit(self.path)
        handler = self._app.posts.get(unquote(split.path))
        length = self._length()
        if handler is None:
            self._send_text(HTTPStatus.NOT_FOUND, "not found", send_body=True)
            return
        if length is None or length > _MAX_POST:
            self._send_text(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too large", send_body=True)
            return
        body = self.rfile.read(length)
        self.unread = 0
        query = {k: v[-1] for k, v in parse_qs(split.query).items()}
        try:
            payload, ctype = handler(query, body)
        except KinetixError as exc:
            message = f"{exc} (fix: {exc.fix})" if exc.fix else str(exc)
            self._send_text(HTTPStatus.BAD_REQUEST, message, send_body=True)
            return
        except (ValueError, LookupError, TypeError) as exc:
            self._send_text(HTTPStatus.BAD_REQUEST, _bad(exc), send_body=True)
            return
        except OSError as exc:  # a dropped connection reads as "failed to fetch" in the page
            self._send_text(
                HTTPStatus.INTERNAL_SERVER_ERROR, f"{type(exc).__name__}: {exc}", send_body=True
            )
            return
        self._head(HTTPStatus.OK, ctype, len(payload), {})
        self.wfile.write(payload)

    def do_PUT(self) -> None:
        if not self._admitted(write=True):
            return
        url_path = unquote(urlsplit(self.path).path)
        name = url_path.removeprefix(SINK_PREFIX)
        sink = self._app.sink
        valid = sink is not None and url_path.startswith(SINK_PREFIX) and _SINK_NAME.fullmatch(name)
        if not valid or sink is None or not (sink / name).parent.is_dir():
            self._head(HTTPStatus.NOT_FOUND, "text/plain", 0, {})
            return
        if "Content-Length" not in self.headers or self._length() is None:
            self._head(HTTPStatus.LENGTH_REQUIRED, "text/plain", 0, {})
            return
        length = self._length() or 0
        if length > MAX_SINK:  # refused before a byte of it is read
            self._head(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "text/plain", 0, {})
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
        self.unread = 0
        if remaining:
            partial.unlink(missing_ok=True)
            self._head(HTTPStatus.BAD_REQUEST, "text/plain", 0, {})
            return
        partial.replace(sink / name)
        self._head(HTTPStatus.NO_CONTENT, "text/plain", 0, {})

    def _head(
        self, status: HTTPStatus, ctype: str, length: int | None, extra: Mapping[str, str]
    ) -> None:
        """Status and headers. ``length`` None: a stream, sent until it ends, then closed."""
        if status >= 400 and 0 < self.unread <= _MAX_POST:
            # Read (never parse) a small refused body before closing: a socket closed with
            # bytes still unread is reset, and the client sees an abort, not our answer.
            self.rfile.read(self.unread)
            self.unread = 0
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        if length is None:
            self.close_connection = True
            self.send_header("Connection", "close")
        else:
            self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        if "Cross-Origin-Resource-Policy" not in extra:
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")  # the token rides in page URLs
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.fresh_cookie and status < 400:
            app = self._app
            self.send_header(
                "Set-Cookie", f"{app.cookie}={app.token}; Path=/; HttpOnly; SameSite=Strict"
            )
        if status >= 400:
            # An early reply leaves the body unread: on a kept-alive connection those bytes
            # would be parsed as the next request (F-13: a smuggled patch ran without Origin).
            self.close_connection = True
            self.send_header("Connection", "close")
        for key, value in extra.items():
            self.send_header(key, value)
        self.end_headers()

    def _stream(self, stream: Stream, *, send_body: bool) -> None:
        """Server-sent events, bounded: MAX_STREAMS at once (the next is told to retry), and
        the stream itself has a deadline (the page's EventSource reconnects by itself)."""
        app = self._app
        if not app.stream_slots.acquire(blocking=False):
            full = HTTPStatus.SERVICE_UNAVAILABLE
            self._send_text(full, "too many event streams", send_body=True)
            return
        try:
            query = {k: v[-1] for k, v in parse_qs(urlsplit(self.path).query).items()}
            self._head(HTTPStatus.OK, "text/event-stream; charset=utf-8", None, {})
            if not send_body:
                return
            for chunk in stream(query):
                self.wfile.write(chunk)
                self.wfile.flush()
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, TimeoutError):
            return  # the page went away (or stopped reading for SOCKET_TIMEOUT_S)
        finally:
            app.stream_slots.release()

    def _respond(self, *, send_body: bool) -> None:
        url_path = unquote(urlsplit(self.path).path)
        stream = self._app.streams.get(url_path)
        if stream is not None:
            self._stream(stream, send_body=send_body)
            return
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
            except (ValueError, LookupError, TypeError) as exc:
                self._send_text(HTTPStatus.BAD_REQUEST, _bad(exc), send_body=send_body)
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
                extra: dict[str, str] = {}
                ours = ctype.startswith(("text/html", "text/javascript"))
                if ours and TOKEN_SLOT.encode() in body:
                    # Our own pages and the runtime say the token on their writes (the Studio's
                    # edits, the export's uploads): it is in them, never in a file on disk.
                    body = body.replace(TOKEN_SLOT.encode(), self._app.token.encode())
                if ctype.startswith("text/html") and self._app.csp:
                    extra["Content-Security-Policy"] = csp_for(self._app.csp, body)
                # A script we make is data (timeline.json); the runtime is in every key already.
                made = self.headers.get("Sec-Fetch-Dest") == "script" and url_path != "/kinetix.js"
                if made:  # data made into a script
                    sha = hashlib.sha256(body).hexdigest()
                    self._app.record.add(unquote(self.path), Fetched("script", sha, None, b""))
                self._head(HTTPStatus.OK, ctype, len(body), extra)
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
            content_range = {"Content-Range": f"bytes {start}-{end}/{size}", **_framable(ctype)}
            self._head(HTTPStatus.PARTIAL_CONTENT, ctype, length, content_range)
        else:
            self._head(HTTPStatus.OK, ctype, length, _framable(ctype))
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


def csp_for(template: str, page: bytes) -> str:
    """A page's Content-Security-Policy: ``template`` with its inline scripts allowed by hash
    (no 'unsafe-inline': a script injected into the page does not run)."""
    hashes = " ".join(
        f"'sha256-{base64.b64encode(hashlib.sha256(code).digest()).decode()}'"
        for code in _INLINE_SCRIPT.findall(page)
    )
    return template.replace(CSP_SCRIPTS, hashes)


def _framable(ctype: str) -> dict[str, str]:
    """An edit's page may be framed by the Studio, which is on another port of loopback (and
    nothing else: a rebound name is not loopback). Chrome refuses to frame a document from
    another port under COEP unless it says CORP cross-origin (measured: ERR_BLOCKED_BY_RESPONSE
    with same-site). Reading it still needs this server's token."""
    if not ctype.startswith("text/html"):
        return {}
    return {
        "Cross-Origin-Resource-Policy": "cross-origin",
        "Content-Security-Policy": f"frame-ancestors 'self' http://{LOOPBACK}:* http://localhost:*",
    }


@dataclass(frozen=True, slots=True)
class LocalServer:
    port: int
    record: Record  # what the page it serves fetched
    find: Callable[[str], Path | None]  # the file an unquoted URL path names
    token: str  # this server's secret: `url()` carries it, so a page we open is let in
    table: tuple[tuple[str, str], ...]  # every (method, path) it answers
    player: LocalServer | None = None  # the Studio's: the server its edit plays on

    @property
    def origin(self) -> str:
        return f"http://{LOOPBACK}:{self.port}"

    def url(self, path: str = "/") -> str:
        """A URL that is let in: the token rides in the query (the server answers with a
        SameSite=Strict cookie for the page's own sub-requests)."""
        path, hash_, fragment = path.lstrip("/").partition("#")
        joiner = "&" if "?" in path else "?"
        return f"{self.origin}/{path}{joiner}{TOKEN_QUERY}={self.token}{hash_}{fragment}"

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
    csp: str = "",
    streams: Mapping[str, Stream] | None = None,
) -> Generator[LocalServer]:
    """Serve ``routes`` and/or files under ``root`` on an ephemeral loopback port.

    ``sink``: directory that receives `PUT /__sink/<name>` uploads (must already exist).
    ``mounts``: URL prefix -> directory, e.g. {"assets": proxy_dir} serves /assets/<file>.
    ``handlers``: exact path -> function(query) for dynamic GET endpoints.
    ``posts``: exact path -> function(query, body) for POST endpoints (Studio edits).
    ``streams``: exact path -> function(query) yielding server-sent event bytes.
    ``csp``: Content-Security-Policy of the HTML pages handlers make (`CSP_SCRIPTS` in it
    becomes the hashes of the page's inline scripts).
    """
    server = _Server(
        routes or {}, root, sink, mounts or {}, handlers or {}, posts or {}, csp, streams or {}
    )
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
        yield LocalServer(
            server.server_address[1], server.record, server.find, server.token, server.table()
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
