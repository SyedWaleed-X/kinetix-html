# HANDOFF (Last Updated: 2026-11-17 06:30)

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
  - Full gate after the docs pass: ruff/ty clean, **121 passed** (~90 s).
  - Via MCP: `export examples/opener` 480 frames 1080p60 at **174 fps**, 3.5 s; frames looked
    at (ink title behind the wolf from frame 0, SVG brackets, typewriter, snow).
  - Via MCP: `rotoscope ../wolf.mp4` frames 0-215: 31 s, 10 fps, SAM 0.93, 1.1 GB VRAM.
  - Motion spike: frame 60 pixel-identical (frame hash) alone / stepwise / after planning.
  - Plan cost with the clock: 20-min edit 0.12 s (3.4 us/frame).

- **Files Changed This Turn (paths + 5-word role):**
  - `AGENTS.md` — rewritten: workflow, principles, budgets, gotchas
  - `PLAN.md` — roadmap rebuilt around the vision
  - `ARCHITECTURE.md` — matches the real system now
  - `README.md` — current capabilities and commands
  - `SKILL.md` — fixed example, fonts note, examples list
  - `DECISIONS.md` — superseded/updated notes on ADR-002/005/017/019
  - `CLAUDE.md` — dogfood + monitor habits
  - `scripts/setup_vendor.py` — deleted (alias of `kinetix setup-vendor`)
  - (previous turn: runtime owns time, /lib, examples/opener; see ADR-027)

- **Locked Invariants / Gotchas Discovered:**
  - kinetix.js must load BEFORE any library (it installs the clock); GSAP's root keeps its
    children (`autoRemoveChildren = false`) or a plan-then-render export cannot rewind.
  - rAF ticks never run while planning; renders run every tick since the last, in order.
    Edits with a live rAF loop key every frame to the project fingerprint (no partial reuse).
  - HTML layer identity = outerHTML + animation progress (+ frame if it holds canvas/video).
  - Responses bounded for long footage (window + cap 400); segments open AUD/SPS/PPS/IDR;
    decode is lookahead (close stale frames on arrival, never per-frame flush).
  - Taste: dark ink on bright plates; rotoscope from the title's first frame.

- **Exact Next 1–3 Steps:** (PLAN.md P1, in order)
  1. Type library: pinned open-license display/text fonts served at `/fonts/`, listed by
     `new_edit`; swap the examples off Arial Black; look at the frames.
  2. Director pass `draft(folder)`: ingest -> first-draft edit.html (beat-cut list, hits on
     drops, title slots, a look); measure clips-in -> first watchable export; dogfood via MCP.
  3. `lint-edit` taste linter (off-beat cuts, type contrast vs plate, faces, easing).

- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
