# HANDOFF (Last Updated: 2026-11-17 10:20)

- **Phase / Milestone:** M0-M4 + long footage + runtime owns time done. PLAN P1 started:
  type library done (ADR-028); next P1 items: director pass, `lint-edit`, recipes.
- **Active Goal:** Agent drops clips in a folder -> `ingest` -> writes edit.html in the web
  code it already knows -> looks at frames -> exports fast. The editor must never be the
  creativity bottleneck (AGENTS.md rule).

- **Environment Status:** `kinetix doctor` all tiers OK; libraries in `models/libs/`
  (gsap 3.12.5, three 0.170.0, lottie 5.12.2, anime 3.2.2; sha256-pinned in vendor.toml).
  Whisper on CPU. Media: `../wolf.mp4`, `examples/montage/clips/`, `bench/media/` (gitignored:
  20-min clip, long20edit, motion spike). Example mattes/depth are gitignored: regenerate with
  the commands in each edit.html. Dogfood: `uv run kinetix mcp --http --port 8765` +
  `bench/mcp_call.py <tool> '<json>'` (restart the server after code changes).

- **Last Verified Command & Result:**
  - Full gate: ruff/ty clean, **124 passed** (~90 s).
  - `bench/bench_encode.py` (fresh pages, repeated): 1080p encode floor 270-310 fps;
    opener 145-157 (GPU-bound on its shaders), motion spike 88 -> ~170 fps with its canvas
    as a k.canvas layer (dom 10.5 -> 3.6 ms/frame).
  - `kinetix export bench/media/motion --json`: `ms_per_frame` + a `notes` entry naming the
    canvas-in-HTML layer and the fix; notes persist on a cached re-export.
  - Rejected on numbers: concurrent per-frame video decode, getError-on-resize only.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/runtime/kinetix.js` — phase timers, segment times, hints
  - `src/kinetix/export.py` — RenderPhases, ms_per_frame, notes persisted
  - `bench/bench_encode.py` — encode floor / phase spike
  - `tests/test_edit.py`, `tests/test_motion.py` — phases + canvas note asserted
  - docs: ADR-029, SKILL speed section, AGENTS budgets/loop, ARCHITECTURE
- **Locked Invariants / Gotchas Discovered:**
  - kinetix.js must load BEFORE any library (it installs the clock); GSAP's root keeps its
    children (`autoRemoveChildren = false`) or a plan-then-render export cannot rewind.
  - rAF ticks never run while planning; renders run every tick since the last, in order.
    Edits with a live rAF loop key every frame to the project fingerprint (no partial reuse).
  - HTML layer identity = outerHTML + animation progress (+ frame if it holds canvas/video).
  - Responses bounded for long footage (window + cap 400); segments open AUD/SPS/PPS/IDR;
    decode is lookahead (close stale frames on arrival, never per-frame flush).
  - Benchmarks: GPU boost clocks swing ±20%: always repeat on fresh pages (bench_encode).
  - Taste: dark ink on bright plates; rotoscope from the title's first frame; use the type
    library (never system display fonts); keep words out from behind the subject.

- **Exact Next 1–3 Steps:** (PLAN.md P1, in order)
  1. Director pass `draft(folder)`: ingest -> first-draft edit.html (beat-cut list as data,
     hits on drops, title slots with library type, a look); measure clips-in -> first
     watchable export; dogfood via MCP on examples/montage/clips; look at frames.
  2. `lint-edit` taste linter (off-beat cuts, type contrast vs plate, faces, easing, fonts).
  3. Recipes as code: transitions, kinetic captions from words, speed ramps, `K.beat`.
- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
