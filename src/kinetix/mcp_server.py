"""MCP server: every registered capability as a tool, over stdio or Streamable HTTP.

Tools are generated from `kinetix.capabilities`; nothing here knows any capability by name.
A tool returns exactly the JSON the CLI prints with `--json`.
"""

from __future__ import annotations

import base64
import hmac
import json
import sys
import threading
from collections.abc import Awaitable, Callable, MutableMapping
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from mcp.types import CallToolResult, ImageContent, TextContent

from kinetix import __version__, session
from kinetix.capabilities import CAPABILITIES, Capability, call, mirror_signature
from kinetix.errors import EXPLAINED, KinetixError, explained
from kinetix.mcp_auth import TOKEN_FILE, http_token, token_file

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


def _failed(error: KinetixError) -> CallToolResult:
    """An error the agent can act on: ``{message, fix}`` as data and as the text (V11-08b)."""
    body = {"message": str(error), "fix": error.fix}
    text = json.dumps(body, separators=(",", ":"))
    return CallToolResult(
        content=[TextContent(type="text", text=text)], structured_content=body, is_error=True
    )


def _png(path: str) -> ImageContent:
    """A PNG the capability wrote, inline. 29 of SHOWCASE45's turns were a call followed by
    a Read of its sheet: each a full turn of context (~16M input tokens in all, est. 10 %)."""
    data = base64.b64encode(Path(path).read_bytes()).decode("ascii")
    return ImageContent(type="image", data=data, mime_type="image/png")


def _tool(capability: Capability) -> Callable[..., CallToolResult]:
    def tool(**arguments: object) -> CallToolResult:
        try:
            result = call(capability, **arguments)
        except (KinetixError, *EXPLAINED) as exc:
            # Returned, not raised: the SDK reports any exception but its own ToolError as
            # "Error executing tool <name>" with the text dropped, so a locked out.mp4 or a
            # torn JSON file reached the agent as nothing it could act on.
            return _failed(explained(exc, command=capability.cli_name))
        # Compact text: the SDK's default text copy is indented JSON, 1.5x the structured
        # result, and the text is what most clients put in the model's context.
        text = json.dumps(result, separators=(",", ":"))
        content: list[TextContent | ImageContent] = [TextContent(type="text", text=text)]
        content += [_png(str(result[k])) for k in capability.images if result.get(k)]
        return CallToolResult(content=content, structured_content=result)

    mirror_signature(tool, capability, returns=dict[str, object])
    return tool


async def _with_fix(ctx: ServerRequestContext[Any, Any], call_next: CallNext) -> HandlerResult:
    """The SDK's own refusals (arguments that fail the schema, an unknown tool) as
    ``{message, fix}`` too, so every tool error an agent sees has the same two fields.
    The chain hands back the wire dict (camelCase keys), already serialised."""
    result = await call_next(ctx)
    if (
        ctx.method != "tools/call"
        or not isinstance(result, dict)
        or not result.get("isError")
        or result.get("structuredContent") is not None
    ):
        return result
    name = str((ctx.params or {}).get("name", ""))
    text = " ".join(str(c.get("text", "")) for c in result.get("content", []))
    fix = (
        f"uv run python bench/mcp_call.py --describe {name} (its arguments and types)"
        if name in {c.name for c in CAPABILITIES}
        else "tools/list names every tool: " + ", ".join(c.name for c in CAPABILITIES)
    )
    body = {"message": text, "fix": fix}
    wire = json.dumps(body, separators=(",", ":"))
    return {**result, "content": [{"type": "text", "text": wire}], "structuredContent": body}


def build() -> MCPServer:
    server = MCPServer(
        "kinetix", version=__version__, instructions=INSTRUCTIONS, middleware=[_with_fix]
    )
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


MAX_CONNECTIONS = 32  # uvicorn refuses past this (503): a bound, not a queue (law 8)
IDLE_S = 15  # a kept-alive connection that says nothing is closed (slowloris)

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
App = Callable[[Scope, Receive, Send], Awaitable[None]]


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
