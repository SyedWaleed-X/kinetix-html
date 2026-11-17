# PLAN

**Vision.** KinetixHTML is one engine with two equal front doors: a keyboard-first Studio
for people and CLI + MCP for agents, over the same pure capability functions. CapCut's
speed, After Effects' creative ceiling (none: an edit is web code), and full agent autonomy.
Drop clips in a folder; an agent (or you) sees everything (shots, beats, drops, motion,
faces, speech, depth), makes a bespoke edit, looks at it, fixes it, and exports, at any
length. Zero bloat: vanilla HTML/CSS/JS in the browser, small pure Python functions behind
it, no React, no Electron, no cloud. The editor is never the bottleneck.

**Rules for every item.** One pure typed function in `kinetix.api`, registered once (CLI
`--json` + MCP generated); tests with known answers; real evidence (ffprobe, frame hashes,
frames looked at); a measured number against the budgets in `AGENTS.md`; docs + ADR;
`HANDOFF.md`. Spike and measure before building anything performance-critical.

## Where we are (2026-11-18)
| Area | State |
|---|---|
| Install, doctor, vendor pins, three doors (CLI / MCP stdio + HTTP / SKILL) | done |
| Analysis: cuts, motion, flow samples, impacts, beats, drops, words, faces; bounded replies | done |
| Open HTML/CSS/JS/GLSL contract; runtime owns time (GSAP/CSS/WAAPI/rAF/Lottie) | done |
| GPU export: dirty 1 s segments, warm < 1 s re-edits, 20-min in 259 s, 4K60 | done |
| AI passes: roto (SAM2.1 + MatAnyone2), depth (VDA-Small), faces (YuNet) | done |
| Type library (13 OFL families), GLSL toolkit (~24 `kx_*`), recipes 1 (ramps, blends, beat, transitions) | done |
| Captions from speech (`captions`, `K.caption`) | done |
| Director v3: beat cuts, velocity ramps, motivated whips, titles off faces; drafts lint 100 | done |
| Lint v3: rhythm, dead drops, code habits, contrast (measured), WCAG flashes, type over faces | done |
| Chaos 1-2: rotation, VFR, odd/10-bit/WebM, corrupt cache, killed export, no GPU, 4K | done |
| Preview == export, colour-exact round trip | done |
| A1 review loop: review + render_frames, piecewise export analysis | done |
| A2 edit data: timeline.json, patch, undo, variants | done |
| **Phase A** — finish the engine, make the look-and-fix loop near-instant, prove it | **in progress (A3 next)** |
| Phase B — Kinetix Studio (human GUI over the same data) | after A |
| Phase C — interactive roto, procedural SFX, stock fetch | after B |
| Phase D — power features + flagship showcase | after C |

## The speed-of-light loop (why Phase A starts where it does)
Machine time for a 5-minute edit is already ~3-5 min (analysis ~25 s, draft ~2 s, final
1080p60 export ~1.5-2 min, any one-change re-export < 1 s). What costs 15-40 min is the
LOOP: an agent writes code, calls tools one at a time, looks at frames one at a time, and
rewrites whole files. Each round trip costs model latency, not GPU time. So the levers are
fewer round trips, smaller edits and better pictures per look:
1. **One call to look**: `review(edit)` = dirty-segment render + lint + ONE annotated sheet
   of exactly the moments that matter (cuts, drops, transitions, title in/out, every
   finding) + a one-image map of the whole edit (beats, cuts, drops, speed curves, motion,
   type spans) + what changed since the last review. 10-20 calls become 1.
2. **Look without exporting**: review frames render straight from the page as small PNGs
   (only the chosen frames, at review resolution): ~0.2 s, not an encode of the edit.
3. **Edit data, not files**: cuts, effects, speeds, titles live in `timeline.json`; `patch`
   applies small ops (`{"op":"set","path":"cuts/7/speed","value":...}`). Tiny tokens,
   instant re-render of only what changed, and the Studio edits the very same data.
4. **Decide once**: `variants` renders 2-4 alternatives of a moment side by side in one
   sheet: pick, do not iterate serially.
5. **Let machines judge the measurable** (lint), so looking is only for taste.
Target: a 5-minute edit, agent wall time **~3-5 min** (draft 30 s, 3-5 review/patch passes
of ~20-40 s each, final export running while the agent writes its summary).

## Phase A — engine polish, the fast loop, proof (EXECUTE NEXT)
- [x] **A1 Review loop** (ADR-042). `review(edit, start, end)` -> score, findings, sheet
      (findings framed red, drops, cuts, type in/out), map (whole edit on one axis),
      `changed_s`; `render_frames(edit, spec)` from one page, no export. The export is
      analysed piecewise (per-segment stats, tiles, type samples; ears per mix). Measured,
      5-min edit warm: one-change review median 2.30 s, unchanged 0.27 s, lint 0.23 s;
      replies 1.6-3.3K chars; sheet 1612 px wide. `variants` moved to A2 (needs paths).
- [x] **A2 Timeline data + patch** (ADR-043): drafts write `timeline.json` (cuts, speed
      stops, whips, drops, title, look) loaded via `/__kinetix/json`; `patch` (RFC 6902
      add/remove/replace/test, type-kept replaces, all or none, ~10 ms), `undo`/redo
      (content-addressed history in `.kinetix/`), `variants` (2-4 values of one path, one
      sheet, nothing written). Free-form code stays first class. Captions/markers/effect
      stacks join the file when the Studio (B) edits them.
- [ ] **A3 Smaller scrub proxies**: measure first (bench): 20-min 1080p proxy is ~7 GB.
      Candidates: analysis proxy at 540p + higher CQ, edit-height proxies built only for
      the source ranges an edit uses (lazily, cached by range). Target 1-2 GB for 20 min,
      frame-exact seeking and render fps unchanged (tests: seek-exactness, export parity).
- [ ] **A4 Recipes 3**: flow-interpolated slow motion below 0.4x (DIS flow, cached per
      range, warp-blend in GLSL; compare to plain blending by eye and by a ghosting
      metric); automatic camera-move motion blur from a layer's own frame-to-frame
      transform (`motionBlur: amount`); match cuts on flow direction.
- [ ] **A5 Director 4**: captions when a clip's own speech is the audio (ducked music),
      more than one look (palette from footage), match cuts; drafts still lint 100.
- [ ] **A6 Whisper on GPU** (CUDA 12 cuBLAS for ctranslate2, DLL dir, CPU fallback with a
      note); measured on the 20-min clip and the speech test.
- [ ] **A7 Proof**: `BENCHMARKS.md`, honest head-to-head vs HyperFrames and Remotion on
      this machine (same composition, clip, output; pinned versions in gitignored
      `bench/rivals/`; cold + warm + one-change re-render). Stress: 9:16 and odd sizes end
      to end, offline with `/lib` missing, zero zombie Chrome/ffmpeg after a hard kill.
- [ ] **A8 Suite health**: back under 2 min (whisper GPU, more tests through `in_page`).

## Phase B — Kinetix Studio (human GUI, same data as the agent)
Served by the same 127.0.0.1 server; vanilla HTML/CSS/JS + Canvas2D timeline; zero
dependencies. **Architecture decision: the GUI never edits code. It edits `timeline.json`
through the same `patch` ops an agent uses**, and edit.html renders from it. Bidirectional
sync is then trivial: both sides change one file, the server pushes a reload (SSE) and the
player keeps the playhead. Undo/redo = the patch log (Ctrl+Z / Ctrl+Y).
- [ ] **B1 Timeline**: tracks, cuts, waveform, beat grid, drops, thumbnails from the proxy
      thumb; numbered cuts and drops (#1, #2 ... D1, D2); keys: M marker, B snap to beat,
      S split, X ripple delete, J/K/L shuttle, arrows step.
- [ ] **B2 Multi-apply grammar**: select an effect/transition/SFX, type `1,2,4,6`, `2-5`,
      `drops`, `all`, `beats:4` -> one patch.
- [ ] **B3 Directives**: click a cut, a time, or draw `[x,y,w,h]` on the frame and write
      intent in words; stored in `directives.json` with frame snapshots and nearest beat;
      MCP `directives` / `resolve_directive`; the agent patches, the Studio hot-reloads at
      your playhead.
- [ ] **B4 Effect stack + curve editor**: per-clip ordered, toggleable shader stack in
      timeline.json; drag cubic-bezier ease and speed curves (E).
- [ ] **B5 Review in the Studio**: the A1 sheet and lint findings as clickable markers.

## Phase C — interactive roto, procedural SFX, stock fetch
- [ ] **C1 Click roto**: positive/negative clicks (or a text prompt via SAM 3) on a Studio
      frame -> mask preview in < 150 ms (SAM2 image embeddings cached per frame; only the
      prompt decoder runs per click) -> bake with MatAnyone2 over a range, cached; one CUDA
      model resident at a time, freed after.
- [ ] **C2 `sfx`**: offline numpy synthesis of BPM-synced sub drops, risers, whooshes,
      impacts, glitches in < 100 ms each, deterministic by seed; no network, no licences.
- [ ] **C3 `fetch`**: adapters for Pexels, Pixabay, Freesound (CC0 by default), Openverse
      (see `resources.md`): search -> download into the edit's `assets/`, content-cached,
      `CREDITS.txt` written automatically; keys from env vars, never stored in the repo.

## Phase D — power features + flagship
- [ ] **D1** 16:9 <-> 9:16 auto-reframe (faces + motion saliency, smoothed crop path);
      speech ducking (word timestamps -> gain envelope) and 10 ms audio crossfades at
      cuts; multi-take A/B/C rough cuts; "steal this look" style DNA (palette, contrast,
      grain, cut-length distribution, type) from a reference clip -> timeline defaults.
- [ ] **D2 Flagship**: an agent drives everything through MCP on a real 1-minute music
      edit (wolf + clips + music): roto behind type, depth, SFX, ramps, captions; lint 100;
      the whole session's timings logged into BENCHMARKS.md.

## Done (details in DECISIONS.md)
M0 doctor, tiers, pins (ADR-001/009/010/013) · M1 analysis + all-intra proxy (016/019) ·
M2 open contract, HTML-in-Canvas, toolkit, ingest (020/021/022) · M3 exporter, dirty
segments, warm session (008/017/023) · M4 roto + depth (024/025) · long footage (026) ·
runtime owns time (027) · type library (028) · speed of light (029) · director (030/036/040)
· lint (031/037/040) · recipes (033) · captions (034) · suite (035/041) · chaos (038/039)
· faces (040) · preview == export + colour (041).

## Creative backlog (pull in when it is the best next visual win)
Manga pack (halftone, speed lines, panel wipes, impact flash) · kinetic type occluded by
the roto matte · audio-reactive visuals from energy/onsets · light leaks, film burn, gate
weave, anamorphic streaks · three.js 3D type in the footage via depth · Lottie example.

## Not doing (and why)
React/Electron/any UI framework (bloat; the Studio is one page) · cloud rendering (local
is faster for this loop) · preset templates (an edit is code; recipes are functions) ·
a second render path for preview (parity is tested, ADR-041).
