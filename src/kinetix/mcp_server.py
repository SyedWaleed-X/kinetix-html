"""MCP server: every registered capability as a tool, over stdio or Streamable HTTP.

Tools are generated from `kinetix.capabilities`; nothing here knows any capability by name.
A tool returns exactly the JSON the CLI prints with `--json`.
"""

from __future__ import annotations

from collections.abc import Callable

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from kinetix import __version__, session
from kinetix.capabilities import CAPABILITIES, Capability, call, mirror_signature
from kinetix.errors import KinetixError

INSTRUCTIONS = (
    "KinetixHTML video editor. Call `analyze` on footage before making any cut decision; "
    "all positions are integer frame indices. Results are cached by content hash, so "
    "repeat calls are free. Use `inspect_frame` to look at a frame (returns a PNG path). "
    "Read SKILL.md in the project root for the editing craft rules."
)


def _tool(capability: Capability) -> Callable[..., dict[str, object]]:
    def tool(**arguments: object) -> dict[str, object]:
        try:
            return call(capability, **arguments)
        except KinetixError as exc:
            # ToolError is the SDK's "the caller can fix this" channel: its message reaches
            # the agent verbatim. Any other exception is reported as an opaque crash, which
            # would hide the fix line the agent needs to recover on its own.
            raise ToolError(f"{exc} | fix: {exc.fix}" if exc.fix else str(exc)) from exc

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
