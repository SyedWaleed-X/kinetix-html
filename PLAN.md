# PLAN

Each milestone ends with: `pytest` green, real `ffprobe` evidence, a measured timing, and
an updated `HANDOFF.md`. Order is firm; the *how* inside each milestone is flexible.

## M0 — Doctor + Isolated Packaging  ✅ (2026-11-15)
- [x] uv project, Python 3.12, tiered extras, committed `uv.lock`
- [x] `kinetix doctor` with real probes + 1-line fixes, `--json`, `--quick`
- [x] Encoder fallback chain (NVENC -> VideoToolbox -> QSV -> AMF -> libx264)
- [x] `vendor.toml` pins, `kinetix setup-vendor`, `kinetix models --from`
- [x] Loopback server (Range + COOP/COEP) and live Chromium WebGL2/WebCodecs probe

## M1 — Eyes & Ears Analyzer + All-Intra Scrub Proxy  ✅ (2026-11-15)
- [x] `probe`: ffprobe -> typed `MediaInfo` (rational fps, VFR flag, bit depth, sha256)
- [x] `preview_proxy`: all-intra CFR H.264, NVDEC -> scale_cuda -> NVENC, software-decode
      fallback (reported), content-addressed cache, atomic writes
- [x] Eyes: cuts (robust to animation on twos/threes), motion curve, DIS optical flow per shot,
      impact frames
- [x] Ears (`--extra audio`): tempo, beats, onsets, per-frame energy, drops; words via faster-whisper
- [x] `analyze` -> one `analysis.json` per clip; summary returned, curves stay in the file
- [x] `inspect_frame`: frame-exact PNG so agents can look before cutting
- [x] Capability registry -> generated CLI (`--json`) + MCP server (stdio + Streamable HTTP)
- [x] `SKILL.md` skeleton with concrete taste bans

## M2 — Open HTML+JS+GLSL Edit Contract + Live Player  (core done; ADR-020/021)
- [x] Spike: HTML-in-Canvas works on Chrome 157 by default; 200 fps dynamic DOM unthrottled
- [x] `runtime/kinetix.js`: `Kinetix.edit`, scenes, `video`/`html`/`canvas`/`shader`/`audio`,
      draw/fill/post with blends + ping-pong post passes; record -> prepare -> execute
- [x] DOM layers via `texElementSubImage2D` (re-upload only on change), foreignObject fallback
- [x] Frame-exact video layers (Range + `VideoDecoder`, 4-slot texture pool, rational fps map)
- [x] Live player with audio (`kinetix preview <folder>`); capabilities `new_edit`, `render_frame`
- [x] `examples/wolf/edit.html`: a real edit over wolf.mp4 placed on its analysed drops
- [x] `ingest <folder>`: every clip + music analysed, beats/drops in seconds, contact sheets;
      `inspect_frames` grids for any video (incl. exports); `examples/montage` (3 clips + music)
- [x] GLSL toolkit `runtime/glsl/` auto-included by name (dirblur, zoomblur, chroma,
      halation, grade, vignette, grain, ink, invert, halftone, speedlines) + `K.pulse`,
      `K.shake`, `K.toFrame`; cost measured (`bench/bench_post.py`): ~200 fps at 1080p each
- [ ] `kinetix lint-edit` (ADR-015) over recorded commands + analysis
- [x] `ready` waits for web fonts and for the document body (script-only pages work)
- [x] Runtime owns time (ADR-027): CSS/WAAPI/GSAP seeked, rAF/now/Date/random virtual;
      pinned offline libs at /lib (GSAP, three, Lottie, anime.js); `examples/opener`
- [ ] three.js example

## M3 — Zero-PNG Exporter + Dirty-Segment Cache  (core done)
- [x] Export: plan (command hashes) -> dirty segments only -> byte concat -> ffmpeg mux
- [x] Audio: `k.audio(src, {at, gain})` mixed with adelay/amix, cut to picture length
- [x] No-browser fast path: unchanged project + media => 0.5 s re-export
- [x] Frame count verified by ffprobe on every export; author errors reported with cause
- [x] Warm browser session in `kinetix mcp` / `kinetix watch`; 1 s segments; cached audio mix;
      streamed splice => one-change re-export **0.83 s** warm (ADR-023)
- [x] Long edits (ADR-026): 20-min 1080p30 export 612 s -> 259 s (lookahead decode, one
      encoder per run); parallel tabs measured (+10%) and rejected
- [ ] Preview-vs-export SSIM check

## M4 — Cached Roto (SAM / MatAnyone2) + Depth Layering  (roto + depth done)
- [x] Spike: SAM2.1 B+ 0.7 GB, MatAnyone2 8.6 fps at 1080x720 / 1.1 GB peak VRAM (ADR-024)
- [x] Capability `rotoscope(src, include, start, end, exclude, out)` -> cached gray matte MP4;
      frames streamed in blocks (flat RAM), models loaded one at a time and released
- [x] Runtime: extra textures per draw (`textures`, `texOf`) -> mattes as masks
- [x] `examples/wolf`: title sandwiched behind the wolf and its sword
- [ ] Matte quality pass: re-seed / exclude objects that enter later (hand merge), edge refine
- [x] Depth pass: VDA-Small (2.5x steadier than DA-V2-Small), streamed per shot, 22 fps /
      3.5 GB; `kx_focus` (scatter-as-gather DoF), `kx_depthfog`; wolf rack focus (ADR-025)
- [ ] Parallax from matte-cut layers (per-pixel 2.5D warp ghosts edges; dropped)
- [ ] SAM2Matting bake-off on anime fast motion (ADR-004)

## M5 — Chaos Tests + Benchmark + 1-Minute Anime Edit Demo
- [ ] Chaos: VFR input, odd dimensions, no audio, missing GPU (forced libx264), killed
      export resume, corrupted cache entry
- [ ] Side-by-side speed benchmark vs hyperframes and Remotion on the same clip + hardware
      (ADR-002 must be proven or rewritten), published as a table
- [ ] 1-minute beat-synced anime edit showcasing every flagship effect

## Creative backlog (pull in when a milestone has slack)
- Optical-flow motion-vector blur and flow-warped frame blending for speed ramps
- Manga pack: halftone, speed lines, ink threshold, panel wipes, impact-frame flash
- Beat-reactive uniforms: any shader parameter can bind to the beat/energy curves
- Kinetic typography driven by word timestamps, occluded by the roto matte
- "Director" pass: analysis.json -> a first-draft edit.html an agent then refines by looking at frames
