# PLAN

**Vision.** Drop clips in a folder; an AI agent sees everything (shots, beats, drops, faces,
depth), writes a bespoke edit in the web code it already knows, looks at its own frames,
and exports an After-Effects-grade video in seconds to minutes, at any length. The editor
is never the bottleneck: speed, determinism and caching are the runtime's job; taste and
ideas are the agent's.

Every item ends with: tests green, real evidence (ffprobe / frame hashes / frames looked
at), a measured number against the budgets in `AGENTS.md`, docs + ADR, `HANDOFF.md`.

## Where we are (2026-11-17)
| Area | State |
|---|---|
| Install, doctor, vendor pins, three doors (CLI / MCP stdio + HTTP / SKILL) | done |
| Eyes & ears analysis, ingest with contact sheets, bounded responses | done |
| Open HTML/CSS/JS/GLSL contract, live player, GLSL toolkit (20 `kx_*` functions) | done |
| Runtime owns time: GSAP / CSS / WAAPI / rAF / Lottie frame-exact, `/lib` offline | done |
| GPU export: dirty 1 s segments, warm 0.83 s re-edits, 20-min in 259 s | done |
| Roto (SAM2.1 + MatAnyone2), depth (Video-Depth-Anything), focus/fog toolkit | done |
| Examples: wolf (hits, roto, rack focus), montage (3 clips + music), opener (GSAP/CSS) | done |
| Type library (13 OFL families, variable axes, offline) | done |
| Director pass: clips in -> first-draft edit (beat cuts, drops, title, look) | done |
| Taste linter: `lint_edit` scores any edit from its export, with fixes | done |
| Recipes part 1: speed ramps, frame blending, beat phase, transitions | done |
| Captions: word-timed phrases, runtime helpers, lint aware of speech | done |
| Director v2: velocity, motivated whips, drafts lint 100 | done |
| Lint v2: measured type contrast, flash safety (WCAG) | done |
| Faces: `faces`, lint v3 (type over faces), director v3 (title placement) | done |
| Preview == export, colour-exact round trip | done |
| Proof: benchmark vs HyperFrames/Remotion; whisper on GPU | **next** |
| Chaos part 1: rotation, VFR, odd/10-bit/WebM, corrupt cache (4 real bugs fixed) | done |
| Proof: benchmark vs HyperFrames/Remotion, chaos part 2, preview==export check | after |
| Showcase: 1-minute beat-synced anime edit | after |

## Done (details in DECISIONS.md)
- M0 doctor, uv tiers, vendor pins (ADR-001/009/010/013) · M1 analysis + all-intra proxy
  (ADR-016/019) · M2 open contract, HTML-in-Canvas, toolkit, ingest (ADR-020/021/022) ·
  M3 exporter, dirty segments, warm session (ADR-008/017/023) · M4 roto + depth
  (ADR-024/025) · long footage (ADR-026) · runtime owns time + `/lib` (ADR-027).

## Next, in order

### P1 — Great edits on tap (the agent's taste and speed)
- [x] **Type library** (ADR-028): 13 OFL families / 19 files, variable axes declared from
      `fvar`, preloaded before frame 0, listed by `new_edit`; examples re-typed.
- [x] **Director pass** `draft(folder)` (ADR-030): beat-cut draft with pacing sections,
      impacts on drops, mono-to-colour, GSAP title; clips in -> exported MP4 in 10.5 s.
- [x] **Director v2** (ADR-036): velocity per section (runs hang and accelerate, drops
      hang 14 frames, ramps into drops) with exact source budgeting, whips only from real
      window flow in its direction; drafts lint 100 (test asserts it).
- [ ] Director v3: faces/subjects for title placement, more than one look, captions when
      a clip's own speech is the audio, match cuts on similar framing.
- [x] **`lint-edit`** (ADR-031): judges the exported MP4 + edit.html: off-beat cuts, dead
      drops, metronome runs, frozen picture, UI fonts, one easing, fade-only entrances.
      0.3 s warm; found a dead drop in examples/opener (fixed with a punch-in).
- [x] **lint v2** (ADR-037): type contrast measured per sampled frame (with/without HTML
      layers, WCAG ratio), WCAG 2.3.1 flash safety per frame and quarter; cached by export.
- [x] **Faces** (ADR-040): YuNet pinned (MIT); `faces` capability; lint v3 `type_over_face`
      (faces found on the plate under the type); director v3 puts the title in the third
      without faces.
- [ ] lint v4: palettes,
      flash/strobe safety (needs per-layer renders or a face pass).
- [x] **Recipes, part 1** (ADR-033): `k.ramp` speed curves, fractional source frames
      that blend, `K.beat`, transitions `kx_whip`/`kx_zoomthrough`/`kx_lumawipe` with the
      outgoing shot fitted by its own aspect; `examples/velocity` (lint 100, 172-192 fps).
- [x] **Captions** (ADR-034): `captions` capability (phrases to a file), `k.data`,
      `K.caption`/`K.captionInto`; `examples/captions`. Fixed whisper word times (1.378x
      late since M1) and lint's false beat findings on speech (pulse gate).
- [ ] Recipes, part 3: optical-flow frame interpolation for slow motion below 0.4x,
      camera moves with motion blur from their own velocity, match cut on flow direction
      chosen from analysis; face-aware caption placement.
- [ ] three.js example (3D type in the footage via depth) + Lottie example.

### P2 — Prove it
- [ ] Benchmark vs HyperFrames and Remotion on the same composition + clip + machine,
      published as a table (ADR-002 must be proven or rewritten).
- [x] **Chaos, part 1** (ADR-038, `bench/chaos_spike.py`, tests/test_chaos.py): phones held
      upright (rotation), VFR on the capture-rate grid, odd sizes, 10-bit HEVC, VP9 WebM,
      3-frame clips, no audio, a half-written proxy (detected, rebuilt), late `k.video`.
- [x] **Chaos, part 2** (ADR-039): killed exports resume from finished segments (3 kill
      timings, 1800/1800 frames); no GPU renders the same picture and says why it is slow;
      4K60 sources (analysis 2.3x realtime) and 4K60 exports (H.264 level by size: was 4.2).
- [ ] Chaos, part 3: sources on a slow network drive, missing `/lib` while offline.
- [x] **Preview == export** (ADR-041): scrub order == export order hash for hash; the MP4
      holds each frame at its own index; rAF state replays on scrub-back. Found + fixed:
      SD colours (BT.601 decoded as 709) and untagged exports (now BT.709).

### P3 — Showcase
- [ ] 1-minute beat-synced anime edit using every flagship effect, made through MCP, with
      the agent's own look-and-fix loop recorded.

### P4 — Scale and quality
- [ ] Ingest many clips: overlap passes across clips (spike 1 vs 2 workers first).
- [ ] Matte quality: re-seed for objects entering later (SAM2 video predictor or re-clicks);
      parallax by moving matte-cut layers; SAM2Matting bake-off on anime (ADR-004).
- [ ] Whisper on GPU (CUDA 12 cuBLAS), 4K sources, HEVC/AV1 export targets.
- [ ] Proxy disk budget: 20-min 1080p proxy is 7 GB; range-limited or lower-bitrate proxies.

## Creative backlog (pull in when it is the best next visual win)
- Optical-flow motion-vector blur and flow-warped frame blending for speed ramps
- Manga pack: halftone, speed lines, ink threshold, panel wipes, impact-frame flash
- Kinetic typography driven by word timestamps, occluded by the roto matte
- Audio-reactive visuals from the energy/onset curves; generated SFX hits on cuts
- Light leaks, film burn, gate weave, anamorphic streaks as GLSL toolkit entries
