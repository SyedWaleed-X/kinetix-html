# HANDOFF (Last Updated: 2026-11-22 23:59)

- **Phase / Milestone:** v1.0.0 launch: Demon Slayer stress-test edit done (MCP only, lint 100),
  real-time-shot bug fixed (ADR-084), benchmarks re-verified on HEAD, MIT LICENSE, README
  rewritten with docs/media loops, pushed to github.com/SyedWaleed-X/kinetix-html.
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`); drafts that sound, hit and frame like an editor made them.

- **Environment Status:** no server or browser left running. Working media lives OUTSIDE the
  repo in the sibling folder `../kinetix-work/` (never committed): `demon-slayer/` (clips copied
  from the user's episode folder, which is read-only; `cut/edit` = the final edit, `showcase.mp4`
  = 9.24 MB 720p for GitHub's drag-and-drop), `wolf-demo/` (the Studio GIF's draft),
  `profile/README.md` (the GitHub profile page source).
- **Last Verified Command & Result:**
  - Gate: ruff + ty clean; `pytest -n 3` 295 passed, 107 s wall incl. uv start-up.
  - Rivals rerun (kinetix only): 10 s cold 10.8 / warm 1.1 / change 3.2 s; 60 s 20.1 / 1.2 /
    3.4 s; full re-render 60 s 12.8-13.6 s; frame-exact every frame.
  - bench_reedit wolf warm: 0.92-1.36 s (1-2 segments): the < 1 s budget is marginal now.
  - Demon Slayer edit (BENCHMARKS.md table): full render 240 fps, one change 1.21 s, -14 LUFS.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/runtime/draft.html` — real-time shots: exact cut frame
  - `tests/test_director.py` — known-answer test for that
  - `bench/demo_capture.py` — CDP screencast -> README WebP
  - `docs/media/*.webp` — studio, demon-slayer, manga, wolf loops
  - `LICENSE`, `pyproject.toml` — MIT + upstream NC roto note
  - `README.md`, `BENCHMARKS.md`, `AGENTS.md`, `DECISIONS.md` (ADR-084), `HANDOFF.md`
  - `bench/rivals/results.kinetix.json` — HEAD rerun numbers
- **Locked Invariants / Gotchas Discovered:**
  - `start:` in a draw counts from the SCENE's first frame; full-length scenes need `frame:`.
  - `patch` never extends /flows: re-timed cuts need /flows replaced (whole-clip `flow` works).
  - Hits >= 0.75 add the negative flash after per-cut fx (it inverts a custom effect's colours).
  - Lint skips beat/drop rules when the mix has no steady pulse: say so when quoting 100.
  - Playwright's own video recorder needs a separate ffmpeg download: demo_capture uses CDP
    `Page.startScreencast` instead; libwebp_anim merges identical frames (count != length).
  - `bench_reedit.py` repeats values across runs: a second run hits the cache (0 segments).
  - Earlier: Wikimedia needs PROJECT_URL in the UA; version bumps rebuild kinetix.exe.
- **Exact Next 1–3 Steps:**
  1. v1.1: `patch` re-flows re-timed cuts; ingest reply under 4K for many clips; `analyze`
     on audio files; the re-edit budget back under 1 s (find where 0.83 -> 0.9-1.4 s went).
  2. A shot-variety pass in `draft` (the anime edit repeated one shot ~5 times in 30 s).
  3. Real actor retakes when such footage exists.
- **Open questions for the user:** keep the Demon Slayer loop in docs/media (fan footage) or
  swap it for a public-domain one.

- **Read On Demand:** `DECISIONS.md` ADR-084 | `BENCHMARKS.md` stress test | `PLAN.md` v1.0
