# KinetixHTML: Claude Code

@AGENTS.md

## Claude-specific (Door 2, engine work)
- Long GPU, model and download commands run in the background; wait on a condition, never in a sleep loop.
- Dogfood new capabilities through the HTTP MCP server (`.mcp.json`, port 8765; restart it after code
  changes) and look at the frames before calling anything done.
- Subagents for wide reading and log forensics, each with a self-contained brief and a reply limit.
- Search primary sources before coding against WebCodecs, the MCP SDK, torch wheels or any AI model.
