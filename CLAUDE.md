# KinetixHTML — Claude Code Rules

The rules live in one place so Claude and other agents can never drift apart:

@AGENTS.md

## Claude-specific
- First action of any session: read `HANDOFF.md`. Last action of every turn: overwrite it
  (<= 80 lines, fixed schema, never append history).
- Long GPU/model/download commands run in the background; never poll with sleep loops.
- Use web search for anything about WebCodecs, Mediabunny, SAM 3.x, MatAnyone2, or torch
  wheel indexes before writing code against them.
