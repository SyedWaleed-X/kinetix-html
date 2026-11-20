# HANDOFF (Last Updated: 2026-11-20 15:10)

- **Phase / Milestone:** Phases A-C done. D1: audio (ADR-067) and the 16:9 -> 9:16 reframe
  (ADR-068) landed. D1 left: multi-take A/B/C rough cuts, "steal this look" style DNA,
  9:16 -> 16:9. Then D2 flagship.
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`); drafts that sound, hit and frame like an editor made them.

- **Environment Status:** doctor OK. No provider keys set (only Openverse runs live).
  Dogfood (gitignored) in `bench/media/a9/`: d1-duck (landscape draft, words-led duck),
  d1-tall (9:16 draft, lint 100), c3-hits, c3-fetch; reframe sheets in
  `bench/media/reframe/`; sessions in d1-session.jsonl. No Studio, MCP server or worktree
  running; browser pane closed.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest 276 green, 127 s.
  - 9:16 draft via MCP: 4.6 s cold (subject paths 0.2-0.9 s a clip), 0.41 s warm; 67/67
    cuts reframed (56 still, 11 pans); review lint 100 after two real fixes (below).
  - clicks: a sine cut mid-cycle stepped 9-10x its slope at the edges, now 0.2-0.3x.
  - duck: music back 0.4 s sooner after the last word; pauses < ~1.2 s stay ducked.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/export.py` — 10 ms edge fades, MIX_VERSION 3
  - `src/kinetix/director.py` — duck_curve; size + crop in timeline
  - `src/kinetix/reframe.py` — subject path, follow, shot crops
  - `src/kinetix/api.py` — draft(aspect), _draft_crops, words to duck
  - `src/kinetix/runtime/draft.html` — size, framing, tall type, falloff
  - `src/kinetix/runtime/glsl/transition.glsl` — fromShift keeps outgoing framing
  - tests: test_reframe (new), test_audio_mix, test_director; bench: click_spike,
    duck_levels, reframe_spike; docs + ADR-067/068
- **Locked Invariants / Gotchas Discovered:**
  - The draw's cover fit crops a CANVAS-SIZED quad: to slide footage, draw it at its full
    width (w = H x aspect, h = H) and move x; moving a cover quad shows black.
  - A transition's `from` texture is sampled with the INCOMING quad's uv: give it
    `fromShift` when the two shots are framed differently, or it jumps mid-whip.
  - Landscape drafts must keep their exact draw commands/shader text (segment keys):
    aspect-dependent values go into the shader text or new keys only when TALL.
  - lavfi `drawbox` with an x expression in `t` drew nothing here; use `overlay`.
  - "Largest face" reframing flips between people; follow one subject (ADR-068).
  - Mix fades are export-only: the preview's <audio> cannot fade 10 ms.
  - Bash: `grep -l ... | xargs sed -i` with no match hangs on stdin.

- **Exact Next 1–3 Steps:**
  1. Reframe without faces: wolf close-up crops to the moving hand (d1-tall frame 420).
     Try SAM2 automatic masks or a saliency pass on such shots; measure on wolf.mp4.
  2. D1 rest (PLAN): multi-take A/B/C rough cuts, or style DNA from a reference clip.
  3. With keys: `uv run python bench/fetch_record.py` (live Pexels/Pixabay/Freesound).
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-065..068 | `PLAN.md` Phase D | `resources.md`
