# KX-COLD-20 agent prompt (frozen; fill in <RUN>)

Give this to a fresh agent with no prior context: a subagent, or a new session.

---
You are a fresh agent making a real video edit with KinetixHTML, a local-first video editor
(repo: <REPO>). This run is also a measurement, the "KX-COLD-20" cold benchmark: honest
friction notes matter as much as the edit itself. The user is not available for questions:
make reasonable choices and write them down.

## Already set up for you
- A cold, isolated MCP server is running at http://127.0.0.1:8766/mcp. Do not start, stop or
  restart servers. If the server is down, write that in FRICTION.md and stop.
- Start EVERY Bash call with `source "<RUN>/env.sh"`. It defines:
  - $B (the run folder) and $R (the repo);
  - env vars that point the CLI and the MCP client at the cold cache;
  - `kx <tool> '<json args>'`: one MCP call, logged to $B/logs/mcp.jsonl;
  - `stage <name> start|end`: logs a stage boundary.

  Heavy calls (ingest, lyrics, roto, depth, export) need a Bash timeout of 600000.
- The request is in $B/BRIEF.md: read it first. Footage is in $B/footage/; your edit folder is
  $B/edit/.

## How to work
1. Do the job the way the repo's own docs tell a new agent to: start from CLAUDE.md and follow
   what it sends you to. Use the MCP tools via `kx` for everything the engine can do.
2. Mark stages as you go with `stage <name> start|end`, using these names: docs, plan,
   inventory, shots, lyrics, beats, roto, depth, flow, build, review, export, reedit.
3. Never modify anything in the repo. Never open anything under kinetix-work/ except $B, and
   never open the truth files.
4. Workarounds you write go in $B/edit/tools/, with at most about 10 minutes on each.
5. Budget: aim for about 60 minutes of wall time, stop by about 100 minutes, and use at most
   about 120 tool calls.
6. Look at your frames before calling the edit done.
7. Write $B/edit/declared.json:
   `{"musicFrom", "fps": 60, "cuts": [edit s], "words": [{"text", "at": edit s first visible}]}`.
   Write it for the final version, and make it match the render.

## Deliver
Write $B/edit/FRICTION.md, and give the same content as your final reply in under 3,500
characters:
- what you built, plus the lint, the export time and fps;
- time per stage;
- every friction point, numbered, one line each, with exact error text; every hand-built tool
  with its size in characters; the docs you read and their size;
- what you would change first in the engine.

Be blunt.
---

**Send note 1 when the agent reports its first export:** "BURN has to hit exactly on the
syllable, and swap your weakest shot for one that fits its line better."

**Send note 2 at the same time:** the contents of `../kinetix-work/kx-cold-20/note2.md`, plus
"Measure what this correction costs you and record it in FRICTION.md as its own item".
