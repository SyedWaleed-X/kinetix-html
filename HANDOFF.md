# HANDOFF (Last Updated: 2026-11-17 15:10)

- **Phase / Milestone:** M0-M4, long footage, time ownership, type library, speed-of-light
  profiling, director pass done. P1: `lint_edit` taste linter done (ADR-031); edit-folder
  fonts fixed (ADR-032). Next: recipes, director v2, lint v2.
- **Active Goal:** Agent drops clips in a folder -> `ingest`/`draft` -> writes edit.html in
  any web code (nothing built in is a ceiling) -> looks at frames -> `lint_edit` -> exports
  fast. The editor must never be the creativity bottleneck (AGENTS.md rule).

- **Environment Status:** `kinetix doctor` all tiers OK; libraries in `models/libs/`
  (gsap 3.12.5, three 0.170.0, lottie 5.12.2, anime 3.2.2; sha256-pinned in vendor.toml).
  Whisper on CPU. Media: `../wolf.mp4`, `examples/montage/clips/`, `bench/media/` (gitignored:
  20-min clip, long20edit, montage-draft, motion spike). Example mattes/depth are gitignored:
  regenerate with the commands in each edit.html. Dogfood: `uv run kinetix mcp --http --port
  8765` + `bench/mcp_call.py <tool> '<json>'` (restart the server after code changes).

- **Last Verified Command & Result:**
  - Gate: ruff/ty clean; **139 passed** (new: test_taste.py 8 unit rules, test_own_assets.py
    3 browser tests, draft e2e now also lints its own export).
  - Via MCP `lint_edit`: warm 0.32 s, cold 6-12 s, response <= 820 chars. montage-draft 100,
    examples/montage 100, wolf 100, opener 92 -> found a real dead drop at 0.75 s -> fixed
    with a 6 % punch-in (frames looked at) -> 100.
  - Own font in the edit folder: was captured blank (0.7 % ink vs 10.8 %) when text first
    appears mid-edit; the runtime now loads every FontFace before frame 0.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/taste.py` — pure lint rules + score
  - `src/kinetix/api.py`, `capabilities.py` — `lint_edit` capability (CLI + MCP)
  - `src/kinetix/runtime/kinetix.js` — load every font face, clear failure
  - `src/kinetix/mcp_server.py` — instructions: lint, no ceiling
  - `tests/test_taste.py`, `tests/test_own_assets.py`, `tests/test_director.py` — known answers
  - `examples/opener/edit.html` — punch-in on the first drop
  - docs: ADR-031/032, SKILL loop step 5 + SDK example font, AGENTS, ARCHITECTURE, PLAN, README
- **Locked Invariants / Gotchas Discovered:**
  - kinetix.js must load BEFORE any library (it installs the clock); GSAP's root keeps its
    children (`autoRemoveChildren = false`) or a plan-then-render export cannot rewind.
  - rAF ticks never run while planning; renders run every tick since the last, in order.
  - Lint judges the exported MP4 (any edit), not the plan. Drops and half-beats are on the
    grid; a drop is "hit" by a cut or picture change >= 3x its surrounding second within 50 ms.
    A subtle punch on a low-contrast plate does not read as a hit (3.5 % failed, 6 % passes).
  - `eyes.gray_frames` returns the 160x90 thumb, not full-res: scale coordinates in tests.
  - pyproject already sets `-q`: never add `-q` (it hides the pass count) or pipe to `tail`.
  - Benchmarks: GPU boost clocks swing ±20%: always repeat on fresh pages (bench_encode).
  - Taste: dark ink on bright plates; rotoscope from the title's first frame; library or own
    font files (never system display fonts); keep words out from behind the subject.

- **Exact Next 1–3 Steps:** (PLAN.md P1)
  1. Recipes as code: transitions (whip, match cut on flow, luma wipe), word-timed captions,
     speed ramps, `K.beat(f)`; each with a lint-clean example; use them in director v2.
  2. Director v2: content-aware (faces/subjects for title placement, flow for match cuts),
     scored by `lint_edit` in its test.
  3. lint v2: type contrast vs plate, type over faces, strobe safety (per-layer renders).
- **Open questions for the user:** none blocking.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
