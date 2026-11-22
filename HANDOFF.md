# HANDOFF (Last Updated: 2026-11-23 01:30)

- **Phase / Milestone:** v1.0.x showcase: MONSTERS (`examples/monsters`, AoT x Demon Slayer,
  47 s, own engine + plan.json) made through MCP, lint 100; 3 new sfx kinds (ADR-085);
  README hero + timings replaced; V1.1.md = the roadmap for the next session.
- **Active Goal:** two equal doors over one data file + patch log: agents (MCP/CLI) and
  people (`kinetix studio`); drafts that sound, hit and frame like an editor made them.

- **Environment Status:** no server or browser left running. Working media lives OUTSIDE the
  repo in `../kinetix-work/` (never committed): `monsters/edit/` (the live MONSTERS edit with
  clips/ hardlinks, flow/, mattes/, depth/, assets/ music; `out.mp4` 74 MB), `monsters/
  showcase.mp4` (9.45 MB 720p for GitHub drag-and-drop), `monsters/session.jsonl` (MCP
  timings), `demon-slayer/` (v1.0 edit), `wolf-demo/` (Studio GIF draft), `profile/`.
  Source episode folders on D: are read-only; never write there.
- **Last Verified Command & Result:**
  - Gate: ruff + ty clean; pytest -n 3 295 passed, 123 s wall.
  - MONSTERS: review 100 (beat rules skipped: tempo octave error, V1.1 §3); full render
    21.7 s / 142 fps; patch one word + export 0.1 + 2.3 s (2 of 48 segments); -13.9 LUFS.
  - New sfx kinds: tests/test_sfx.py shapes (reverse swell, braam low, shing high + decay).
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/sfx.py`, `tests/test_sfx.py` — reverse, braam, shing kinds
  - `examples/monsters/*` — bespoke engine, plan, how-to
  - `docs/media/monsters.webp` (new hero), `docs/media/demon-slayer.webp` removed
  - `README.md`, `BENCHMARKS.md` (MONSTERS table), `SKILL.md` (sfx kinds), `AGENTS.md`
    (budgets), `DECISIONS.md` (ADR-085), `V1.1.md` (roadmap), `HANDOFF.md`
- **Locked Invariants / Gotchas Discovered:**
  - HTML layers: hidden (`display:none`) elements keep stale inline styles in the layer's
    markup and dirty later segments: detach hidden type instead (11 -> 2 of 48 segments).
  - `getBoundingClientRect` inside an HTML layer reads 0 (laid out offscreen): use known boxes.
  - Falloff under type: Gaussian of distance outside the box, in `screen` space (uv shifts
    with punch/push); hard edges read as a dark box.
  - Ears tempo can be off by 3:2 (168 BPM DnB read as 112): fit a grid to onsets_s.
  - `np.roll` as a delay wraps audio; use zero-padded `_delayed`.
  - `fetch` needs the folder to exist; Openverse audio is mostly short samples.
  - `bench/mcp_call.py` truncates replies at 4,000 chars: use the CLI `--json` for long ones.
  - Moving media files does not invalidate segments (content-addressed): review stayed 5.2 s.
- **Exact Next 1–3 Steps:** (all in `V1.1.md`)
  1. Engine vocabulary in `draft`: transition library, type styles as data, per-act looks,
     type falloff; fix tempo octave errors so the lint judges rhythm.
  2. AX fixes: patch re-flows, analyze on audio, ingest reply < 4K, fetch mkdir/min_seconds.
  3. Win back the warm re-edit budget (< 1 s) and keep roto/depth models resident.
- **Open questions for the user:** keep fan-footage loops in the README or swap for PD/original.

- **Read On Demand:** `V1.1.md` | `examples/monsters/README.md` | `BENCHMARKS.md` MONSTERS
