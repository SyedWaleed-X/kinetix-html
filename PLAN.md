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

## M2 — Single-HTML AE-grade WebGL2 Shader Engine + Live Player
- [ ] `TIMELINE` schema v1 (see ARCHITECTURE) + validation in Python; layers-at-frame via
      sorted starts + bisect (interval query), never a per-frame scan
- [ ] `kinetix lint-edit`: taste linter over TIMELINE + analysis (off-beat cuts, uniform easing,
      opacity-only entrances, banned palettes, equal shot runs) — ADR-015
- [ ] New capabilities `build_edit`, `lint_edit` registered once => CLI + MCP for free
- [ ] WebGL2 compositor: layers, transforms, blend modes, keyframes + easing, track mattes
- [ ] Frame-exact video layers via WebCodecs `VideoDecoder` over the all-intra proxy
- [ ] Shader pack v1: glow, chromatic split, directional blur, shake, speed-ramp, impact frame
- [ ] Live player: scrubber, play/pause, frame-step, layer list — all inside `edit.html`
- Exit proof: `seekFrame(f)` twice -> identical pixel hash; 1080p60 preview holds 60 fps

## M3 — Zero-PNG Exporter + < 1 s Dirty-Segment Cache
- [ ] Capabilities `export`, `segment_reedit` (registry => CLI + MCP)
- [ ] Headless Chrome drives `seekFrame` -> WebCodecs -> Mediabunny (ADR-008); benchmark
      against raw-RGBA -> ffmpeg pipe; keep the faster correct path
- [ ] Fixed closed-GOP segments hashed by (TIMELINE slice + asset hashes + engine version)
- [ ] Re-edit: re-render dirty segments only, `ffmpeg -c copy` concat, audio mux
- Exit proof: preview frame == export frame (SSIM >= 0.99 at sampled frames);
  one-keyframe change on a 60 s edit re-exports in < 1 s after the dirty segment renders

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
