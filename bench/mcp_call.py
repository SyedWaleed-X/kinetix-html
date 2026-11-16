"""Call one KinetixHTML MCP tool the way an agent does, and time it.

    uv run kinetix mcp --http --port 8765          # once, long-lived (warm browser)
    uv run python bench/mcp_call.py analyze '{"src": "../wolf.mp4"}'
    uv run python bench/mcp_call.py --list

Prints the tool's structured result (or its error text) and the wall time of the call.
"""

import asyncio
import json
import os
import sys
import time

from mcp import Client

URL = os.environ.get("KINETIX_MCP_URL", "http://127.0.0.1:8765/mcp")


async def main() -> int:
    async with Client(URL) as client:
        if sys.argv[1] == "--list":
            for tool in (await client.list_tools()).tools:
                print(f"{tool.name}: {(tool.description or '')[:100]}")
            return 0
        arguments = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
        started = time.perf_counter()
        result = await client.call_tool(sys.argv[1], arguments)
        elapsed = time.perf_counter() - started
        if result.is_error:
            print("ERROR:", " ".join(str(getattr(c, "text", c)) for c in result.content))
        else:
            print(json.dumps(result.structured_content, indent=1)[:4000])
        print(f"[{sys.argv[1]} via MCP: {elapsed:.2f} s]")
        return 1 if result.is_error else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
