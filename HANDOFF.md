# HANDOFF (Last Updated: 2026-11-17 20:30)

- **Phase / Milestone:** M0-M4, long footage, time ownership, type library, speed-of-light
  profiling, `lint_edit` (ADR-031), recipes part 1 (ADR-033), captions (ADR-034), suite
  speed (ADR-035), director v2 (ADR-036) done. Next: lint v2, director v3, recipes part 3.
- **Active Goal:** Agent drops clips in a folder -> `ingest`/`draft` -> writes edit.html in
  any web code (nothing built in is a ceiling) -> looks at frames -> `lint_edit` -> exports
  fast. The editor must never be the creativity bottleneck (AGENTS.md rule).

- **Environment Status:** `kinetix doctor` all tiers OK; libraries in `models/libs/`.
  Whisper on CPU (cublas64_12.dll missing for CUDA). Media: `../wolf.mp4`,
  `examples/montage/clips/`, `examples/captions/clips/talk.mp4` (gitignored, SAPI TTS),
  `bench/media/` (gitignored: pan/ = synthetic pans + dance + music for whip dogfooding,
  montage-draft/, pan-draft/, 20-min clip). Dogfood: `uv run kinetix mcp --http --port 8765`
  as a tracked background task + `bench/mcp_call.py <tool> '<json>'`; restart after changes.

- **Last Verified Command & Result:**
  - Gate: ruff/ty clean, **156 passed in 104 s**; ruff re-run after the last docs edit.
  - test_director: speed curves (build = real time, run hangs then 2.2x, drop hangs 14 f),
    whips only with window flow and in its direction, rendered draft lints exactly 100.
  - test_recipes: `kx_whip(0 deg)` moves content right (a white bar's centroid).
  - Via MCP: draft montage clips 0.67 s / pan folder 1.65 s; export 181 / 171 fps; both lint
    100; whips at 178-179 deg out of the left pans; frames looked at (whips read as pans,
    drops hard-cut + punch, title). examples/velocity still 100 after the whip flip.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/director.py` — velocity, motivated whips, one scene
  - `src/kinetix/eyes.py`, `api.py` — flow samples kept (v6)
  - `src/kinetix/runtime/glsl/transition.glsl` — whip degrees = content travel
  - `src/kinetix/runtime/kinetix.js` — k.ramp memory bounded by stops
  - `examples/velocity/edit.html` — whip angles for new meaning
  - `tests/test_director.py`, `tests/test_recipes.py` — known answers
  - docs: ADR-036, SKILL (draft, blending at 1x, whip degrees), PLAN, ARCHITECTURE
- **Locked Invariants / Gotchas Discovered:**
  - ANALYZER_VERSION 6: analysis JSON has `flow` [(frame, dx, dy)] ~8 Hz; shot means
    cancel out for back-and-forth motion, so judge a WINDOW's flow.
  - `kx_whip` degrees = direction the content travels = `flow_dir_deg` as is.
  - Fractional `time`/`frame` blends: only for retimed shots; 1x on lower-fps sources
    ghosts and turns source cuts into 1-frame dissolves (draw whole frames at 1x).
  - Lint rhythm rules need a pulse (>= 0.9 onsets on grid); captions emphasis is the
    agent's choice (data-w); tests run in one warm session (`cold` fixture for CLI path).
  - Run ruff AFTER the last docs edit (twice a docs patch broke mcp_server line length).

- **Exact Next 1–3 Steps:** (PLAN.md P1)
  1. lint v2: type contrast vs the plate under it (render with and without HTML layers),
     type over faces (needs a face pass), flash/strobe safety (luma swings per second).
  2. Director v3: face-aware title placement, a second look, captions from clip speech.
  3. Recipes part 3: flow interpolation for < 0.4x slow motion, camera-move motion blur.
- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
