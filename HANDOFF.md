# HANDOFF (Last Updated: 2026-11-20 01:50)

- **Phase / Milestone:** Phase A done. **Phase B done**: B1 Studio (ADR-057), B2 selectors
  (ADR-058), B3 directives (ADR-059), B4 effect stacks + curve editor + render ahead
  (ADR-060), suite back under budget (ADR-061), **B5 review in the Studio (ADR-062)**.
  Next: Phase C, starting with C1 click roto.
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`); a review either side runs is what both see.

- **Environment Status:** doctor OK. Dogfood folders (gitignored) in `bench/media/a9/`:
  b4-ahead (60 s draft: B4 fx dogfood, B5 review loop; lint 100 now; b4/b5-session.jsonl),
  clips2-draft-fx (B4 Studio dogfood). No Studio, MCP server or worktree left running;
  browser pane viewport reset.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest 258 green, 141 s wall (earlier runs today
    125 / 132 s; it swings ~10 s run to run).
  - B5 loop: MCP patch nudged a cut off the grid -> MCP review lint 97 -> open Studio
    showed it untouched, F -> frame 562, footer "off_beat_cut ... -> move the cut to frame
    557" -> roll to 557 -> header "before your last change" -> R 3.9 s -> lint 100.
  - B4: fx off = 0 segments re-render; three fx on every cut ~2 %; first review after an
    MCP draft 8.9 s (full render alone 20.5 s).
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/api.py` — review keeps `.kinetix/review.json`
  - `src/kinetix/studio.py` — last_review, stale, review endpoints
  - `src/kinetix/runtime/studio.html` — findings row, F, R, lint header
  - `src/kinetix/cli.py` — studio holds one warm browser
  - `src/kinetix/serve.py` — 50 ms shutdown poll (ADR-061)
  - tests (review, studio, serve), bench (bench_look, bench_small_export), docs, ADR-061/062
- **Locked Invariants / Gotchas Discovered:**
  - `.kinetix/review.json` is written by every `review`; `stale` = project fingerprint
    (out.mp4 excluded) differs; notes make it stale on purpose.
  - The Studio reloads its player only when timeline.json or edit.html change (key parts
    0 and 2); notes and reviews refresh the timeline only.
  - An effect that is off adds NO draw command; JS and Python `bezier` must stay the same
    operations in the same order (exact parity test).
  - The suite's time is opening edits, not encoding (all exports: 12.2 s); a fresh edit's
    look ~290 ms vs ~170 ms for an open one (bench/bench_look.py).
  - Built-in browser: hidden pane -> stale screenshots; read state with javascript_tool;
    reset resize_window to "desktop" after.

- **Exact Next 1–3 Steps:**
  1. C1 click roto (PLAN): spike SAM2 image-embedding cache + prompt decoder latency on
     wolf.mp4 frames first (< 150 ms per click target), then a Studio click layer.
  2. Taste (ADR-056 Revisit): scale each drop's hit with its strength in drafts.
  3. Suite (125-141 s): keep under 150; next lever is a fresh edit's tab (ADR-061 Revisit).
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-056..062 | `PLAN.md` Phase C
