# HANDOFF (Last Updated: 2026-11-18 02:40)

- **Phase / Milestone:** Engine, analysis, AI passes, director v3, lint v3, recipes 1,
  captions, faces, chaos 1-2, preview == export (colour-exact) are DONE. This turn was a
  planning turn: PLAN.md rewritten into Phases A-D (A next), ARCHITECTURE.md got the target
  architecture, SKILL.md a "work fast" section, resources.md created. No code changed.
- **Active Goal:** One engine, two front doors (Studio for people, MCP/CLI for agents) over
  the same pure capabilities and the same edit data. Make the agent's look-and-fix loop
  near-instant: a 5-minute edit in ~3-5 min of agent time (PLAN "speed-of-light loop").

- **Environment Status:** `kinetix doctor` all tiers OK; YuNet pinned; whisper on CPU
  (cublas64_12.dll missing; cached models: faster-whisper small, medium.en,
  large-v3-turbo). `gh` absent (use curl + api.github.com). Cache ~21 GB. The user OK'd
  safe downloads (pinned versions, isolated folders, sha256 where possible). Media:
  `../wolf.mp4`, `examples/montage/clips/`, `examples/captions/clips/` (gitignored),
  `bench/media/` (gitignored: pan/, 4k/, drafts).

- **Last Verified Command & Result:**
  - Gate (last code turn, commit 72822ec): ruff/ty clean, **178 passed in 132 s**
    (budget 2.5 min, ADR-041). Nothing to re-verify this turn (docs only).
- **Files Changed This Turn (paths + 5-word role):**
  - `PLAN.md` — Phases A-D, loop rationale
  - `ARCHITECTURE.md` — timeline.json/review target design
  - `SKILL.md` — "work fast today" section
  - `resources.md` — stock/SFX API rules (new)
  - `AGENTS.md` — doc map adds resources.md
- **Locked Invariants / Gotchas Discovered:**
  - Decision (PLAN Phase B): the Studio never edits code; GUI and agent edit
    `timeline.json` through the same `patch` ops; edit.html reads it via `k.data`.
  - Decision (PLAN A1): looking never needs an export; review renders chosen frames as
    PNGs from one warm page (same path as player/exporter; parity tested).
  - resources.md facts marked (verify) must be checked against official docs when built.
  - Tests: open pages through `in_page`; seek+frameHash in one evaluate; polling=ms.
  - Run ruff AFTER the last docs edit; write patch scripts with the Write tool (bash
    heredocs eat `\n`).

- **Exact Next 1–3 Steps:** (PLAN.md Phase A, in order)
  1. A1 `review` + `render_frames` + `variants`: one call -> score, findings, annotated
     sheet of auto-picked moments, edit map, changed segments; < 3 s warm on a 5-min edit.
  2. A2 `timeline.json` + `patch` (JSON-pointer ops, validation, undo log); director
     writes timeline.json + a thin edit.html.
  3. A3 smaller proxies (bench first), A6 whisper on GPU, A7 BENCHMARKS.md vs HyperFrames/
     Remotion + stress (9:16, offline /lib, zero zombies), then A4/A5.
- **Open questions for the user:** approve Phase A order (A1 review loop first) — the user
  said they may compact or start a new session before Phase A begins.

- **Read On Demand:** `PLAN.md` (Phases) | `ARCHITECTURE.md` | `DECISIONS.md` | `SKILL.md` |
  `resources.md`
