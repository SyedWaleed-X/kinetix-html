# HANDOFF (Last Updated: 2026-11-19 16:40)

- **Phase / Milestone:** Phase A done (A9, ADR-056). Phase B: **B1 Studio timeline**
  (ADR-057) and **B2 multi-apply grammar** (ADR-058) done. Next: B3 directives.
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`), each seeing the other's changes live.

- **Environment Status:** doctor OK (whisper CUDA). Dogfood folders (gitignored):
  `bench/media/a9/` (clips, clips2 = cold copies; session1/2.jsonl = timed MCP logs;
  clips2-draft = B1 dogfood edit; b2-draft = B2 dogfood edit with selector patches and
  beats:4 whips in its log). No server or worktree left running.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **249 passed, 132 s** gate wall (budget 150).
  - B2 via MCP: `/cuts/[drops]/speed/0/1` = 16 ops, 11 ms; a typo answers with the grammar.
  - B2 in the Studio (built-in browser): apply bar `beats:4 whip=90` -> 10 ops, preview lit
    the same 10 cuts; `clip:pan_left.mp4` + X deleted 10 cuts in one patch, Ctrl+Z restored
    all 67. Looked at the new whip frames (vertical smear for 90 deg, as specified).
  - Tool list + instructions 12.8K chars (budget 15K).
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/timeline.py` — `select` + `expand`: selector grammar
  - `src/kinetix/api.py` — patch expands selectors; `music_beats`, `timeline_beats`
  - `src/kinetix/studio.py` — apply, multi-delete, select endpoint
  - `src/kinetix/runtime/studio.html` — selection set, apply bar, preview
  - `src/kinetix/mcp_server.py` — instructions mention selectors
  - `tests/test_timeline.py`, `tests/test_studio.py`, SKILL/PLAN/ARCHITECTURE, ADR-058
- **Locked Invariants / Gotchas Discovered:**
  - A [selector] is one bracketed path token where the path reaches an array; the log only
    ever holds concrete ops. Removes expand last-first. `add` needs a key after it.
  - `beats:N` = cuts within one frame of every Nth beat of the timeline's `music`.
  - Patch replies list <= 40 paths; `ops` is the concrete count.
  - Studio edits are `api.patch` ops (+ a `test` guard); delete is not a ripple.
  - Split/roll keep the speed curve exactly (negative-frame stop); new times on the grid.
  - Browsers without HTML-in-Canvas draw DOM layers via an off-screen box (force with
    `KINETIX_BROWSER_ARGS=--disable-blink-features=CanvasDrawElement`).
  - Built-in browser screenshots may crop the page: check layout with JS rects.

- **Exact Next 1–3 Steps:**
  1. B3 directives (PLAN): click a cut/time or draw [x,y,w,h] on the frame, write intent;
     `directives.json` with frame snapshot + nearest beat; MCP `directives` /
     `resolve_directive` (consider folding into existing tools first: ADR-056 rule).
  2. ADR-056 Revisit: start the first export in the background when `draft` returns.
  3. Director taste: scale each drop's hit with its strength (16 equal hits read monotone).
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-056 (A9), ADR-057 (Studio), ADR-058 (selectors)
  | `PLAN.md` Phase B
