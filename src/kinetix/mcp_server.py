"""MCP server: every registered capability as a tool, over stdio or Streamable HTTP.

Tools are generated from `kinetix.capabilities`; nothing here knows any capability by name.
A tool returns exactly the JSON the CLI prints with `--json`.
"""

from __future__ import annotations

import json
import sys
import threading
from collections.abc import Callable

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent

from kinetix import __version__, session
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
            server.run(transport="streamable-http", host=host, port=port)
        else:
            server.run()
