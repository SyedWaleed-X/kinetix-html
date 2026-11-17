# HANDOFF (Last Updated: 2026-11-17 12:40)

- **Phase / Milestone:** M0-M4, long footage, time ownership, type library, speed-of-light
  profiling done. P1: director pass done (ADR-030); next: `lint-edit`, recipes, director v2.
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
  - Full gate: ruff/ty clean, **128 passed** (new test_director.py: beats, drops, varied
    lengths, sections, impacts on drops, no reused ranges, folder -> exportable edit).
  - Via MCP: `draft examples/montage/clips` 0.8 s (13 cuts), `export` 187 fps; clips in ->
    exported MP4 **10.5 s**. Frames looked at: mono build, ink on the big drop, colour flood,
    GSAP "MONTAGE" title lower third, whip runs.
  - Every export returns `ms_per_frame` + `notes` (ADR-029); 1080p encode floor 270-310 fps.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/director.py` — pure planner + draft HTML
  - `src/kinetix/api.py`, `capabilities.py` — `draft` capability (CLI + MCP)
  - `src/kinetix/mcp_server.py` — instructions point at draft
  - `tests/test_director.py` — pacing rules as numbers
  - docs: ADR-030, SKILL loop, AGENTS, ARCHITECTURE, PLAN, README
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

- **Exact Next 1–3 Steps:** (PLAN.md P1)
  1. `lint-edit` taste linter as a capability: off-beat cuts, equal shot runs, opacity-only
     entrances, uniform easing, type contrast vs plate, type over faces; score drafts with it.
  2. Recipes as code: transitions (whip, match cut on flow, luma wipe), word-timed captions,
     speed ramps, `K.beat(f)`; use them in director v2.
  3. Director v2: content-aware (faces/subjects for title placement, flow for match cuts).
- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
