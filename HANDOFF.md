# HANDOFF (Last Updated: 2026-12-13)

- **Phase:** V12-30 3D landed on branch `v1.2/V12-30-space` (ADR-119, PLAN card V12-30).
  User re-planned: 3D first, then the list below.
- **Built:** 3D layers (`z rx ry cull shade`), `s.camera`/`s.view`/`s.project`,
  `camera: false`, `k.wait`, `k.canvas(el, {paint})`, `space.js`: `k.cube/flip/ring/orbit`,
  `k.world(THREE)` (same camera, `w.video`, `w.text`, `w.model`, auto key). three addons pinned.
- **Proof:** `tests/test_space.py` (7 known answers; 3 mutants killed). `examples/space` review
  100 via MCP. Speed: SKILL 6.10.
- **Pre-read:** 30K full.
- **User's floor (2026-12-13):** `../kinetix-work/refs/e33_ref.mp4` (yt wMBslVGXyrQ). Its 3D is
  compositing in depth: 3D particle sparks/embers with streaks + bokeh, real bloom, god rays,
  write-on light strokes, title behind subject + CA, letterbox, per-section grade.
  Spike frames = slop. BUILD NEXT: `w.particles` (seekable GPU), `s.bloom` (mip chain), `kx_rays`,
  `kx_anamorph`; PLAYBOOK §20 3D+light; proof edit judged per second vs the ref.
- **Gate:** failures passed alone (load); rerun idle.
- **Then:** V11-03, V11-21, Blocks, floors on `some cool edits` (PLAN).
