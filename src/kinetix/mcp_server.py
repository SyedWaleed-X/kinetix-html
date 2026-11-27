"""MCP server: every registered capability as a tool, over stdio or Streamable HTTP.

Tools are generated from `kinetix.capabilities`; nothing here knows any capability by name.
A tool returns exactly the JSON the CLI prints with `--json`.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import sys
import threading
from collections.abc import Awaitable, Callable, MutableMapping
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent

from kinetix import __version__, paths, session
from kinetix.capabilities import CAPABILITIES, Capability, call, mirror_signature
from kinetix.errors import KinetixError

INSTRUCTIONS = (
    "KinetixHTML video editor: an edit is web code (HTML/CSS/JS/GLSL) rendered frame-exact "
    "on the GPU; everything is cached by content. First plan only the stages THIS request "
    "needs (WORKFLOW.md): inventory -> understand (captions song=true for lyrics) -> edit -> "
    "review -> export; never move or rewrite the user's originals. The fast loop: `draft` "
    "a folder of clips "
    "(ingests it, cuts to the music, writes timeline.json + edit.html), then `review` (ONE "
    "call: exports only changed 1 s segments, lints, returns a sheet of the frames that "
    "matter and a map of the whole edit: read both), fix the worst thing with `patch` (JSON "
    "Patch on timeline.json, ~10 ms; review's 'cut #i' and draft's cut_list '#i' are "
    "/cuts/i; '/cuts/[drops]/whip' changes many at once; /cuts/i/fx is a shot's effect "
    "stack, eases may be CSS cubic-bezier(), /sfx lists synthesised sound effects "
    "(sfx:impact|sub|riser|whoosh|glitch?seconds=&seed=); a person's Studio notes come "
    "first as review's `directives`: do them, then patch file=directives.json done+reply), "
    "`draft` takes=3: three paces; settle a choice with `variants` (2-4 values side by "
    "side), review again, `export` when done. Writing by hand instead: "
    "`ingest` to see the footage, `new_edit`, SKILL.md (SDK + craft rules), `render_frames` "
    "while writing. Passes for bigger looks: `rotoscope` (type behind a subject), `depth` "
    "(fog, focus pulls), `flow` (slow motion that warps instead of ghosting), `captions` "
    "(speech as timed phrases), `faces` (keep type off them), `match_cuts` (moves that carry "
    "across a cut), `fetch` (stock footage, photos, sounds: search, then download by id into "
    "assets/, credited; no key needed). Nothing built in is a ceiling: any shader, font or "
    "JS library in the edit folder works."
)


def _tool(capability: Capability) -> Callable[..., CallToolResult]:
    def tool(**arguments: object) -> CallToolResult:
        try:
            result = call(capability, **arguments)
        except KinetixError as exc:
            # ToolError is the SDK's "the caller can fix this" channel: its message reaches
            # the agent verbatim. Any other exception is reported as an opaque crash, which
            # would hide the fix line the agent needs to recover on its own.
            raise ToolError(f"{exc} | fix: {exc.fix}" if exc.fix else str(exc)) from exc
        # Compact text: the SDK's default text copy is indented JSON, 1.5x the structured
        # result, and the text is what most clients put in the model's context.
        text = json.dumps(result, separators=(",", ":"))
        return CallToolResult(
            content=[TextContent(type="text", text=text)], structured_content=result
        )

    mirror_signature(tool, capability, returns=dict[str, object])
    return tool


def build() -> MCPServer:
    server = MCPServer("kinetix", version=__version__, instructions=INSTRUCTIONS)
    for capability in CAPABILITIES:
        server.tool(name=capability.name, description=capability.summary)(_tool(capability))
    return server


def _canary() -> None:
    from kinetix import export

    try:
        found = export.canary()
    except KinetixError as exc:
        print(f"kinetix: EXPORT CANARY FAILED: {exc} | fix: {exc.fix}", file=sys.stderr)
        return
    rng = "full" if found.full_range else "limited"
    print(
        f"kinetix: export canary ok: {found.frames} frames, {found.seconds:.3f} s, "
        f"{found.browser} ({found.encoder}, {rng} range), {found.took:.1f} s",
        file=sys.stderr,
    )


TOKEN_FILE = "mcp-http.token"  # noqa: S105 (a file name)
MAX_CONNECTIONS = 32  # uvicorn refuses past this (503): a bound, not a queue (law 8)
IDLE_S = 15  # a kept-alive connection that says nothing is closed (slowloris)

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
App = Callable[[Scope, Receive, Send], Awaitable[None]]


def token_file() -> Path:
    """The MCP HTTP server's token, made once per KINETIX_HOME (owner-only where POSIX
    allows): an agent's client config names it once, e.g. a header in .mcp.json."""
    return paths.cache_dir() / TOKEN_FILE


def http_token() -> str:
    file = token_file()
    if not file.is_file():
        file.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as out:
            out.write(secrets.token_hex(16))
    return file.read_text(encoding="ascii").strip()


def locked(app: App, token: str, hosts: frozenset[str]) -> App:
    """The MCP app behind the same door as every other server of ours (ADR-111): the Host
    must name this server (DNS rebinding) and the token must come as `Authorization: Bearer`
    or `X-Kinetix-Token`. Anything else is answered at once and the connection closed."""
    want = token.encode()

    async def door(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v for k, v in scope["headers"]}
        host = headers.get("host", b"").decode("latin-1").lower()
        bearer = headers.get("authorization", b"").removeprefix(b"Bearer ").strip()
        given = headers.get("x-kinetix-token", b"") or bearer
        status, why = (
            (421, b"unknown Host")
            if host not in hosts
            else (401, b"token required: Authorization: Bearer <" + TOKEN_FILE.encode() + b">")
            if not hmac.compare_digest(given, want)
            else (0, b"")
        )
        if not status:
            await app(scope, receive, send)
            return
        await send({"type": "http.response.start", "status": status, "headers": [
            (b"content-type", b"text/plain"), (b"connection", b"close"),
            (b"content-length", str(len(why)).encode())]})  # fmt: skip
        await send({"type": "http.response.body", "body": why})

    return door


def _serve_http(server: MCPServer, host: str, port: int) -> None:
    import uvicorn

    token = http_token()
    hosts = frozenset({f"{host}:{port}", f"127.0.0.1:{port}", f"localhost:{port}"})
    app = locked(server.streamable_http_app(host=host), token, hosts)
    print(
        f"kinetix: MCP over HTTP at http://{host}:{port}/mcp; send the header "
        f'"Authorization: Bearer <token>", token in {token_file()}',
        file=sys.stderr,
    )
    config = uvicorn.Config(
        app, host=host, port=port, log_level="warning",
        limit_concurrency=MAX_CONNECTIONS, timeout_keep_alive=IDLE_S,
    )  # fmt: skip
    uvicorn.Server(config).run()


def serve(*, http: bool, host: str, port: int) -> None:
    """Block serving MCP. stdio by default (stdout is the wire); ``http`` listens on a port."""
    server = build()
    # One warm browser for the server's lifetime: an agent re-exports and re-renders frames
    # many times per edit, and each would otherwise pay a cold Chrome start. It works ahead:
    # a draft's first render starts while the agent reads the reply (ADR-060).
    with session.activated(ahead=True):
        # A real 2 s export on the warm browser while the server comes up (ADR-098): Chrome
        # updates itself, and its 158 encoder broke every export's timing silently. stderr
        # is the log channel under stdio (stdout is the wire).
        threading.Thread(target=_canary, name="kinetix-canary", daemon=True).start()
        if http:
            _serve_http(server, host, port)
        else:
            server.run()
