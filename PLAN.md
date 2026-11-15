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

## M2 — Single-HTML AE-grade WebGL2 Shader Engine + Live Player  (in progress)
- [x] `TIMELINE` v1 + strict validation (unknown keys are errors); active-layer set cached per
      change-point span in the engine, never a per-frame scan
- [x] Engine: solid / shader / video layers, transform + opacity keyframes, 8 easings,
      premultiplied compositing; pure `seekFrame(f)`, `frameHash()`
- [x] Frame-exact video layers: Range-fetched all-intra Annex B + `VideoDecoder`, rational
      frame-rate mapping, cover/contain/stretch (spiked first: `bench/bench_video.py`)
- [x] Live player in `edit.html`: scrubber, play/pause, frame-step (`kinetix preview`)
- [x] Capability `build_edit` (CLI + MCP)
- [ ] `kinetix lint-edit` taste linter (ADR-015) as capability `lint_edit`
- [ ] Text layers (canvas-rasterised glyph texture), blend modes, track mattes
- [ ] Effects as post passes (framebuffer ping-pong): directional blur, glow/halation, grain,
      chromatic split, shake, impact frame; any uniform bindable to beat/energy curves
- [ ] Audio in preview (proxy `.m4a` drives the play clock)
- Exit proof so far: same frame -> identical pixel hash after seeking away (tested)

## M3 — Zero-PNG Exporter + < 1 s Dirty-Segment Cache  (core done)
- [x] Capability `export`: headless Chrome `seekFrame` -> WebCodecs H.264 -> Annex B segments
      (ADR-008/017); a re-edit is the same call
- [x] Segments keyed by engine + shader hash, bracketing keyframes, asset content keys
- [x] Splice = byte concat + `ffmpeg -c copy`; frame count verified by ffprobe on every export
- [x] Measured: unchanged re-export 0.22 s; one-keyframe edit re-renders 1 of 5 segments
- [ ] Warm browser (kept alive by the MCP server / preview) so a dirty re-edit is < 1 s
      end to end; today it is ~2.7 s, of which ~2 s is Chrome start-up
- [ ] Audio mux into the MP4; parallel segment encodes; software path B for no-H.264 browsers
- [ ] Preview-vs-export pixel comparison (SSIM) at sampled frames

## M4 — Cached Roto (SAM / MatAnyone2) + Depth Layering
- [ ] Capabilities `rotoscope`, `depth` (registry => CLI + MCP): `--range a:b --prompt box|point|text`
      -> alpha matte video in cache
- [ ] Bake-off ADR-003 vs SAM2Matting on real anime fast motion: quality, fps, peak VRAM
- [ ] Depth pass (DA-V2-Small) -> packed depth video; strict model unload between stages
- [ ] Engine: matte + depth as layers => text *behind* the subject, depth fog, parallax
- Exit proof: 5 s 1080p roto within 12 GB VRAM (peak logged); second run is a cache hit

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
- "Director" pass: analysis.json -> suggested cut list an LLM can edit as plain TIMELINE JSON
