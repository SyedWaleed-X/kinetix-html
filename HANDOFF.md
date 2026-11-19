# HANDOFF (Last Updated: 2026-11-19 18:30)

- **Phase / Milestone:** Phase A done (A9, ADR-056). Phase B: B1 Studio timeline (ADR-057),
  B2 multi-apply selectors (ADR-058), **B3 directives** (ADR-059) done. Next: B4.
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`); a person's note now reaches the agent and its reply comes back.

- **Environment Status:** doctor OK (whisper CUDA). Dogfood folders (gitignored):
  `bench/media/a9/` (clips, clips2 = cold copies; session1/2.jsonl = timed MCP logs;
  clips2-draft = B1 dogfood; b2-draft = B2/B3 dogfood: selector patches, two resolved
  notes, title CSS 152 px warm). No server or worktree left running.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **253 passed**, 139 s (one run 167 s: noise
    near the 150 s budget; see Next step 3).
  - B3 loop dogfooded: note + box in the Studio -> MCP `review` showed it first with the
    amber box -> title CSS changed -> lint 92 (face) twice -> 152 px lower third = 100 ->
    `patch` file=directives.json done + reply -> reply shown in the Studio footer.
  - Tool list + instructions 13.1K chars (budget 15K); still 18 tools.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/review.py` — `Directive`; notes first, per frame
  - `src/kinetix/sheet.py` — amber note boxes on tiles
  - `src/kinetix/api.py` — review reads `directives.json`
  - `src/kinetix/studio.py` — note ops, notes model, key
  - `src/kinetix/runtime/studio.html` — N note bar, box drag, flags; playhead owner
  - `src/kinetix/cli.py` (fail fast), `mcp_server.py` (instructions)
  - tests (`test_review.py`, `test_studio.py`), SKILL/PLAN/ARCHITECTURE, ADR-059
- **Locked Invariants / Gotchas Discovered:**
  - Notes live in `directives.json` (`/notes/i`: frame, cut, clip, src, beat, region,
    text, done, reply). Agents resolve with `patch` file="directives.json"; no new tools.
  - The Studio owns the playhead: it follows the player only while playing (a seek's
    latest-wins loop passes through other frames) and on trusted slider drags.
  - The Studio's poll key covers timeline.json, directives.json and edit.html.
  - [selector] paths expand to concrete ops; delete is not a ripple; split/roll keep the
    speed curve exactly; new cut times on the 60 fps grid.
  - Built-in browser: when the pane is hidden the page is 0x0; emulate a size with
    resize_window, and reset it to "desktop" after.

- **Exact Next 1–3 Steps:**
  1. B4 effect stack + curve editor (PLAN): per-clip ordered, toggleable shader stack in
     timeline.json; drag cubic-bezier ease and speed curves (E).
  2. ADR-056 Revisit: start the first export in the background when `draft` returns.
  3. Suite wall time: 139-167 s against 150; ADR-055 Revisit (share one export between
     the 1-3 s export tests) if it stays over.
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-056..059 | `PLAN.md` Phase B
