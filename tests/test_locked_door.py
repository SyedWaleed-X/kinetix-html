"""V11-13 Locked door: every attack in the ledger (F-13, F-14, F-15) against OUR loopback servers.

Raw sockets first: no browser protection (CORS, Local Network Access, SameSite) is what saves
us here. Then real Chrome, with other host names mapped to 127.0.0.1, so a page on
`evil.test` or a DNS-rebound `rebind.test` is a different site on the very same address.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import socket
import threading
import time
from collections.abc import Generator
from contextlib import ExitStack, contextmanager, suppress
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from kinetix import home, project, serve, studio
from kinetix.serve import LocalServer

SECRET = "TOPSECRET-7f3a"  # noqa: S105 (a marker the attacks must never read)


@pytest.fixture
def door(tmp_path: Path, clip: Path) -> Path:
    """An edit beside a folder it does not own: a secret, an undeclared and a declared song."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text(SECRET, encoding="utf-8")
    (outside / "song.mp3").write_bytes(b"ID3" + SECRET.encode())
    (outside / "declared.mp3").write_bytes(b"ID3declared")
    folder = tmp_path / "edits" / "e"
    (folder / ".kinetix" / "history").mkdir(parents=True)
    (folder / ".kinetix" / "history" / "log.jsonl").write_text(SECRET, encoding="utf-8")
    (folder / "sub").mkdir()
    (folder / "longfilename-for-alias.txt").write_text(SECRET, encoding="utf-8")
    shutil.copyfile(clip, folder / "a.mp4")
    (folder / "edit.html").write_text(
        '<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>'
        "const k = window.k = Kinetix.edit({ size: [64, 36], fps: 60, frames: 120 });"
        "const fx = k.shader('vec4 pixel(vec2 uv) { return vec4(uv, 0.0, 1.0); }');"
        "k.scene('a', 0, 120, (s) => s.fill(fx));</script><!--ATTACK-->",
        encoding="utf-8",
    )
    cut = {"at": 0.0, "clip": "a.mp4", "src": 0.5, "speed": [[0, 1.0, "linear"]]}
    doc = {"frames": 120, "clips": {"a.mp4": ["a.mp4"]}, "cuts": [cut], "markers": [],
           "sfx_note": "../../outside/declared.mp3"}  # fmt: skip
    (folder / "timeline.json").write_text(json.dumps(doc), encoding="utf-8")
    return folder / "edit.html"


def b64(value: object) -> str:
    return base64.b64encode(json.dumps(value).encode()).decode()


def _token(server: LocalServer) -> str:
    return getattr(server, "token", "")


def exchange(port: int, raw: bytes, *, wait: float = 3.0) -> tuple[list[int], bytes, bool]:
    """Send raw bytes, read until the server closes or goes quiet. (statuses, bytes, closed)."""
    with socket.create_connection(("127.0.0.1", port), timeout=wait) as sock:
        # Refused and closed before all of it was sent: still read the answer.
        with suppress(ConnectionResetError, ConnectionAbortedError):
            sock.sendall(raw)
        got, closed = b"", False
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            sock.settimeout(max(0.05, min(0.5, deadline - time.monotonic())))
            try:
                chunk = sock.recv(65536)
            except TimeoutError:
                if got:
                    break  # answered and kept open: quiet now
                continue
            except (ConnectionResetError, ConnectionAbortedError):
                closed = True
                break
            if not chunk:
                closed = True
                break
            got += chunk
    return [int(s) for s in re.findall(rb"HTTP/1\.[01] (\d{3})", got)], got, closed


def request(
    port: int,
    method: str,
    path: str,
    *,
    host: str = "",
    headers: dict[str, str] | None = None,
    body: bytes = b"",
    wait: float = 3.0,
) -> tuple[list[int], bytes, bool]:
    lines = [f"{method} {path} HTTP/1.1", f"Host: {host or f'127.0.0.1:{port}'}"]
    lines += [f"{k}: {v}" for k, v in (headers or {}).items()]
    if body or method in ("POST", "PUT"):
        lines.append(f"Content-Length: {len(body)}")
    return exchange(port, ("\r\n".join(lines) + "\r\n\r\n").encode() + body, wait=wait)


def authed(server: LocalServer) -> dict[str, str]:
    return {"X-Kinetix-Token": _token(server)}


@contextmanager
def every_server(edit: Path, root: Path) -> Generator[dict[str, LocalServer]]:
    """Each kind of server we start: an export's (with a sink), a Studio (and its player), a
    Home."""
    sink = root / "sink"
    (sink / "segments").mkdir(parents=True, exist_ok=True)
    (sink / "index").mkdir(exist_ok=True)
    with ExitStack() as stack:
        servers = {
            "export": stack.enter_context(project.hosted(edit, sink=sink)),
            "studio": stack.enter_context(studio.hosted(edit)),
            "home": stack.enter_context(home.hosted(root)),
        }
        player = getattr(servers["studio"], "player", None)
        if player is not None:
            servers["player"] = player
        yield servers


# Routes from the ledger: if the route table ever drops one, the table is lying.
KNOWN = {
    "export": [("GET", "/edit.html"), ("GET", "/kinetix.js"), ("GET", "/timeline.json"),
               ("GET", "/__kinetix/json?src=timeline.json&as=T"), ("PUT", "/__sink/segments/x")],
    "studio": [("GET", "/__kinetix/studio"), ("GET", "/__kinetix/studio/model"),
               ("POST", "/__kinetix/studio/edit"), ("POST", "/__kinetix/studio/undo"),
               ("GET", "/__kinetix/studio/events")],
    "home": [("GET", "/"), ("GET", "/__kinetix/home/state"), ("POST", "/__kinetix/home/open")],
}  # fmt: skip


def test_every_route_of_every_server_refuses_without_the_token(door: Path) -> None:
    with every_server(door, door.parents[2]) as servers:
        refused: dict[str, list[str]] = {}
        for name, server in servers.items():
            table = list(getattr(server, "table", ()))
            for method, path in KNOWN.get(name, []) if table else []:
                bare = path.split("?")[0]
                assert any(
                    m == method
                    and (p == bare or (p.endswith(">") and bare.startswith(p[: p.index("<")])))
                    for m, p in table
                ), f"{name}: the route table misses {method} {bare}"
            for method, path in table or KNOWN[name]:
                probe = path.replace("<file>", "x").replace("<name>", "segments/x")
                statuses, got, _ = request(server.port, method, probe, body=b"{}")
                if not statuses or statuses[0] not in (401, 403):
                    refused.setdefault(name, []).append(f"{method} {probe} -> {statuses[:1]}")
        assert not refused, f"answered without a token: {refused}"
        # The token is the way in: the same reads work with it, by header or by cookie.
        export = servers["export"]
        statuses, got, _ = request(export.port, "GET", "/edit.html", headers=authed(export))
        assert statuses[:1] == [200] and b"Kinetix.edit" in got


def test_a_cookie_alone_never_writes_and_never_reads_from_another_port(door: Path) -> None:
    """The cookie rides along on its own (another port of 127.0.0.1 is the same site): a write
    needs the token said explicitly, and a read from another port's page needs it too."""
    with studio.hosted(door) as server:
        token = _token(server)
        jar = {"Cookie": f"kx{server.port}={token}"}
        model = "/__kinetix/studio/model"
        assert request(server.port, "GET", model, headers=jar)[0][:1] == [200]
        assert request(server.port, "GET", f"{model}?kx={'0' * 32}")[0][:1] == [401]
        sideways = {**jar, "Sec-Fetch-Site": "same-site", "Sec-Fetch-Mode": "cors"}
        assert request(server.port, "GET", model, headers=sideways)[0][:1] == [401]
        marker = b'{"kind": "marker", "seconds": 1.0}'
        statuses, _, _ = request(server.port, "POST", "/__kinetix/studio/edit", headers=jar,
                                 body=marker)  # fmt: skip
        assert statuses == [401] and _markers(door) == []
        statuses, _, _ = request(server.port, "POST", "/__kinetix/studio/edit",
                                 headers={"X-Kinetix-Token": token}, body=marker)  # fmt: skip
        assert statuses == [200] and _markers(door) == [1.0]


def test_a_foreign_host_is_refused_even_with_the_token(door: Path) -> None:
    """DNS rebinding: a page on rebind.test (resolving to 127.0.0.1) is same-origin with itself."""
    with project.hosted(door) as server:
        for host in (f"rebind.test:{server.port}", "evil.test", f"127.0.0.1:{server.port + 1}"):
            statuses, got, closed = request(
                server.port, "GET", "/edit.html", host=host, headers=authed(server)
            )
            assert statuses[:1] in ([421], [403]) and b"Kinetix.edit" not in got, (host, got[:200])
            assert closed, "an early reply closes the connection"
        assert request(server.port, "GET", "/edit.html", headers=authed(server))[0][:1] == [200]


def _markers(edit: Path) -> list[object]:
    return json.loads((edit.parent / "timeline.json").read_text(encoding="utf-8"))["markers"]


def test_an_unread_body_never_becomes_the_next_request(door: Path) -> None:
    """F-13: a refused POST left its body unread on a keep-alive connection, so a request
    smuggled in that body ran next, without the Origin that got the first one refused."""
    with studio.hosted(door) as server:
        inner = b'{"kind": "marker", "seconds": 1.0}'
        smuggled = (
            f"POST /__kinetix/studio/edit?kx={_token(server)} HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{server.port}\r\nContent-Length: {len(inner)}\r\n\r\n"
        ).encode() + inner
        for path, origin in (
            ("/__kinetix/studio/edit", "http://evil.test"),  # refused: foreign Origin
            ("/__kinetix/nope", "http://evil.test"),  # refused: no such route
            ("/__kinetix/studio/edit", ""),  # refused: no token
        ):
            headers = {"Origin": origin, "Content-Type": "text/plain"} if origin else {}
            statuses, _, closed = request(server.port, "POST", path, headers=headers,
                                          body=smuggled)  # fmt: skip
            assert statuses[:1] in ([401], [403], [404]) and len(statuses) == 1, (path, statuses)
            assert closed, f"{path}: the connection stays open with an unread body"
        assert _markers(door) == [], "the smuggled request ran"
        # Past 1 MB a refused body is not even read: only the closed connection stops the
        # bytes after the smuggled request's from being parsed as requests of their own.
        big = smuggled + b"\r\n" * (1 << 19) + b"x"
        statuses, _, closed = request(server.port, "POST", "/__kinetix/studio/edit",
                                      headers={"Origin": "http://evil.test"}, body=big)  # fmt: skip
        assert statuses[:1] == [403] and len(statuses) == 1, statuses
        assert closed and _markers(door) == [], "the smuggled request ran"


def _spying(monkeypatch: pytest.MonkeyPatch, needle: str) -> list[str]:
    """Record (and fail fast) every stat/realpath of a path containing ``needle``: a UNC path
    resolved even once is an SMB connection to that host (F-14: 42 s, and NTLM to anyone)."""
    touched: list[str] = []
    real_stat, real_realpath = os.stat, os.path.realpath

    def unc(path: str | os.PathLike[str]) -> bool:
        text = os.fspath(path).replace("/", "\\")
        return text.startswith("\\\\" + needle)

    def stat(path: str | os.PathLike[str], *args: Any, **kwargs: Any) -> os.stat_result:
        if unc(path):
            touched.append(f"stat {path}")
            raise OSError("spy: no SMB from a test")
        return real_stat(path, *args, **kwargs)

    def realpath(path: str | os.PathLike[str], *args: Any, **kwargs: Any) -> str:
        if unc(path):
            touched.append(f"realpath {path}")
            raise OSError("spy: no SMB from a test")
        return real_realpath(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", stat)
    monkeypatch.setattr(os.path, "realpath", realpath)
    return touched


def test_paths_outside_the_edit_are_refused_before_any_filesystem_call(
    door: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, outside = door.parent, door.parents[2] / "outside"
    alias = ""
    if os.name == "nt":  # an 8.3 alias exists only where the volume still makes them
        import ctypes

        buffer = ctypes.create_unicode_buffer(260)
        long_name = str(folder / "longfilename-for-alias.txt")
        if ctypes.windll.kernel32.GetShortPathNameW(long_name, buffer, 260):
            alias = Path(buffer.value).name if "~" in buffer.value else ""
    link = ""
    try:
        (folder / "link.txt").symlink_to(outside / "secret.txt")
        link = "link.txt"
    except OSError:  # Windows without developer mode: a junction needs no privilege
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(outside), str(folder / "out"))
            link = "out/secret.txt"
    with project.hosted(door) as server:
        token = {"X-Kinetix-Token": _token(server)}

        def get(path: str) -> tuple[list[int], bytes]:
            statuses, got, _ = request(server.port, "GET", path, headers=token)
            return statuses, got

        media = "/__kinetix/media?src="
        attacks = [
            media + quote(str(outside / "secret.txt")),  # absolute
            media + quote((outside / "secret.txt").as_posix()),  # absolute, forward slashes
            media + quote("../../outside/secret.txt"),  # not media, not declared
            media + quote("../../outside/song.mp3"),  # media, but the edit never names it
            media + quote("..\\..\\outside\\secret.txt"),  # backslashes
            media + quote("edit.html::$DATA"),  # NTFS alternate data stream
            "/__kinetix/asset?src=" + quote(str(outside / "song.mp3")),
            "/__kinetix/json?src=" + quote(str(outside / "secret.txt")) + "&as=T",
            "/.kinetix/history/log.jsonl",  # a dotfile folder
            "/%2Ekinetix/history/log.jsonl",
            "/edit.html::$DATA",
            "/edit.html%3A%3A%24DATA",
            "/edit.html.",  # Windows drops a trailing dot: the same file
            "/edit.html%20",
            "/sub%5C..%5C..%5C..%5Coutside%5Csecret.txt",
            "/sub/../../../outside/secret.txt",
            *([f"/{alias}"] if alias else []),
            *([f"/{link}", media + quote(link)] if link else []),
        ]
        leaked = []
        for path in attacks:
            statuses, got = get(path)
            if not statuses or statuses[0] < 400 or SECRET.encode() in got:
                leaked.append(f"{path} -> {statuses[:1]}")
        assert not leaked, f"served outside the edit: {leaked}"
        # What the edit declares (timeline.json names it) and what lies beside it still play.
        assert get(media + quote("../../outside/declared.mp3"))[0][:1] == [200]
        assert get(media + "a.mp4")[0][:1] == [200]
        assert get("/__kinetix/json?src=timeline.json&as=T")[0][:1] == [200]
        # F-14: a UNC path is refused before the server touches it, so no SMB connection.
        touched = _spying(monkeypatch, "192.0.2.1")
        for path in (
            "/%5C%5C192.0.2.1%5Cs%5Cx",
            "//192.0.2.1/s/x",
            media + quote("\\\\192.0.2.1\\s\\x.mp3"),
            media + quote("//192.0.2.1/s/x.mp3"),
            "/__kinetix/json?src=" + quote("\\\\192.0.2.1\\s\\x.json") + "&as=T",
        ):
            assert get(path)[0][:1] in ([400], [403], [404]), path
        assert touched == [], f"touched the network path: {touched}"


def test_the_sink_takes_only_its_own_names_from_its_own_origin(door: Path) -> None:
    """F-15: a foreign-Origin PUT of index/sha256.json was 204: the page could rewrite the
    cache's memo of file identities. The sink takes segments, frames and plates, capped."""
    sink = door.parents[2] / "sink"
    for sub in ("segments", "index", "frames"):
        (sink / sub).mkdir(parents=True, exist_ok=True)
    with project.hosted(door, sink=sink) as server:
        good = f"/__sink/segments/{'a' * 32}.h264"

        def put(path: str, headers: dict[str, str], body: bytes = b"x") -> list[int]:
            return request(server.port, "PUT", path, headers=headers, body=body)[0]

        token = authed(server)
        assert put(good, {}) in ([401], [403]), "a PUT without the token"
        assert put(good, {**token, "Origin": "http://evil.test"}) == [403]
        assert put("/__sink/index/sha256.json", token) in ([403], [404])
        assert not (sink / "index" / "sha256.json").exists()
        assert put(good, token) == [204] and (sink / "segments" / f"{'a' * 32}.h264").is_file()
        # A huge declared length is refused before a byte of it is read.
        started = time.monotonic()
        head = (
            f"PUT {good} HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\n"
            f"X-Kinetix-Token: {_token(server)}\r\nContent-Length: {10**12}\r\n\r\n"
        ).encode()
        statuses, _, closed = exchange(server.port, head, wait=4)
        assert statuses == [413] and closed and time.monotonic() - started < 2


def test_half_open_sockets_cannot_hold_every_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    """F-15: 400 half-open sockets held 402 threads; none ever timed out (slowloris)."""
    monkeypatch.setattr(serve, "SOCKET_TIMEOUT_S", 0.5, raising=False)
    with serve.serve(routes={"/": (b"hi", "text/plain")}) as server:
        before = threading.active_count()
        socks = [socket.create_connection(("127.0.0.1", server.port)) for _ in range(100)]
        try:
            for sock in socks:
                try:
                    sock.sendall(b"GET / HTTP/1.1\r\n")  # and never the rest
                except OSError:  # over the cap: closed at once
                    continue
            time.sleep(0.3)
            held = threading.active_count() - before
            cap = getattr(serve, "MAX_THREADS", 0)
            assert cap and held <= cap, f"{held} threads for 100 half-open sockets (cap {cap})"
            # A socket that stops sending is dropped after the timeout.
            socks[0].settimeout(4)
            started = time.monotonic()
            try:
                assert socks[0].recv(1024) == b"", "a silent socket got an answer"
            except TimeoutError:
                pytest.fail("a silent socket was never timed out")
            except (ConnectionResetError, ConnectionAbortedError):
                pass  # dropped: as good as closed
            assert time.monotonic() - started < 3
        finally:
            for sock in socks:
                sock.close()


def test_the_studio_page_carries_a_csp_and_frames_the_edit_elsewhere(door: Path) -> None:
    with studio.hosted(door) as server:
        statuses, got, _ = request(server.port, "GET", "/__kinetix/studio", headers=authed(server))
        assert statuses[:1] == [200]
        head = got.split(b"\r\n\r\n", 1)[0].decode("latin-1").lower()
        csp = next((line for line in head.splitlines() if line.startswith("content-security")), "")
        assert csp, "no Content-Security-Policy on the Studio page"
        player = getattr(server, "player", None)
        assert player is not None and player.port != server.port, "the edit shares the origin"
        assert f"frame-src http://127.0.0.1:{player.port}" in csp
        assert "'unsafe-inline'" not in csp.split("script-src", 1)[1].split(";")[0]
        assert "frame-ancestors 'none'" in csp and "connect-src 'self'" in csp
        # The Studio's origin serves no edit document: the edit's code never runs on it.
        statuses, _, _ = request(server.port, "GET", "/edit.html", headers=authed(server))
        assert statuses[:1] == [404]


# ---- real Chrome: another site on the same address ----


class _Attacker(BaseHTTPRequestHandler):
    page = b""

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(self.page)))
        self.end_headers()
        self.wfile.write(self.page)

    def log_message(self, format: str, *args: object) -> None:
        return


@contextmanager
def attacker(page: str) -> Generator[int]:
    """The attacker's own web server (not ours: it answers any Host)."""
    handler = type("Page", (_Attacker,), {"page": page.encode()})
    httpd = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05})
    thread.start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()


@pytest.mark.slow
def test_chrome_on_another_site_cannot_write_read_or_rebind(door: Path) -> None:
    from playwright.sync_api import sync_playwright

    secret = quote(str(door.parents[2] / "outside" / "secret.txt"))
    media = "/__kinetix/media?src="
    reads = [
        media + secret,  # absolute
        media + quote("../../outside/secret.txt"),
        media + quote("../../outside/song.mp3"),  # media the edit never names
        media + quote("\\\\192.0.2.1\\s\\x.mp3"),  # UNC
        media + quote("edit.html::$DATA"),  # NTFS stream
        "/.kinetix/history/log.jsonl",  # dotfile
        "/LONGFI~1.TXT",  # 8.3 alias
        "/longfilename-for-alias.txt.",  # trailing dot
    ]
    with studio.hosted(door) as server:
        player = getattr(server, "player", server)
        inner = '{"kind": "marker", "seconds": 1.0}'
        smuggled = (
            f"POST /__kinetix/studio/edit HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\n"
            f"Content-Length: {len(inner)}\r\n\r\n{inner}"
        )
        evil = (
            "<script>window.done = (async () => {"
            f"  const target = 'http://127.0.0.1:{server.port}/__kinetix/studio/edit';"
            f"  const body = {json.dumps(smuggled)};"
            "  for (let i = 0; i < 3; i++) await fetch(target, {method: 'POST', mode: 'no-cors',"
            "    headers: {'Content-Type': 'text/plain'}, body}).catch(() => {});"
            f"  await fetch(target, {{method: 'POST', mode: 'no-cors', body: {json.dumps(inner)}}})"
            "    .catch(() => {});"
            "  return 'sent'; })();</script>"
        )
        # The edit's own code, inside the Studio, tries the Studio's routes and its page.
        studio_origin = f"http://127.0.0.1:{server.port}"
        door.write_text(
            door.read_text(encoding="utf-8").replace(
                "<!--ATTACK-->",
                "<script>window.attack = (async () => { const out = {};"
                "  try { out.parent = parent.document.title; }"
                "  catch (e) { out.parent = 'blocked'; }"
                "  for (const url of ['/__kinetix/studio/edit',"
                f"    '{studio_origin}/__kinetix/studio/edit']) {{"
                f"    out[url] = await fetch(url, {{method: 'POST', body: {json.dumps(inner)}}})"
                "      .then((r) => r.status, (e) => 'failed'); }"
                f"  out.model = await fetch('{studio_origin}/__kinetix/studio/model')"
                "    .then((r) => r.text(), () => 'failed');"
                # Its own server, with its own cookie: files outside the edit stay out of reach.
                # The paths are made at run time: a path the edit's code spells out is one the
                # edit declares (ADR-111), so a literal here would be allowed by design.
                f"  out.reads = {{}}; for (const path of JSON.parse(atob('{b64(reads)}'))) {{"
                "    out.reads[path] = await fetch(path, {signal: AbortSignal.timeout(4000)})"
                "      .then(async (r) => `${r.status} ${await r.text()}`, () => 'failed'); }"
                "  return out; })();</script>",
            ),
            encoding="utf-8",
        )
        rules = "MAP evil.test 127.0.0.1, MAP rebind.test 127.0.0.1"
        with attacker(evil) as evil_port, sync_playwright() as pw:
            browser = pw.chromium.launch(
                channel="chrome", headless=True, args=[f"--host-resolver-rules={rules}"]
            )
            try:
                tab = browser.new_page()
                tab.goto(f"http://evil.test:{evil_port}/")
                assert tab.evaluate("() => window.done") == "sent"
                time.sleep(0.3)
                assert _markers(door) == [], "a page on another site wrote to the Studio"
                # DNS rebinding: the rebound name is the page's own origin, so CORS allows it.
                reply = tab.goto(f"http://rebind.test:{player.port}/edit.html")
                assert reply is not None and reply.status in (403, 421), reply and reply.status
                text = tab.evaluate(
                    f"() => fetch('/__kinetix/media?src={secret}').then((r) => r.text())"
                )
                assert SECRET not in text, "a rebound page read a file"
                # The edit's own code cannot reach the Studio that frames it.
                tab.goto(server.url("__kinetix/studio"))
                tab.wait_for_function("() => window.studio", timeout=30_000)
                tab.evaluate("() => studio.ready")
                frame = next(f for f in tab.frames if f.url.split("?")[0].endswith("/edit.html"))
                out = frame.evaluate("() => window.attack")
                assert out["parent"] == "blocked", out
                assert all(out[k] in (401, 403, 404, "failed") for k in out if "/__" in k), out
                assert out["model"] == "failed" or '"cuts"' not in out["model"], out
                assert _markers(door) == [], "the edit's code wrote to the Studio"
                leaked = {p: got[:40] for p, got in out["reads"].items() if SECRET in got}
                assert not leaked and len(out["reads"]) == len(reads), out["reads"]
            finally:
                browser.close()
