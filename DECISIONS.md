# DECISIONS (ADRs — 3 lines each: Decision / Why / Revisit when)

**ADR-001 — Python 3.12 + uv, tiered extras (core / roto / audio / all)**
Decision: `requires-python >=3.12,<3.13`; default `uv sync` has no torch; AI lives in extras.
Why: librosa 1.0 and sam3 both need >=3.12; core must install in seconds on any machine.
Revisit: when torch + all vendor repos are proven on 3.13.

**ADR-002 — Why we beat screenshot-based renderers (hyperframes / Remotion) — measured 2026-11-15**
Superseded in part: the declarative TIMELINE became open code (ADR-021) and arbitrary DOM/CSS/GSAP is now first-class (ADR-020, ADR-027); the capture argument below still holds.
Decision: constrain the renderer to one WebGL2 canvas + declarative TIMELINE instead of arbitrary DOM/CSS. `bench/bench_export.py`, 1080p, headless Chrome 157, RTX 3060, same shader:
1. *Capture* — canvas -> `VideoFrame` -> hardware WebCodecs H.264: **271 fps** (valid stream, 600/600 frames via ffprobe). One CDP screenshot per frame, the primitive general HTML renderers build on: **17 fps JPEG, 2.2 fps PNG**. That is 16x / 123x per capture thread.
2. *No GPU needed to win* — software WebCodecs: 74 fps, still faster than realtime and 4x the JPEG screenshot path.
3. *Video inputs* — all-intra NVDEC-built proxy (22x realtime to build): any frame is one independent decode; no async `<video>` seek, no pre-extracted frame folders.
4. *Re-edits* — content-hashed closed-GOP segments: only dirty segments re-render, the rest is byte-concatenated (ADR-017). They re-render the timeline.
5. *Intelligence* — cuts/flow/beats and MatAnyone2/SAM mattes + depth are cached assets, so beat sync, flow blur and depth-sandwiched type are lookups at render time.
Why: the gap is architectural (CPU capture of a general page vs. a GPU texture that never leaves the GPU process).
Caveat: row 1 measures the capture primitive, not their products; both parallelise across tabs/workers and hyperframes has a macOS in-page fast path. Revisit: M5 end-to-end run of both tools on the same edit. Target >= 5x; rewrite this ADR if not.

**ADR-003 — Matting = MatAnyone2; tracking = SAM2.1 B+; text grounding = SAM 3.1 on keyframes only**
Decision: prompt (box/point, or text via SAM 3.1 image mode on 1 keyframe) -> SAM2.1 B+ mask -> MatAnyone2 propagates alpha. SAM 3.1 never tracks whole clips.
Why: MatAnyone2 + SAM2.1 B+ weights are already on disk, sha-verified, proven in 12 GB. SAM 3.1 weights are gated on HF and its video-mode VRAM on 12 GB is unverified; using it for one frame sidesteps both.
Revisit: M4 bake-off (below) on a real anime fast-motion clip.

**ADR-004 — SAM2Matting is a bake-off candidate, not the default**
Decision: vendor it pinned; benchmark SAM2Matting-SAM2.1B+ vs ADR-003 in M4 (quality, fps, peak VRAM).
Why: it explicitly targets anime + rapid motion and unifies tracking+matting, but pins torch 2.8 / torch-tensorrt and is unproven here.
Revisit: winner of the M4 benchmark becomes default; loser is removed from vendor.toml.

**ADR-005 — Depth = Depth-Anything-V2-Small via `transformers`, no vendored repo** (superseded by ADR-025: it shimmered 2.0x; VDA-Small 0.8x)
Decision: load `depth-anything/Depth-Anything-V2-Small-hf` through transformers.
Why: Apache-2.0, ~25M params, no repo clone to maintain; depth is used for layering, not metric accuracy.
Revisit: if temporal flicker hurts Z-layering, evaluate Video-Depth-Anything / DA3 in M4.

**ADR-006 — Licenses: the AI tier is non-commercial as shipped**
Decision: keep MatAnyone2 (NTU S-Lab 1.0), SAM2Matting (CC BY-NC-SA), SAM 3 (SAM License) strictly in optional `roto`, in gitignored `vendor/`.
Why: core editor + exporter stay clean/redistributable; nothing restricted is committed.
Revisit: before any paid/SaaS use — swap models or obtain licenses.

**ADR-007 — Serve over http://127.0.0.1, never file://**
Decision: `kinetix.serve` loopback server with Range + COOP/COEP for preview and export.
Why: WebCodecs/SharedArrayBuffer/fetch need a secure context; verified by doctor's live probe.
Revisit: never.

**ADR-008 — Export = WebGL2 -> WebCodecs in the page; ffmpeg only muxes (measured)**
Decision: path A (in-page hardware H.264) is the exporter. The page emits Annex B elementary-stream segments; ffmpeg stream-copies them into MP4 and adds audio. No JS muxer dependency (Mediabunny dropped).
Why: measured 271 fps vs 185 fps for `readPixels` alone (path B's floor, before any pipe or encode cost). Annex B needs no muxer in the page and makes segment splicing a byte concat.
Revisit: if a browser lacks an H.264 encoder (bundled Chromium) add path B as the reported fallback; if B-frames ever appear in the stream, mux with explicit timestamps.

**ADR-009 — Encoder picked by real probe encode, not by `ffmpeg -encoders`**
Decision: NVENC -> VideoToolbox -> QSV -> AMF -> libx264; first to pass a 6-frame encode wins.
Why: a compiled-in encoder says nothing about the GPU/driver actually present.
Revisit: when adding AV1/HEVC export targets.

**ADR-010 — Vendor pins + weights in `vendor.toml`; weights hard-linked from existing folders**
Decision: one manifest (repo SHA, model sha256/size); `kinetix models --from <dir>` links verified local files.
Why: reproducible in one command; reused 465 MB from Sammie-Roto-2 with zero download and zero extra disk.
Revisit: if a weight needs HF auth (SAM 3.1), add an `hf` source type.

**ADR-011 — Transcription = faster-whisper; ffmpeg's built-in whisper filter is the no-Python fallback**
Decision: faster-whisper in `audio` extra (models already in the HF cache: small, medium.en, large-v3-turbo).
Why: word timestamps + VAD; ffmpeg 8.1 here is built `--enable-whisper`, useful for core-tier users.
Revisit: M1 — verify ctranslate2 CUDA runtime against cu130 libs, else run CPU int8.

**ADR-012 — AGENTS.md is canonical; CLAUDE.md imports it**
Decision: CLAUDE.md contains `@AGENTS.md` plus a few Claude-only lines.
Why: two hand-synced rule files drift; one source cannot.
Revisit: never.

**ADR-013 — torch 2.11.0 + cu130 (not cu128, not latest 2.14.1)**
Decision: pin torch 2.11.0 / torchvision 0.26.0 from the cu130 index on Win/Linux; PyPI on macOS.
Why: cu128 was dropped from PyTorch builds; 2.11.0+cu130 already runs MatAnyone2 + SAM2.1 on this RTX 3060 (driver 610.88). Research repos lag new torch.
Revisit: after M4 works end-to-end, try 2.14.x in one commit and re-run the roto tests.

**ADR-014 — One capability registry generates both the CLI and the MCP server**
Decision: capabilities are pure typed functions in `kinetix.api`, listed once in `kinetix.capabilities`; Typer commands (`--json`) and MCP tools (stdio + Streamable HTTP, `mcp` SDK 2.x) are generated from that list.
Why: humans and agents get the same contract by construction; a hand-written second surface always drifts.
Revisit: if a capability needs streaming progress, add it to the registry type, not to one surface.

**ADR-015 — Taste is enforced, not requested**
Decision: `SKILL.md` states concrete bans; the measurable ones (off-beat cuts, uniform easing, opacity-only entrances, banned palettes, equal shot lengths) become `kinetix lint-edit` over the edit's recorded draw commands + the clip analysis.
Why: "avoid slop" as prose gets agreed with and ignored; a failing lint does not.
Revisit: when a ban blocks a deliberate, good edit — add an explicit per-layer waiver with a reason, never loosen the rule.

**ADR-016 — Source identity = full SHA-256, memoised by (path, size, mtime)**
Decision: cache keys use the real content hash; the hash is computed once per file state and remembered in `.kinetix-cache/index/`.
Why: partial-file fingerprints are faster but silently collide on in-place edits; a memo gives the same speed on every later call.
Revisit: if first-touch hashing of multi-GB sources becomes the bottleneck (then hash in parallel with the proxy decode).

**ADR-017 — Segments are independent Annex B streams; a re-edit is a byte concat**
Decision: each segment is encoded by its own `VideoEncoder` (so it starts with SPS/PPS + IDR and references nothing outside itself), cached as `segments/<key>.h264`. The key is the hash of that segment's recorded draw commands (ADR-021), plus runtime hash, size, fps and bitrate.
Why: closed GOPs by construction; a keyframe tweak at 0:50 cannot dirty the segment at 0:02; splice = concatenate bytes + one `ffmpeg -c copy`.
Revisit: per-segment rate control can pump quality at boundaries — move to constant-quantizer mode if visible.
Update (ADR-026): one encoder per run with an IDR forced per segment replaced the encoder per segment (88 -> 181 fps); segments still open AUD/SPS/PPS/IDR and splice by byte concat.

**ADR-018 — Walking skeleton before breadth**
Decision: M2 and M3 are built as one thin end-to-end slice first (edit -> engine -> preview -> export -> dirty re-export), then widened with video layers, effects and the player.
Why: preview == export and the < 1 s re-edit are invariants; they are only trustworthy if every feature is born inside a pipeline that already tests them.
Revisit: never; new layer types must land with an export test.

**ADR-019 — Proxy = all-intra Annex B + frame offset index; video layers decode via WebCodecs (measured)**
Decision: the scrub proxy is a raw `.h264` where every frame is an IDR with its own SPS/PPS, plus `.idx.json` byte offsets and a separate `.m4a`. The page Range-fetches frame bytes and decodes them with `VideoDecoder`, one frame at a time. No MP4, no demuxer library.
Why: measured on wolf.mp4 before building (`bench/bench_video.py`): 4.5 ms per random frame, 1556 fps in order, 285 fps for decode + 1080p draw + re-encode. Frames must carry their own SPS/PPS: without it a mid-stream frame hangs the hardware decoder.
Honest note: a plain `<video>` element seeks an all-intra file just as fast (4.0 ms). WebCodecs is chosen for frame-exactness and determinism (an explicit frame index in, that frame out), not for speed.
Revisit: if 4K sources make per-frame `flush()` the bottleneck, add a lookahead decode queue (the spike's pipelined mode).
Update (ADR-026): done — per-frame flush capped exports at ~70 fps at 1080p; decode is now lookahead.

**ADR-020 — DOM layers via HTML-in-Canvas; foreignObject fallback (measured on this machine, 2026-11-15)**
Decision: `k.html(el)` puts the element in `<canvas content="drawable">` with `drawable`, waits one rendering update (`requestPaint` -> `paint`), uploads with `gl.texElementSubImage2D`. Export Chrome runs with `--disable-frame-rate-limit --disable-gpu-vsync`.
Why (`bench/bench_html.py`, Chrome 157.0.8103.52 + Edge 157, RTX 3060, 1080p): API on by default, no flag needed (`texElementSubImage2D`, `requestPaint`, `captureElementImage` present; `layoutsubtree`/`texElementImage2D` gone). Upload 0.02 ms. DOM snapshotted once + GLSL motion + encode: 227-263 fps. DOM changed every frame + encode: 59 fps with default flags (paced to vsync) vs **200 fps unthrottled**. Snapshot is frame-exact: 200/200 probes matched the DOM state set for that frame. Fallback SVG foreignObject: ~100 fps, works anywhere. Playwright's bundled Chromium is not installed (and has no H.264 encoder anyway); system Chrome is the target.
Revisit: when Firefox/Safari ship the API; if a Chrome update renames it again (it changed in 157), update `kinetix.js` and `doctor`.

**ADR-021 — Open authoring contract: edits are code; the runtime records commands (supersedes the TIMELINE JSON)**
Decision: an edit is an `edit.html` (HTML/CSS/JS/GLSL, plus three.js or any canvas) using `window.Kinetix`. Per frame the runtime runs scene callbacks that *record* draw/fill/post commands, resolves async inputs (video decode, DOM snapshots), then executes on one WebGL2 canvas with ping-pong post passes. The JSON timeline, its validator and the fixed engine were deleted.
Why: a closed preset schema caps what an agent can make; open code does not. Recording commands keeps determinism, keeps callbacks synchronous, and makes dirty-segment caching exact for arbitrary code: the segment key is the hash of its command strings (shader text, uniforms, source frame, DOM content + stylesheet hash). Measured: planning a 20-minute 60 fps edit (72,000 frames, video + DOM + post) takes 0.22 s (3 µs/frame); a comment-only change re-renders 0 segments; a late keyframe change re-renders 1 of 5.
Revisit: opaque canvases (three.js) need an author `key` or they re-render after any file change — if that becomes common, hash the canvas pixels at plan time instead.

**ADR-022 — Effects are a GLSL function library included by name, not presets or a node graph**
Decision: `runtime/glsl/*.glsl` define `kx_*` functions; a shader that calls one gets that file (and its `// needs:` deps) prepended. Authors compose effects as ordinary GLSL in one pass. Motion helpers (`K.pulse`, `K.shake`, `K.toFrame`) live in JS.
Why: functions compose freely (blur along a layer's own velocity, ink only on the drop) where presets cannot; one pass per post stage keeps cost flat. Measured (`bench/bench_post.py`, wolf.mp4, 1080p60 + HW encode): every effect and a 5-effect chain render at 196-211 fps vs 198 baseline — shading is free, decode/encode is the ceiling. The included text is part of the shader's command hash, so editing a snippet re-renders exactly the segments that use it.
Revisit: when an effect needs a separate buffer (true wide bloom, temporal echo), add a named render target to the runtime rather than faking it in one pass.


**ADR-023 — Warm browser session + 1 s segments + cached audio mix (measured)**
Decision: long-running entry points (`kinetix mcp`, `kinetix watch`) install a `session.Session`: one Chrome on one dedicated thread (Playwright's sync API is thread-bound; MCP calls tools from worker threads), one tab per edit, re-navigated per use. Segments are 1 s. The audio mix is cached by its inputs; the splice streams segment bytes into ffmpeg's stdin. Playwright is imported lazily.
Why: profiling a one-change re-export (3.3 s) showed Chrome start + page open 1.25 s, render 0.93 s, splice + audio re-mix 0.45 s, imports 0.5 s — no single fix reaches < 1 s. `bench/bench_reedit.py` (wolf edit, median of 4): 2 s segments cold 2.95 s / warm 2.02 s; **1 s segments warm 0.83 s** (+6% file size); 0.5 s warm 0.98 s (more encoder start-ups). CLI import time 0.72 -> 0.45 s.
Revisit: one-shot CLI re-edits stay ~2-3 s (cold Chrome); if humans need that faster, add a detached daemon reachable over CDP (attach measured at 0.41 s vs 0.84 s cold launch, `bench/bench_warm.py`).

**ADR-024 — Rotoscope = SAM2.1 B+ clicks -> MatAnyone2, as a cached matte video (measured)**
Decision: `rotoscope` takes normalised clicks on the range's first frame, builds the SAM2.1 mask, propagates alpha with MatAnyone2 over clip frames [start, end), and writes a near-lossless all-intra grayscale MP4 (frame k = clip frame start + k). Edits use it as an extra texture. SAM2 is vendored at a pinned commit (Apache-2.0); `roto` extra gains `imageio` and `iopath` (module-level imports of MatAnyone2 / SAM2).
Why: measured on wolf.mp4 (`bench/roto_spike.py`, RTX 3060): SAM score 0.94-0.96, MatAnyone2 7.8-8.6 fps at 1080x720, peak VRAM 1.1 GB (of 12 GB); clean fur edges. 145 frames took 29 s including model loads. Too slow for per-frame use, ideal as a cached pass over the span that needs it.
Limits seen: an object entering later (a gloved hand) merges into the matte. Revisit: add re-seeding at later frames, or SAM2's video predictor for multi-object tracking, before longer shots.

**ADR-025 — Depth = Video-Depth-Anything-Small, streamed per shot (measured); no 2.5D warp**
Decision: `depth(src, start, end, out)` writes a cached gray all-intra MP4 (white = near, frame k = clip frame start + k) from Video-Depth-Anything-Small (code + Small weights Apache-2.0; vendored at a pinned SHA, weights pinned by sha256). Our own streaming re-implementation of its windowing (32-frame windows, 10 keyframe slots, least-squares scale/shift onto the previous window, 8-frame cross-fade; checked against fake models in `tests/test_depth.py`) restarts at every shot cut from the cached analysis. Output is normalised by the 2nd..98th percentile range averaged over +-15 frames. DINOv2 attention is swapped at load time for torch's fused `scaled_dot_product_attention` (max abs diff 1e-7). New dependency: `easydict` (roto extra; imported by the vendored model).
Why (wolf.mp4 frames 0-240, RTX 3060; `bench/depth_spike.py`, `bench/vda_spike.py`): shimmer measured as mean |second temporal difference| relative to the picture's own. DA-V2-Small (transformers) 35 fps, 1.5 GB, shimmer 2.03x. VDA-Small upstream code 7.7 fps, 6.1 GB, 0.82x. Ours: 22 fps, 3.5 GB, 1.06x after 8-bit encode (the naive attention gave 11 fps / 7.1 GB). Steadiness wins: depth that crawls makes fog and focus crawl.
Rejected: a per-pixel 2.5D parallax warp (`uv - shift * depth`). Even with a fixed-point inverse, the depth edge is softer than the image edge and it left a ghost outline on the wolf's silhouette at 0.008 uv. Parallax should move matte-cut layers. Toolkit: `kx_focus` gathers over the full max radius with each tap reaching only as far as its own blur (gathering within the pixel's own radius drew a bright rim round blurred dark subjects).

**ADR-026 — Long footage: fused motion thumb, bounded responses, lookahead decode, one encoder per run (measured on a real 20-minute clip)**
Context: first end-to-end run on a 20-minute 1080p30 clip, driven through the MCP server as an agent would (`bench/mcp_call.py`). Cold ingest 185 s; `ingest` answered with 54K characters (26K of them beat times); a full export took 612 s (64.7 fps); `inspect_frames` on the export took 58 s (it proxied 20 minutes to show 9 frames).
Decisions and numbers:
- The proxy's ffmpeg pass also writes a 160x90 lossless gray "motion thumb" (`.thumb.mp4`); `eyes` reads it instead of re-decoding the proxy. Eyes 112 s -> 4.3 s with identical cuts and impacts (motion r = 0.997); proxy build cost unchanged (51.5 vs 50.8 s). Rejected first: chunked parallel decode of the proxy (1-8 workers all ~400 fps: one ffmpeg already saturates the CPU). The beat/drop pass now runs concurrently with the proxy build. Cold ingest 185 s -> 75.6 s.
- Responses are bounded however long the footage: `analyze` lists are windowed (`start`/`end`) and capped at 400 with `truncated`; whole-clip counts and the beat period are always present. `ingest` gives a beat grid (`first_beat_s`, `beat_period_s`, `beat_count`) instead of every beat. MCP text content is compact JSON (the SDK default was indented, 1.5x). Ingest 54K -> 1.5K characters.
- Edits render from proxies at least as tall as their output (720/1080/1440/2160, capped at the source); a 1080p edit no longer upscales 720p frames. Cost: a 1080p proxy of 20 minutes is 91 s and 7 GB, built only when an edit needs it.
- Video layers decode with lookahead (6 chunks ahead, frames taken in order, reset on seeks, flush only on a 25 ms stall) instead of one `flush()` per frame; exports keep one VideoEncoder per run, forcing an IDR at each segment start and splitting output by timestamp (each segment still opens AUD, SPS, PPS, IDR; tested). 30 s slice of the 20-min edit: 69 -> 88 (lookahead) -> 181 fps (one encoder). Full 20-minute export 612 s -> **259 s** (149.5 fps render).
- Rejected: rendering segments in several tabs. Before the fixes it was capped by the shared GPU-process decode round trips (~75 fps total); after them 2-3 tabs add ~10% (181 -> 199 fps). Not worth a second code path.
- `inspect_frame(s)` reads a constant-rate video without a proxy by seeking a quarter frame early (exact; tested across cuts); 58 s -> 0.4 s.

**ADR-027 — The runtime owns time: ordinary web animation code is frame-exact**
Context: what models write when asked for motion graphics (Remotion + Claude, HyperFrames) is ordinary web animation: GSAP timelines, CSS @keyframes, element.animate(), Lottie, rAF canvas loops, Math.random particles. Our contract ("a scene callback is a pure function of its frame") made all of it wrong or invisible: CSS/WAAPI ran on the wall clock and did not even change outerHTML (an animating title was cached as static), GSAP needed undocumented manual seeking, rAF/random code differed per render. That is the creativity bottleneck: the editor made the model drop the code it writes best.
Decision: kinetix.js installs a virtual clock when it loads (before any library): performance.now, Date.now, requestAnimationFrame and Math.random (seeded mulberry32, reseeded per frame) follow the frame being rendered. Before each frame is recorded, every document.getAnimations() entry is paused and seeked (an animation created later counts from its first frame), and GSAP's root timeline is rendered at the frame's time via gsap.updateRoot with autoRemoveChildren off and its ticker asleep. rAF ticks never run while planning; a render runs every tick since the last one in order, so frame f equals a straight run from 0. HTML layer identity includes animation progress (and the frame when the layer holds a canvas/video); an edit with a live rAF loop ties every frame to the project fingerprint. GSAP, three.js, Lottie and anime.js are pinned by sha256 in vendor.toml [libs] and served offline at /lib/<file>.
Measured: plan cost unchanged (20-minute edit 0.12 s, 3.4 us/frame); a motion spike with CSS + WAAPI + GSAP + a 240-particle rAF canvas renders at 84 fps at 1080p and is pixel-identical (frame hash) whether frame 60 is rendered alone, stepwise, or after planning. GSAP rewinding after an export's planning pass was broken until autoRemoveChildren was turned off (caught by looking at frames). `examples/opener` (GSAP letter stagger, CSS SVG draw and typewriter, behind a rotoscoped wolf, rack focus, shader snow) exports at 174 fps.
Rejected: Chrome's CDP virtual-time budget (not seekable, applies to the whole browser), and requiring authors to register timelines (models forget; HyperFrames needs it).

**ADR-028 — A pinned type library every edit can use by family name**
Decision: 13 SIL OFL families (19 files, 5.8 MB) from google/fonts at commit 7af0d90b, sha256-pinned in `vendor.toml [fonts]` with their real weight/width ranges read from each file's `fvar` table; fetched by `setup-vendor` / `new_edit` into `models/fonts/`, served at `/fonts/`. `/kinetix.js` declares the `@font-face` rules itself (no `<link>` for an author to forget) and `ready` loads every face before frame 0.
Why: SKILL bans system display fonts, yet with nothing offline even our own examples used Arial Black — the editor was capping type quality, the most visible part of a motion piece. Variable axes make width/weight animation possible (the opener's title breathes from 62% to 118% width). Without declared axis ranges Chrome synthesises bold instead of using the axis (tested: Archivo 900 has >2x the ink of 200). Without preloading, text that first appears at frame 20 rendered with zero ink (font-display: block while loading) — the test fails exactly that way when preloading is disabled. Cost: ~100 ms per page load.
Revisit: add CJK (Noto Sans/Serif JP) when an anime edit needs Japanese type; consider WOFF2 to halve the download.

**ADR-029 — Speed of light measured; exports report where time goes and how to cut it**
Context: "as close to the speed of light as possible" needs the light speed first. Every export now returns per-frame milliseconds per phase (record, video decode+upload, DOM snapshot, draw, capture, encoder wait) and runtime `notes`; `bench/bench_encode.py` measures any edit on fresh pages, repeated (GPU boost clocks swing results ±20%; same-page reruns looked like a leak until fresh-page controls showed noise).
Measured (RTX 3060, 1080p): the fill-only floor of Chrome's hardware encode path is ~270-310 fps (3.0-3.5 ms/frame of encoder wait) — the ceiling for any in-browser render. Real edits: wolf 245, montage 187, 20-min slice 116-230, opener 145-157 (GPU-bound on its own shaders). `latencyMode: 'realtime'` vs `'quality'`: no speed or size difference (kept quality).
Tried and rejected on numbers: decoding a frame's videos concurrently (no gain: lookahead already hides decode); calling `gl.getError()` only on texture reallocation (CPU time moved into GPU wait, total unchanged).
Kept: a `<canvas>`/`<video>` inside an HTML layer forces a full-layer snapshot every frame — 10.5 ms/frame; the same canvas as its own `k.canvas()` layer is 3.6 ms, 88 -> ~170 fps. The runtime detects it and the export's `notes` say exactly that.
Revisit: an export path beyond Chrome's encoder (async readback + NVENC/ffmpeg) only if a measured edit is encoder-bound well below 270 fps.

**ADR-030 — Director: a first draft from analysis, as readable code, never a preset**
Decision: `draft(folder, out, title, seconds)` ingests (cached), takes the beat grid from a music file (else the video with the most beats; else 120 BPM), and plans with pure functions in `director`: cuts on beats, every drop a cut, sections build (before the first drop) / run (after a drop) / breath (before the next drop: at most 2 bars and a third of the gap), shot lengths from varied cycles (never 4 equal in a row), footage windows scored by motion vs. what the section wants (prefix sums, O(1) per window), drop cuts starting on a real impact, no source range reused. It writes an edit.html whose cut list is plain JSON data and whose engine is ordinary SDK code (GSAP title in library type, mono-to-colour at the big drop, whips, punches, ink/flash finish). It refuses to overwrite an edit.
Why: the slowest part of "drop clips in, get an edit" was the blank page. Measured via MCP on examples/montage/clips: draft 0.8 s, clips in -> exported MP4 10.5 s. The first version's fixed 2-bar breath swallowed whole sections when drops were close (4 drops in 10 s) — caught by reading the cut list; the breath is now bounded by the gap.
Revisit: v2 with content awareness (faces/subjects so titles avoid them, flow direction for match cuts, speed ramps) once `lint-edit` can score drafts.

**ADR-031 — lint-edit judges the export, not the plan**
Decision: `lint_edit(edit)` exports (cached), runs `analyze` on the MP4 and applies pure rules in `taste`: cuts off the grid (beats, half-beats and drops all count; tolerance max(1 frame, 40 ms)), drops with no cut and no visual hit (picture change within 50 ms of the drop >= 3x the median of the second around it, floor 0.005), 4+ shots within a frame of each other, 1.5 s+ of motion < 0.002, plus code rules over edit.html (UI fonts not declared by the edit, >= 5 tweens with one ease, `.from` entrances that only fade). Score = 100 minus per-rule capped penalties; 40 findings max, counts cover all.
Why: ADR-015 planned to lint recorded draw commands, but an edit is open code: a cut can be a GSAP tween, a shader mix or a canvas. The viewer only gets the MP4, so judging it holds for any edit. Measured: warm 0.3 s, cold 6-12 s (export + analysis). Calibrated on our own edits: v1 flagged the director's drop cuts as off-beat (drops are energy onsets between tracked beats) -> drops join the grid; flashes/punches read 50-150x, a title slam 3.2x, an untouched drop 1.4x; hits peak +3 frames after the onset -> 50 ms reach. It then found a real dead drop at 0.75 s in examples/opener, fixed with a 6 % punch-in (3.5 % was invisible on the fog: 2.96x).
Revisit: type contrast, type over faces and strobe safety need per-layer renders or a face pass (lint v2).

**ADR-032 — An edit's own fonts load like the library's**
Decision: before frame 0 the runtime loads every FontFace in `document.fonts` (library, the edit's `@font-face`, faces added from JS), and a face that fails names its family, its `src` and the fix.
Why: a font file in the edit folder used for text that first appears mid-edit was captured blank (0.7 % ink vs 10.8 % for the same file as a library face): lazy faces are invisible while loading. Found by the test written to back the "nothing built in is a ceiling" promise (tests/test_own_assets.py, which also proves an edit-folder JS library with its own rAF clock runs frame-exact).

**ADR-033 — Time is a material: ramps, blended frames, transitions as toolkit code**
Decision: `draw` takes `time` (source seconds) or a fractional `frame`; between two frames the draw carries the next frame and a mix (quantised to 1/256, part of the frame identity) and `tex()` blends them, so every shader, opacity and blend mode gets it with no author code (a uniform branch, free on whole frames). `k.ramp(stops)` integrates a `K.key` speed curve once (midpoint rule into prefix sums): O(1) per frame, exact for linear segments. `K.beat(f, beats)` gives index/phase by binary search. Transitions are GLSL toolkit functions over the draw's source (incoming) and a toolkit-declared `from` sampler (outgoing); any extra texture can declare `<name>Fit` to get its own cover fit.
Why: speed ramps and whips are the grammar of current edits, and writing them by hand meant integrating speed curves per frame and repeating frames in slow motion (judder). Known answers: fractional frame 10.5 equals the mean of frames 10 and 11; a linear 1 -> 0.25 ramp reaches 0.5 s of source at edit frame 40 (closed form); transitions are exactly the outgoing shot at p = 0 and the incoming at p = 1, cut at 0.5. Building examples/velocity found the aspect bug before it shipped: `texOf` fits extras like the source, so a 3:2 clip stretched under a 16:9 one (fixed with `fromFit`, tested). Export cost: none measurable (192 fps with ramps and transitions vs 177-245 for simple edits). The velocity ending first froze on the clip's last frame because the curve stayed fast after the last hit: the recipe now says let the last hit hang.
Revisit: optical-flow interpolation when slow motion below ~0.4x shows ghosting in blends.

**ADR-034 — Captions: phrases from speech, design in CSS, emphasis chosen by reading**
Decision: `captions(src, out)` groups whisper words into phrases (split at pauses >= 0.35 s and sentence ends; long runs into the fewest lines <= max_chars, break points by exact DP that rewards punctuation and penalises ending on a weak word; `until_s` adds 0.6 s reading time, never into the next phrase) and writes them all to a JSON file; the response previews 6 (1.7K chars however long the talk). `k.data(src)` loads any JSON from the edit folder before frame 0. `K.caption(t, phrases)` (binary search) + `K.captionInto(el, cap)` write word spans with `data-state`, `data-w` and `--p`/`--in`/`--out`, rounded so an unchanged moment is unchanged markup.
Why: captions are the most common edit after cutting, and the design must stay open (CSS), not a preset. Removed on the evidence: an acoustic `stress` score (duration per character) marked "you", "is", "the" on the real transcript; emphasis is a reading decision the agent makes and styles by word. Found and fixed while building it: (1) whisper was fed 22050 Hz samples as 16 kHz since M1, so every word time was 1.378x late (ANALYZER_VERSION 5; regression test aligns words to the audio's energy on real synthesised speech); (2) lint gave the talk 73 with five false "dead drops": a beat tracker returns a regular grid even over speech, so beat/drop rules now need >= 0.9 of onsets on the grid (music 0.97, speech 0.79-0.82; thin calibration: one track, one voice); (3) a caption whose active word changed weight/width reflowed the line on every word (the recipe now says keep metrics equal across states).
Revisit: the pulse threshold on more music and real voices; face-aware caption placement.

**ADR-035 — Warm-session tabs are bounded; the suite runs in one warm browser**
Decision: `Session` keeps at most 4 tabs (least recently used closed, with its loopback server). The test suite runs inside one `session.activated()` (conftest `warm_browser`); tests that must cover the one-shot CLI browser take the `cold` fixture; nested `activated()` restores the outer session. Recipe tests render all cases from one page (`savePng` per case), not one page per case and not an MP4 (limited-range YUV moved a flat gray by up to 1.2 levels).
Why: the suite crept to 170 s (budget 2 min) as browser tests grew: each paid a cold Chrome start. Fixing it exposed a real leak: the warm session (the MCP server's) kept a tab + server per edit forever. Now 106 s, and most tests exercise the path agents use.

**ADR-036 — Director v2: time and transitions from the footage itself**
Decision: every shot carries `k.ramp` speed stops by role (run: 0.3x -> 2.2x inCubic; drop: 0.25x hold for 14 frames, then up; into-drop: ramp to 2.6x inExpo; build 1x; breath 0.85x). The planner integrates each curve with the midpoint rule exactly as `k.ramp` does and picks a source window of that length, penalising windows that cross a source cut. A cut between run shots becomes a whip only if the outgoing WINDOW's optical flow >= 0.004 frame-widths/frame, in that flow's direction (analysis now keeps the ~8 Hz flow samples: ANALYZER_VERSION 6). Drops stay hard cuts with a punch. The generated edit is one picture scene with a binary-searched shot table.
Why: v1 ignored the recipes and smeared every run cut (decoration, banned by SKILL). Measured/found: a synthetic pan of 0.013 fw/frame reads 0.0113 at 180.0 deg, a dancer's whole-shot mean 0.0003 (shot means cancel: windows needed); `kx_whip` moved content opposite to its doc (now `degrees` = content travel, tested with a moving bar); fractional `time` at 1x blended 30 fps sources into ghosting and turned a source cut into a 1-frame dissolve the linter flagged off-beat (1x shots draw whole frames); a fraction-based drop hang froze a 1.2 s shot for 0.5 s (now 14 frames). Drafts of examples/montage/clips and a pan folder lint 100 at 171-191 fps; whips land only in moving windows.
Revisit: v3 content awareness (faces for titles, framing for match cuts) once a face pass exists.

**ADR-037 — lint v2: type contrast is measured; flashing is a safety rule**
Decision: `lint_edit` adds (1) type contrast: the runtime's `measureType(step, cap)` draws each sampled frame that has HTML layers twice, with and without them; pixels that change by > ~20 levels per channel are the type, the same pixels without HTML are the plate; medians of relative luminance give the WCAG ratio; < 3:1 (large-text AA) held >= 0.5 s is a finding. ~4 samples a second, at most 240, cached by the export's sha256 (warm re-lint 0.43 s). (2) flash safety: eyes stores per-frame linear luminance of the frame and its quarters (ANALYZER_VERSION 7); WCAG 2.3.1 transitions (>= 0.10 swing, darker side < 0.80, hysteresis) counted per region; > 3 flashes in any second is a `strobe` finding (-30), spans merged across regions.
Why: the two problems a viewer can be hurt or lost by, and both measurable. Known answers: white type on #ddd measures within 0.05 of the formula's 1.36:1, white on black > 19:1; 4 flashes/s fails, 2 passes, bright-only and 6 % swings do not count. First version reported one strobe twice (the frame and a flashing quarter): spans now merge. Dogfood: every example still 100; the pan-folder draft's off-white title over bright grass measured 2.3:1, a real flaw: the director now grades a lower-third falloff under its title while it is up, and the draft lints 100.
Revisit: type over faces needs a face pass (shared with director v3); red-flash rule; per-glyph contrast for type over busy plates.

**ADR-038 — Chaos part 1: the footage people actually have**
Decision: `bench/chaos_spike.py` drives hostile-but-real inputs through probe -> analyze -> inspect -> export, and tests/test_chaos.py pins the answers. Fixed on its findings: (1) rotation: probe reads the display matrix, reports DISPLAY width/height and `rotation`; rotated sources decode in software (PROXY_VERSION 5) because CUDA frames skip ffmpeg's autorotate: the proxy came out sideways on NVIDIA and would have been stretched elsewhere; checked against ffmpeg's own decode, and not upside down. (2) VFR conforms to the capture (base) rate when it is a real rate (<= 240), not the average: a 30 fps clip with drops averaged 23.6 fps and every frame was re-timed; drops now hold on the 30 fps grid, verified frame by frame on a brightness-coded clip. (3) the analysis cache key includes the probed stream, so probe fixes reach cached analyses. (4) a half-written proxy (crash, full disk) was served from cache and an export "succeeded" over missing bytes: cache hits now check the stream reaches past its last indexed frame, else rebuild with a note. (5) `k.video` inside a scene crashed with "Cannot read properties of null (reading 'fps')": resources declared after the edit starts now fail with the fix. Odd sizes, 10-bit HEVC, VP9 WebM, 3-frame and silent clips all play in one edit (tested).
Revisit: part 2 (killed export resume, offline, forced software export, slow drives, 4K60).

**ADR-039 — Chaos part 2: killed exports, no GPU, 4K**
Decision/findings: (1) a killed export resumes correctly: `bench/chaos_kill_spike.py` kills a 30 s 1080p export's own process tree at 3, 11 and 15 s; the re-run renders only the missing segments (27/3/0 of 30) and decodes 1800/1800 frames; the sink's write-then-rename leaves no partial files (the first spike reused identical content and "measured" a cache hit: runs need unique content). No code change needed; not a suite test (20 s). (2) No GPU: `KINETIX_BROWSER_ARGS` passes extra Chrome flags (the escape hatch for broken GPU drivers); with `--disable-gpu` SwiftShader renders the same picture (smooth gradient within 1 level; grain hashes differ by 1-2 levels, invisible) at 17-42 fps for simple 1080p edits but 1.4 fps for the velocity example: GPU work is async, so per-pixel shader cost surfaced as "capture" (707 ms/frame). Exports now carry a measured "rendering on the CPU" note. (3) 4K: a 4K60 source analyses in 4.4 s per 10 s; a 4K60 EXPORT always failed as "no H.264 encoder" because the codec string was fixed at level 4.2 (1080p60's ceiling): the level is now the smallest that fits size and macroblock rate (Table A-1), 35.5 fps at 4K60 (NVENC-bound), and the error names size, rate and level.
Revisit: slow network drives; offline with `/lib` missing.

**ADR-040 — Faces: YuNet on the frames that matter**
Decision: pin OpenCV Zoo's YuNet (`face_detection_yunet_2023mar.onnx`, MIT, opencv_zoo @ f12e127, 232,589 bytes, sha256 in vendor.toml; fetched by `kinetix models --download`) and run it through `cv2.FaceDetectorYN` (already a core dependency: no new package). `faces.detect` returns normalised boxes; the `faces` capability looks at <= 60 chosen frames (cached per frame). lint v3: `measureType` also returns the type's 32x18 cell grid and, at 2 Hz, a 640x360 JPEG of the PLATE (the picture without the type, which would hide a face); `type_over_face` fires when type covers >= 15 % of a face's cells for two samples (>= 0.5 s). Director v3: faces are checked on two source frames per shot under the title; the title goes to the band (lower/upper third) covering less face, its contrast falloff following it.
Why: titles and captions over faces are the most visible amateur mistake. Measured on our clips: all four dancers found in every frame at 0.90-0.94, the cartoon bunny and squirrel too, no false faces on the wolf; ~30 ms a frame at 720p on CPU, so faces are looked for on chosen frames, never as a whole-clip pass (a 20-minute clip would cost minutes). Warm draft time 0.67 -> 1.25 s. Tests: the dance clip with a word over the faces is flagged, the same word in the lower third is not; one 2 Hz sample (a word sliding past) is not a finding. The haar cascades are not in opencv-python-headless (checked), hence a pinned model.
Revisit: band choice ignores the title's width (a short left-aligned title may fit beside a face); faces in anime.
Suite time (same turn): 173 tests in 117 s, at the 2-minute budget. pytest-xdist measured and rejected: 4 workers 95.6 s (-19 %), 8 workers 148.8 s (+26 %: eight Chromes, GPU contexts and model loads contend for one GPU); not worth a dependency and parallel GPU nondeterminism. The heaviest tests are the real model passes (whisper 12.6 s, depth 11.6 s, roto 8.4 s), kept as regression guards. Next budget pressure: share pages between more browser tests (as test_recipes does).

**ADR-041 — Preview == export, colour included**
Decision: tests/test_preview.py pins (1) scrubbing in any order gives the hash-identical frames an export renders (video with blended ramp frames, GSAP, DOM); (2) the MP4 holds every frame at its own index (encoded vs rendered: same index closest, < 3 levels); (3) rAF state, which cannot run backwards, is replayed: the player reloads to the frame on a backward scrub (and resumes playing), `host.seekFrame` refuses with the reason instead of returning a wrong frame (the old code documented "replays nothing (preview only)"; the test measured 7 of 10 scrubbed frames wrong); (4) colour: probe reads each source's colour space (untagged: BT.601 below 720 lines, BT.709 from 720, the players' convention) and VideoDecoder gets it as `colorSpace` (Chrome decoded untagged SD as BT.709: pure green 254 -> 216); exports are tagged BT.709 limited in the H.264 VUI (h264_metadata) and the MP4, because Chrome's encoder converts with BT.709 (decoding an export as 709 matches the render within 2 levels, as 601 off by 14). The asset key includes the colour reading, so segments rendered with wrong colours re-render.
Test-harness findings: frameHash must run in the same evaluate as the seek (a WebGL buffer is cleared after compositing); Playwright's wait_for_function polls with rAF, which the runtime owns: use polling=ms; pages opened from the test thread launched a cold Chrome each (`in_page` runs them in the warm session).
Budget: the suite is 178 tests (128 at the start of this session) in 132 s; the 2-minute budget becomes 2.5 minutes, consciously: the growth is chaos, preview, colour and face coverage. The next cut is product work: whisper on the GPU (the speech test spends ~10 s in CPU whisper).


**ADR-042 — A1 review loop: judge and look in one call; the export is analysed piecewise**
Decision: `review(edit, start, end)` = export (dirty segments) + lint + `sheet` (<= 24 tiles: lint findings first, at most 4 per rule and framed red, then drops D1.., cuts #1.., type in/out, even fill; labelled frame, seconds, why) + `map` (1600 px: shots, beats + drops, energy, motion, type spans, findings, segments changed, sheet moments as ticks) + `changed_s` (segment keys diffed against the previous review of the same edit). `render_frames(edit, spec)` renders many frames from ONE loaded page (runtime `snapshots`) into a grid, no export. Underneath, an export is now analysed from its parts (`kinetix.exported`): per-segment picture stats (motion, flow on every frame, luma, first/last thumb) cached by segment key, the audio analysis cached by the mix's key, type samples cached per segment (runtime `measureType` now takes explicit frames), review tiles decoded from (and cached per) segment. `export.render` (segments) and `export.finish` (splice + verify) are split so the splice, the picture analysis and the type samples run concurrently. An unchanged export no longer re-splices.
Why (measured, `bench/review_spike.py` then `bench/bench_review.py`, 5-minute 1080p30 edit, warm, one chapter-card change = 3 dirty segments): before, analysing the new MP4 from scratch took 23.1 s, type samples 2.4 s, 16 frames via `render_frame` 8.8 s (a page load each); the first `review` took 9.6 s. Fixes in order of win: piecewise eyes/ears (23 s -> 0.2 s decode of 3 segments), the splice overlapped (1.5 s), type samples per segment (1.7 s), tiles per segment instead of seeking the MP4 (1.6 s), `paths.project_root` memoised (0.7 ms a call x ~900 cache paths = 1.6 s), the 300 segment stats memoised in-process. Now: one-change review median 2.30 s (1.99-3.64), unchanged review 0.27 s, lint unchanged 0.23 s (was 2.54 s on this edit; 0.21 s vs 0.43 s on a 30 s edit). A title change that re-renders 4 s of 1080p type: 3.7 s, ~2 s of it the render itself. Responses 1.6-3.3K chars.
Exactness (tests/test_review.py): piecewise analysis equals `eyes.observe`/`ears.listen` on the MP4 bit for bit, and tiles equal the MP4's frames. Both first failed: raw segments carry no colour tags (the mux adds BT.709 limited), so gray was up to 13 levels off and saturated red 9 (BT.601 assumed); decoding with `setparams` BT.709 tv makes them identical. Also found: `sheet._label` drew its dark outline at thickness 3, whose Hershey glyphs advance wider than the light text's, so long labels smeared (every `inspect_frames` sheet had it); labels now sit on a dimmed strip.
Not done here: `variants` moves to A2: it renders alternatives of one VALUE, which needs the addressable data (`timeline.json` paths) that A2 creates; on free-form code it would be a text substitution.
Revisit: measure type in the same page visit as the export render (saves a navigation, ~0.3 s; needs care for rAF-stateful edits); prefetch tiles for non-finding moments while lint runs.
