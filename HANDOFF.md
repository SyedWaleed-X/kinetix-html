# HANDOFF (Last Updated: 2026-11-21 03:50)

- **Phase / Milestone:** Phases A-C done. D1 done except multi-take rough cuts (no retake
  footage); vertical footage in wide edits shows whole over a blurred fill (ADR-077). D2 flagship done (ADR-073). Faceless close-ups measured and
  left as shipped (ADR-072). Patched vertical shots re-crop themselves (ADR-074). Type's
  falloff is a knee: black subjects under titles keep their faces (ADR-075). The Studio
  crops vertical shots by hand: C, drag the window (ADR-076).
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`); drafts that sound, hit and frame like an editor made them.

- **Environment Status:** doctor OK. No provider keys set (only Openverse runs live).
  D2 dogfood (gitignored) in `bench/media/d2/`: clips/ (copy of A9 clips2), flag/ (the
  flagship: 9:16, styled, matte + depth + sfx + ramp; out.mp4), session.jsonl. Close-up
  sheet `bench/media/reframe/wolf-closeup.png`. Grounding DINO weights deleted after the
  spike. No MCP server, Studio or browser pane left running.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest 286 green, 144.6 s (other runs 146.3 / 150.7 s).
    (A/B vs c452582 back to back: 134.9 vs 142.5 s at 283 tests; +6 s = D2 draft checks.)
  - Fill via MCP (bench/media/d2/mixed: 9:16 crops of dance + wolf, bunny, pan, music):
    16:9 draft 0.45-6.5 s, lint 100, 35/69 shots whole, 4 whips; with whips it was 70.
  - Studio crop in the built-in browser on d2/flag: shot 23's window drawn; a mouse drag
    of 72 px -> crop 0.4501 -> 0.3311; player reloaded; undone (flag left as delivered).
  - Knee via MCP: 9:16 A9 draft 1.97 s, lint 100; landscape lint 100; wolf shot 7 p90 9 -> 20.
  - Re-crop via MCP: cut 23 wolf -> example_dance @2.0 s: 3 ops (clip, src, crop 0.842),
    0.09 s; frames centred on the dancer; one undo restored all three (edit left as before).
  - D2 through MCP: draft 2.16 s -> review 34.6 s (lint 100) -> inspect 0.17 -> rotoscope
    19.0 s (SAM 0.94) -> depth 4.75 s -> one 8-op patch 0.09 s -> review 8.55 s (2 s of
    60 re-rendered) -> render_frames 1.7 s -> variants x3 -> review 33.7 s (full: engine
    replaced mid-session) -> export 0.15 s. 110.5 s tool time, lint 100 throughout.
  - Frames: wolf walks in front of "LONE WOLF"; rack soft 40.3 s -> sharp 41.2 s, castle
    gone in haze, no ring; captions on talk; whoosh +2.6 dB highs at 39.7 s.
  - Close-ups: mass window centre 0.27-0.29, face 0.30-0.42; interior detail chased the
    glove/sword; thick-core detail and DINO "animal face." within ~0.03 of mass.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/runtime/draft.html` — fit blur: whole + fill
  - `src/kinetix/director.py` — fit in timeline; no whips there
  - `src/kinetix/api.py` — _fills: clips much taller
  - `src/kinetix/runtime/studio.html` — C: crop view, drag window
  - `src/kinetix/studio.py` — crop_ops, model size/crop, thumb w
  - `tests/test_studio.py` — crop ops + page drag test
  - `src/kinetix/runtime/draft.html` — falloff under type: a knee
  - `bench/shadow_spike.py` — source vs export shadow levels
  - `src/kinetix/api.py` — patch re-crops changed vertical shots
  - `tests/test_reframe.py` — re-crop known answers, undo
  - `src/kinetix/runtime/draft.html` — /cuts/i/depth: focus, fog, shownFrame
  - `src/kinetix/runtime/glsl/depth.glsl` — kx_focusfog: fog taps before blur
  - `src/kinetix/api.py` (earlier) — depth docstring: the draft patch
  - `tests/test_director.py` — depth known answers, fog step
  - `bench/closeup_spike.py` — faceless close-up signals compared
  - `SKILL.md`, `DECISIONS.md` (ADR-072..078), `PLAN.md`, `BENCHMARKS.md`, `AGENTS.md` (suite)
- **Locked Invariants / Gotchas Discovered:**
  - Dragging over an <img> in a page: native image drag eats moves + mouseup; set
    draggable=false and preventDefault on mousedown (Studio crop view).
  - Fog belongs in the scene before the lens: fogging the blurred picture by the sharp depth
    rings out-of-focus subjects (depth maps reach past silhouettes). Use kx_focusfog.
  - A draft's edit.html is a COPY of runtime/draft.html: engine fixes reach an existing
    draft only by copying it over (then the next review re-renders everything).
  - `floorAt` (falloff) runs while the title's time is up even when /title is "".
  - `patch` may add ops (/cuts/i/crop) on vertical drafts: tests that compare `paths` or
    the file after a clip/src/speed/at change must expect them (ADR-074).
  - Draw-object key order may feed segment keys: add new keys, never reorder old ones.
  - Extra textures (matte, depth) get their own cover fit per layer (`<name>Fit`).
  - The draw cover fit crops a CANVAS-SIZED quad: slide footage at full width (ADR-068).
  - Landscape drafts keep exact draw commands/shader text: new shader variants only when used.
  - Video black is ~16 (limited range); long20.mp4 is a montage of the A9 clips.
  - Bash: `grep -l ... | xargs sed -i` with no match hangs on stdin.

- **Exact Next 1–3 Steps:**
  1. Suite 145-151 s (budget 150, noise +-10 s). Measured: the draft test is 23 renders
     (0.43 s) + 6 exports + a cold ingest; a render after a patch costs the same as one of
     an unchanged edit (0.22 s), so reloads are not the lever. Next lever: xdist with a
     pinned GPU group (ADR-061), or the user raises the budget.
  2. Still open: multi-take A/B/C (needs real retakes), live provider
     fixtures when keys exist (`bench/fetch_record.py`).
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-068..078 | `PLAN.md` Phase D | `BENCHMARKS.md` D2
