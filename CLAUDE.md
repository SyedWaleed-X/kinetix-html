# KinetixHTML — Claude Code Rules

The rules live in one place so Claude and other agents can never drift apart:

@AGENTS.md

## Claude-specific
- First action of any session: read `HANDOFF.md`. Last action of every turn: overwrite it
  (<= 80 lines, fixed schema, never append history).
- Long GPU/model/download commands run in the background; wait with a Monitor on a
  condition, never sleep loops, never `| tail` on a long run (it hides progress).
- Dogfood new capabilities through the HTTP MCP server + `bench/mcp_call.py` (restart the
  server after code changes) and look at the frames you produce before calling it done.
- Use web search for anything about WebCodecs, GSAP/animation libraries, SAM 3.x,
  MatAnyone2, depth models, the MCP SDK, or torch wheel indexes before coding against them.
