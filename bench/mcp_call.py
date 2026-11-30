"""Call KinetixHTML MCP tools the way an agent does, and time them.

    uv run kinetix mcp --http --port 8765          # once, long-lived (warm browser)
    uv run python bench/mcp_call.py analyze '{"src": "../wolf.mp4"}'
    uv run python bench/mcp_call.py --batch calls.json     # [["probe", {...}], ...]: one client
    uv run python bench/mcp_call.py --describe ingest      # full description + argument schema
    uv run python bench/mcp_call.py --list
    KINETIX_MCP_LOG=session.jsonl uv run python bench/mcp_call.py review '{...}'

Claude Code needs none of this: the project `.mcp.json` connects it to the same server once
per session. From a shell, each process pays ~1.4 s before its first call (`import mcp` ~1.0 s,
`uv run`, the session handshake), so send several calls with `--batch`: one start for all.
Prints each tool's structured result (or its error text) and the wall time of the call. Output
over 4K chars is cut LOUDLY (the cut is named, with its size); `--json` prints it all.
With KINETIX_MCP_LOG set, each call also appends one JSON line (tool, arguments, start and
end epoch seconds, reply characters as the model sees them, error), so the gaps between
calls (the agent's own think time) can be measured alongside the tool time (A9).
"""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from kinetix.mcp_auth import headers

URL = os.environ.get("KINETIX_MCP_URL", "http://127.0.0.1:8765/mcp")
LOG = os.environ.get("KINETIX_MCP_LOG", "")
SHOWN = 4000  # chars printed per result unless --json


async def run_calls(url: str, calls: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Every call through ONE client session, in order: what an agent's native client does.
    Each row: tool, error, text (what the model sees), structured, seconds, start (epoch)."""
    rows: list[dict[str, Any]] = []
    async with (
        httpx2.AsyncClient(headers=headers(), timeout=None) as http,
        Client(streamable_http_client(url, http_client=http)) as client,
    ):
        for tool, arguments in calls:
            wall, started = time.time(), time.perf_counter()
            result = await client.call_tool(tool, arguments)
            text = " ".join(str(c.text) for c in result.content if c.type == "text")
            images = sum(c.type == "image" for c in result.content)
            rows.append({"tool": tool, "args": arguments, "error": result.is_error, "text": text,
                         "images": images, "structured": result.structured_content,
                         "start": wall, "seconds": time.perf_counter() - started})  # fmt: skip
    return rows


async def _tools(url: str) -> list[Any]:
    async with (
        httpx2.AsyncClient(headers=headers(), timeout=None) as http,
        Client(streamable_http_client(url, http_client=http)) as client,
    ):
        return list((await client.list_tools()).tools)


def _show(row: dict[str, Any], full: bool) -> None:
    body = "ERROR: " + row["text"] if row["error"] else json.dumps(row["structured"], indent=1)
    if not full and len(body) > SHOWN:
        cut = f"\n[CUT at {SHOWN} of {len(body)} chars: --json prints all]"
        body = body[:SHOWN] + cut
    print(body)
    pictures = f", {row['images']} image(s) inline" if row.get("images") else ""
    print(f"[{row['tool']} via MCP: {row['seconds']:.2f} s, {len(row['text'])} chars{pictures}]")
    if LOG:
        entry = {"tool": row["tool"], "args": row["args"], "start": round(row["start"], 3),
                 "end": round(row["start"] + row["seconds"], 3),
                 "seconds": round(row["seconds"], 3), "chars": len(row["text"]),
                 "error": row["error"]}  # fmt: skip
        with Path(LOG).open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")


def main(argv: list[str]) -> int:
    full = "--json" in argv
    args = [a for a in argv if a != "--json"]
    if args[0] == "--list":
        for tool in asyncio.run(_tools(URL)):
            print(f"{tool.name}: {(tool.description or '')[:100]}")
        return 0
    if args[0] == "--describe":
        (tool,) = [t for t in asyncio.run(_tools(URL)) if t.name == args[1]]
        print(tool.description)
        print(json.dumps(tool.input_schema.get("properties", {}), indent=1))
        return 0
    if args[0] == "--batch":
        listed = json.loads(Path(args[1]).read_text(encoding="utf-8"))
        calls = [(str(tool), dict(arguments)) for tool, arguments in listed]
    else:
        calls = [(args[0], json.loads(args[1]) if len(args) > 1 else {})]
    rows = asyncio.run(run_calls(URL, calls))
    for row in rows:
        _show(row, full)
    return 1 if any(row["error"] for row in rows) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
