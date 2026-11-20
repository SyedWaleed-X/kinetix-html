# HANDOFF (Last Updated: 2026-11-20 11:10)

- **Phase / Milestone:** Phases A and B done. Phase C: **C1 click roto + type behind the
  subject done (ADR-063)**. Next: C2 `sfx` (procedural, offline).
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`); a person's clicks and an agent's `rotoscope` land on the same
  `/cuts/i/matte`.

- **Environment Status:** doctor OK (CUDA, roto tier, SAM2 + MatAnyone2 weights in models/).
  Dogfood (gitignored) `bench/media/a9/b4-ahead`: engine copied from the current
  draft.html, title "BIG BUNNY ENERGY", mattes on cuts #5 (rabbit) and #7 (wolf) in
  mattes/; frames 380 / 432 show the type behind them. No Studio, MCP server or worktree
  running; browser pane viewport reset.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest 259 green, 128 s and 129 s wall.
  - Click latency (bench/click_roto_spike.py, wolf.mp4): SAM2 load 1.45 s once, encode
    85-106 ms per new frame, decoder ~16 ms per click; in the Studio click -> mask on
    screen 30-82 ms; first open of a frame in a Studio 7.1 s (load, once).
  - Bake: 17 clip frames 7.2 s in a warm Studio, 11.9 s fresh process; the Studio's first
    bake 27.9 s (one-time warm-up).
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/roto.py` — resident SAM2, embedding LRU, clicks
  - `src/kinetix/studio.py` — shot_source, roto frame/mask/bake endpoints
  - `src/kinetix/runtime/studio.html` — O roto overlay, mask tint, bake
  - `src/kinetix/runtime/draft.html` — `subject` scene: matte over type
  - `src/kinetix/api.py` — rotoscope docstring: draft matte patch
  - tests (roto, studio, director), bench/click_roto_spike.py, SKILL/PLAN/ARCH/AGENTS, ADR-063
- **Locked Invariants / Gotchas Discovered:**
  - One CUDA model at a time: `rotoscope` calls `roto.release_clicks()` first; the Studio
    frees the click model on exit.
  - Clicks are on a shot's FIRST source frame (rotoscope seeds there), never the edit's
    picture (zoom/shake/punch); `studio.shot_source` = the clip frames the shot plays.
  - The subject redraw happens only while the title/captions are up (segment keys of
    other frames unchanged); it does not re-apply the cut's fx stack (ADR-063 Revisit).
  - A draft keeps the engine it was made with: older drafts ignore new data fields; the
    bake reply says so (copy runtime/draft.html over edit.html).
  - Built-in browser: hidden pane -> screenshots time out; drive with javascript_tool and
    look at frames via render-frames; reset resize_window to "desktop" after.

- **Exact Next 1–3 Steps:**
  1. C2 `sfx`: spike numpy synthesis (sub drop, riser, whoosh, impact) < 100 ms each,
     deterministic by seed; land on drops/whips in drafts as a known-answer test.
  2. Taste (ADR-056 Revisit): scale each drop's hit with its strength in drafts.
  3. Suite 125-143 s: keep under 150; next lever is a fresh edit's tab (ADR-061 Revisit).
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-060..063 | `PLAN.md` Phase C
