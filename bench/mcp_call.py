"""Call one KinetixHTML MCP tool the way an agent does, and time it.

    uv run kinetix mcp --http --port 8765          # once, long-lived (warm browser)
    uv run python bench/mcp_call.py analyze '{"src": "../wolf.mp4"}'
    uv run python bench/mcp_call.py --list
    KINETIX_MCP_LOG=session.jsonl uv run python bench/mcp_call.py review '{...}'

Prints the tool's structured result (or its error text) and the wall time of the call.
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

from mcp import Client

URL = os.environ.get("KINETIX_MCP_URL", "http://127.0.0.1:8765/mcp")
LOG = os.environ.get("KINETIX_MCP_LOG", "")


async def main() -> int:
    async with Client(URL) as client:
        if sys.argv[1] == "--list":
            for tool in (await client.list_tools()).tools:
                print(f"{tool.name}: {(tool.description or '')[:100]}")
            return 0
        arguments = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
        wall = time.time()
        started = time.perf_counter()
        result = await client.call_tool(sys.argv[1], arguments)
        elapsed = time.perf_counter() - started
        text = " ".join(str(getattr(c, "text", c)) for c in result.content)
        if result.is_error:
            print("ERROR:", text)
        else:
            print(json.dumps(result.structured_content, indent=1)[:4000])
        print(f"[{sys.argv[1]} via MCP: {elapsed:.2f} s, {len(text)} chars]")
        if LOG:
            row = {"tool": sys.argv[1], "args": arguments, "start": round(wall, 3),
                   "end": round(wall + elapsed, 3), "seconds": round(elapsed, 3),
                   "chars": len(text), "error": result.is_error}  # fmt: skip
            with Path(LOG).open("a", encoding="utf-8") as log:
                log.write(json.dumps(row) + "\n")
        return 1 if result.is_error else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
