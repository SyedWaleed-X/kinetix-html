# HANDOFF (Last Updated: 2026-11-17 20:10)

- **Phase / Milestone:** PLAN Phase A. **A1 review loop is DONE** (ADR-042): `review` and
  `render_frames` capabilities; an export is analysed piecewise (per-segment picture stats,
  tiles and type samples cached by segment key; ears per audio mix); export split into
  `render` (segments) + `finish` (splice + verify), run concurrently with the analysis.
- **Active Goal:** the speed-of-light loop (PLAN): a 5-min edit in ~3-5 min of agent time.
  Next lever: A2 `timeline.json` + `patch` (+ `variants`, moved here from A1).

- **Environment Status:** `kinetix doctor` OK (not re-run this turn); whisper on CPU
  (cublas64_12.dll missing). `gh` absent. Media: `../wolf.mp4`, `examples/*/clips/`,
  `bench/media/` (gitignored; `review5/` = 5-min bench edit, `dogfood-a1/` = montage
  draft retitled "MOVES!" during dogfooding). No MCP server left running.

- **Last Verified Command & Result:**
  - Gate: ruff check + format --check + ty clean; pytest **184 passed**, 153 s wall incl.
    start-up (budget 150 s: ~3 s over; test_review adds ~10 s; A8/A6 are the fix).
  - `uv run python bench/bench_review.py bench/media/review5` -> one-change review median
    **2.30 s** (1.99-3.64), unchanged 0.27 s, lint unchanged 0.23 s.
  - Dogfood via MCP: draft montage -> review (score 100, 1.6K chars) -> retitle -> review
    (`changed_s` [(3.0, 7.0)], exactly the title's segments). Sheet + map looked at.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/exported.py` — export analysed from its segments (new)
  - `src/kinetix/review.py` — moments, changed ranges, map image (new)
  - `src/kinetix/api.py` — review, render_frames, `_judge`, per-segment type samples
  - `src/kinetix/export.py` — Plan, render/finish split, render_sheet
  - `src/kinetix/eyes.py` — per-frame pieces + `summarize`
  - `src/kinetix/runtime/kinetix.js` — `snapshots`; `measureType(frames, plates)`
  - `src/kinetix/sheet.py` — label strip fix, red marked tiles
  - `src/kinetix/paths.py` — memoised project root (1.6 s/review)
  - `src/kinetix/capabilities.py`, `mcp_server.py` — register + instructions
  - `tests/test_review.py` (new), `tests/test_lint.py` (new measureType signature)
  - `bench/bench_review.py` (new), `bench/review_spike.py` (the A1 measurements)
  - docs: ADR-042, PLAN (A1 done), ARCHITECTURE (review path, cache), SKILL, AGENTS budgets
- **Locked Invariants / Gotchas Discovered:**
  - Raw export segments have NO colour tags: decode them with `exported.TAGS`
    (setparams BT.709 tv) or gray is 13 levels off and red 9 vs the MP4 (tested equal now).
  - Hershey text: thickness changes glyph advance; never outline text with a thicker pass.
  - Type sample frames are `range(0, frames, _type_step)`; plates on even candidates.
  - Review/lint cost is dominated by re-rendering dirty segments (type-heavy 4 s: ~2 s).
  - Many worktree files are CRLF (index LF): patch scripts normalise before matching.
  - Bench values must change visible pixels (bench_review keeps the card hold < 240).
  - Profile with cProfile before guessing: the 1.6 s `project_root` cost was invisible.

- **Exact Next 1–3 Steps:** (PLAN.md Phase A, in order)
  1. A2 `timeline.json` + `patch` (JSON-pointer ops, validation, content-addressed undo
     snapshots); director writes timeline.json + thin edit.html (`k.data`); then
     `variants(edit, path, values)` = render_frames of 2-4 patched copies in one sheet.
  2. A3 smaller proxies (bench first), A6 whisper on GPU (also the suite's slowest test).
  3. A7 BENCHMARKS.md vs HyperFrames/Remotion + stress; then A4/A5, A8 suite health.
- **Open questions for the user:** none blocking. FYI: `variants` moved from A1 to A2
  (it needs addressable timeline paths; on free-form code it would be text substitution).

- **Read On Demand:** `PLAN.md` | `ARCHITECTURE.md` (review path) | `DECISIONS.md` ADR-042 |
  `SKILL.md` §0 | `bench/bench_review.py`
