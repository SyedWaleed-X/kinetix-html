# HANDOFF (Last Updated: 2026-11-19 15:20)

- **Phase / Milestone:** Phase A done (A9 lean audit, ADR-056). Phase B: **B1 Studio
  timeline done** (ADR-057). Next: B2 multi-apply grammar.
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`), each seeing the other's changes live.

- **Environment Status:** doctor OK (whisper CUDA). Dogfood folders (gitignored):
  `bench/media/a9/` (clips, clips2 = cold copies; session1/2.jsonl = timed MCP call logs;
  clips2-draft = the Studio dogfood edit, has a split, a roll and an agent title patch in
  its log). No server or worktree left running.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **229 passed, 133 s** gate wall (budget 150).
  - Studio on the 60 s draft (67 cuts): model 30 ms, edit + undo 36 ms, key poll 2.6 ms;
    S / M / Ctrl+Z / Ctrl+Y / drag-roll driven in the built-in browser, all logged patches;
    a CLI patch showed in the open Studio at the same playhead. Frames looked at.
  - A9: agent session tool time 114 -> 64.9 s; drafts warm 2.72 -> 0.15 s; 22 -> 18 tools.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/studio.py` — Studio ops, model, hosting
  - `src/kinetix/runtime/studio.html` — player + Canvas2D timeline page
  - `src/kinetix/serve.py` (POST handlers), `project.py` (extra endpoints), `cli.py` (studio)
  - `src/kinetix/runtime/kinetix.js` — fallback DOM layers; stage centring
  - `src/kinetix/director.py` — full runtime ease table
  - `src/kinetix/api.py` — `audio_summary` public (Studio beats)
  - `tests/test_studio.py`, `test_chaos.py` (fallback layer), `test_m1.py` (order-proof),
    docs, ADR-057
- **Locked Invariants / Gotchas Discovered:**
  - The Studio never edits code: every edit is `api.patch` ops (+ a `test` op on the cut's
    `at`); delete is NOT a ripple (music is the clock).
  - Split/roll keep the speed curve exactly: shifted stops keep the last stop before the
    cut at a NEGATIVE frame; never pin a stop to 0 (bends eased segments).
  - New cut times land on the 60 fps grid (`studio._on_grid`).
  - Browsers without HTML-in-Canvas (the app's built-in browser, plain Chrome) now draw
    DOM layers via an off-screen box; force that path with
    `KINETIX_BROWSER_ARGS=--disable-blink-features=CanvasDrawElement`.
  - The draft engine restarts its slow push-in per shot, so a split is visible as a tiny
    scale step: by design (source time is what a split preserves).
  - Built-in browser screenshots crop an emulated viewport: use preset "desktop" to look.

- **Exact Next 1–3 Steps:**
  1. B2 multi-apply grammar: select an effect/transition/SFX, type `1,2,4,6`, `2-5`,
     `drops`, `all`, `beats:4` -> one patch (Studio + a pure `studio` function + tests).
  2. ADR-056 Revisit: start the first export in the background when `draft` returns.
  3. Director taste: scale each drop's hit with its strength (16 equal hits read monotone).
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-043 (patch), ADR-056 (A9), ADR-057 (Studio) |
  `PLAN.md` Phase B
