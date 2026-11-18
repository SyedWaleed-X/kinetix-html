"""MCP server: every registered capability as a tool, over stdio or Streamable HTTP.

Tools are generated from `kinetix.capabilities`; nothing here knows any capability by name.
A tool returns exactly the JSON the CLI prints with `--json`.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent

from kinetix import __version__, session
from kinetix.capabilities import CAPABILITIES, Capability, call, mirror_signature
from kinetix.errors import KinetixError

INSTRUCTIONS = (
    "KinetixHTML video editor. Start with `ingest` on the folder of clips: one call gives "
    "every clip's shots, impacts, tempo, beat grid and drops plus a contact sheet PNG to look "
    "at. For exact beats/shots in a section use `analyze` with start/end (frame indices; "
    "long footage is analysed section by section). Look with `inspect_frames` before cutting. "
    "Fastest start: `draft` the folder (a beat-cut first draft in under a second), export "
    "it, look, and rewrite what is generic. Or `new_edit` and write edit.html "
    "(HTML/CSS/JS/GLSL; SKILL.md in the project root is the SDK and the craft rules), "
    "look at frames while writing with `render_frames` (many frames, one grid, no export). "
    "Then loop on `review`: ONE call exports (only changed segments re-render), lints "
    "(off-beat cuts, dead drops, unreadable type, strobing, ... with a fix per finding), and "
    "returns a sheet PNG of the moments that matter (findings framed in red) plus a map PNG "
    "of the whole edit, and what changed since the last review. Read both images, fix the "
    "worst thing, review again (~2 s warm on a 5-minute edit). A draft's data (cuts, speed "
    "stops, whips, drops, title, look values) is timeline.json: change it with `patch` "
    "(JSON Patch ops, ~10 ms, logged; `undo` walks back) instead of rewriting files, and "
    "settle a choice in one look with `variants` (2-4 values of one path side by side). "
    "Nothing built in is a ceiling: any shader, font "
    "file, JS library "
    "or HTML in the edit folder works frame-exact. Speed ramps (`k.ramp`), beat phase "
    "(`K.beat`) and transitions (`kx_whip`, `kx_zoomthrough`, `kx_lumawipe`) are recipes "
    "in SKILL.md; `captions` turns speech into phrases for `K.caption`; `faces` says where "
    "faces are so type stays off them. `rotoscope` and "
    "`depth` are cached AI passes for type behind a subject, focus pulls and depth fog; "
    "`flow` makes slow motion warp frames instead of ghosting (drafts do it for you; "
    "pass it as the draw's `flow`); "
    "`match_cuts` finds cuts where a move carries from one clip into another. "
    "Everything is cached by content hash."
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


def serve(*, http: bool, host: str, port: int) -> None:
    """Block serving MCP. stdio by default (stdout is the wire); ``http`` listens on a port."""
    server = build()
    # One warm browser for the server's lifetime: an agent re-exports and re-renders frames
    # many times per edit, and each would otherwise pay a cold Chrome start.
    with session.activated():
        if http:
            server.run(transport="streamable-http", host=host, port=port)
        else:
            server.run()
