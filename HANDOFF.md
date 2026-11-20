# HANDOFF (Last Updated: 2026-11-20 14:20)

- **Phase / Milestone:** Phases A and B done. Phase C: C1 click roto (ADR-063), **C2 sound
  effects (ADR-064)** done. Next: C3 `fetch` (stock media), or the taste item below.
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`); the edit sounds as finished as it looks.

- **Environment Status:** doctor OK (CUDA, roto + audio tiers). Dogfood (gitignored) in
  `bench/media/a9/`: c2-sfx (MCP draft with 29 effects, lint 100; c2-session.jsonl),
  b4-ahead (mattes on #5/#7, "BIG BUNNY ENERGY"). No Studio, MCP server or worktree
  running; browser pane viewport reset.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest 263 green, 128 s (lint/ty add ~5 s).
  - sfx: 1.4-33 ms per effect; MCP draft 8.6 s, first review 1.2 s, lint 100; big drop's
    sub +7.5 dB / impact +4.7 dB over the music; mix peak 0.919, 0 clipped samples.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/sfx.py` — five effects synthesised by name
  - `src/kinetix/project.py`, `export.py` — resolve sfx: names; mix limiter
  - `src/kinetix/ears.py` — energy by 99th percentile, not peak
  - `src/kinetix/director.py`, `api.py`, `runtime/draft.html` — drafts place effects
  - `src/kinetix/mcp_server.py` — instructions mention /sfx
  - tests/test_sfx.py, bench/sfx_spike.py, SKILL/PLAN/ARCH/AGENTS, ADR-064
- **Locked Invariants / Gotchas Discovered:**
  - An effect is its name (`sfx:<kind>?seconds=&seed=`): same name = same bytes; preview
    (`/__kinetix/media`) and export mix resolve it through `sfx.path`. Bump SFX_VERSION
    when synthesis changes.
  - `ears.frame_energy` normalises by the 99th percentile (ENERGY_TOP); a peak lets one
    loud hit hide every other drop. ANALYZER_VERSION 8 / EARS_VERSION 3.
  - The mix ends in apad + alimiter(limit 0.955, level=0, latency=1): without latency=1
    the whole mix is 5 ms late (test_sfx catches it). MIX_VERSION is in its cache key.
  - An export whose project files did not change reuses out.mp4 without re-muxing: after a
    Python-side mix change, delete out.mp4 to hear it.
  - A draft keeps the engine it was made with (copy runtime/draft.html to update one).

- **Exact Next 1–3 Steps:**
  1. C3 `fetch` (PLAN): read resources.md first; Pexels/Pixabay/Freesound/Openverse
     adapters, keys from env vars, CREDITS.txt; no network in tests (fixtures).
  2. Taste (ADR-056 Revisit): scale each drop's hit (punch, shake, impact gain) with its
     strength in drafts; 16 identical hits read as monotone.
  3. Studio: show `sfx` as a row (ADR-064 Revisit); suite at 128-143 s, keep < 150.
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-060..064 | `PLAN.md` Phase C | `resources.md`
