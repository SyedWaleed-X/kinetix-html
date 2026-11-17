# HANDOFF (Last Updated: 2026-11-17 22:30)

- **Phase / Milestone:** PLAN Phase A. A1 review loop DONE (ADR-042). **A2 edit data DONE**
  (ADR-043): drafts write `timeline.json` + an edit.html that loads it via
  `/__kinetix/json?src=timeline.json&as=TIMELINE`; `patch` (RFC 6902), `undo`/redo
  (history in `<edit>/.kinetix/`), `variants` (2-4 values of one path in one sheet).
- **Active Goal:** the speed-of-light loop (PLAN): a 5-min edit in ~3-5 min of agent time.
  The agent loop is now: draft -> review -> patch (or variants -> patch) -> review.

- **Environment Status:** `kinetix doctor` OK (not re-run); whisper on CPU (cublas64_12.dll
  missing). `gh` absent. Media: `../wolf.mp4`, `examples/*/clips/`, `bench/media/`
  (gitignored; `review5/` 5-min bench edit; `patch-a2/` data-driven draft, title "MOVES",
  vignette patched to 0.5 while dogfooding). No MCP server left running.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **194 passed**, 134 s wall (A1's run was
    153 s: runs swing ~15 %; the budget is 150 s, so A6/A8 still matter).
  - `uv run python bench/bench_patch.py examples/montage/clips bench/media/<new>`:
    draft 1.16 s, patch 6-10 ms, review after title patch 3.74 s (`changed_s` = the
    title's segments only), undo 10 ms + review 0.62 s (segments from cache), variants
    3 values x 2 frames 1.5 s. Drafts still lint 100.
  - Dogfood via MCP: test+replace patch, a typo'd path (error lists the real keys),
    variants of a cut's speed and of grain; sheets looked at.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/timeline.py` — JSON Patch, history, undo/redo (new)
  - `src/kinetix/api.py` — patch, undo, variants; draft writes data
  - `src/kinetix/director.py` — `timeline_json`, `EDIT_HTML` reads TIMELINE
  - `src/kinetix/project.py` — `/__kinetix/json` route; fingerprint skips .kinetix*
  - `src/kinetix/export.py` — `_snap`, `render_rows` (variant pages)
  - `src/kinetix/capabilities.py`, `mcp_server.py` — register + instructions
  - `tests/test_timeline.py` (new), `tests/test_director.py` (data assertions)
  - `bench/bench_patch.py` (new); docs: ADR-043, PLAN, ARCHITECTURE, SKILL, AGENTS
- **Locked Invariants / Gotchas Discovered:**
  - Data that sizes an edit (frames, clips) must load synchronously: the json route, not
    `k.data` (which resolves only before frame 0).
  - `.kinetix*` paths never enter the render fingerprint (history, variant pages).
  - Variant pages are SIBLINGS of edit.html (relative media paths); deleted after use.
  - Replace keeps JSON type; null <-> number allowed. Ops are all-or-none.
  - Draft cut length is derived (next cut's `at`); cuts sorted by `at` in the page.
  - Variant tiles need width (~800 px for 2 frames) to judge texture/grain.
  - Patch scripts: avoid inline heredoc Python with nested quotes; use Write + run.

- **Exact Next 1–3 Steps:** (PLAN.md Phase A, in order)
  1. A3 smaller scrub proxies: bench first (20-min 1080p proxy ~7 GB): 540p analysis
     proxy + higher CQ, edit-height proxies only for used ranges; keep seek-exactness and
     export parity tests green.
  2. A6 whisper on GPU (CUDA 12 cuBLAS for ctranslate2; also the suite's slowest test)
     and A8 suite back under budget.
  3. A7 BENCHMARKS.md vs HyperFrames/Remotion + stress; then A4/A5.
- **Open questions for the user:** none blocking.

- **Read On Demand:** `PLAN.md` | `DECISIONS.md` ADR-042/043 | `ARCHITECTURE.md` (review
  path) | `SKILL.md` §0 | `bench/bench_review.py`, `bench/bench_patch.py`
