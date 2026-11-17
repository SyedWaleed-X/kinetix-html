# HANDOFF (Last Updated: 2026-11-17 21:40)

- **Phase / Milestone:** M0-M4, long footage, time ownership, type library, speed-of-light
  profiling, lint (ADR-031) + lint v2 (ADR-037), recipes part 1 (ADR-033), captions
  (ADR-034), suite speed (ADR-035), director v2 (ADR-036) done. Next: a face pass feeding
  lint v3 (type over faces) and director v3; then P2 proof (benchmark, chaos tests).
- **Active Goal:** Agent drops clips in a folder -> `ingest`/`draft` -> writes edit.html in
  any web code (nothing built in is a ceiling) -> looks at frames -> `lint_edit` -> exports
  fast. The editor must never be the creativity bottleneck (AGENTS.md rule).

- **Environment Status:** `kinetix doctor` all tiers OK; libraries in `models/libs/`.
  Whisper on CPU (cublas64_12.dll missing for CUDA). Media: `../wolf.mp4`,
  `examples/montage/clips/`, `examples/captions/clips/talk.mp4` (gitignored, SAPI TTS),
  `bench/media/` (gitignored: pan/ = synthetic pans + dance + music, montage-draft/,
  pan-draft/, 20-min clip). Dogfood: `uv run kinetix mcp --http --port 8765` as a tracked
  background task + `bench/mcp_call.py <tool> '<json>'`; restart after code changes.

- **Last Verified Command & Result:**
  - Gate: ruff/ty clean, **161 passed in 98.5 s**; ruff re-run after the last docs edit.
  - test_lint.py: white type on #ddd measures within 0.05 of WCAG's 1.36:1, on black > 19:1;
    an edit with both flaws lints with exactly one strobe (at ~1 s) and one low_contrast;
    re-lint is cached. test_taste: 4 flashes/s fail, 2 pass, bright-only and 6 % swings
    don't count, a flashing quarter is one merged finding; short contrast dips ignored.
  - Lint of every example (opener, wolf, montage, velocity, captions) 100; montage and pan
    drafts 100 (via MCP and CLI). Warm re-lint 0.43 s; cold 5-8 s (export + analysis).
  - Found + fixed by lint v2: draft title (off-white) over bright grass at 2.3:1 -> the
    director grades a lower-third falloff (0.7) under its title, also when there are no drops.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/taste.py` — strobe (WCAG 2.3.1), contrast stretches
  - `src/kinetix/eyes.py`, `api.py` — per-frame luma (v7), lint wiring, cache
  - `src/kinetix/runtime/kinetix.js` — measureType: with/without HTML layers
  - `src/kinetix/export.py` — measure_type (session-aware)
  - `src/kinetix/director.py` — title floor falloff for contrast
  - `tests/test_lint.py`, `tests/test_taste.py` — known answers
  - docs: ADR-037, SKILL loop step 5, PLAN, ARCHITECTURE, MCP instructions
- **Locked Invariants / Gotchas Discovered:**
  - ANALYZER_VERSION 7: analysis has `luma` per frame [frame, TL, TR, BL, BR] (linear).
  - Type contrast = pixels that change when HTML layers are removed; cached by the export
    sha256 + step. Contrast must stay < 3:1 for 0.5 s to count (fade-ins pass through).
  - Strobe costs 30 (safety). A flashing quarter also moves the frame mean: spans merge.
  - `kx_whip` degrees = content travel; fractional `time` only for retimed shots.
  - Run ruff AFTER the last docs edit (it caught mcp_server line length again this turn).

- **Exact Next 1–3 Steps:**
  1. Face pass (cached, per shot, OpenCV or a small model; spike accuracy on our clips):
     lint v3 `type_over_face` using measureType's mask + director v3 title placement.
  2. P2 proof: benchmark vs HyperFrames/Remotion on the same composition; chaos tests (VFR,
     no audio, odd sizes, forced libx264, killed export resume, corrupted cache entry).
  3. Recipes part 3: flow interpolation for < 0.4x slow motion, camera-move motion blur.
- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
