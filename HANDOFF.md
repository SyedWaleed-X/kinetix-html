# HANDOFF (Last Updated: 2026-11-17 16:40)

- **Phase / Milestone:** M0-M4, long footage, time ownership, type library, speed-of-light
  profiling, director, `lint_edit` (ADR-031) done. Recipes part 1 done (ADR-033): speed
  ramps, blended fractional frames, `K.beat`, whip/zoom-through/luma-wipe transitions.
  Next: captions recipe, director v2 using the recipes, lint v2.
- **Active Goal:** Agent drops clips in a folder -> `ingest`/`draft` -> writes edit.html in
  any web code (nothing built in is a ceiling) -> looks at frames -> `lint_edit` -> exports
  fast. The editor must never be the creativity bottleneck (AGENTS.md rule).

- **Environment Status:** `kinetix doctor` all tiers OK; libraries in `models/libs/`
  (gsap 3.12.5, three 0.170.0, lottie 5.12.2, anime 3.2.2; sha256-pinned in vendor.toml).
  Whisper on CPU. Media: `../wolf.mp4`, `examples/montage/clips/` (also used by
  examples/velocity via `../montage/clips`), `bench/media/` (gitignored). Dogfood:
  `uv run kinetix mcp --http --port 8765` (as a tracked background task) +
  `bench/mcp_call.py <tool> '<json>'`; restart the server after code changes.

- **Last Verified Command & Result:**
  - Gate: ruff/ty clean, **146 passed** (the toolkit compile test now covers transitions).
  - test_recipes.py (7): fractional frame 10.5 = mean(10, 11) and 10.25 = 3:1 blend; linear
    1 -> 0.25 ramp reaches clip frame 15 at edit frame 40 (closed form) and holds after the
    last stop; K.beat phase; each transition = outgoing at p 0, incoming at p 1, cut at 0.5;
    a 4:3 outgoing shot under a 16:9 one is pixel-identical to drawing it alone.
  - Via MCP: examples/velocity export 192 fps cold (172 after the ending fix), one-change
    re-export 1.8 s (2 segments), `lint_edit` 100; frames looked at: whip on 0.75, velocity
    blends, title lower-left, zoom-through 4.25, luma wipe 5.83, whip+ink 7.55, slow hang end.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/runtime/kinetix.js` — time/frame blend, ramp, beat, fits
  - `src/kinetix/runtime/glsl/transition.glsl` — whip, zoom-through, luma wipe
  - `src/kinetix/mcp_server.py` — instructions name the recipes
  - `tests/test_recipes.py` — known answers for recipes
  - `examples/velocity/edit.html` — velocity edit showcasing recipes
  - docs: ADR-033, SKILL (time, transitions, velocity), PLAN, ARCHITECTURE, README
- **Locked Invariants / Gotchas Discovered:**
  - kinetix.js must load BEFORE any library (it installs the clock); GSAP's root keeps its
    children (`autoRemoveChildren = false`) or a plan-then-render export cannot rewind.
  - A fractional source position = `sourceFrame` + `next` + `mix` (1/256 steps) in the draw
    command and its identity; `tex()` mixes. Extras (`textures`) take whole frames only.
  - Transition toolkit declares `uniform sampler2D from` + `fromFit`: authors must not
    redeclare `from`. Any extra texture can declare `<name>Fit` for its own aspect fit.
  - Lint judges the exported MP4: drops/half-beats on the grid; a drop is hit by a cut or a
    picture change >= 3x its surrounding second within 50 ms.
  - `eyes.gray_frames` returns the 160x90 thumb. pyproject sets `-q`: never add `-q`.
  - Never start the MCP server detached (`&`): run it as a tracked background task, or you
    must hunt its PID by port to stop it.
  - Taste: dark ink on bright plates; library or own font files; anchor type off-centre;
    the last velocity hit hangs in slow motion (never run a clip out).

- **Exact Next 1–3 Steps:** (PLAN.md P1)
  1. Captions recipe from `analyze --words`: phrase chunks, emphasis by weight/width axis,
     no karaoke; a lint rule for caption readability (contrast) if cheap.
  2. Director v2 using the recipes: ramps into drops, whips on flow direction, content-aware
     titles; its test asserts `lint_edit` 100 on the rendered draft.
  3. lint v2: type contrast vs plate, type over faces, strobe safety.
- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
