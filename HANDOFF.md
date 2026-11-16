# HANDOFF (Last Updated: 2026-11-17 05:40)

- **Phase / Milestone:** M0-M4 done; long footage verified (ADR-026). This turn: the runtime
  owns time (ADR-027), so ordinary web animation code (GSAP, CSS, WAAPI, rAF, Lottie,
  three.js) is frame-exact; pinned offline libraries at `/lib/`; `examples/opener`.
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
  - Full gate: ruff/ty clean, **121 passed in 91 s** (new: test_motion CSS/WAAPI/rAF/GSAP).
  - Via MCP: `export examples/opener` 480 frames 1080p60 at **174 fps**, 3.5 s; frames looked
    at (ink title behind the wolf from frame 0, SVG brackets, typewriter, snow).
  - Via MCP: `rotoscope ../wolf.mp4` frames 0-215: 31 s, 10 fps, SAM 0.93, 1.1 GB VRAM.
  - Motion spike: frame 60 pixel-identical (frame hash) alone / stepwise / after planning.
  - Plan cost with the clock: 20-min edit 0.12 s (3.4 us/frame).

- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/runtime/kinetix.js` — virtual clock, seek animations, GSAP
  - `src/kinetix/vendor.py`, `vendor.toml` — pinned web libs, ensure_libs
  - `src/kinetix/project.py` — /lib mount for edits
  - `src/kinetix/api.py` — new_edit lists libraries, notes
  - `src/kinetix/errors.py`, `browser.py`, `session.py` — missing-library error names fix
  - `src/kinetix/serve.py` — quiet aborted Range requests
  - `src/kinetix/cli.py`, `doctor.py` — setup-vendor fetches libs; checks
  - `examples/opener/edit.html` — GSAP/CSS titles behind rotoscoped wolf
  - `tests/test_motion.py`, `test_vendor_doctor.py` — time ownership, libs, errors
  - docs: ADR-027, SKILL motion rules + taste, ARCHITECTURE time, AGENTS, PLAN, template

- **Locked Invariants / Gotchas Discovered:**
  - kinetix.js must load BEFORE any library (it installs the clock); GSAP's root keeps its
    children (`autoRemoveChildren = false`) or a plan-then-render export cannot rewind.
  - rAF ticks never run while planning; renders run every tick since the last, in order.
    Edits with a live rAF loop key every frame to the project fingerprint (no partial reuse).
  - HTML layer identity = outerHTML + animation progress (+ frame if it holds canvas/video).
  - Responses bounded for long footage (window + cap 400); segments open AUD/SPS/PPS/IDR;
    decode is lookahead (close stale frames on arrival, never per-frame flush).
  - Taste: dark ink on bright plates; rotoscope from the title's first frame.

- **Exact Next 1–3 Steps:**
  1. "Director" pass: analysis -> a first-draft edit.html (beat-cut list, hits on drops,
     titles) that an agent refines by looking; dogfood it via MCP on the montage clips.
  2. `lint-edit` taste linter (ADR-015) incl. readability (contrast of type vs plate).
  3. Real benchmark vs HyperFrames on the same GSAP composition (ADR-002); three.js example.

- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
