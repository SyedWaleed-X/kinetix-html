# HANDOFF (Last Updated: 2026-11-20 18:50)

- **Phase / Milestone:** Phases A-C done. D1: audio (ADR-067), 16:9 -> 9:16 reframe
  (ADR-068/069), "steal this look" `draft(style=)` (ADR-070). D1 left: multi-take rough
  cuts (no retake footage on disk) and 9:16 -> 16:9. Grain now survives exports (ADR-071).
  Then D2 flagship.
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`); drafts that sound, hit and frame like an editor made them.

- **Environment Status:** doctor OK. No provider keys set (only Openverse runs live).
  Dogfood (gitignored) in `bench/media/a9/`: d1-duck (landscape draft, words-led duck),
  d1-tall (9:16), d1-style-wolf / d1-style-roundtrip (styled), c3-*; reframe sheets in
  `bench/media/reframe/`; sessions in d1-session.jsonl. No Studio, MCP server or worktree
  running; browser pane closed.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest 282 green, 134 s.
  - style via MCP: wolf -> sat 0.09, contrast 0.8 (range end), pacing kept; the A9 export
    as its own style -> pace x1.0, spread 0.628 vs 0.645; both drafts lint 100.
  - faceless: mass speaks on 206/241 wolf frames, 0 on busy clips, abstains on long20;
    9:16 A9 draft 1.6 s, lint 100, every wolf shot on the wolf (was: the hand).
  - 9:16 draft via MCP: 4.6 s cold (subject paths 0.2-0.9 s a clip), 0.41 s warm; 67/67
    cuts reframed (56 still, 11 pans); review lint 100 after two real fixes (below).
  - clicks: a sine cut mid-cycle stepped 9-10x its slope at the edges, now 0.2-0.3x.
  - duck: music back 0.4 s sooner after the last word; pauses < ~1.2 s stay ducked.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/export.py` — 10 ms edge fades, MIX_VERSION 3
  - `src/kinetix/director.py` — duck_curve; size + crop in timeline
  - `src/kinetix/reframe.py` — subject path, follow, mass, crops
  - `src/kinetix/style.py` — reference look -> draft defaults
  - `src/kinetix/runtime/glsl/grain.glsl` — lattice grain survives H.264
  - `src/kinetix/api.py` — draft(aspect), _draft_crops, words to duck
  - `src/kinetix/runtime/draft.html` — size, framing, tall type, falloff
  - `src/kinetix/runtime/glsl/transition.glsl` — fromShift keeps outgoing framing
  - tests: test_reframe, test_audio_mix, test_director; bench: click_spike,
    duck_levels, reframe_spike, faceless_spike, style_spike, grain_spike; test_style;
    ADR-067..071
- **Locked Invariants / Gotchas Discovered:**
  - The draw's cover fit crops a CANVAS-SIZED quad: to slide footage, draw it at its full
    width (w = H x aspect, h = H) and move x; moving a cover quad shows black.
  - A transition's `from` texture is sampled with the INCOMING quad's uv: give it
    `fromShift` when the two shots are framed differently, or it jumps mid-whip.
  - Landscape drafts must keep their exact draw commands/shader text (segment keys):
    aspect-dependent values go into the shader text or new keys only when TALL.
  - lavfi `drawbox` with an x expression in `t` drew nothing here; use `overlay`.
  - "Largest face" reframing flips between people; follow one subject (ADR-068).
  - Video black is ~16 (limited range), not 0: a "dark" test on raw frames needs margin.
  - ffmpeg lutrgb on a yuv video barely applied its curve here; grade test references in
    numpy (style._contrast) and encode from rawvideo instead.
  - A luma-spread measure is blind to contrast on mid-grey or test-pattern tones.
  - long20.mp4 is the wolf footage again (tighter, pillarboxed), not varied footage.
  - Mix fades are export-only: the preview's <audio> cannot fade 10 ms.
  - Bash: `grep -l ... | xargs sed -i` with no match hangs on stdin.

- **Exact Next 1–3 Steps:**
  1. Close-ups without faces centre on the body's core (black fur, eye at the edge:
     d1-tall 7.2 s / 35.4 s); dark-background faceless shots still follow motion.
     Try SAM2 automatic masks / an animal face detector; measure on wolf.mp4 + long20.
  2. D2 flagship (PLAN): an agent drives everything through MCP on a real 1-minute edit;
     log the session's timings into BENCHMARKS.md.
  3. With keys: `uv run python bench/fetch_record.py` (live Pexels/Pixabay/Freesound).
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-065..071 | `PLAN.md` Phase D | `resources.md`
