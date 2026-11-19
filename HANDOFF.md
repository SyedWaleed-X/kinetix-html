# HANDOFF (Last Updated: 2026-11-20 00:40)

- **Phase / Milestone:** Phase A done. Phase B: B1 Studio (ADR-057), B2 selectors (ADR-058),
  B3 directives (ADR-059), **B4 effect stacks + curve editor + render ahead (ADR-060)** done.
  Next: B5 (review in the Studio).
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`).

- **Environment Status:** doctor OK. Dogfood folders (gitignored) in `bench/media/a9/`:
  clips2-draft-fx (B4 Studio dogfood: cut #1 has a dragged bezier and zoomblur+halftone),
  b4-ahead (MCP render-ahead session; drop fx added then switched off; b4-session.jsonl).
  No server, MCP or Studio left running; browser pane viewport reset.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest 258 green, 125 s and 132 s wall (was 148-153:
    ADR-061, closing a tab's server waited out a 0.5 s poll; now 50 ms).
  - Suite probe: all 31 exports in the suite encode for 12.2 s in total; the time was in
    opening edits (a look at a fresh edit 513-800 -> 290-370 ms, bench/bench_look.py).
  - fx cost (bench/fx_spike.py, 60 s draft, fresh renders): no stack 184-191 fps, three
    effects on every cut 183 fps (encode-bound); stack off -> 0 of 60 segments re-render.
  - Render ahead (bench/ahead_session.py via MCP): draft 4.3 s, 10 s read, review 8.9 s
    (lint 100) vs 20.5 s for a full render alone.
  - Studio in the built-in browser: E opens the inspector; a real mouse drag on a handle
    wrote `cubic-bezier(0.32, 0, 0.669, 0.924)` as one patch; the fx menu added effects;
    render_frames showed zoomblur -> halftone on that cut only.
- **Files Changed This Turn (paths + 5-word role):**
  - `runtime/draft.html` — FX table; stack as post passes
  - `runtime/kinetix.js` — K.key cubic-bezier; hasOwn ease fix
  - `director.py` — `bezier`, `ease_of`; same doubles
  - `studio.py` — speed/fx ops, clip lengths in model
  - `runtime/studio.html` — E inspector: curve drag, fx list
  - `session.py`, `mcp_server.py`, `api.py` — draft renders ahead (MCP only)
  - `serve.py` — quiet connection aborts; 50 ms shutdown poll
  - bench: `bench_look.py`, `bench_small_export.py` (where test time goes)
  - tests (director, studio), bench (fx_spike, ahead_session), SKILL/PLAN/ARCH, ADR-060
- **Locked Invariants / Gotchas Discovered:**
  - An effect that is off adds NO command (segment keys unchanged); keep it that way.
  - Ease strings: names or `cubic-bezier(x1,y1,x2,y2)`; JS `bezier` and Python `bezier`
    must stay the same operations in the same order (parity test compares exactly).
  - Editing kinetix.js mid-benchmark changes the runtime hash in every segment key: all
    segments re-render. Don't touch runtime files while a spike runs.
  - `Session(ahead=True)` only in the MCP server; tests flip `session.ACTIVE.ahead`.
  - Built-in browser: screenshots can come back stale when the pane is hidden; read state
    with javascript_tool; reset resize_window to "desktop" after.

- **Exact Next 1–3 Steps:**
  1. B5 review in the Studio: the A1 sheet and lint findings as clickable markers.
  2. Suite 125-132 s: if it nears 150 again, the next lever is a fresh edit's tab (~290 ms
     vs 170 ms open, ADR-061 Revisit); sharing exports is worth <= 12 s (measured).
  3. Taste (ADR-056 Revisit): scale each drop's hit with its strength; per-effect keyframes
     only when someone asks (ADR-060 Revisit).
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-056..060 | `PLAN.md` Phase B
