# KinetixHTML: Claude Code Rules

The rules live in one place, so Claude and other agents can never drift apart:

@AGENTS.md

## Claude-specific
- **First action of any session:** read `HANDOFF.md`. For engine work, read only your PLAN.md
  card and the files it lists.
- **Last action of every engine turn:** overwrite `HANDOFF.md` (<= 60 lines, fixed schema, never
  append history).
- **Long GPU/model/download commands** run in the background. Wait with a Monitor on a
  condition, never sleep loops, and never `| tail` a long run (it hides progress).
- **Dogfood new capabilities** through the HTTP MCP server + `bench/mcp_call.py`. Each call
  pays a 1.1 s client start until V11-08 adds native `.mcp.json`. Restart the server after
  code changes, and look at the frames you produce before calling anything done.
- **Use subagents** for wide reading, web research and log forensics, so the main context
  stays small. Give each a self-contained brief and a size limit on its reply.
- **Web search before coding** against WebCodecs, GSAP/animation libraries, SAM 3.x,
  MatAnyone2, depth models, RIFE/TensorRT, the MCP SDK or torch wheel indexes.
