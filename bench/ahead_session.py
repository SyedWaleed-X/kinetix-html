"""ADR-056 Revisit, measured: does a draft's render ahead shorten the agent's first review?

Run against a live server (`uv run kinetix mcp --http --port 8765`, restarted after code
changes): `uv run python bench/ahead_session.py <clips folder> <out folder> [read_s]`.
Drafts through MCP, waits `read_s` (the agent reading the reply; A9 measured 5-15 s), then
reviews, as an agent would; then exports the same edit at an unused bitrate, which renders
every segment: what that first review would have cost without the render ahead. JSON out.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time

from mcp import Client

URL = "http://127.0.0.1:8765/mcp"


async def timed(client: Client, tool: str, args: dict[str, object]) -> tuple[float, object]:
    started = time.perf_counter()
    result = await client.call_tool(tool, args)
    if result.is_error:
        raise SystemExit(f"{tool} failed: {result.content}")
    return round(time.perf_counter() - started, 2), result.structured_content


async def main() -> None:
    clips, out = sys.argv[1], sys.argv[2]
    read_s = float(sys.argv[3]) if len(sys.argv) > 3 else 10.0
    async with Client(URL) as client:
        draft_s, _ = await timed(client, "draft", {"folder": clips, "out": out})
        await asyncio.sleep(read_s)
        review_s, judged = await timed(client, "review", {"edit": out})
        full_s, export = await timed(client, "export", {"edit": out, "bitrate_mbps": 11.37})
    if not isinstance(judged, dict) or not isinstance(export, dict):
        raise SystemExit("no structured result")
    print(json.dumps({"draft_s": draft_s, "read_s": read_s, "review_s": review_s,
                      "score": judged.get("score"), "full_render_s": full_s,
                      "segments": export.get("segments"),
                      "rendered_by_full": export.get("segments_rendered")}, indent=1))  # fmt: skip


if __name__ == "__main__":
    asyncio.run(main())
