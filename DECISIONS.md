# DECISIONS (ADRs — 3 lines each: Decision / Why / Revisit when)

## Index (one line per ADR: grep here first, then read the entry)
- ADR-001 Python 3.12 + uv, tiered extras (core / roto / audio / all)
- ADR-002 Why we beat screenshot-based renderers (hyperframes / Remotion) — measured 2026-11-15
- ADR-003 Matting = MatAnyone2; tracking = SAM2.1 B+; text grounding = SAM 3.1 on keyframes only
- ADR-004 SAM2Matting is a bake-off candidate, not the default
- ADR-005 Depth = Depth-Anything-V2-Small via `transformers`, no vendored repo
- ADR-006 Licenses: the AI tier is non-commercial as shipped
- ADR-007 Serve over http://127.0.0.1, never file://
- ADR-008 Export = WebGL2 -> WebCodecs in the page; ffmpeg only muxes (measured)
- ADR-009 Encoder picked by real probe encode, not by `ffmpeg -encoders`
- ADR-010 Vendor pins + weights in `vendor.toml`; weights hard-linked from existing folders
- ADR-011 Transcription = faster-whisper; ffmpeg's built-in whisper filter is the no-Python fallback
- ADR-012 AGENTS.md is canonical; CLAUDE.md imports it
- ADR-013 torch 2.11.0 + cu130 (not cu128, not latest 2.14.1)
- ADR-014 One capability registry generates both the CLI and the MCP server
- ADR-015 Taste is enforced, not requested
- ADR-016 Source identity = full SHA-256, memoised by (path, size, mtime)
- ADR-017 Segments are independent Annex B streams; a re-edit is a byte concat
- ADR-018 Walking skeleton before breadth
- ADR-019 Proxy = all-intra Annex B + frame offset index; video layers decode via WebCodecs (measured)
- ADR-020 DOM layers via HTML-in-Canvas; foreignObject fallback (measured on this machine, 2026-11-15)
- ADR-021 Open authoring contract: edits are code; the runtime records commands (supersedes the TIMELINE JSON)
- ADR-022 Effects are a GLSL function library included by name, not presets or a node graph
- ADR-023 Warm browser session + 1 s segments + cached audio mix (measured)
- ADR-024 Rotoscope = SAM2.1 B+ clicks -> MatAnyone2, as a cached matte video (measured)
- ADR-025 Depth = Video-Depth-Anything-Small, streamed per shot (measured); no 2.5D warp
- ADR-026 Long footage: fused motion thumb, bounded responses, lookahead decode, one encoder per run (measured on a real 20-minute clip)
- ADR-027 The runtime owns time: ordinary web animation code is frame-exact
- ADR-028 A pinned type library every edit can use by family name
- ADR-029 Speed of light measured; exports report where time goes and how to cut it
- ADR-030 Director: a first draft from analysis, as readable code, never a preset
- ADR-031 lint-edit judges the export, not the plan
- ADR-032 An edit's own fonts load like the library's
- ADR-033 Time is a material: ramps, blended frames, transitions as toolkit code
- ADR-034 Captions: phrases from speech, design in CSS, emphasis chosen by reading
- ADR-035 Warm-session tabs are bounded; the suite runs in one warm browser
- ADR-036 Director v2: time and transitions from the footage itself
- ADR-037 lint v2: type contrast is measured; flashing is a safety rule
- ADR-038 Chaos part 1: the footage people actually have
- ADR-039 Chaos part 2: killed exports, no GPU, 4K
- ADR-040 Faces: YuNet on the frames that matter
- ADR-041 Preview == export, colour included
- ADR-042 A1 review loop: judge and look in one call; the export is analysed piecewise
- ADR-043 A2 edit data: timeline.json, JSON Patch, undo, variants
- ADR-044 A3 proxies: short GOPs, not all-intra (6x smaller, seeks as fast or faster)
- ADR-045 A6 whisper on the GPU: pinned CUDA 12 cuBLAS, batched on CUDA
- ADR-046 A7 proof: a reproducible head-to-head and stress suite
- ADR-047 A4 flow slow motion: a cached DIS flow pass, warped in tex()
- ADR-048 A4 motion blur from a layer's own move (`motionBlur`)
- ADR-049 A4 match cuts from the analysis' flow samples
- ADR-050 A5 part 1: drafts use flow, motion blur and match cuts; two planner fixes
- ADR-051 Drops with hysteresis: a re-encode cannot flip lint's verdict
- ADR-052 Audio in-points, lengths and gain curves; drafts give a talking clip a voice moment
- ADR-053 Texture frames are clamped; the decoder rejects frames a clip does not have
- ADR-054 Drafts grade with the footage's own palette; the title box holds its motion
- ADR-055 A8: whisper stays loaded across a draft; one spoken clip per test session
- ADR-056 A9 lean audit: a real agent session timed; what made it slow or confused, fixed
- ADR-057 B1 Studio: one page over timeline.json; edits are patch ops with exact speed math
- ADR-058 B2 multi-apply: a [selector] token inside patch paths, not a new tool
- ADR-059 B3 directives: Studio notes reach the agent through `review`; no new tools
- ADR-060 B4 effect stacks, cubic-bezier eases, the curve editor; MCP drafts render ahead
- ADR-061 Suite back under budget: closing a loopback server no longer waits out a poll
- ADR-062 B5 review in the Studio: the agent's review, kept next to the edit, drawn as markers
- ADR-063 C1 click roto: SAM2 stays loaded in the Studio, a click is the prompt decoder only; type behind the subject in drafts
- ADR-064 C2 sound effects: synthesised by name, resolved like files; drop detection by the 99th percentile; a limiter on the mix
- ADR-065 C3 `fetch`: stock media by search then id, licence-checked, credited, keys from the environment; a tool of its own
- ADR-066 Each drop hits as hard as the music and the phrasing say; /sfx is a Studio row
- ADR-067 D1 audio: no cut clicks (10 ms fades where the mix cuts a waveform); the music under a voice follows the words
- ADR-068 D1 reframe: vertical drafts follow one subject, one editor's crop per shot
- ADR-069 Reframing without faces: the thickest mass on a light plain background, before motion
- ADR-070 "Steal this look": a reference clip's pacing, palette, contrast and saturation as draft defaults
- ADR-071 Grain survives the export: smooth lattice noise a few pixels across, same strength
- ADR-072 Faceless close-ups keep the mass rule: three face signals measured, none centres the face
- ADR-073 D2: depth reaches drafts as data (/cuts/i/depth), and fog goes through the lens
- ADR-074 A patched shot is re-cropped on what it now plays
- ADR-075 The falloff under type is a knee, not a gain: black subjects keep their faces
- ADR-076 The Studio crops vertical shots by hand: C, drag the 9:16 window
- ADR-077 Vertical footage in a wide edit: shown whole over a blurred fill of itself, cut to, never whipped
- ADR-078 No title, no falloff
- ADR-079 The gate runs the suite on 3 workers (pytest-xdist 3.8.0, dev only)
- ADR-080 Studio Home: `kinetix studio` with no edit, a double-click launcher, and loopback POSTs refuse foreign origins
- ADR-081 Takes: `draft(takes=3)` writes three rough cuts at three paces and one sheet to choose from (D1)
- ADR-082 Zero-key stock: Wikimedia Commons (video, images, audio) and the Internet Archive (video)
- ADR-083 examples/manga: the creative backlog's manga pack as one shader
- ADR-084 A draft's real-time shots draw their exact cut-local frame
- ADR-085 Three more synthesised sounds: reverse, braam, shing
- ADR-086 Tempo by grid fit: the tracker's tempo times seven ratios, scored by how well a beat grid matches the onsets
- ADR-087 The Studio never sits on "loading": fields in the shapes it edits, every error on the picture
- ADR-088 Pins: a note anchored to a point, box or range, which follows the object through its shot
- ADR-089 Words: transcribe any source of an edit onto its timeline, export it anywhere
- ADR-090 Studio pages (DaVinci page bar, CapCut side panel), explicit pin modes, a live pin watcher
- ADR-091 Beat This! (CPJKU, ISMIR 2024, MIT) measured: right tempo everywhere, real downbeats, rejects speech; not adopted yet
- ADR-092 Lyrics: BS-RoFormer vocals -> Qwen3-ASR-1.7B -> Qwen3-ForcedAligner, word-timed, cached; a default WORKFLOW.md
- ADR-093 Roadmap re-plan: v1.1 -> v2.0+ in one-session chunks, judged by outcome budgets
- ADR-094 Never write into the user's source folders; shots are ranges by default
- ADR-095 KX-COLD-20: the frozen cold-agent benchmark
- ADR-096 Sync targets and the lyric method
- ADR-097 Blocks + anchors: an edit is data that picks seek-safe blocks
- ADR-098 Export integrity: explicit timestamps, an index-checked grid, encoder-keyed segments, a canary
- (ADR-099..101 are on branch `v1.1/V11-hear`)
- ADR-102 A green light must come from the delivered file (audit of 2026-11-25; the twelve laws)
- ADR-103 Chrome keeps its shaders: persistent browser profile, programs started together
- ADR-104 Linear light before blocks; looks are versioned
- ADR-105 Two encoders: WebCodecs for drafts, a mezzanine + NVENC for masters
- ADR-106 One writer: a locked, revisioned patch log; SSE; a token on every loopback server
- ADR-107 The export's segments are the Studio's render cache
- ADR-108 The artefact check: background watch, byte-proof after the mux, second look on suspicion
- ADR-109 Identity closure: segments are bound to the bytes they can see, as served
- ADR-110 Purity is probed on every export; a wrong word raises; timers and dates are virtual
- ADR-111 Locked door: one gate on every loopback server; the edit plays on its own origin
- ADR-112 Gemini hearing: the vocal stem to Gemini when keyed; two clocks fused; stdlib HTTP, no SDK
- ADR-113 Standards by evidence: SECURITY.md and the living EDIT_PLAN.md in; Hypothesis, CI and a trace deferred
- ADR-114 Agent diet: pre-read docs under a tested 30K; native `.mcp.json` over HTTP; ingest as rows + a details file
- ADR-115 Agent diet II: errors are {message, fix}; pictures inline and <= 1,000 px; batch; audio-only analyze; state in README
- ADR-116 One writer: a locked revisioned authored log, undo a per-author cursor, cut ids, SSE, cache prune
- ADR-118 Beat truth = Beat This! (beats + downbeats), checked on the export; never a hand-fit grid
- ADR-119 3D = one camera space: layers as homographies in the runtime, three.js through the same camera
- ADR-120 Light: mip-chain bloom in the runtime, stateless GPU particles in k.world, rays/anamorph as toolkit
- ADR-121 Forms: depth-mesh footage, Voronoi shatter, write-on light, per-letter type; lint masks glyphs
- ADR-122 Named vocabulary: k.move, k.transition (incl. depth blade), k.cuts, w.dust; held world frames decode once
- ADR-123 The floor: space + a signature from the edit's own passes in every music edit (Card 10, lint, draft)
- ADR-124 Beat This! in ears: beats, downbeats, sub-band drops, even-pulse music gate; `hold` transition
- ADR-125 Any genre from a vague prompt: `music:` cues, `mosh`, photos as footage, genre router
- ADR-127 Breathtaking is the floor: `start` (one brief, dealt cards), `review` watches and listens, `score:`, `gather`, a blind judge; the house-style rules removed
- ADR-126 The slop matrix: `voice` (Kokoro), `talk`, `w.reel`, `K.rig`, fetch truth + opt-in CC BY, every-second meter, tiny_type, -1 dBTP mix
- ADR-117 Taste is measured too: energy floors + word coverage on the export; restraint needs a floor; references are measured, not kept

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

**ADR-043 — A2 edit data: timeline.json, JSON Patch, undo, variants**
Decision: an edit's DATA lives in a JSON file next to edit.html (drafts: `timeline.json` with frames, title, titleTop, look {halation, contrast, vignette, grain, punch}, cuts {at, clip, src, section, drop, speed, whip}, drops, big, clips, music). The page loads it as a classic script through a new server route, `<script src="/__kinetix/json?src=timeline.json&as=TIMELINE">`, so the data exists before `K.edit` (it sizes the edit); `k.data` stays for data used only inside scenes. `patch(edit, ops, file)` applies RFC 6902 ops (add, remove, replace, test; RFC 6901 pointers), all or none; `replace` keeps the JSON type (null <-> number allowed); errors name the op and list the keys or index range that do exist. Every patch snapshots before/after content-addressed in `<edit>/.kinetix/history/` with a `log.jsonl` line; `undo(edit, file, redo)` restores the `before` of the newest patch (or redo) whose `after` is the current content, redo reverses the newest undo, and a new patch drops the redo branch. `.kinetix*` paths are outside the render fingerprint. `variants(edit, path, values, frames)` writes each value's data under `.kinetix/variants/` and a sibling page `.kinetix-variant-<key>.html` (edit.html with the data file name pointed at it, so relative media paths still resolve), renders the frames from each page, and returns one sheet (a row per value, tiles up to 800 px wide); nothing in the edit changes. Drafts: the cut length is no longer stored (it runs to the next cut's `at`; cuts are sorted by `at` in the page), the title's letters are built from `TIMELINE.title`, and the finish's look values are uniforms from `TIMELINE.look`.
Why: rewriting edit.html to change one value costs an agent a whole file of tokens and risks breaking code; free-form code cannot be edited safely both by a GUI and an agent (parse/print round trips lose intent). Data plus small ops is what Phase B's Studio needs too (same ops, same undo log). A synchronous route, not `k.data`, because frame count and clip list must exist before the edit is declared; a variant as a sibling page (not a server override) because it needs no shared mutable state in the server and keeps relative paths. `test` ops make concurrent writers (agent + person) fail loudly instead of overwriting each other. Rejected: `move`/`copy` ops (no use yet), aliases like "set" (one vocabulary: RFC 6902 is what models know).
Measured (`bench/bench_patch.py`, montage clips, warm): draft 1.16 s; patch 6-10 ms (0.11 s via MCP); review after a title patch 3.74 s (`changed_s` [(3.0, 7.0)]: exactly the title's segments); undo 10 ms and the review after it 0.62 s (the old segments come back from cache); variants of /look/grain x3 values x2 frames 1.5 s, 2 values x1 frame at 800 px 3.0 s cold. Drafts still lint 100. Found while looking: 320 px variant tiles could not show a grain difference; tiles now fill a ~1600 px sheet.
Revisit: B4 effect stacks belong in this file when the Studio edits them; a schema per data file if agents keep making type-preserving but meaningless edits (lint and review catch most).

**ADR-044 — A3 proxies: short GOPs, not all-intra (6x smaller, seeks as fast or faster)**
Decision: scrub proxies get a keyframe every 8 frames (`hardware.PROXY_GOP`), no B-frames, NVENC constqp 22 (was all-intra QP 20); every frame opens with an access unit delimiter (`h264_metadata=aud=insert`), and the index is `{"offsets", "keys"}` (keys = frames carrying an SPS). Frame k decodes from the keyframe at or before it: the runtime feeds from `keyBefore(k)` on a backward jump or a forward jump past the next key, marks chunks `key`/`delta`, and after a stall `flush()` (Chrome then refuses a delta chunk) goes back to the keyframe and closes duplicate outputs. Python readers go through one primitive, `proxy.decodable(proxy, first, last) -> (bytes, skip)`: `inspect_frame`, contact-sheet tiles, roto/depth `rgb_blocks`. PROXY_VERSION 6.
Why (measured): `bench/bench_proxy_size.py` on three sources (wolf 20-min 1080p30, dance 1080p25, a 4K60 clip at 43 Mbit/s) -- all-intra QP 20: 3.8-6.9 GB per 20 min of 1080p; lowering QP or height alone bottoms out near 2-4 GB; GOP 8 QP 24: 0.77-1.95 GB at 46.9-50.7 dB PSNR-Y vs the source, as good as all-intra QP 28 and, on the 4K-derived 1080p, equal to the 12 Mbit/s export itself (51.3 dB). QP 22 keeps ~1 dB of margin because proxy loss stacks on the export's. `bench/bench_seek.py` (Chrome, warm, timed from Python: in-page `performance.now()` is the runtime's virtual clock): random seeks 3.3 -> 4.0 ms (10 s clip), 10.4 -> 10.4 ms (4K source), 24 -> 13.9 ms (20-min clip: a 32-frame Range block is 6x fewer bytes); in-order 0.9-2.1 -> 0.85-1.4 ms. On the 20-minute clip: 720p proxy 4.14 -> 0.69 GB, 1080p 7.05 -> 1.17 GB (11.2 -> 1.86 GB per clip edited at 1080p); cold ingest 75.6 -> 68.6 s; cold 20-min 1080p30 export 259 -> 234 s (188 fps). Rejected: lower-QP all-intra (still 2-4 GB), x264 intra (CPU, and worse per byte than NVENC GOP 8 here), building edit-height proxies only for used ranges (needs a chunked manifest and lazy builds; the GOP change already meets the 1-2 GB target with no new moving parts).
Tests: the proxy test checks with ffprobe that the index's keyframes are the stream's and never more than 8 apart (NVENC and the libx264 fallback; x264 restarts its GOP at scene cuts); scrubbing [45, 3, 59, 20, 21, 7, 33, 33, 12, 58] equals in-order frames hash for hash; roto/depth/sheets unchanged. The flush path was hit only by the 4K bench (timing-dependent), not a test.
Note: proxies built before this are not reused (new key) and stay in `.kinetix-cache/proxy` until deleted. `bench/roto_spike.py` and `bench/eyes_parallel_spike.py` are historical: they read the pre-ADR-044 index.
Revisit: VideoToolbox/QSV/AMF honour `-g 8` without IDRs at every GOP start (untested here: the index then records sparser keys and the build notes it; correct but slower seeks).

**ADR-045 — A6 whisper on the GPU: pinned CUDA 12 cuBLAS, batched on CUDA**
Decision: a new manifest section `[runtimes]` pins native libraries taken from a wheel: `cuda12_cublas` = nvidia-cublas-cu12 12.9.1.4 (win_amd64, wheel sha256 pinned), of which only `cublasLt64_12.dll` and `cublas64_12.dll` are kept in `models/cuda12/` (each sha256-checked; the 553 MB wheel is deleted). `kinetix models --download` fetches it; `vendor.load_runtime` loads both by full path before whisper tries CUDA; missing, whisper falls back to CPU with the fix in its note, and `doctor` reports the whisper device. On CUDA, transcription uses faster-whisper's `BatchedInferencePipeline` (batch 8); CPU stays sequential.
Why (measured): ctranslate2 4.9's Windows wheel names `cublas64_12.dll` (read from the binary) and ships `cudnn64_9.dll`; torch here is cu130 (cuBLAS 13), so GPU whisper always fell back to CPU. Both cuBLAS DLLs import only `nvcuda.dll` (the driver), and whisper ran on CUDA without torch's cuDNN on the path: no 696 MB cuDNN wheel needed. `add_dll_directory` does not help: ctranslate2 loads cuBLAS by bare name with the default search, so the DLLs are preloaded instead. 12 s clip: CPU 7.0 s -> CUDA 1.0 s, same 30 words. 10 minutes of speech (the clip looped, scored per word against the clip's own transcript at its time modulo the loop): CPU 857 s; CUDA sequential 141 s (94.6 % of words match, start error median 9 / p95 65 ms); CUDA batched 6.7 s (89.4 %, 10 / 94 ms) -- the batched "misses" are words paired with their neighbour (timing slips at word boundaries), while the sequential run misheard a word 11 times; batch 16 is no faster. The speech test: 22 s -> 8.7 s. Measurement traps found on the way: comparing two transcripts of a looped clip by position or by difflib (autojunk drops repeated words; blocks pair loop k with k+n) measures nonsense.
Suite: 195 tests in 123 s (was 135-159 s), with the speech test at 6 s; part of that was found while chasing a slow depth test: agent shells set PYTHONDONTWRITEBYTECODE=1, so every run recompiled torch and librosa from source (fixed by a one-time compileall; AGENTS.md gotcha).
Revisit: Linux/macOS (the runtime is win32-only; Linux would pin the same wheel's .so files and preload with ctypes.CDLL); batched CPU (unmeasured); cuDNN if a future ctranslate2 needs its sub-libraries.

**ADR-046 — A7 proof: a reproducible head-to-head and stress suite**
Decision: `BENCHMARKS.md` records KinetixHTML vs HyperFrames 0.9.9 vs Remotion 4.0.540 on one composition written for all three by `bench/rivals/make.py` (clip + CSS-semantics grade + animated title + per-frame DOM progress bar, 1080p30, 12 Mbit/s), timed by `bench/rivals/run.py` as each tool's own CLI (cold / warm / one change, 10 s and 60 s) and verified on every output frame by a 12-bit frame counter burned into the clip. Rival pins: newest releases >= 14 days old, exact versions + lockfiles committed, installed with `--ignore-scripts`, telemetry off, every cache and temp folder pointed inside `bench/rivals/`. `bench/stress_spike.py` covers 9:16 / small / odd sizes, offline with `/lib` missing, and hard kills.
Why (measured): one-change re-renders 2.9 / 3.1 s vs 27.9 / 123.3 s (HyperFrames) and 43.9 / 240.6 s (Remotion); like-for-like full re-renders 3.9 / 13.4 s vs 22.0 / 122.4 s and 44.2 / 244.3 s; cold 9.8 / 19.2 s (proxy build included) vs 24.7 / 134.2 s and 55.5 / 261.7 s. All three are frame-exact on every frame and agree within 0.6-0.7 levels of 255. Stress found two AX defects, fixed: an odd size failed with a generic fix (now names `[1278,720] or [1280,722]`, tested); offline, `new_edit` returned 23 notes (~3.5K characters: now one note) and a GSAP edit said "gsap is not defined" when the tag was there and the file was not (now "/lib/gsap.min.js is not on this machine" + `setup-vendor`). Hard kills (mid-render, mid-proxy-build; via `uv run` and via the venv launcher) left 0 of 11-14 child processes alive.
Measurement traps on the way: in-page `performance.now()` is the runtime's virtual clock; the frame counter (not visual comparison) is what makes "frame-exact" checkable across tools.
Revisit: rerun with newer rival pins (HyperFrames ships daily); Linux (HyperFrames BeginFrame capture); a heavier composition (shaders, many layers) where CSS-only rivals cannot express the same picture.

**ADR-047 — A4 flow slow motion: a cached DIS flow pass, warped in tex()**
Decision: `flow(src, start, end)` stores, per source frame pair (k, k+1), forward and backward DIS flow (OpenCV, preset MEDIUM, computed on luma at half the proxy size) in ONE gray all-intra MP4 the size of the proxy: four quadrants F01.x | F01.y over F10.x | F10.y, each component square-root companded into codes 0..254 around 127 over +-256 quadrant px; pairs across a shot cut (and the clip's last frame) hold zero flow. A draw opts in with `flow: [k.video(flowFile), start]`; on a fractional source frame inside the range the runtime binds the pair's flow frame (`srcFlow`, decoded like any frame, part of the frame hash) and `tex()` warps both neighbours to time t with Super SloMo's linear approximation (both flows read at the target pixel: F_t0 = -(1-t)t F01 + t^2 F10, F_t1 = (1-t)^2 F01 - t(1-t) F10), then fades to the plain blend where forward and backward flow disagree (|F01 + F10(x+F01)| over 2 px + 0.5|F|). Flow units are quadrant pixels converted with the flow video's own size, so a 720p flow serves a 1080p render.
Why (measured, `bench/flow_spike.py` on Xiph 720p50 park_joy / ducks_take_off / old_town_cross, every other or 3 of 4 frames dropped and rebuilt, scored vs the real frame): blend 19.0 / 30.7 / 30.9 dB -> flow 24.6 / 30.2 / 33.7 dB at 0.5x; at 0.25x 17.8 / 27.4 / 28.0 -> 21.5 / 27.2 / 33.1 (SSIM on park_joy 0.45 -> 0.84). DIS presets at half size: ultrafast 3 ms, fast 9 ms, medium 29 ms per pair (both directions); full size is 4x the cost for less than medium-vs-fast. Storage (`bench/flow_roundtrip.py`): linear +-128 px lost 0.6 dB, sqrt +-256 0.02 dB; through the real chain (qp 4 store -> NVENC GOP-8 edit proxy -> decode) 0.17 dB, so no 16-bit split is needed. The consistency fade: plain flow LOST to blending on ducks (small chaotic water motion, 30.23 vs 30.65 dB); a fixed px tolerance helped ducks but cost park_joy up to 0.9 dB (flow error grows with motion), the motion-relative one gained 0.1-0.25 dB on park_joy and ducks and cost 0.03 on old_town_cross, and makes flow beat blend at 0.25x on all three. End to end (`bench/media/slowmo/edit.html` through MCP: flow 5.9 s for 100 pairs, export, `bench/flow_dogfood_score.py`): in-betweens 25.2 dB / SSIM 0.83 vs blend 19.5 / 0.57; the 480-frame export ran at 289 fps with draw at 0.12 ms/frame (the warp is free next to the encoder). Known answer (`tests/test_flow.py`, a texture panning 8 px/frame vs truth at 2 px/frame, rendered in the page): half 60.8 dB, quarter 67.5 dB, blend 23.5 dB; whole frames and frames outside the range are pixel-identical to drawing without flow.
Rejected: forward splatting / softmax splatting (needs compute or point rendering, not one fragment shader); a learned interpolator (RIFE/FILM: a new model tier and licence for a few dB more, revisit if slow-mo becomes a flagship look); flow inside the edit's own proxy (would tie it to the render height).
Revisit: GPU flow (NVIDIA Optical Flow SDK or a WebGPU pass) if long slow-mo ranges make 20 pairs/s the wait; the director (A5) should run `flow` on its own slow sections; motion blur from the same flow for footage that moves.

**ADR-048 — A4 motion blur from a layer's own move (`motionBlur`)**
Decision: `s.draw(r, { motionBlur: true | shutter })` (true = 0.5, a 180 degree shutter). When a frame has such a draw, the runtime records frame f - 1 as well (planning: no rAF ticks) and then f again, so GSAP/CSS/DOM end on f; each draw has a slot (scene + order) that finds its own previous pose. In execute, the layer's matrix now and at the shutter's open (f - shutter, the matrices linearly interpolated) give a covering quad and two uv maps; a second fragment tail averages the author's own `pixel()` at N points between them (N = moved px / 1.5, at most 64; under 1.5 px the draw is unchanged). The previous pose and the shutter are part of the frame hash.
Why: open code has no keyframes to differentiate, so re-running it is the only source of truth for "where was this layer"; recording costs ~0.03 ms and only blurred frames pay it. Calling the author's `pixel()` per tap means every shader, extra texture and fit gets blur with no author work; drawing a covering quad keeps the trail of a small flying layer that would otherwise be clipped at its current footprint. Trailing shutter (f - s .. f) instead of centred: it needs no frame f + 1 and the lag (half the shutter) is below what reads as late.
Measured: known answer (`tests/test_motion_blur.py`): a 20 px bar at 40 px/frame matches the exact box-averaged profile within 0.8 levels mean / 9.3 max (the tap staircase), brightness ratio 1.000, centroid 10 px behind; a still layer, a scene's first frame and whole-frame keys are pixel-identical / distinct as they should be; preview parity still holds. Cost (`bench/media/mblur_*`, 1080p60, full-frame layer moving ~150 px every frame, ~50 taps a pixel): export 192 vs 204 fps without blur, one run each (inside the +-20 % clock noise). Looked at (`bench/media/mblur/edit.html`): a 1400 px whip with a punch-in smears like a camera; a flying title streaks along its path.
Rejected: blur from optical flow for this (that is footage motion, already in the footage; flow-based blur for retimed fast-forward stays a backlog idea); a velocity buffer post pass (needs per-layer velocity targets; the per-layer tail is exact for affine moves and simpler).
Revisit: rotation-heavy moves (taps lerp uv along a chord, not the arc: fine per frame, visible only for > ~30 degrees per frame); stateful rAF edits get no prior pose for rAF-driven state (recorded as planning).

**ADR-049 — A4 match cuts from the analysis' flow samples**
Decision: `match_cuts(folder, top)` ingests (cached) and ranks cuts between clips where a move carries across: `director.moments` turns each clip's 8 Hz flow samples into ~0.5 s windows inside one shot, kept only if moving >= 0.05 frame-widths per SECOND (per second, so 24 and 30 fps clips compare) in a steady direction (|mean vector| >= 0.8 x mean |vector|), strongest first, >= 1 s apart, <= 120 per clip; `director.match_cuts` scores all pairs at once (numpy: cos(angle) x slower/faster speed), drops same-shot pairs and anything under 0.5, and lists each pair of clips once, in its best direction. No new pass: the analysis already has the samples.
Why (measured): synthetic known answers (`tests/test_match.py`: a 30 fps and a 24 fps clip at the same per-second speed score > 0.99; rendered noise-texture pans, the rightward pans pair and the cut-in fall never pairs with them); 20 clips x 5 min rank in 0.46 s. Dogfood through MCP on 7 real clips (montage + Xiph + pan_left, `bench/media/matchdog`): 5.6 s cold-ish, 2 KB reply; looked at every cut (`bench/media/matchdog/edit.html`): ducks -> park_joy and wolf -> park_joy carry a camera drift through the cut; dance pairs match a dancer's sway (weaker). Found while dogfooding: every match came twice, mirrored (A->B, B->A): half the list was redundant, now one per clip pair; `bench/media/pan/pan_right.mp4` is not a pan (locked-off, butterfly moving): zero moves is the right answer.
Rejected: matching subject position/shape (needs saliency or masks; the flow match is the cheap 80 %); per-frame flow for this (8 Hz is enough for 0.5 s windows).
Revisit: weight camera moves (whole-frame coherent flow) over subject moves; the director (A5) should place one or two per minute on beats.

**ADR-050 — A5 part 1: drafts use flow, motion blur and match cuts; two planner fixes**
Decision: (1) `draft` runs ONE flow pass per clip over `director.slow_spans` (the source frames each shot reads below 0.5x, integrated like k.ramp, merged per clip when < 0.5 s apart) via `flow.flow_ranges` (one video, `ranges` [start, end, offset]; the runtime's `flow` option takes `[video, ranges]` as well as `[video, start]`), DIS FAST for drafts, MEDIUM for the `flow` capability. timeline.json `flows: {clip: [src, ranges]}`; the engine passes `flow: FLOWS[cut.clip]` and the runtime finds the range. (2) The footage draw has `motionBlur: local > 0` (never on a shot's first frame: the previous pose is another shot's). (3) The planner replaces an ordinary non-drop, non-breath cut with a match cut when another clip has a steady move within ~30 degrees (cos >= 0.85) of the outgoing shot's last 0.5 s ON SCREEN, playable at 0.5-2.5x to match the on-screen speed (no clamping: a clamped speed is not a match), fitting inside its shot, reusing no footage; at most one per 20 s; no whip on it; `match` (the cos) in timeline.json. (4) Fixes found on the way: `_pick` summed the overlap with every used range for every candidate (O(candidates x cuts)): 112 of 114 s of a 5-minute one-clip draft; now a per-clip coverage prefix sum, same plan byte for byte, 3.2 s warm. `cut_times` after a drop between beats added one period from the off-grid drop and every later cut inherited the offset (lint: a cut 4 frames off the grid): now the next beat after t + MIN_SHOT_S.
Why (measured): flow pass for a 5-minute draft (148 spans, 2,434 pairs): one call per span 136 s (0.6 s each in process starts: two ffmpeg spawns + analysis read); one per clip with 8 threads, half-size gray straight from ffmpeg (`proxy.half_gray`, -threads 1: the RGB pipe + numpy luma decoded 93 frames/s across 8 threads) and a bounded queue overlapping the encoder: MEDIUM 70 s (DIS-bound, 35-46 pairs/s on this footage), FAST 24 s + 2.7 s encode. FAST vs MEDIUM with the consistency fade on the three truth clips: -0.53 / -0.36 / -0.19 dB (still +5.2 dB over blending on park_joy). 10 s montage draft: 6.7 s cold, 1.3 s warm; lints 100. Export of that draft: 179-186 fps with flow + blur vs 238-241 without (cache-busted repeats): the cost sits on drop frames, where a 0.25x hang (flow per tap) meets the punch blur; above the 150 fps budget. Looked at: at full size the blended hang frame doubles a raised hand and hair edges; the flow frame does not. Match cuts: first version matched a montage file into itself (same scene, other shot: a jump cut, seen in a 5-minute draft), so drafts now require another clip; 60 s, 7 real clips: one match (bunny's leftward drift into park_joy's pan, 0.82x).
Found, not fixed (pre-existing, reproduced with match cuts off): on a 60 s song with more than MAX_DROPS = 16 drop candidates, the 16th and 17th strongest swap between the source music and the export's re-encoded audio, so lint flags one "dead drop" and one off-grid drop cut (score 89). Needs an analyzer change (a relative threshold or a margin at the cap) and a re-check of every draft: its own item.
Tests: slow spans (known frames, merge, float edge), a drop between beats keeps later cuts on the grid, match cuts continue the move at the on-screen speed ratio and are spaced; the existing draft test exports and lints 100 with all of it on.

**ADR-051 — Drops with hysteresis: a re-encode cannot flip lint's verdict**
Decision: `ears.listen` reports three drop sets: `drop_frames` (unchanged: the <= 16 strongest rises > DROP_MIN_RISE; the director cuts on these), `firm_drop_frames` (those with rise >= MIN + DROP_MARGIN) and `soft_drop_frames` (rise >= MIN - DROP_MARGIN, up to 64). Lint demands a cut or hit on firm drops only, and counts a cut on any soft drop as on the grid. DROP_MARGIN = 0.01. EARS_VERSION 2 (export ears re-analysed); clip analysis unchanged.
Why (measured): a 60 s draft scored 89: one "dead drop" at 24.35 s and one off-grid drop cut at 55.65 s. On that song all 18 spaced candidates rise 0.204-0.236 (the threshold is 0.2): the 16th/17th strongest swapped between the source music and the export's re-encoded audio, whose rises differ by <= 0.002, so the planner cut on a drop the export did not list and the export listed one the planner never saw. No single threshold or cap can be stable when every candidate sits near it; two thresholds 5x the noise apart can. After: both 60 s drafts (with and without match cuts) lint 100 from the same exports. Test: synthetic energy with a 0.3 and a 0.205 rise -> one firm, one soft; a missed firm drop is still flagged; a cut on an off-grid soft drop is clean with the soft list and flagged without it.
Rejected: raising DROP_MIN_RISE or a relative threshold (moves the boundary, keeps it: measured rises cluster); the planner reading drops from the export (it plans before there is one).

**ADR-052 — Audio in-points, lengths and gain curves; drafts give a talking clip a voice moment**
Decision: `k.audio(src, {at, gain, from, length})`: `from` seconds into the file, `length` edit frames, `gain` a number or `[[editFrame, gain], ...]` joined linearly (held outside). The export maps them to `atrim=start:duration, asetpts, adelay, volume='<piecewise expr in t>':eval=frame` (`export.gain_filter`); the preview plays the same curve (`gainAt`, clamped to 1) and stops at `length`. Drafts: when whisper runs on the GPU (`ears.whisper_off_gpu()` == ""; doctor uses the same check), every clip with audio other than the music is transcribed (cached), the one with the most words (>= 6) offers `director.voice_run` = the first 2.5-7 s run of whole caption phrases inside one source shot that ends a sentence; `voice_window` puts it at a cut (calm sections first) ending on a beat, clear of drops (1 s before, 0.25 s after) and the title, at most a third of the edit; the planner drops the cuts inside, reserves those source frames, and the engine plays the clip's sound (`from`/`length`), ducks the music to 0.25 with 0.2 s ramps, captions it word by word (`captions.json`, K.caption) over a darkened floor. `analyze(words=True)` is now the plain analysis plus a transcript layer (it used to redo everything under another key: a 20-minute clip's eyes pass alone is ~1 min). On the CPU the draft says "no voice moment: whisper would run on the CPU (...)".
Why (measured): tone known answer (`tests/test_audio_mix.py`): in-point, start, fade and end land within 0.03 RMS of the exact envelope. Dogfood (`bench/media/voice60`, 60 s, talk + montage + music): one voice moment "Nobody tells you this. The first edit is never the edit." at 17.0-21.3 s; export audio decoded seek-free: music x0.242 in the window (target 0.25), 0.996 outside, voice RMS 0.0996 vs 0.0998 in the file (full level, 6-9 dB over the ducked music), talk lag 0.3 ms; lint 100 on the first 40 s; captions legible at full size. Found on the way: a drop 0.43 s before the voice lost its rise to the duck and lint called its cut off-beat (now 1 s clearance); a 3.3 s line in a 4.5 s edit made the export speech and left no beat to judge (now <= 1/3 of the edit); measuring with `ffmpeg -ss` on AAC files is not sample-accurate (46 ms steps): decode from the start and slice.
Also: exports can no longer hang. Every wait in `exportSegments` (a frame's render, the encoder's 'dequeue', the flush) ends within 60 s with the frame named, or at once when the encoder reports an error: a draft's export waited > 10 minutes at frame 2993.
Open (pre-existing, reproduced on the runtime before ADR-047; RESOLVED in ADR-053): that frame stalls/crashes the renderer: the first frame of a whip into `example_dance.mp4` at 3.36 s (proxy frame 84) in the 60 s voice60 / match60 drafts; not with the whip removed, not with the outgoing texture from another clip at a constant frame, not in an isolated 12-frame replay. Repro: draft `bench/media/voice60/clips`, export (now fails in ~77 s naming frame 2993), or step frames 2985-3000 with `export.opened` + `seekFrame` ("Target crashed").
Tests: `test_audio_mix` (filter + known envelope), director voice_run / voice_window / plan known answers, and a SAPI-voiced draft whose page plays exactly the planned tracks and shows the words mid-moment.

**ADR-053 — Texture frames are clamped; the decoder rejects frames a clip does not have**
Decision: `textures: { name: [video, frame] }` clamps `frame` to the clip (rounded, held at the last frame past the end), as a draw's `frame`/`time` already did; `resource.decode(k)` rejects any k outside 0..frames-1 with the clip and range named instead of waiting.
Why (root cause of ADR-052's open stall): the draft's whip passes the outgoing shot's frame as `Math.round(frameOf(sourceTime))`. A run shot ramping up to 2.2x reached 326.83 of example_bunny.mp4 (327 frames): frame 327 was requested and the decoder waited for a frame it never produces (in export: a hang, now cut off by the 60 s guard; via seekFrame the renderer crashed). It needed exactly that clip ending inside the whip window, which is why removing the whip, or pointing `from` at another clip at a constant frame, made it disappear, and why it predated A4. Measured after: frames 2985-2996 render; the full 60 s voice60 draft exports in 23 s at 186 fps and lints 100. Test: `test_recipes` renders a transition whose outgoing texture asks for frame 45 of a 40-frame clip: identical to frame 39.

**ADR-054 — Drafts grade with the footage's own palette; the title box holds its motion**
Decision: `api.palette(clips)` decodes 8 evenly spaced 160 px frames per clip from the cached proxy (`sheet.proxy_tiles`, one ffmpeg call a clip), drops near-black and clipped pixels, and returns the chroma (rgb / luma - 1) of the darkest and brightest quarter; `director.palette_look` turns them into kx_grade's `lift` (shadows toward their hue, |lift| <= 0.05) and `gain` (highlights toward theirs, <= 0.08), full strength at chroma 0.15 and proportionally less below (near-gray footage stays near neutral instead of having a cast normalised up). timeline.json `look` gains `tint` (1 = on, 0 = neutral), `lift`, `gain`; the footage and whip shaders grade with them. "More than one look" = one parameter an agent sweeps with `variants /look/tint`, not a menu of presets (an edit is code; the plan's "Not doing: preset templates").
Why (measured): montage: shadows red-warm (0.39, -0.10, -0.16) -> lift (0.045, -0.012, -0.018); Xiph park footage: green shadows, sky-blue highlights; 0.6-1.2 s per draft. Looked at with `variants`: tint 1 warms the wolf's shadows to brown and the dancers' blacks slightly, cohesive, not filtered. Tests: gray -> neutral, strong hue capped at PALETTE_LIFT, faint hue -> proportionally faint; a synthetic blue-shadow / orange-highlight clip reads back as such.
Also found while looking (pre-existing): the title's exit (letters rise 70 px) and entry (from 110 px below) were sliced at the edge of the captured `#title` box (stray bars mid-exit). The box now has 130 px vertical padding (symmetric: same centre); frames show whole letters leaving.

**ADR-055 — A8: whisper stays loaded across a draft; one spoken clip per test session**
Decision: `ears.whisper_loaded()` keeps the whisper model between transcriptions inside the block and frees it on exit (one CUDA model at a time still holds outside); `draft` transcribes its talking clips inside one. Tests: a session fixture `talk` (Windows SAPI, made once) serves the captions and the voice-moment tests with identical bytes, so the second finds its analysis and transcript in the content cache.
Why (measured): two clips transcribed 3.46 s with a load each, 1.79 s with one load (more clips save ~2.5 s each). Voice-moment test 6.4 -> 4.1 s. Suite: 128 s wall (220 tests; runs vary 123-140 s), inside the 150 s budget (ADR-041) but not under the 120 s A8 target. Where the rest goes (`--durations=0`, summed): 9 tests >= 3 s = 52 s (real depth/roto/whisper passes, the draft exports: regression guards, kept), 30 tests of 1-3 s = 51 s (each a small export or page render), 76 short ones = 22 s; collection + imports ~6 s. No single cut reaches 120 s without either parallel workers (measured -19 % and rejected in ADR-041: a dependency and four Chromes contending for one GPU) or merging tests into fewer, less legible ones.
Revisit: when the suite nears 150 s, share one exported edit between the 1-3 s export tests (as test_recipes shares one page), or re-measure xdist with a GPU-bound group pinned to one worker.


**ADR-056 — A9 lean audit: a real agent session timed; what made it slow or confused, fixed**
Method: a fresh HTTP MCP server, cache-cold copies of six real clips (`bench/media/a9`, 60 s of music, a talking clip), driven as an agent: draft -> review -> patch (thin the drop clusters) -> review -> variants (/cuts/40/src) -> patch (title) -> review -> patch (look/punch) -> review -> export. `bench/mcp_call.py` logs every call (KINETIX_MCP_LOG: start/end, reply chars); `bench/bench_draft.py` splits a draft into its passes.
Session 1 (before): 206 s wall, 114 s of tool time (draft 38.6, first review 36.3 = a full export + lint, punch review 25.9), 10.4K reply chars, plus 16.4K of tool list + instructions loaded up front. Found:
1. Review numbered cuts as the export showed them ("cut #34") while timeline.json had that shot at /cuts/40: an agent patching "#34" changes the wrong shot. I mapped it by hand from `cut_list`, which had no indices. Fix: with a timeline.json, review names each seen cut by the timeline cut starting within 2 frames ("#40" = /cuts/40; a cut inside a clip's own footage is unnumbered), on the sheet, the map and in each moment's new `cut` field; `cut_list` lines start "#i"; (frame, index) pairs keep it right when an agent appends a cut out of order. Without a timeline nothing changes.
2. Patching /look/punch re-rendered every segment (25.9 s): the engine passed `reach: LOOK.punch` on every frame although the shader ignores it below punch 0.01, so every frame's draw commands (= segment keys) changed. Now `reach` is 0 where the punch is: pixels identical, and the patch re-renders only the drop segments (5.6 s). Test: the draft test adds a drop, patches the punch and requires <= 2 of its segments to re-render (5 of 5 without the fix). Rule: a value that changes no pixels on a frame must not reach that frame's commands.
3. Drafts were slower than the budget table said (10 s montage: 9.1 s with passes cold, 2.7 s fully warm; budget 6.7 / 1.3), and not because of flow, whisper or palette: `media.probe` spawned ffprobe ~40 times a draft (2.0-2.6 s even warm), the faces under the title were found one `faces` call per frame (each re-probing and spawning ffmpeg: 3.9 s cold), and the palette was decoded on every draft. Fixes: an in-process probe memo on (path, size, mtime_ns), the sha256 memo's rule; one `faces` call per clip; the palette cached by proxy; palette overlapped with whisper and flow with faces in two threads. After: montage 9.1 -> 4.2 s passes cold, 2.72 -> 0.15 s warm; 60 s six clips 7.7 s / 0.33 s; through MCP the cold draft 38.6 -> 18.5 s.
4. Git Bash agents pass `/c/Work/...` over MCP, where no shell converts it; Python read it as `C:\c\Work` and said "no such folder". `capabilities.call` converts MSYS paths in src/folder/edit/out on Windows when the drive path exists and the literal one does not (test).
Surface: 22 -> 18 tools. `inspect_frame` / `render_frame` folded into `inspect_frames` / `render_frames` (one frame comes back alone at full size with its width/height: the pixels for roto points stay), `lint_edit` into `review` (a superset at the same unchanged cost, 0.27 vs 0.23 s; Review gained `cuts`/`beats`), `preview_proxy` dropped (ingest/analyze build proxies; its docstring still said all-intra after ADR-044). Every docstring rewritten to when / cost / how to use the result in ~6 lines; INSTRUCTIONS describe the loop in 1.1K (was 2.0K). Tool list + instructions 16.4K -> 12.7K chars.
Code: the draft engine (~220 lines of HTML/JS/GLSL) moved from a Python string to `runtime/draft.html` (director.py 999 -> 781 lines). api.py stays one file: it is the surface (each capability beside its result type and docstring, five sections); a split means a re-export layer or rewriting ~200 `api.x` call sites for no behavioural gain.
Session 2 (after, same steps, new cold copies, `/c/...` paths on purpose): tool time 114 -> 64.9 s (draft 18.5, first review 29.2, patch reviews 5.4 / 4.3 / 5.6, variants 1.5), replies 11.3K chars (the cut indices). A 60 s edit's loop fits the 3-5 min target with room; for a 5-minute edit the first review's full export (~18,000 frames at ~190 fps, ~95 s) is now the largest single wait.
Rejected: a `fast`/skip flag on `draft` for flow, whisper and palette. With the waste gone those passes cost 4-8 s once per edit, against a first review that exports for 30+ s; and a draft made without them cannot gain them later without redrafting into a new folder, losing the agent's patches. Caching and overlap gave the speed without the feature loss.
Revisit: start the first export in the background when `draft` returns (the agent reads the reply for ~5-15 s; review would then find most segments rendered); drafts give all 16 drops the same punch + shake + negative frame, which reads as monotone in a 60 s edit (a taste item for the director: scale the hit with the drop's strength).

**ADR-057 — B1 Studio: one page over timeline.json; edits are patch ops with exact speed math**
Decision: `kinetix studio <edit>` serves `/__kinetix/studio` (runtime/studio.html, vanilla, no dependencies) next to the edit. The edit plays in a same-origin iframe through its OWN player controls (#k-scrub / #k-toggle), so audio sync, latest-wins seeking and the rAF-state reload stay one implementation; a Canvas2D timeline draws `/__kinetix/studio/model` (cuts in time order with their timeline index #i = /cuts/i, drops D1.., markers, the music's beats and energy from the cached analysis, thumbnails from the clip proxies via /thumb). Every edit is a POST to /__kinetix/studio/edit ({kind: split|roll|delete|marker}) that `studio.ops_for` turns into JSON Patch ops applied by `api.patch` (logged, `undo`-able by agents and the page alike, with a `test` op on the cut's `at` so a lost race fails instead of landing on a moved cut); /undo calls `api.undo`. The page polls /key (timeline.json size + mtime, 2.6 ms) every 0.3 s and on any change reloads the model and the player at the same frame (kinetix.js RESUME).
Why: the GUI never edits code (PLAN Phase B): a person and an agent change one file through one op log, so sync and undo come free. Ops are computed in Python with the director's own speed math rather than re-implemented in JS. A split keeps the speed curve exactly by shifting the stops and keeping the last stop at or before the split at a NEGATIVE frame (K.key interpolates across it); re-anchoring a stop at 0 bends an eased segment. (The same mistake in a first version of the earlier roll, pinning the first stop to frame 0, put the source 0.22 s off; the test caught it.) A roll is the split's second half (later) or the shot reaching back at its first speed (earlier); delete removes the cut and the shot before plays on: no ripple, because the music is the timeline's clock and closing the gap would pull every later cut off the beat. Polling over SSE: no streaming machinery in serve.py, survives a server restart, and 0.3 s is below what reads as a delay for a change someone else made.
Measured (60 s draft, 67 cuts): model 30 ms (21 KB), edit + undo round trip 36 ms, cached thumbnail 2.7 ms; an agent's CLI patch showed in the open Studio at the same playhead.
Tests (`tests/test_studio.py`): a split replays the source time of the original curve to 1e-12 (eased segment included) and the runtime's own k.ramp agrees on the shifted stops to < 1e-9; rolls keep what plays after the cut (both directions) and land on the frame grid; deletes (middle, first); bad requests answer 400 with a fix; the page's own S key and Ctrl+Z land as patch + undo and restore timeline.json byte for byte.
Also found while looking at it (pre-existing runtime bugs, fixed): (1) in a browser without HTML-in-Canvas (the foreignObject fallback) every k.html layer failed "zero size": the element sat inside <canvas>, whose children such a browser does not lay out. Fallback layers now live in an invisible box the canvas's size: pixel-identical to HTML-in-Canvas (test forces the fallback with --disable-blink-features=CanvasDrawElement; it failed with the original error before). Every plain preview outside the export's Chrome had hit this. (2) the stage was centred by a grid track that grew to 1920 px, so in any window narrower than that it scaled about a centre off to the right; now translate(-50%, -50%) scale(s). director.EASES now mirrors the runtime's eases (unknown = linear, as K.key) so Python speed math matches any ease an agent writes.
Rejected: SSE push (above); editing edit.html from the GUI (code is the agent's and the person's to write freely); a ripple delete (above); a second player implementation in the Studio.
Revisit: title / voice / caption spans as their own tracks (with B4's effect stacks); scale each drop's hit with its strength (ADR-056).

**ADR-058 — B2 multi-apply: a [selector] token inside patch paths, not a new tool**
Decision: one token of a patch path may be a selector in brackets where the path reaches an array: `{"op": "replace", "path": "/cuts/[drops]/whip", "value": 0}`. `timeline.expand` turns it into one concrete op per selected item before `patch_file` applies them (all or none) and logs them, so history, undo and the test-op race guard see only ordinary ops. Grammar, joined by commas: `3`, `2-5`, `all`, `every:N`, and on cuts `drops` (drop: true), `section:NAME`, `clip:NAME`, `beats:N` (cuts starting within a frame of every Nth beat of the timeline's music, read lazily from the cached analysis). Removes run from the last item back so their indices stay valid; an add whose selector is the last token is refused (inserting at many indices is ambiguous); one selector per path; a selector that names nothing is an error with the grammar as its fix. Patch replies list at most 40 paths plus `ops`, the concrete count. Studio: Ctrl/Shift-click builds a selection; X deletes all of it in one patch (`delete_many_ops`: last first, each against what the ones before left); `A` opens an apply bar: "<selector> <field>=<json>", or "<field>=<json>" for the selection, or a bare selector to select; `/__kinetix/studio/select` resolves the selector with the same `timeline.select` as the patch, so the cuts that light up while typing are the ones that change.
Why: PLAN B2 asked for "type 1,2,4,6 / drops / all / beats:4 -> one patch". Putting the grammar in the path gives agents the same power with no new tool (the A9 rule: a tool must earn its place in every agent's context) and keeps one implementation for both doors. RFC 6901 array tokens are only digits or "-", so a bracketed token can never be read as an index. Measured through MCP on the 60 s draft: `/cuts/[drops]/speed/0/1` = 16 ops in 11 ms; in session 1 thinning the drops took nine hand-indexed ops. A typo (`secton:run`) answered with the full grammar.
Tests: every grammar part against a 5-cut fixture (beats:N within a frame of the grid), expansion and reverse removes, six error cases, patch logs concrete ops and undoes them; Studio: multi-delete, apply, the select endpoint and an apply over HTTP that whips exactly the cuts the preview named.
Rejected: a separate `apply` capability (one more tool for what a path already says); evaluating selectors in the page (two implementations would drift).

**ADR-059 — B3 directives: Studio notes reach the agent through `review`; no new tools**
Decision: in the Studio, N opens a note bar at the playhead; dragging on the picture boxes what the note means (x, y, w, h in 0..1 of the frame, measured against the edit's own stage inside the player). Enter appends `{frame, at, beat, cut, clip, src, region, text, done: false, reply: ""}` to `directives.json` next to edit.html as a logged `api.patch` (the file is created on the first note). The note records what was on screen (cut index, clip and source second, nearest beat), so it keeps its meaning after cuts move. `review` reads the pending notes: they are the first moments on the sheet (notes on one frame share a tile, "note #0 #1: ..."), their boxes are outlined in amber on the tile, and the reply lists them as `directives` (index, frame, cut, text, region; at most 12). The agent resolves a note with `patch` on file="directives.json" (`/notes/<i>/done` true, `/notes/<i>/reply`; `[all]` works); the next review stops showing it and the Studio shows the reply in its footer at that frame, the box dashed grey, the flag grey. The Studio's poll key now covers timeline.json, directives.json and edit.html, so an agent's code edits reload the player too.
Why: PLAN B3 sketched `directives` / `resolve_directive` tools; by the A9 rule a tool must earn its place in every agent's context. An agent already calls `review` after every change, so that is where a person's request belongs, ranked above anything the lint found; resolving is a patch, so it is logged and undoable like everything else. No snapshot is stored with a note: the review shows the current frame with the box, which is what the agent fixes, and cut/clip/src say what the person saw.
Dogfood (b2-draft, built-in browser + MCP): the person wrote "title is too small and grey: make it bigger and warmer" with a box over the title; the agent's review showed it first with the box; the agent changed the title CSS (132 -> 176 px, warm), and the lint answered 92 (type over a face at 6.0 s); upper third: 92 again (the dancers' faces at 7.5 s); 152 px in the lower third: 100. It replied with that, and the reply showed in the Studio. The review and lint together kept the person's request from costing the edit.
Found on the way and fixed: (1) two notes on one frame shared a tile but only the first (box-less) note's box was looked up: boxes are now gathered per frame; (2) the Studio's playhead adopted the player's slider value, which a latest-wins seek walks through (0 on the way to 12), so a note written right after an edit landed on frame 0: the Studio now owns the playhead, follows the player only while it plays, and takes a person's drag on the player's slider from trusted input events; keys inside the player are captured for the Studio (nothing steps twice).
Tests: a note keeps cut/clip/source/beat and clips its box to the frame; bad boxes and empty notes refused; notes come first on the sheet and share a tile per frame (a finding a frame away adds none); `sheet.build` draws the box exactly (pixel edges on a flat tile); a review lists a pending note and stops after a `patch` marks it done; the Studio page's N + typing lands the note at the playhead (deterministic after the playhead fix, three runs).
Rejected: `directives` / `resolve_directive` tools (above); a frame snapshot per note (stale after the next change; the review renders the current frame).

**ADR-060 — B4 effect stacks, cubic-bezier eases, the curve editor; MCP drafts render ahead**
Decision (effects): a cut's `fx` is an ordered list `[{"fx": "kx_chroma", "on": true, "amount": 0.012}, ...]` in timeline.json. The draft engine (runtime/draft.html) has an `FX` table, effect name -> [default params, GLSL that changes `c` at `uv`], for 12 toolkit functions that make sense on a whole shot (zoomblur, dirblur_deg, chroma, grade, contrast, halation, vignette, ink, halftone, invert, speedlines, grain); each effect that is on runs as ONE `s.post` pass after the shot is drawn, in order, so it sees the one before (a blur after a grade blurs the graded picture), before the title and the finish. Missing params take the defaults; a typo fails the page with the path and what would have worked (`/cuts/0/fx/0: no effect "kx_invret"; one of ...`). An effect that is off, or a cut with no `fx`, adds no command, so its frames' commands (= segment keys) are exactly what they were without it. Names are the toolkit's own (kx_*), so an agent has one vocabulary; the table is plain engine code, open to extend.
Why: PLAN B4. Post passes instead of one fused shader: spatial effects (zoomblur, chroma) read `tex()`, which in a fused shader is the ungraded source, not the previous effect's result; a pass per effect is the stack people expect from After Effects. Measured (bench/fx_spike.py, 60 s six-clip draft, fresh renders at unused bitrates, two runs each): no stack 183.8 / 190.8 fps, zoomblur + grade + grain on every cut 183.4 / 183.0 fps; draw 0.17-0.19 -> 0.20-0.21 ms/frame against a 3.9 ms encoder wait. Switching the stack off re-rendered 0 of 60 segments; one cut's value changed re-rendered its 2. (A first run said 60: kinetix.js had been edited mid-run, which changes the runtime hash in every segment key. The plan hashes were identical: diagnosed, not assumed.) Patches and selectors reach the stack like any path: `/cuts/[drops]/fx` (add), `/cuts/[drops]/fx/1/on`.
Decision (eases): an ease may be CSS's `cubic-bezier(x1, y1, x2, y2)` (x1, x2 in 0..1) wherever a stop takes one: K.key, k.ramp, director.key/consumed_s. It stays a string, so the stop's shape `[frame, value, ease]` and every type-kept replace are unchanged: no format change for files that exist. kinetix.js `bezier` and director.py `bezier` are the same operations in the same order (Newton from t = u, 8 steps; bisection where the slope is flat; one strict number pattern), so the page and Python get the same doubles; parsed once per string (a Map, functools.cache), not per frame. Unknown names, malformed strings and x out of range are linear on both sides (also fixed: K.key took `ease["toString"]` as an ease).
Why: the curve editor's handles are a bezier, and CSS's syntax is what agents and people already know. Tests: closed forms (control points on the diagonal = u; x1 = 1/3, x2 = 2/3 = the Bernstein cubic; x1 = x2 = 1 = the bisection path; CSS `ease` at 0.5 = 0.8024034); the page's K.key == director.key exactly at 98 points for four curves, k.ramp == consumed_s to 1e-12, and a ramp against its closed-form midpoint sum to 1e-11.
Decision (Studio): E opens the cut inspector under the player: the shot's speed curve drawn with the edit's own K.key (what you see is what renders), stops and bezier handles dragged with the mouse (real time is a detent, double-click adds a stop on the curve, right-click removes one; named eases show their easings.net bezier until a handle moves), the source seconds the curve plays shown live and red when it runs out of footage. A drag edits a local copy; mouse-up sends ONE `speed` edit: Python checks the stops, refuses a curve that plays past the clip's end (it would freeze the last frame; the next cut stays put, the music is the clock), and patches with a test op on the old curve. Beside it, the effect stack: tick or 1-9 toggles, arrow moves earlier, x removes, a menu (the page's own `FX`, exposed as `window.kxEffects`) adds one with defaults; `fx` edits are guarded patches too; values go through the apply bar (`fx/0/amount=0.2`). Cuts with effects on show "fxN" on the timeline.
Decision (ahead): in the MCP server (`session.activated(ahead=True)`), `draft` queues the first `export.render` on the session's browser thread and returns without waiting. The thread runs one job at a time, so the agent's `review` queues behind it and finds the segments rendered; a failure there is the page's error, which the review reports itself. `watch`, the CLI and the tests do not work ahead.
Why (measured, bench/ahead_session.py through MCP, 60 s six-clip draft): draft 4.3 s, 10 s of reading, then review 8.9 s (lint 100); rendering every segment of that edit alone is 20.5 s, which the first review used to pay before linting (ADR-056: 29.2 s). Test (inside the draft test, which also stops exporting the same edit twice at two bitrates): with ahead on, the first export after a draft renders 0 segments (5 with it off). Suite: 148-153 s warm (257 tests), 176 s with cold model loads: at the 150 s line, so ADR-055's Revisit is next.
Also: the loopback server printed a ConnectionAbortedError traceback after every CLI render (Chrome closing idle keep-alive connections); `handle_error` drops those three connection errors and still prints anything else.
Rejected: a fused single-pass stack (wrong order semantics for spatial effects, no measurable speed to win); effects as a new capability or tool (they are data a patch reaches); a JSON array ease ([x1, y1, x2, y2]) (a new stop shape every reader and type-kept replace would have to learn); deriving effects from GLSL signatures automatically (signatures do not say which argument is the picture or what a sane default is).
Revisit: per-effect keyframes (an amount that animates across the shot) when a person or agent asks; effects on spans that are not cuts (title, captions) with B5's tracks.

**ADR-061 — Suite back under budget: closing a loopback server no longer waits out a poll**
Decision: `serve.serve` runs `serve_forever(poll_interval=0.05)` (SHUTDOWN_POLL_S). `shutdown()` blocks until the serving loop next wakes; at socketserver's default 0.5 s that was ~0.25 s on average per closed server. A warm session keeps 4 tabs (MAX_TABS), each with its own server, so every new edit past the fourth closed one: a look at a fresh edit cost 513-800 ms instead of ~290 (bench/bench_look.py; the same edit looked at again: 165-175 ms). An idle wake-up every 50 ms is one select() per server.
Why (measured): the suite was 148-153 s warm (176 s with cold model loads) against 150 s after B4. ADR-055's Revisit assumed the 1-3 s tests were small exports to share; a probe logging every export's frames and encode time across the whole suite (31 exports, 2,634 frames) found only 12.2 s of encoding in total, so sharing exports could save a few seconds at most. The time was in opening edits: ~100 tests each use a new folder, so a new tab, and past four tabs a 0.25 s wait to close one. After: 125 s and 132 s gate wall (lint + types + 258 tests), the same tests. Agents gain the same per new draft or edit opened in a long MCP session. Test: five servers each close in < 0.15 s (0.51 s with the old poll).
Rejected: sharing exports across tests (the 12.2 s total above); raising MAX_TABS (hides the wait in the suite, keeps it for agents, holds more pages open); closing servers on a background thread (the port and thread outlive the tab with nothing waiting for them).
Revisit: a fresh edit's look is still ~290 ms against 170 ms for an open one (new tab + server); the suite's next lever if it nears 150 s again.

**ADR-062 — B5 review in the Studio: the agent's review, kept next to the edit, drawn as markers**
Decision: `review` also writes its whole result for the Studio to `.kinetix/review.json` next to edit.html (api.LAST_REVIEW; `.kinetix/` never enters a render fingerprint): every lint finding (up to LINT_CAP, time order) on its frame with its message and fix, the sheet's moments, the sheet and map paths, and the project's fingerprint as judged. The Studio's model carries it with `stale` = a file of the edit changed since (the fingerprint differs); its poll key includes the file, so a review an agent runs anywhere (MCP, CLI) appears in an open Studio within 0.3 s. On the page: the lint score in the header (grey, "before your last change", when stale), links to the review's sheet and map (served from the paths in that file only), a findings row of red markers with the rule beside them; a click or F / Shift+F goes to the next / previous finding and the footer shows "rule: message -> fix"; R runs the same `api.review` (the `kinetix studio` process now holds one warm browser for it). A review or a note no longer reloads the player: only timeline.json and edit.html change pixels.
Why: PLAN B5 ("the A1 sheet and lint findings as clickable markers"). No new tool and no second judge: the person sees exactly what the agent's review said, on the frames it meant, and either side can act on it (the agent with `patch`, the person with a roll). The sheet is already the player in the Studio, so its moments are the timeline's own cuts, drops and markers, and the PNGs are one click away instead of re-drawn. A notes edit also marks the review stale on purpose: the agent should review again for the note.
Dogfood (b4-ahead, built-in browser + MCP, Studio open): an agent nudged /cuts/10/at off the grid and reviewed through MCP (4.3 s, lint 97); the open Studio showed "lint 97 · 1 finding" untouched, F went to frame 562, the footer read "off_beat_cut: cut 5 frames off the beat grid -> move the cut to frame 557"; the person rolled #10 to 557, the header went grey "before your last change", R reviewed in 3.9 s: lint 100. Two nudged cuts showed as two red markers labelled off_beat_cut (screenshot looked at).
Tests: the kept review lists the same findings as the review (count, the flagged tile's frame among them, fixes, time order) and turns stale when edit.html changes; the Studio's R answers with the score the model then carries, the sheet is served as a PNG, and with known findings written on frames 40 and 150 the page's F / Shift+F and a click on a marker land on those frames, the footer shows the words, the header counts the code finding apart.
Rejected: a `findings` endpoint that lints without exporting (the lint judges the exported MP4: it would be a second, different judge); embedding the sheet in the page (the player shows the real frame; the sheet is a link); running a review automatically on every change in the Studio (an export per edit while a person is dragging; R and the agent's own reviews are the moments that matter).
Revisit: the map as a strip under the timeline (one more image per review) if people open it often.

**ADR-063 — C1 click roto: SAM2 stays loaded in the Studio, a click is the prompt decoder only; type behind the subject in drafts**
Decision: `roto.click_frame` / `roto.click_mask` keep SAM2.1 B+ loaded between calls (module state behind a lock: the Studio serves requests on several threads) with an LRU of 8 frame embeddings (SAM2ImagePredictor's `_features` / `_orig_hw`, saved and restored), so a click runs only the prompt decoder. `rotoscope` (a bake) frees the click model first: one CUDA model at a time still holds. Studio: O shows cut i's FIRST source frame (from the proxy), not the edit's picture: the picture is zoomed, shaken and punched, the footage is not, and `rotoscope` seeds on a range's first frame and propagates forward, so seeding there covers the whole shot. The frame request also encodes it, so the first click is already decoder-only. Left click = subject, right/Alt = not, Backspace undoes, each click shows SAM2's mask tinted orange over the frame with its score ("unsure" under 0.8); Enter bakes over exactly the clip frames the shot plays (its speed curve integrated as k.ramp does, + 1; `studio.shot_source`), copies the matte to mattes/ next to edit.html and patches /cuts/i/matte = {src, start}, guarded on the cut's source. Engine: where the shot on screen has a matte and the title or captions are up, a `subject` scene draws the shot again over the type with the same pose, grade and motion blur, times its matte (the footage shader as a template with a cutout variant): type behind the subject. Only on those frames, so a matte re-renders the title's segments and nothing else (ADR-056). Agents: `rotoscope(out="mattes/x.mp4")` then the same patch; no new tool.
Why (measured, bench/click_roto_spike.py, wolf.mp4, RTX 3060): SAM2 load 1.45 s once; image encoder 85-106 ms per new frame (1.0 s the very first: cuDNN warm-up); prompt decoder ~16 ms; mask PNG 3 ms; 0.68 GB resident. In the Studio (built-in browser, the 60 s draft): first open of a frame 7.1 s (imports + load, once), click -> mask decoded in the page 30-82 ms (target < 150); SAM2 0.99 on the rabbit with two clicks. Bakes: 17 clip frames in 7.2 s in a warm Studio, 11.9 s in a fresh process; the Studio's very first bake took 27.9 s (one-time warm-up of that process: MatAnyone2 imports and kernels next to the page's own Chrome). Looked at: "BIG BUNNY ENERGY" runs behind the rabbit (a clean edge along the fur) and behind the wolf's head on the next shot, the unclicked gloved hand stays behind the type.
Found on the way: a draft keeps the engine it was made with, so a draft made before C1 silently ignored its new matte (the bake wrote valid data, the picture did not change). The bake's reply now says so with the fix (copy the current engine over edit.html), shown in the Studio.
Tests: the click mask is the same on a second (decoder-only) click, its score equals the bake's SAM score, the bake frees the click model, and the matte's first frame overlaps the clicked mask (IoU 0.924 measured, > 0.85); synthetic mattes in a real draft: all white hides the title wholly (equals the frame with no title, max 3 levels), all black changes nothing (max 1), and adding a matte re-renders exactly the title's segments; the bake covers exactly the clip frames a shot plays (30..91 at 1x; clamped at the clip's end on a ramp) and patches /cuts/i/matte.
Rejected: clicking on the edit's picture and inverting its transform (zoom, shake, punch, fit: fragile, and the bake seeds on the source anyway); keeping SAM2 loaded during a bake (two models at once); a `click_roto` capability (an agent has no mouse: it reads coordinates off `inspect_frames` and calls `rotoscope`); a SAM 3 text prompt (no SAM 3 weights on disk; revisit when they are).
Revisit: the redrawn subject does not get the cut's effect stack (B4) on top; re-seeding later in a shot (an object entering, ADR-024); a mask preview across the shot before baking (SAM2's video predictor).

**ADR-064 — C2 sound effects: synthesised by name, resolved like files; drop detection by the 99th percentile; a limiter on the mix**
Decision: `kinetix.sfx` synthesises five kinds in numpy (impact, sub, riser, whoosh, glitch; 48 kHz stereo, peak -1 dBFS; band sweeps by Gaussian-shaped FFT frames with overlap-add, no scipy) from a name, `sfx:<kind>?seconds=<s>&seed=<n>`, seeded, so a name is always the same bytes; the WAV is cached by name. Edits use the name wherever they would name an audio file: the preview's `/__kinetix/media` and the export's mix both resolve it (`sfx.path`), so changing a value is a new name and needs no file. Drafts write `sfx` = [{src, at, gain}] in timeline.json (`director.sound_effects`): a one-bar riser (1-4 s) that ENDS on the big drop, a sub drop and a full impact on it, a lighter impact on every other drop, a whoosh centred on every whip, nothing that would sound into the voice moment; the engine adds one `k.audio` per entry. Agents patch /sfx like any data (gain 0 silences one); no new tool.
Why (measured, bench/sfx_spike.py): 1.4-33 ms per effect (budget 100); shapes as named (impact decays 0.34 -> 0.006 RMS, sub centroid 91 -> 34 Hz, riser grows and climbs 1.8 -> 4.5 kHz, whoosh loudest mid and starting left). Through MCP (60 s six-clip draft, 29 effects): draft 8.6 s, first review 1.2 s, lint 100; the big drop's sub stands +7.5 dB and its impact +4.7 dB over the music where they sound.
Found on the way and fixed (measured): (1) with effects on, lint fell 100 -> 76 (nine "off-beat" cuts that were drop cuts). The lint hears drops in the export's mix, and `ears.frame_energy` normalised energy by its loudest frame: the sub + impact on the big drop raised that peak and pushed every other drop's rise under DROP_MIN_RISE (11 firm drops heard -> 2). Normalised by the 99th percentile (clipped at 1) instead, the music alone, the export without effects and the export with them give the same 16 drops (98 % agrees too; 99.5 % already let the export differ from the music); the peak-normalised music itself only gave 11. ANALYZER_VERSION 8, EARS_VERSION 3; the whole suite passed unchanged. (2) the mix clipped (150 samples at full scale: tracks stacked on the big drop; amix never normalises). An `alimiter` after amix at -0.4 dBFS with level=0 (no auto gain) and latency=1: without latency the mix came out 238 samples late (test_sfx's impact landed 5.9 ms late and failed), and compensating leaves it 5 ms short, so `apad` goes first. Music through it equals music to 1 LSB; MIX_VERSION in the mix's cache key.
Tests: a name is the same bytes, a seed varies it, bad names fail with the grammar; each kind's envelope / centroid / pan as named; draft placement against a hand-built plan (riser ends on the big drop, nothing rings into the voice: the 2.5 s sub at 10.0 with the voice at 12.0 is left out); an export puts an impact at frame 30 at 0.500 s +- 2 ms with silence before, two full-gain effects on one frame (1.52 unlimited) stay at <= 0.97 with nothing clipped, and the preview's media route serves the very same WAV.
Rejected: an `sfx` capability (a name is enough: no tool, no files, the same in both doors); writing WAVs into the edit folder (a patch would need a file written; cached by name instead); lowering effect gains instead of a limiter (any edit stacking audio could clip); analysing drops from the source music instead of the export (the lint judges what a viewer hears).
Revisit: effects as a Studio row (they are only in the data and the sound for now); BPM-locked glitch grains; a person's own samples by the same route.

**ADR-065 — C3 `fetch`: stock media by search then id, licence-checked, credited, keys from the environment; a tool of its own**
Decision: `kinetix.fetch` + one capability `fetch(edit, query, kind, id, provider, seconds)`. With `query`: up to 12 hits (id, title, seconds, size, licence, author; ~1-1.4K chars) from Pexels/Pixabay (video, photos), Freesound (sounds) or Openverse (photos, sounds), the provider picked as the first with a key set, else the first that needs none (the reply says which key would change that); `seconds` keeps media at most that long (Freesound filters server-side). With `id` ("openverse:audio/<uuid>"): the file streamed into the content cache once, copied to `<folder>/assets/<provider>/<kind>-<id>.<ext>`, and a credit line (title, author, origin, licence, page) appended to the folder's CREDITS.txt once. Licence first: only Pexels/Pixabay licences, CC0 and PDM are accepted, and a hit outside them is refused even if the provider's filter let it through (tested with a CC-BY sound in a reply). Keys: KINETIX_PEXELS_KEY / KINETIX_PIXABAY_KEY / KINETIX_FREESOUND_TOKEN / KINETIX_OPENVERSE_TOKEN, sent as headers except Pixabay (URL only); cache keys are built from the query, never the URL, so no key reaches a file, a reply or an error (a test hunts a fake key through every file written). Searches cached 24 h (Pixabay requires it; repeat queries cost no quota); each hit is remembered by id, so a download needs no lookup endpoint per provider (which also kept the one unverifiable path, Pexels' video-by-id, out). 429 -> the provider's reason and reset, never retried; 401/403 -> the env var to check; 5xx -> "having trouble, try again", nothing cached. Every network byte goes through `fetch.request`/`fetch.save`; tests replace them with recorded replies (Openverse's are live recordings, `bench/fetch_record.py`; the others are built from each provider's documented example because no key was available here, and the script replaces them when keys are set).
Why a tool and not a fold (ADR-056 rule): no existing capability touches the network or knows licences; resolving names lazily like `sfx:` would still need a search step, and search results are what an agent chooses from. Cost to every agent's context: +1.2K chars (19 tools, 14.6K of 15K).
Measured (live, this machine, Openverse): searches 0.5-9 s on Openverse's side (curl alone 1.4 / 9.1 s for two queries; once a 504, once a 500), 0.42-0.49 s cached through MCP; download 1.0 s (77 KB mp3), 0.8 s from cache into another folder. Dogfood through MCP on the C2 draft: search, download, `patch` /sfx/1 src to the file, review: lint 100, and the export minus an export without it differs only at 3.0-3.2 s (the fetched whoosh's peak is at 3.09 s; elsewhere ~2e-5, AAC noise).
Found on the way: (1) `draft` took the FIRST audio file with beats as the music, and assets/... sorts before music.m4a: a fetched 0.8 s whoosh in a clips folder would have become the edit's clock. Now the longest audio file wins (test fails on the old code). (2) A comparison against the C2 dogfood export first showed the whole mix 238 samples late: a mix cached at 10:11, before the limiter's latency fix landed in the 10:16 commit, under the same MIX_VERSION. Re-mixed, both exports are sample-exact against the music; the code was right, the dogfood cache was stale (HANDOFF gotcha).
Rejected: a `credits` or `licence` parameter (allowed set fixed to free-for-commercial with no attribution owed; credits are written anyway); hotlinking provider URLs into edits (Pixabay forbids it, links expire); a lookup call per download (quota, and an unverified endpoint).
Revisit: record live Pexels/Pixabay/Freesound fixtures when keys exist (`bench/fetch_record.py`); orientation (9:16 stock) when reframing lands (D1); Openverse `length` buckets instead of client-side duration filtering.

**ADR-066 — Each drop hits as hard as the music and the phrasing say; /sfx is a Studio row**
Decision: drafts measure each drop's rise from the analysis's own energy curve (`director.drop_rises`: mean energy 0.5 s after minus 0.5 s before, ears' own measure) and give its cut `hit` = rise / strongest, x0.55 when the drop comes within 3 s of the previous one (a follow-up answers the drop before it), floored at 0.3, 1 on the big drop. timeline.json carries `hit` on drop cuts only (`/cuts/[drops]/hit` sets them all); the engine scales the zoom punch, the shake and the drop's scale-in by it and keeps the negative frame for hits >= 0.75; impacts on non-big drops play at SFX_GAINS["impact"] x hit. Drafts made before keep their engine (no `hit` = 1 = as before).
Why (measured): the A9 music rises the same at all 16 drops (0.195-0.224: a looped pattern), so strength from the rise alone would still be 16 near-identical hits; the phrasing is what varies. New A9 draft: 7 full hits + 9 light ones (0.48-0.52) instead of 16 identical; frames show the strong drop at 12.0 s with its negative frame and full zoom blur and the follow-up at 14.3 s cutting in clean with a small punch; the export minus its music puts the big drop's effects at -5 dBFS, strong drops' impacts at -20..-23 and follow-ups at -25..-29 dBFS (the gains predict 6.1 dB; `bench/hit_levels.py`). Lint 100.
Studio: the model lists /sfx (index, edit seconds, length from the name or a probe of the file, gain, label; a name that does not resolve still shows, labelled "?", so it can be found and removed). The page draws them as blocks in up to three lanes in a 32 px row (a riser ends where the big drop's sub and impact start: three lanes in 22 px left no room for a label, seen in the built-in browser), brighter = louder; a click selects one and seeks to it, the footer names /sfx/i, X removes it as a test-guarded patch, Ctrl+Z restores it (page test).
Also seen, not changed: the A9 draft shows the same clip within 1 s of source twice in 2.3 s (12.0 / 14.3 s, wolf.mp4) and 31 such near repeats in 67 cuts (`bench/repeat_count.py`), but its six clips hold ~46 s of footage for a 60 s edit: repeats cannot be avoided there, and padding the used ranges would only trade near repeats for exact ones. Measure on a folder with enough footage before changing `_pick`.
Rejected: scaling hits by the rise stretched min..max (it would invent a hierarchy out of 0.03 of noise); a partial negative frame (half-inverted reads as a grey wash, not a lighter hit).
Revisit: hits from the drop's place in the song's form (verse/chorus) once sections are detected; dragging effects in the sfx row.

**ADR-067 — D1 audio: no cut clicks (10 ms fades where the mix cuts a waveform); the music under a voice follows the words**
Decision: (1) the export's mix fades 10 ms in where a track's `from` cuts into its file, 10 ms out where its `length` cuts it off, and 10 ms out at the edit's last frame (the picture's end cuts music that outlasts it). A track played from its file's start is not faded: an impact's transient is the point of it, and test_sfx's onset at 0.500 s +- 2 ms still holds. MIX_VERSION 3. (2) Drafts write the music's gain under a voice moment as `voice.gain` = `director.duck_curve(window, src, words)`: down 0.2 s before the voice shot (as before), held 0.3 s past each word, up over 0.5 s after the last; a pause that cannot leave the music up for 0.5 s between a release and the next attack stays ducked. Without words, the whole shot is ducked as before. The engine uses `voice.gain` when it is there, so older drafts sound as they did.
Why (measured): `bench/click_spike.py` cuts a 0.5-amplitude 440 Hz sine in and out mid-cycle: the mix stepped 0.27 / 0.30 between samples at the edges, 9.4x / 10.3x the sine's own steepest step (0.029); with the fades 0.007 / 0.007 (0.3x / 0.2x), and the level 20 ms inside and silence 5 ms outside are where they were (test). Any agent edit that cuts dialogue per shot with `from`/`length` clicked at every cut. Ducking, A9 draft through MCP (draft 1.1 s, lint 100; `bench/duck_levels.py`): the 0.84 s pause between "Nobody tells you this." and "The first edit" stays down in both (-25..-30 dBFS: no pumping), and through the 1 s of room tone after the last word the music comes back 0.4 s sooner, +1..+10 dB over 20.44-20.84 s.
Not done: the preview's <audio> elements cannot fade 10 ms (they play the gain curve; the 10 ms edges are export-only, like the limiter). Rejected: fading every track's edges (kills attacks); a fixed sidechain-style compressor on the music (it would duck under everything loud, effects included, not under the words).
Revisit: speech ducking for hand-written edits (a `K.duck(words)` helper over the same rule) if agents keep writing it by hand.

**ADR-068 — D1 reframe: vertical drafts follow one subject, one editor's crop per shot**
Decision: `draft(..., aspect="9:16")` writes a 1080x1920 draft (timeline.json `size`). Per clip wider than the edit, `kinetix.reframe.subject_path` gives the subject's x on every frame, cached by content: faces (YuNet) 4 times a second from one 640x360 ffmpeg decode, ONE subject followed (the nearest face at least 0.4 of the larger of this sample's largest and the subject's own size; a face more than a window away takes over only after ~1 s without the subject), the motion thumb's frame-difference centroid where no face is seen, the last position where neither is. Per shot (`reframe.shot_crop`, over exactly the source frames the shot plays): a still crop at the median while the subject stays within 0.3 of the window either side of its centre, else one eased pan between its first- and last-quarter medians; clamped inside the frame. Each cut carries `crop` (k.key stops, patchable). Engine: canvas size from the data; a reframed shot is drawn at its full width (H x source aspect) and slid so the crop's x sits mid-frame (a canvas-sized quad's cover fit crops the centre: sliding it showed black, the test's first answer 0.4 instead of > 150); whips pass the outgoing shot's own framing (`fromShift`, new in transition.glsl, 0 = as before); `.tall` type: title 960 px wide at 65 % height, captions 920 px above the bottom fifth; the falloff under low type moves to 42-62 % (written into the shader text, so landscape drafts keep their bytes and segment keys).
Why (measured, bench/reframe_spike.py on the A9 clips): faces by seeking the full-resolution sources cost 2-17 s a clip, one 640x360 decode 0.3-0.8 s; motion 0.07 s. "Largest face" per sample flipped the crop between two dancers, and the window travelled ~1 frame-width per clip; following one subject stayed on one dancer for the whole clip (a smoothed window over the followed path travels 0.01 on the dance clips). That, not the per-shot rule, is what stopped the wandering: per-shot travel (0.07-0.87) counts its re-centring at each shot boundary, which is a cut, not motion. Per shot was chosen because draft shots are cut anyway and a still crop or one pan reads as an editor's choice, where a per-frame ease lags the subject by ~0.3 s and drifts inside the shot. MCP: a 9:16 draft of the A9 folder 4.6 s with paths cold, 0.41 s warm; 67 of 67 cuts reframed (56 still, 11 pans); first review lint 82 -> fixed -> 100. The two findings were real: (1) the vertical title sat over a white jacket at 1.3:1 because the landscape falloff band darkened 9 % at its height; (2) two cuts "5 frames off the beat": whips drew the outgoing clip through the incoming quad, so it jumped to the incoming crop for the whip's first 5 frames, which lint saw as the cut. Frames: subjects centred on the bunny, the dancer, the squirrel; title and captions read.
Tests: follow keeps one subject, replaces it only after 4 samples lost, never takes a small background face; shot_crop still / pan / clamp / tall footage untouched; a white square moving at 150 px/s (no face) is tracked within 0.03 of its centre; in the draft test, a half-white half-black clip at crop 0.25 is white edge to edge and at 0.75 black (fails without the full-width draw).
Not done: the no-face case follows motion, so the wolf close-up crops to the moving hand and sword rather than the still wolf (frame 420 of the A9 draft); the faces under the title are still judged on the landscape frame; 9:16 -> 16:9 (pillarbox or blur fill) is not built.
Revisit: a saliency or subject-mask model for shots without faces (SAM's automatic masks are on disk); show and drag `crop` in the Studio; per-shot crop for hand-written edits (a helper over `reframe.subject_path`).

**ADR-069 — Reframing without faces: the thickest mass on a light plain background, before motion**
Decision: where no face is seen, `reframe.subject_path` asks the motion thumb's frame for the subject's MASS before falling back to motion (`reframe.mass_centre`, same decode as motion): flat black bars trimmed (video black is ~16, so the bar test is < 28); the background is the border's dominant 16-level band when it holds >= 30 % of the border AND is light (median >= 96); pixels > 40 levels from it stand apart, at least 3 % of the frame must; the subject's x is the peak of the distance transform of what stands apart, with outside the picture counted as background. REFRAME_VERSION 6. `shot_crop` also turns a pan whose two ends land on the same x into a still crop.
Why (measured on wolf.mp4 and the A9 clips; bench/faceless_spike.py, bench/reframe_spike.py): on the close-up, motion (0.06 s) and depth (Video Depth Anything, 14.5 s) both framed the moving gloved hand: it is genuinely nearest the camera, so depth is not the answer. Each rule above was forced by a sheet: (1) border median + 2x spread as the background: the wolf's black body touching an edge made the spread ~100 levels and nothing stood apart; (2) a centroid of everything apart framed the gap between wolf and hand; the largest region, when the sword joins wolf, arm and glove, framed the glove; the distance-transform peak (a body is thicker than an arm or a blade) framed the wolf; (3) counting off-frame as mass made a sleeve filling a corner "thick": padded with background; (4) long20's tighter close-up has a mostly black border, so black became the background and the snow the subject: dark backgrounds now abstain. Selectivity: mass speaks on 206/241 wolf frames and 0 frames of the busy clips (bunny, dance, pan, talk: dominant border band <= 0.26); on long20 it abstains entirely (dark-border close-ups, walk-in just under 0.30), so long20 frames by motion as before. MCP 9:16 draft of the A9 folder: 1.6 s (paths cached for faces), lint 100; every wolf shot now frames the wolf (the walk-in, the head with the sword at 12.3 / 14.5 / 23.5 s), where the close-up at 7.0 s used to frame the hand.
Not solved: in the tightest close-ups the thickest point is the body's core, so the crop is mostly black fur with the eye at its edge (7.2 s, 35.4 s): on the subject, not on its face. Dark-background faceless shots (night, stage) still follow motion.
Tests: known answers on synthetic 160x90 frames: a dark subject on snow, a body joined by an arm to a hand (the body), a corner wedge (the body), pillarbox bars (trimmed, full-frame x); a busy frame, a dark background and a 0.1 % speck all abstain; a wander-and-return pan is a still crop.
Revisit: SAM2 automatic masks or a face/eye detector for animals to centre on the face in close-ups; a dark-background rule that knows which side is the subject (motion parallax, or the depth pass's near region when the camera is not also holding something).

**ADR-070 — "Steal this look": a reference clip's pacing, palette, contrast and saturation as draft defaults**
Decision: `draft(..., style=<video>)` (no new tool; `style` joins the MSYS-converted path arguments) measures the reference and the footage from the same small proxy frames (`api._samples`, shared with the palette) and writes: the reference's palette as lift/gain; `look.contrast` = the kx_contrast amount that gives the FOOTAGE the reference's luma spread (p90 - p10), solved by bisection over the shader's exact curve (`style.contrast_for`), or kept (with a note) when the footage's spread moves less than 0.06 across the whole range; `look.sat` = reference chroma / footage chroma (0..1.6), where the colour settles after the big drop (the engine floods to sat + 0.25 x min(1, sat), so a black-and-white reference stays black and white; drafts without look.sat keep 1.3 / 1.05 and their commands); a pace factor on the beat cycles = reference median shot / the default draft's median (quarter steps, 0.5-4; kept below 3 reference cuts); halation and vignette off (the reference's own are already in its spread and palette: kept on, a round trip flattened twice). The draft's notes say what was taken and what was kept.
Why (measured; bench/style_spike.py): grain does not survive an export: a draft exported with grain 0.12 (~0.035 of noise added before encoding) read 0.0013 -> 0.0023 at full resolution after Chrome's H.264 at 12 Mbps, so a reference's grain is unknowable (and the drafts' own grain 0.04 is nearly invisible after export: see Revisit). Contrast is measurable: an export with contrast 0.4 moved the spread 0.671 -> 0.733 and the solve gave 0.377. The conditioning guard came from known-answer references: tones at mid-grey or pure test-pattern colours barely respond to an S-curve (a mandelbrot clip +0.002 for amount 0.4), and their encode noise read as -0.5 / 0.07 for a true 0.4. Through MCP (A9 folder, drafts 1.6-1.8 s, both lint 100): style = wolf.mp4 -> saturation 0.09, contrast 0.8 (its 0.965 spread is out of the footage's reach: the range's end, said in the note), pacing kept (one take): frames read black and white with a faint warm cast and harder contrast; style = the A9 default draft's own export (60 cuts) -> pace x1.0, the styled export's spread 0.628 vs the reference's 0.645, chroma 0.065 vs 0.0555 (saturation is solved against the raw footage, not the graded draft).
Tests: a known S-curve on random pixels comes back to 0.01 (positive, negative); mid-grey and pure extremes abstain; through H.264 + the proxy path, references graded exactly as the engine grades (contrast 0.4, half saturation) of wide-tone numpy footage come back as 0.4 +- 0.05 and 0.5 +- 0.06; the test clip's three shots (median 1.5 s) give pace 0.5 against a 20 s all-build default, which halves the median cut, and its bars report "contrast kept".
Not done: type (no OCR of the reference's titles); cut-length distribution beyond the median; saturation against the graded draft rather than the raw footage.
Revisit: drafts' grain: 1-pixel grain is removed by the export's encoder, so either clump it (2-3 px) or raise the bitrate where grain is asked for; measure with bench/style_spike.py.

**ADR-071 — Grain survives the export: smooth lattice noise a few pixels across, same strength**
Decision: `kx_grain` draws smooth value noise on a lattice of height / 400 px (2.7 px at 1080p, never under 2) instead of one hash per pixel, rescaled by 1.35 (computed: the lattice noise's std is 0.2145 against the uniform noise's 0.2887) so `amount` keeps its meaning: std = 0.289 x amount at mid-grey before encoding (test, within 8 %). New toolkit function `kx_grainNoise(p, cell, jump)`.
Why (measured; bench/grain_spike.py, four variants side by side at amount 0.12 on mid-grey, 1080p60, temporal noise relative to the pre-encode std from a lossless frame): through the export's H.264 at 12 Mbps per-pixel grain kept 6 % (24 Mbps: 7 %), 2 px blocks 34 % (57 %), smooth 2 px 48 % (68 %), smooth 3 px 72 % (79 %). Every draft's grain 0.04 was therefore invisible in its export (ADR-070 found it measuring a reference). At 3x zoom on a draft frame the new grain reads as film clumps rather than pixel fizz, a little stronger to the eye at the same std because it is coarser. Test: the old shader fails the survival check (> 50 % kept), the new keeps ~72 %.
Rejected: raising the bitrate (24 Mbps still kept only 7 % of per-pixel grain, and doubles every file); hard 2 px blocks (blocky, 34 %).
Effect: every edit using kx_grain changes its pixels (and re-renders its segments once).

**ADR-072 — Faceless close-ups keep the mass rule: three face signals measured, none centres the face**
Decision: nothing built; `reframe.mass_centre` stays as ADR-069 shipped it. bench/closeup_spike.py keeps the comparison.
Why (measured on wolf.mp4 4-10 s, 41 samples at 4 Hz, 640x360; sheet bench/media/reframe/wolf-closeup.png): with the shadows lifted (gamma 0.35) the wolf's eyes and nose sit at x 0.30-0.42 of the frame in the close-ups, and the shipped mass window (0.316 wide) is centred at 0.27-0.29, so the face is inside it with the nose near its right edge: off by ~0.1, not off the subject. (1) Interior detail (|Laplacian| inside the eroded apart-mask, the window holding the most): 2.6 ms a sample, and it framed the knit glove at 7.0 / 7.5 s and the sword guard at 4.0 s. (2) The same restricted to the thick core (distance >= 0.35 of its peak) on gamma-lifted shadows: 7.9 ms, within ~0.02 of mass on every sample: a black animal's fur has as much texture as its face. (3) Grounding DINO tiny (Apache-2.0, transformers already in the roto tier), prompt "animal face.": its boxes are the whole wolf, its window within ~0.03 of mass, at 371 ms a sample, 2.0 GB VRAM, a 660 MB download (deleted after). SAM2 automatic masks were not run: they would separate wolf from glove, which the thickness rule already does, and none of its parts is labelled "face". Also seen: the d1-tall close-ups (7.2 s, 35.4 s) read as black mainly because the footage is near-black fur on the graded draft, which no crop changes.
No dark-background footage exists on disk (long20 is a montage of the A9 clips), so "dark-background faceless shots follow motion" stays untested rather than unsolved.
Revisit: an animal-face/keypoint model trained for faces (eyes, nose) if footage of animals or creatures becomes common; night/stage footage to measure the dark-background rule; lifting shadows in drafts when the subject is near-black.

**ADR-073 — D2: depth reaches drafts as data (/cuts/i/depth), and fog goes through the lens**
Decision: (1) a draft cut may carry `depth` = {src, start, focus, range, blur, fog, haze, near, far} beside `matte`: frame k of the depth video = clip frame start + k (one `shownFrame` helper now indexes both), focus a number or k.key stops in shot frames (a rack focus); unknown keys fail the page with what it takes. The footage shader gets a third variant, built only when a cut has depth, so every other draft keeps its shader text and segment keys; the matte's subject redraw uses it too. The `depth` tool's docstring says how (+150 chars of tool list). (2) New toolkit function `kx_focusfog`: each tap is fogged by its own depth BEFORE the focus gather; `kx_focus` is now it with fog 0 (same pixels: mix(c, fog, 0) = c).
Why (the D2 session, an agent's MCP calls on bench/media/d2): the flagship asks for depth, and a draft had no way to use the `depth` pass without rewriting edit.html (mattes had /cuts/i/matte since C1). First version fogged the focused picture by the pixel's sharp depth; `variants` on /cuts/44/depth/fog [0, 0.45] showed a hard grey ring around the out-of-focus wolf only with fog: Video Depth Anything's near region reaches past the silhouette, and the blurred wolf's spill was fogged outside that edge and not inside. A real lens blurs a scene that already has its fog. Known answer (test_director): a near region reaching to 0.55 of the width against a dark subject ending at 0.5, focus far, blur 12, fog 1: fogging after the blur jumps ~225 levels in one pixel at the depth edge; fogging the taps lets the spill fall off across the blur (steepest 49 a pixel). Other known answers: all-near depth changes nothing; all-far with fog 1 is the same frame whatever the footage; focus on near over all-far widens a hard edge by >= 8 px; the test fails on the engine without depth (at "the footage is gone").
Rejected: a depth entry in the /fx stack (a full-frame pass samples screen uv, but crops, punches and reframing move the footage: the depth must be sampled in the footage's own uv, as the matte is).

**ADR-074 — A patched shot is re-cropped on what it now plays**
Decision: `patch` on a vertical draft's timeline.json (size taller than wide) applies the ops in memory, and for every cut whose clip, src, speed stops or length (its `at` or the next cut's) changed, appends one op setting `/cuts/i/crop` from `reframe.subject_path` over exactly the source frames it now plays (`api._shot_crop`, shared with `draft`), or removing it when the new clip is not wider than the edit. A crop the same ops set themselves wins. The extra ops are part of the same atomic patch: one log entry, one `undo`, listed in the reply's `paths`. Landscape drafts, other data files and hand-written cuts without clip/src/speed get nothing added.
Why (measured): in the D2 session moving the wolf walk-in onto the big drop kept the bunny's crop (0.51 -> 0.75 pan), and the agent had to read the wolf's x off a frame and patch it by hand. Through MCP on the D2 edit, moving cut 23 from wolf.mp4 to example_dance.mp4 @ 2.0 s: 3 ops (clip, src, crop 0.842), 0.09 s with the clip's subject path cached; frames 23.3-23.6 s are centred on the dancer the clip's path follows; one undo restored all three. Known answer (test_reframe): a dark square on a light ground at x 0.2 and at 0.8; a cut moved to the 0.8 clip is cropped at 0.8 +- 0.03 while its neighbour keeps 0.2; a crop in the same patch is kept; one undo takes both back; a landscape doc gets no crop. The test fails on the old `patch` (no crop op).
Cost: a warm clip is a cached JSON read; a clip never ingested builds its proxy and subject path inside the patch (not measured here; the same work as `ingest`).

**ADR-075 — The falloff under type is a knee, not a gain: black subjects keep their faces**
Decision: while type is up, the band under it is mapped by `mix(c, min(c, 0.1 + (c - 0.1) * 0.2222), floor * under)` per channel (draft footage and whip shaders) instead of `c * (1 - 0.7 * floor * under)`: below 0.1 nothing changes; above it the picture compresses so that 1.0 lands on 0.3, where the gain put it, so type over the brightest background keeps exactly its old contrast. Both curves are monotone, so no tone inverts.
Why (measured; bench/shadow_spike.py, same crop of the same source frame against the export): the "near-black wolf close-ups" are near-black in the source (84-92 % of the picture below 24, median 6-8). With every look stage switched off (lift, gain, contrast, vignette, halation, grain, saturation 1) shots 30 and 40 render as the source (p50/p90 8/23 vs 7/23); shot 7 lost two-thirds from half-height down (p90 28 -> 8, 42 -> 12) and matched above it: the title falloff, where a close-up keeps its muzzle and mouth. Per stage on those shots (variants): the palette lift, contrast 0.18 and vignette 0.32 cost 1-3 levels each, the look working as meant. With the knee, a fresh 9:16 draft of the A9 folder through MCP: shot 7 p90 9 -> 20 (source 29), muzzle and sword visible under the title; lint 100 in 9:16 and 16:9 (type contrast included). Test: on a uniform clip at the titled frame, bottom band over top band is 0.29 for a dark grey (20) with the gain (fails) and > 0.85 with the knee; white stays < 0.4.
Also found: `floorAt` follows the title's time even when /title is "" (the falloff runs under no type). Left as is: drafts always have a title; noted for whoever touches it.
Not done: a shadow lift for near-black subjects (the source is that dark; lifting it is a look choice, not a fix).

**ADR-076 — The Studio crops vertical shots by hand: C, drag the 9:16 window**
Decision: in a vertical draft, C opens the shot's first source frame (the cached proxy via `/__kinetix/studio/thumb`, now up to 960 px wide with `w=`; no SAM2 load, unlike roto's frame) with its window drawn where the shot starts (solid) and ends (dashed, a pan), the rest dimmed. A drag slides it and the release sends `{"kind": "crop", "cut", "x"}`: `/cuts/i/crop` = a still `[[0, x]]`; Shift+drag sets where a pan ends (`end`: from the shot's start crop to x over the whole shot, inOutCubic). Guarded by a test op on the crop the page drew. The model carries `size` and each cut's `crop`; the view reads the crop live from the model, so Ctrl+Z inside it redraws the undone crop. Esc closes. A landscape edit says crop is for vertical drafts.
Why: ADR-068's Revisit, and D2: the agent read the wolf's x off a frame to fix a crop; a person had no way to see or move it at all. Found while testing: a drag over an `<img>` starts the browser's native image drag a few pixels in, which eats the rest of the moves and the release (the window moved 35 of 143 px and nothing landed): `draggable="false"` and preventDefault on mousedown.
Measured: page test (a 9:16 draft of the test clip): a drag of 0.2 of the source width lands within 0.005 of the expected x, clamped inside the frame; Shift+drag makes a two-stop pan keeping the start; Ctrl+Z inside the view; Esc. Pure test: still, pan over the shot's frames, out-of-frame x refused, a crop changed by someone else since the page drew it fails the patch. In the built-in browser on the D2 edit: shot #23's frame and window drawn; a real mouse drag of 72 px moved the crop 0.4501 -> 0.3311 (0.12 of a 605 px source), the player reloaded reframed; undone after.
Suite: 285 tests, 149.8 s: AT the 150 s budget. The next slow test needs a saving elsewhere first.

**ADR-077 — Vertical footage in a wide edit: shown whole over a blurred fill of itself, cut to, never whipped**
Decision: `draft` marks the shots of a clip taller than the edit whose cover fit would keep less than half its picture (`api.FILL_BELOW` = 0.5: 9:16 in 16:9 keeps 0.32; 4:3 keeps 0.75 and still covers) with `/cuts/i/fit` = "blur". The engine draws such a shot whole (full height, its own width: the same full-width quad reframing uses) over the same frame cover-fit, scaled 1.08, blurred over a 32-tap disc 0.06 of the height and dimmed to 0.8, graded and fallen off like the shot (a `fill` variant of the footage shader, built only when used). Drafts cut into and out of these shots instead of whipping (`timeline_json`: a cut is still when it or the shot before is a fill clip). A whip patched in by hand still works: it covers the frame for its 10 frames and then settles. A vertical (9:16) draft keeps reframing wider clips (ADR-068): only TALLER clips fill.
Why (measured; bench/media/d2/mixed, 16:9 drafts through MCP): cover fit showed a vertical clip's middle band upscaled ~3x (a bunny's eye, a strip of bark under the title). Raw vertical clips (9:16 crops of the dance and wolf clips) on the same draft: fills with whips lint 70 (two strobe findings on the right where a fill sits); the same draft with the fills removed lints 100; with fills and the whips left in, the frames showed why: the whip covers the frame (into the wolf: a band of black fur), then the shot settles whole and its fill is bright snow, so the sides flipped black/white within a few frames, again and again. Dimming the fill less (0.45 -> 0.8) did not fix it; dropping the whips did: lint 100 with 35 of 69 shots shown whole, 4 whips left between wide shots. Using an edited montage as "vertical footage" first linted 46 and 61 (fill/cover): its own cuts and flashes, so the A/B moved to raw vertical clips.
Tests: a 9:16 clip black in its top and bottom tenths: cover fit shows neither bar (top 244 of 255), shown whole both appear (< 0.3x / 0.5x of cover at the same frame) and the side fill is light; fails on the engine without `fit`. The whip rule: three panning clips, one a fill clip: its shots and the shots after them have no whip, every other cut keeps the plan's own whip exactly.
Not done: a scale step at the end of a hand-patched whip into a fill shot; rotation metadata of phone clips is not read (a rotated clip's probe width/height decides).

**ADR-078 — No title, no falloff**
Decision: the draft's falloff under the title (`floorAt`) is 0 when /title is "" (it followed the title's time whether or not there was one, ADR-075's note). A title that draws nothing but exists (" ") keeps it.
Test (known answer): a uniform white clip at the titled frame: bottom band over top band < 0.4 with a title, > 0.85 with /title "" (the old engine: 0.25). The matte test that compares against an untitled frame now uses " " so the falloff under it is the same.

**ADR-079 — The gate runs the suite on 3 workers (pytest-xdist 3.8.0, dev only)**
Decision: `uv run pytest -n 3` in the gate (AGENTS.md, README). pytest-xdist==3.8.0 (+ execnet) joins the dev group only; nothing ships with it. Each worker has its own warm browser session (the session-scoped fixtures are per worker). Single tests and `-k` runs stay serial (worker start-up costs more than they take).
Why (measured, this machine, RTX 3060 12 GB, 286 tests): serial 145-151 s against the 150 s budget after D2's checks (ADR-073..078; the growth is real checks: renders after a patch cost what unchanged ones do, 0.22 s, so page reloads were not a lever). Parallel, back to back: -n 3 89.1 / 90.6 / 71.4 s, -n 2 99.9 s, -n 4 102.7 s (GPU contention starts at 4, as ADR-055 found at 8); all 286 passed in all five parallel runs, the frame-exact and pixel-hash tests included. ADR-055 rejected xdist at 173 tests (4 workers -19 %): the suite has since grown in browser and GPU tests that wait on page loads and decoders, which overlap well across 3 workers.
Rejected: raising the budget (it would stop guarding anything); pinning a GPU-bound group to one worker (not needed: no failures or contention at 3); deleting the new known-answer checks.
Revisit: if a parallel run ever fails where a serial one passes, find the shared state (cache writes, ports, VRAM) before adding retries; on a smaller GPU, -n 2.

**ADR-080 — Studio Home: `kinetix studio` with no edit, a double-click launcher, and loopback POSTs refuse foreign origins**
Decision: `kinetix studio` with no argument serves the Home (`kinetix.home`, `runtime/home.html`, vanilla like the Studio): it lists edits (recent ones made or opened here, kept in `.kinetix-cache/home.json`; `examples/`; drafts and code edits under the folder it was started in, 4 deep, tooling folders skipped, folded "other code edits"), browses folders on the server (a page cannot read a folder path from a picker) with media counts two levels deep, drafts (16:9/9:16, style clip, title, length, takes), opens any edit in its own Studio server (or the plain player when it has no timeline.json) and exports it, with a poster per edit from its out.mp4 (cached by the file's state). A free starter pack (4 short Commons shots + one public-domain march, through `fetch`) gives a first draft with zero files and zero keys. The Studio links back (`?home=`, only a 127.0.0.1 origin accepted). `KinetixStudio.bat` / `KinetixStudio.command` at the repo root run it; `kinetix studio <edit>` now opens the browser too (`--no-browser`). No new capability: every button calls `api.draft` / `export` / `fetch`.
Security: every POST endpoint of every loopback server (Studio, Home) now refuses a request whose Origin is not its own page (403): a web page on any site can POST text/plain to 127.0.0.1 without a CORS preflight, and the Home drafts and exports anywhere on disk. Requests without an Origin (urllib, curl, tests, agents) are local processes. OSError in a POST handler is now a 500 with the reason instead of a dropped connection.
Measured (built-in browser, this repo as the root): starter pack 4 clips + 1 music, then a 9:16 draft and the Studio opened on its own; 3 takes from the page in 10.7 s with the sheet; the D2 flagship opened from the Home with the way back. Tests: listing order and groups, nested media counts, starter picks (short, distinct, one bed), and the buttons over HTTP (draft -> open -> export -> MP4 served -> poster; foreign origin 403; a missing folder's fix).

**ADR-081 — Takes: `draft(takes=3)` writes three rough cuts at three paces and one sheet to choose from (D1)**
Decision: `takes` 2-3 makes complete drafts in `<out>/A`, `B`, `C` (default `<folder>-takes`) at pace x0.5 (tight), x1 (on the beat), x2 (long takes) on top of a style reference's pace, from one ingest, plus `compare.png`: per take a strip of its cuts over the whole edit (drops in orange) above its frames at the same six edit seconds (render_frames, no export). The reply is take B's Draft with `takes` (folder, cuts, median shot) and `compare`; drafts made as takes do not render ahead (three queued exports would hold up the sheet). One parameter, no new tool.
Why: PLAN D1's "multi-take A/B/C" needed actor retakes we do not have; what a person actually cannot say in words is the rhythm. Choosing from three is faster than describing one (the `variants` idea, for a whole cut).
Measured (bench/media/d2/clips, six clips, 60 s music): 22.2 s for three drafts + the sheet; 100 / 67 / 41 cuts, median 0.43 / 0.77 / 1.19 s; A and C both lint 100 (review 29 s each). Test: cut_times at the three paces on a 120 BPM grid with two drops: counts and medians strictly ordered, every cut on the grid, both drops cut at every pace; the full call on the test clip writes three drafts and a sheet of the right height; takes=4 fails with the range.
Not done: real retakes (the same line read twice, pick the best read): needs footage of retakes and a speech-aligned comparison.

**ADR-082 — Zero-key stock: Wikimedia Commons (video, images, audio) and the Internet Archive (video)**
Decision: two keyless providers in `kinetix.fetch` (resources.md has every fact). Commons: search through api.wikimedia.org's REST gateway with `haswbstatement` CC0/public-domain filters, then one batched `prop=videoinfo` call through en.wikipedia.org (the shared repository; commons.wikimedia.org itself is reset at TLS on the dev machine's network), each file's licence checked again from extmetadata; WebM transcodes <= 1080 short side, mp3 transcodes, 1920 px image renditions. Archive: title/subject search of public-domain movies with an MP4; the item's file list is read only on download (licence re-checked, largest mp4 <= 1080). Video no longer needs a key: Commons answers first, `provider=archive` second; keys still upgrade to Pexels/Pixabay/Freesound. The User-Agent carries `kinetix.PROJECT_URL`: measured 7 of 12 back-to-back upload.wikimedia.org downloads 429 without a contact URL, 12 of 12 with one. A 429 on a download now says to wait (it said "links expire").
Measured live (no keys): Commons searches 0.8-1.5 s (two calls), Archive 1.2-5 s; downloads 0.8-12.8 s; all six files probe; credits name the author and licence. Full-text Archive queries matched council meetings for "city traffic"; title/subject matched street footage. Fixtures: real recorded replies (bench/fetch_record.py). Tests: hits from each, licence refusal, rendition choice, `runtime` parsing (":26"), the two-call search, the Archive's file pick and its licence re-check.

**ADR-083 — examples/manga: the creative backlog's manga pack as one shader**
Decision: an 8 s example over the wolf clip: one panel shader (Sobel outlines; solid blacks; a 45-degree halftone screen for midtones; paper whites; white feathering strokes inside the blacks from a Sobel on luminance^0.4, 2.5 px taps; ink border; slash reveal; shear; per-panel ink flash and speed lines; matte cutout), a paper fill, a three-panel page that wipes into one panel, two ink-negative frames on the big hit, "SHING!" slammed behind the wolf (the wolf example's matte draws the wolf and hilt over it), and a page of slanted strips with the chapter title on the paper, landing on the clip's fourth drop.
Why the l^0.4: the wolf's fur is luma 0.012-0.05 (measured); a plain threshold gave a flat black blob and black panels. Looked at frame by frame: first cut lint 93 (a 1.7 s still end page, a cut 4 frames off the beat), fixed (strips drift, the cut on the beat); then 6.1-7.7 s was 1.5 s of near-black wolf filling the frame: cut, the strips moved onto drop D4, the piece ends at 8 s. Lint 100, review 9.9 s.

**ADR-084 — A draft's real-time shots draw their exact cut-local frame**
Decision: `draft.html` draws a real-time shot (speed exactly 1) with `frame: shownFrame(cut, f, local)` (the clip frame counted from the cut's start, whole frames) instead of `start: <first source frame>`.
Why (found dogfooding a 50 s Demon Slayer edit through MCP): `start` counts from the scene's first frame, and the draft's picture scene spans the whole edit, so every real-time shot after the first resolved past its clip's end and held the LAST frame: one clip's last frame is black and showed as two black shots (lint "frozen"); every other real-time shot was silently the wrong picture (a "grin" shot showed the clip's final leap). Ramped shots (`time`) were right. Test: two identical real-time shots at 0 s and 2 s show the same picture 6 frames in (mean diff 98 levels before, < 1 after). Segment keys of real-time frames change once (their draw commands now carry `frame`), so old drafts re-render those segments on their next export.
Also found, not changed: `patch` does not extend `/flows` when a cut is re-timed (slow motion then blends instead of warping until /flows covers it); `analyze` refuses an audio-only file; a 9-clip `ingest` replies with 5.35K chars (budget 4K).

**ADR-085 — Three more synthesised sounds: reverse, braam, shing**
Decision: `sfx` kinds `reverse` (a hit plus a band-passed noise tail, reversed and shaped from silence: a swell that ENDS on the hit), `braam` (two detuned band-limited saws, 55 + 110 Hz, saturated, with a slow swell of grit: trailer brass) and `shing` (a downward band-noise scrape into four inharmonic partials 2.4-6.9 kHz: a blade). Same grammar, same cache key scheme (the kind is in the key, so existing sounds keep their bytes; SFX_VERSION unchanged).
Why: the v1.0 anime edit's sound was one impact per drop; MONSTERS needed a sound for every hit, move and type slam (60 placed), and five kinds made every big hit the same. Tests: the reverse peaks in its last tenth and is 8x quieter in its first; the braam's centroid stays low (523 Hz measured, < 700); the shing rings above 2.5 kHz (3.9 kHz) and decays.
Found on the way: `np.roll` as a stereo delay wraps the end of a sound to its start: the reversed swell's loud end reappeared at the start of the right channel (first tenth 0.027 rms vs 0.001 expected). New kinds delay with zero padding (`_delayed`); `_glitch` still rolls (its bytes are cached under SFX_VERSION 1; change it with a version bump).

**ADR-086 — Tempo by grid fit: the tracker's tempo times seven ratios, scored by how well a beat grid matches the onsets**
Decision: `ears.listen` keeps librosa's tracker for a first tempo, then `grid_tempo` scores candidates tempo x {1, 2, 1/2, 3/2, 2/3, 4/3, 3/4} (60-200 BPM) by the F-measure between a beat grid of that period (best phase) and the onsets (recall weighted by onset strength, 35 ms tolerance), per 8 s window, median over windows. Another ratio wins only by +15 % (SWITCH_MARGIN); the tracker's own octave stays unless its double/half wins by +25 % (OCTAVE_MARGIN), since hats on the 8ths make the double grid score as well. Beats are then tracked at that tempo with tightness 400 on librosa's own (median) envelope. The lint's pulse reads the stronger half of the onsets (`Ears.accent_frames`) and the gate is 0.75 (was 0.9 on all onsets). ANALYZER_VERSION 9, EARS_VERSION 4.
Why: the ears called a 168 BPM DnB track 112 (3:2) and the lint skipped its rhythm. BeatScope (studied: its Python folds tempo into 80-160, tries only x2/x0.5, has no drop detector) would fail the same way. A first spike scoring "energy on the grid" picked the slowest grid (84) as theory predicts; F-measure does not reward sparse or dense grids.
Measured (`bench/tempo_spike2.py`, scratch ears check): DnB 112.3 -> 168.5 (F 0.635 vs 0.497), its export 168.5; 93 BPM phonk 92.3, 99 BPM draft music 99.4, montage 161.5, the ae_showcase export 92.3 (4:3 had 0.375 vs 0.357: the margin keeps it); grid fit adds 0.02-0.2 s. Pulse (accent onsets): speech 0.65, DnB 0.82-0.89, 99 BPM 0.88, montage 1.0. Not fixed: loose phonk reads 0.52-0.72 (808 slides, triplet hats), so its rhythm rules stay off; HPSS-percussive pulse was worse (0.77 vs 0.89 on 99 BPM). A drum stem (Demucs) is the measured next step for that genre only (V1.1 Phase 5). Tests: synthetic 168 grid from a 112 start -> 168; quiet 8th hats keep 99; random onsets keep the tracker's tempo.

**ADR-087 — The Studio never sits on "loading": fields in the shapes it edits, every error on the picture**
Decision: `studio.model` hands each cut's `fx`/`speed`/`crop` only in the shapes the Studio edits (B4 stack, stop lists) and keeps anything else under `own` (shown on the cut and in the inspector, set with A; `fx_ops` refuses with an apply-bar fix). The page shows every error on the picture with its source: its own (`error`, `unhandledrejection`), the edit page's (listeners after load, plus `window.__kinetixErrors`, which kinetix.js now records from its first line, so a script that stops before `Kinetix.edit()` is named), a failed model fetch (HTTP status + body), a rejected `ready`; a 15 s watchdog names what it still waits on. `_stops` reads a cut without stops as real time.
Why: `kinetix studio ../kinetix-work/ae_showcase` stayed black on "loading": its engine writes `fx: "flare"`, draw() called `c.fx.filter` inside the ready promise, nothing caught it, the iframe never got its src. Found in the browser console in one call. kinetix.js changed, so `runtime_hash` changes and cached exports re-render once.
Measured: ae_showcase opens in 5.3 s with its 50 cuts and their fx names. Tests: a bespoke timeline (fx/speed as strings) reaches ready with `own` set; an edit that throws before Kinetix.edit() rejects `studio.ready` and puts "boom in the edit" + the page name on the picture; `studio_shapes` and the fx refusal.

**ADR-088 — Pins: a note anchored to a point, box or range, which follows the object through its shot**
Decision: in the Studio, a click on the picture while the note bar is open pins a point (a drag still boxes); Shift-click on the timeline makes it a range; a double-click on the timeline seeks there and opens the note; "📍 pin a note" and "copy agent prompt" are buttons. Each note in directives.json now also carries `when` (m:ss.ss), `bar` (bar.beat of the nearest beat, 4/4 assumed), `kinds` (sfx / vfx / text / cut / speed / look / other, from keywords; double-quoted words = text), `point`, `until`, `look` (a 480 px JPEG of exactly what the person saw, captured from the player's canvas right after seekFrame, the pin drawn on it) and `track`: [[edit frame, x, y], ...] every 2 frames, the point (or box centre) followed through its whole shot by pyramidal Lucas-Kanade on the shot's half-size proxy luma, forwards and backwards from the clicked frame, stopping where the forward-backward error passes 2 px. Draft edits map edit <-> source through the shot's crop window; a bespoke engine (no draft signature in edit.html) moves its picture itself, so its pins get no track and say so (`track_note`). `review`'s directives carry when/kinds/point/until/look (the track stays in the file: replies stay small). The Studio draws the pin where its object is now while you play. No new tool.
Why: the user wants to click a person's eye and say "a red glint here" and have an agent know exactly what and where from the note alone; the eye moves, so a still box is not enough to attach an effect for the whole shot.
Measured: a still test pattern sliding at 200 px/s, pinned on frame 60: the track is on its centre on every frame both ways (0.0 px error; an animated pattern drifted 23 px because the pattern itself moved: the tracker follows texture). Tracking a shot costs 0.16-0.20 s; one pin in directives.json ~1.0K chars with its track. Dogfooded in the browser on the 9:16 starter draft (cloud pinned, dot followed) and on ae_showcase (look image right, no track, as designed).
Not done: tracking in edit space for bespoke engines (needs rendered frames: Phase 4); beat/bar are on the music file's clock, so an edit that starts its music later (ae_showcase: musicFrom 19.53 s) reports the track's beat, not the edit's (pre-existing in B3's `beat`).

**ADR-089 — Words: transcribe any source of an edit onto its timeline, export it anywhere**
Decision: `kinetix.words` runs `ears.transcribe` (CTranslate2 faster-whisper, GPU first; small / medium / large-v3-turbo) over one source of the edit: its music (shifted by a bespoke engine's `musicFrom`; drafts start the song at 0), one clip (each word inside a stretch some cut plays, placed through that cut at its average speed), or its last export. Words are cached by file content, kept in `.kinetix/words.json`, drawn on a WORDS lane at the bottom of the timeline (click = seek) and exported as SRT (lines <= 32 chars, a new line after a 0.6 s pause), TXT or JSON into any absolute folder (created). Studio routes `/__kinetix/studio/words` and `/words/export`; no new capability (`captions` stays the agent's door).
Why: the user wants to use the editor just to transcribe, see the words on the timeline and choose where the file goes. Loud edit music rarely transcribes: the WORDS page points to text-on-screen pins instead.
Measured: a 2:47 instrumental march: 3.0 s, 0 words (said plainly, with the alternative). Tests: known word times through a half-speed shot and a musicFrom shift; SRT/TXT/JSON bytes; real SAPI speech placed 2 s into an edit ("cut it ... faster").

**ADR-090 — Studio pages (DaVinci page bar, CapCut side panel), explicit pin modes, a live pin watcher**
Decision: the Studio body is header / (side panel | picture) / inspector / timeline / note bar / apply bar / page bar / footer. The bottom page bar (EDIT, PINS, ROTO, WORDS, BEATS, GUIDES, ⇤ hide) switches only the left panel; picture and timeline never move. Panels live in `runtime/studio_panels.js` (served at /__kinetix/studio/panels.js) and act only through `window.studio`. The note bar has five modes (● spot, ▭ area, ↔ from–to, ⏱ this moment, T words on screen), reads the pin back in words (#note-what), and refuses a half-made pin with what is missing; a click on the picture is a spot and a drag an area from any mode; in from–to / text modes a plain timeline click sets the end; text pins store the exact words as `show`. Pins can be deleted (guarded by their words). The timeline gets lane names, a WORDS lane, ruler steps down to 0.05 s with minor ticks and a tick per frame, zoom to 3000 px/s. `python -m kinetix.pins <edit folder>` prints each new pending pin as one JSON line: run under an agent's background monitor, the agent acts on pins as they are dropped (agents work in turns; nothing else wakes them). GUIDES holds the how-tos (pins, roto, transcribe, beats, curves, apply, review, Claude, shortcuts).
Why: the user could not tell how to point at "this spot" vs "frames 1-25", did not know what happens after a note, and found features hidden behind keys. Each step now says what it did and what is next.
Measured (built-in browser, 1440x900): a text pin "LET THE WORLD BURN" 0:00-0:20.82 made with three clicks, saved with `show` and kinds [text]; 21 Studio tests pass. Test: a from-to pin without its end is refused, a timeline click ends it, it is deleted; the WORDS page renders.
Not done (Studio 2, PLAN E4): importing clips into an open edit, exporting a matte on its own, a media bin with drag-drop, edit-space tracking for bespoke engines.

**ADR-091 — Beat This! (CPJKU, ISMIR 2024, MIT) measured: right tempo everywhere, real downbeats, rejects speech; not adopted yet**
Measured (`bench/beat_this_spike.py`, final0 checkpoint 81 MB, CUDA, 0.05-1.6 s per track): DnB 166.7 (ours 168.5), phonk 93.7 (92.3), its export 93.7, 99 BPM 100.0 (99.4), montage 157.9 (161.5), speech **0 beats** (ours tracks a 152 BPM grid and leans on the pulse gate). Our accent pulse on its beats is lower (0.44-0.80 vs 0.56-1.00): it works on 50 fps frames and places beats perceptually, not on onset peaks. So: our grid fit stays the tempo/beat source; Beat This! is the next step for real downbeats (bars that start on "1", not every 4th tracked beat) and as a speech/no-pulse detector (V1.1 Phase 5).
Cost to adopt: torchaudio (must match torch 2.11+cu130: `uv pip install --no-deps` from the cu130 index; `uv run --with beat-this` pulled a CPU torch from PyPI and shadowed CUDA), einops, soxr, rotary-embedding-torch, the checkpoint (torch hub cache); torch 2.11's weights_only load of a URL checkpoint fails inside beat_this's catch-all ("Could not load the checkpoint"), a local path works. BeatScope itself has no beat model and no drop detector (ADR-086).

**ADR-092 — Lyrics: BS-RoFormer vocals -> Qwen3-ASR-1.7B -> Qwen3-ForcedAligner, word-timed, cached; a default WORKFLOW.md**
Decision: `kinetix.lyrics` (new `lyrics` extra: BS-RoFormer 0.3.10, rotary-embedding-torch 0.9.2, beartype 0.23.1, all MIT; transformers 5.23 has Qwen3-ASR natively) separates the vocals (viperx BS-RoFormer ep_317, fp16, 8 s chunks, 2x overlap, weighted overlap-add; config held in code), finds where the stem sings (segments <= 12 s, split at breaths), transcribes the segments batched (16) with Qwen3-ASR-1.7B, times every word with Qwen3-ForcedAligner-0.6B (batched), and repairs: a segment's first word pinned to the window start is clamped to 0.8 s before its end, zero-length words end at the next word, a segment whose words share one instant is dropped (a made-up phrase). Stem and words are cached by the song's content. Doors: the Studio's WORDS page (engine "lyrics", the default for music; whisper sizes stay for speech) and "export vocals" (the editor as a vocal remover, any folder); agents: `captions(src, song=true)` (works on audio-only files: analyze needs a picture, this does not). Weights: the checkpoint is pinned in vendor.toml (`kinetix models --download`); Qwen loads from `models/lyrics/*-hf` (here: converted from the ComfyUI copies already on disk by a key rename, 707/708 keys checked) else from the Hugging Face `-hf` repos. One CUDA model at a time, each freed before the next.
Why: whisper on the loud phonk mix heard "Thank you."; on the separated vocals it stopped 45 s in; Qwen on the whole mix timed 60 of 77 words at 0.0 s and dropped the verse. Separating first and aligning per segment fixed all three.
Measured (bench/lyrics_spike.py + this module, RTX 3060): "Let the world burn" (81 s): 130 words 3.45-79.05 s, (the first sung line, word for word), cold 37.8 s (separation 20.4, ASR 11.4 incl. load, align 3.0), cached 0.05 s; through MCP 2.5 s wall, reply 3.8K chars. Synthetic bass-boosted rap with known words: WER 0.03 / 0.12 / 0.24 at 0 / -6 / -12 dB voice, line starts 23-30 ms median; 0 words on three instrumentals. BS-RoFormer 13-14 s per minute, 3.3 GB; fp16 = fp32 at 68 dB SDR and 13x faster; bf16 fails in view_as_complex; 1 s overlap halves the time but let one phrase through on an instrumental. Tool context after the `song` flag and the workflow line: 14.66K chars (budget 15K).
Also: WORKFLOW.md, the default plan agents read first (stages, recipes, folder rules, costs); AGENTS.md and the MCP instructions point to it. Originals are never moved or rewritten; derived shots go to `<source>/shots/` (E2).
Risks / not done: the BS-RoFormer weights carry no stated licence (fine locally; check before shipping); bs-roformer 0.3.10 needs one patch for torch 2.11 (sdp_kernel removed). Edits that splice their song (ae_showcase `musicSegs`) place words by `musicFrom` only: words after a splice drift. Who-says-what (speaker diarization) is not built (PLAN E2). The Qwen aligner covers 11 languages and raises on others: a word list without times is the fallback to build.

**ADR-093 — Roadmap re-plan: v1.1 -> v2.0+ in one-session chunks, judged by outcome budgets**
Decision:
- PLAN.md is the single roadmap. Versions: v1.1 (Truth, Blocks, Diet), v1.2 (footage
  intelligence + fast passes), v1.3 (Studio for people), v2.0+ (frontier).
- Each version is split into cards with entry criteria, files, known-answer tests and a bench
  target.
- V1.1.md and the old phase history move word for word to `docs/archive/2026-11-24_pre-roadmap/`.
- Outcome budgets (KX-COLD-20 tokens, wall time, sync error) outrank proxy caps such as the
  15K tool-context chars. Those caps stay as guards that may be traded when the benchmark
  shows the trade pays.

Why:
- The render core is fast.
- Time and quality go elsewhere: 115-317K output tokens per showcase edit ($28.69 for
  SHOWCASE45), agent think time 2-8x tool time, hand-built aligners and grids, untrusted
  signals.
- The proxy cap blocked the vocabulary that would cut those costs.

Revisit: at each version milestone (a KX-COLD-20 re-run).

**ADR-094 — Never write into the user's source folders; shots are ranges by default**
Decision:
- Nothing derived is written beside the user's originals; WORKFLOW rule 7 and stage 2 change
  accordingly.
- Split shots go to `<edit>/shots/`, or stay as virtual ranges (`shots.jsonl`, V12-01).
- The `shots/` folders earlier sessions wrote beside the D: sources (66 files) are left as
  they are, read-only.

Why:
- The user's rule: "READ-ONLY originals, never modify D:".
- Read-only media, network drives and archives must work too.

Revisit: never for originals. A user may name a folder for split files.

**ADR-095 — KX-COLD-20: the frozen cold-agent benchmark**
Decision: `bench/cold_edit/`.
- Inputs: 7 files pinned by sha256 (AoT S1E1 x2, Demon Slayer S4E8 x3, Mushoku Tensei AV1
  720p60, "Let the World Burn").
- Fixed: the song window 19.53-40.70 s, the brief and the scripted user notes.
- Run setup: a fresh agent, a fresh KINETIX_HOME and server, telemetry every 0.5 s.
- `analyze.py` reports stages, tool time and GPU/CPU use. `score.py` scores cuts against the
  measured grid and word onsets against the corrected truth.
- The truth contains lyrics, so it stays local in `../kinetix-work/kx-cold-20/` (copyright).
- Runs happen at milestones only.

Why:
- Warm, self-reported numbers hid the real costs.
- This window carries user-approved truth from SHOWCASE45's three review rounds. score.py's
  self-test on SHOWCASE45: cuts 4.7 ms median, words 0.12 frames.

Revisit: new footage or a new song means v2 with new truth. Never edit v1.

**ADR-096 — Sync targets and the lyric method**
Decision:
- `review` measures sync (V11-01). Words: first visible frame within ±1 frame of the sung
  onset. Cuts: within ±1 frame of the measured grid.
- `captions(song=true, text=...)` aligns confirmed text with a CTC aligner on the vocal stem
  (wav2vec2-large-960h-lv60-self, Apache-2.0). We own the Viterbi, because torchaudio's
  `forced_align` is deprecated.
- Each word then snaps to the nearest vocal-stem onset within ±80 ms. Per word: onset, vowel,
  confidence.
- Whether type reads best at the consonant or at the vowel onset (P-center) is measured in
  V11-02, not assumed.
- MMS_FA weights (CC-BY-NC) and madmom models (non-commercial) are not adopted.

Why:
- Published state of the art on sung vocals is ~40 ms median (Jamendo, 2025-26); nobody
  publishes 1 frame.
- The user hears 2-3 frames.
- SHOWCASE45's fix was this method, done by hand.

Revisit: when a lyrics-specific aligner with released, licence-clean weights beats it on the
local truth.

**ADR-097 — Blocks + anchors: an edit is data that picks seek-safe blocks**
Decision:
- `runtime/blocks/*.js` holds blocks of `{id, JSON-Schema params + defaults, cost_ms_1080p,
  draw}`: pure in the frame (seeded RNG), with post passes fused per layer.
- Time fields accept anchors (beat, bar, word, drop, section, shot, track + an offset),
  resolved by one Python resolver.
- Edit-local blocks are the escape hatch. A block reused twice is promoted.
- Glow is a mip-chain / dual-filter bloom.
- The HyperFrames sub-composition contract (Apache-2.0) is the reference shape, so its
  registry can be bridged in v2.0.
- Theatre.js studio (AGPL) and LYGIA (non-commercial) are not dependencies.

Why:
- MONSTERS -> hype30 -> ae_showcase re-typed the same mechanisms, and SHOWCASE45 patched a
  copied 100K-char engine with ~105K chars of scripts.
- A 60-150 line plan is ~20x fewer output tokens than a rewrite.
- Anchors let a fixed signal re-time the edit.

Revisit: after V11-05's spike (the cost of each block, and a frame-diff vs ae_showcase).

**ADR-098 — Export integrity: explicit timestamps, an index-checked grid, encoder-keyed segments, a canary**
Decision:
- The mux writes every frame's time and duration (`setts=ts=N*den/(num*TB):duration=...`).
  `-framerate` alone only seeds ffmpeg's probe: once Chrome 158 dropped VUI timing_info,
  every packet after the ~50 probed ones was 1 tick long (KX-COLD-20: 1,270 frames in 0.83 s).
- `mp4.check_grid` reads the MP4 index (stts/ctts/elst; no sample is read, ~ms for 20 min)
  and refuses wrong frame counts, a frame off its slot by > 1 tick, the last frame's
  duration and the total (±1 frame), naming the frame. It runs on every splice, every reuse
  of an out.mp4, in review (`broken_timing`, scores 0) and on recorded exports in inspect_frames.
- Segments are keyed by the browser build + its resolved encoder config, and tagged with the
  colour range the encoder reports (`decoderConfig.colorSpace`): Chrome 158's hardware encoder
  writes full-range BT.709 with no colour VUI, its software one and Chrome <= 157 limited.
- One 30 s no-progress watchdog covers every await of an export, naming the stage.
- `export.canary()` (a fresh 2 s export) runs in `doctor` and at MCP-server start.

Why: Chrome auto-updated (158.0.8127.37, 2026-11-24) and silently broke timing and colour;
the packet-count check passed a 0.83 s file, and review scored it 100.

Revisit: if WebCodecs gains a colour-range option (exports could be limited everywhere again).

**ADR-102 — A green light must come from the delivered file**
Decision: every pass/score/canary decodes what was delivered. The twelve laws (AGENTS.md) replace the
older principle list; each has a probe. The ledger in PLAN.md is the only list of known flaws; a row
leaves it only with a known-answer test.
Why (measured 2026-11-25): a context loss gave black video and lint 100; stale assets exported as new
(0 segments rendered); translucent pixels drew at full strength through two review rounds and lint
88/100; 6 of 11 broken-formula mutants passed the render tests.
Revisit: never relaxed; a probe that costs more than 3 % of an export gets a cheaper probe.

**ADR-103 — Chrome keeps its shaders (V11-11)**
Decision: the export browser runs on a persistent profile per slot under `.kinetix-cache/browser/<n>`
(a profile admits one process at a time; the slot is an OS file lock, so a crash frees it). Before each
launch everything but the GPU caches is deleted: no cookie, storage or HTTP cache reaches a render.
After `plan()` every program a dirty segment needs is started without reading a status, then read
before the segment that needs it. `compile_ms` is its own phase.
Never poll `COMPLETION_STATUS_KHR`: Chrome 158 does not write a program polled until done to its disk
cache (24 s again in every process; 0.1 s when LINK_STATUS alone waits; bench/v11_11_spike.py).
Why: 150 ae_showcase frames took 41.2 s fresh and 3.2 s on a kept profile (9.8 MB); one ANGLE link took
25-30 s, so the 30 s watchdog was one slow PC away from failing healthy exports.
Revisit: a Chrome or driver update invalidates the cache (expected: one slow run).

**ADR-104 — Linear light before blocks; looks are versioned (planned, V12-10)**
Decision: RGBA16F linear premultiplied compositing with a dithered encode lands before V11-05..07. An
edit declares `light: 2`; `light: 1` stays pixel-identical. The premultiply fix (F-01) is a bug fix and
applies to every edit.
Why: 50 % red over green is (126,128,0) today, (188,188,0) in linear light; two inverse posts leave 12 of
32 levels. Blocks tuned on the wrong light would be tuned twice. Cost risk: showcases are shader-bound.
Revisit: if V12-10's spike exceeds 1 ms/frame at 1080p, use R11F_G11F_B10F where alpha is not needed.

**ADR-105 — Two encoders (planned, V11-16)**
Decision: WebCodecs stays for drafts (plus an IDR at cuts). Masters come from a near-lossless,
content-addressed mezzanine through NVENC/x264/VideoToolbox, gated by worst-frame PSNR and VMAF.
Why: Chrome at "12M" = VMAF 80.4 / worst 16.4 dB, at "40M" = 86.5 / 16.4; `h264_nvenc` p4 = 88.3 / 32.9
(15.3 Mbps spent), `hevc_nvenc` p7 Main10 = 90.5 / 26.6 (13.2). 120 frames of one edit: one sample.
Revisit: `bitrateMode: "quantizer"` may fix drafts alone.

**ADR-106 — One writer (planned, V11-13/14)**
Decision: an edit changes only through an inter-process-locked, revisioned, authored patch log; clients
follow it by SSE (ADR-057's 300 ms poll goes). Every loopback server needs a token and a Host match;
ADR-081's Origin check alone is bypassable.
Why: two processes x 50 patches left 50 of 100; ten quick key presses applied one; a cross-origin page
wrote a marker; a rebound one read a system file.
Revisit: a CRDT only when several humans edit offline.

**ADR-107 — The export's segments are the Studio's render cache (planned, V11-18b)**
Decision: playback decodes the same content-addressed segments export splices; an idle worker renders
dirty ones near the playhead. Live rendering stays for scrubbing. No preview proxy of the edit.
Why: live playback showed 17 (showcase45) and 115 (ae_showcase) of 240 frames in 4 s; the segments
already hold exactly the pixels that ship.
Revisit: if decode + seek of 1 s H.264 segments cannot hold 60 fps beside the timeline.

**ADR-108 — The artefact check (V11-11)**
Decision: each segment's coded frames are decoded at 160x90 in the background while the GPU renders,
and the verdict is kept with the segment. After the mux the MP4 must carry exactly those coded slices
(digest of both); if not, the whole file is decoded. Black or frozen stretches the plan does not ask
for are proven by drawing a few of their frames again: what the edit itself draws is never a flaw.
Verified black/frozen raises `BrokenPicture` and reviews 0; dead or one-sided audio is reported.
Why: decoding the MP4 costs 1.3-2.0 s (NVDEC 3.4-4.2 s), 3 % of a showcase but ~12 % of a fast edit;
this costs 0.3 s. Fades to black and held frames are normal editing, so a pixel rule alone would lie.
Also: all draws of a page run one at a time (F-52), and uploads are premultiplied except video (F-01).
Revisit: if a splice ever re-encodes, the byte proof always fails and the check costs a full decode.

**ADR-109 — Identity closure (V11-12)**
Decision: the server records every file a page load fetched (path -> sha256 of the bytes it sent).
`plan()` says what each segment can see: the paths its DOM layers name (attributes, url(), the rules
and @font-face that reach them), `code` for a keyed canvas, `all` for an unkeyed canvas, a canvas
inside a layer, rAF and timer code. `project.closure` binds the segment to exactly those bytes.
A keyed canvas binds to the edit's scripts and what they load, comments removed (`codeprint`: unsure
where a comment ends = every byte counts), NOT to timeline.json / k.data: 23 of 45 showcase segments
draw one, so every patch would re-render ~25 s; those values belong in the key. The memo is stamped
once, before the page loads. File states include the file system's change time (NTFS ChangeTime,
POSIX ctime): a swap that keeps size and mtime is seen. An edit's own `lib/` and `fonts/` files win
file by file; the pinned ones stay reachable (a whole-folder rule would drop every library typeface).
Also: `layerState` sees ancestors, stylesheets, CSSOM edits, shadow roots, scroll, form values; the
layer's own opacity and transform are repainted every time (F-55); GSAP rewinds through 0 (F-56);
motion blur reuses the frame before (ae_showcase plan 1.17 -> 0.42 s).
Why: hashing what a load fetches costs 20-50 ms (the fonts and libraries, then memoised per state).
Revisit: if a keyed canvas is ever caught stale on data (F-58), bind it to data it declares reading.

**ADR-110 — Purity probe, schema, virtual time (V11-12)**
Decision: 3 random frames of what an export rendered are drawn again in the other order. Plain numbers
(every option, uniform, source frame; plan vs render vs redraw) must be equal; pixels may slide 2 px
at an edge or move 3 levels, because Chrome rasterises the very same type up to a pixel elsewhere after
a rewind and a decoded frame can move a level. Markup is not compared: GSAP leaves other markup for the
same picture. A mismatch deletes the run's segments and raises, naming the scene. rAF and timer edits
are replayed in order, not probed. A CSS transition started inside a scene is history, so it is refused.
`Kinetix.strict` (Studio: "check frames") does the same for the frame on screen.
Unknown options, uniforms and blends, wrong types, NaN raise in the scene that passed them; a uniform
left out is 0, not the last draw's. setTimeout, setInterval and Date follow the frame's clock; a 0 ms
timer and a pinned library's timers while loading, and timers no page script asked for, stay real.
Why: the probe found three bugs no test had (F-55, F-56, uniforms kept between draws). It costs 0.4 s
of 45 s (ae_showcase, 1.0 %).
Revisit: if a probe ever flags a pure edit, fix the runtime first (it was right three times of four).

**ADR-111 — Locked door (V11-13)**
Decision: every server we start (Studio, its player, Home, export, MCP HTTP) passes each request
through one gate before any route: the Host must name the server (`127.0.0.1:port`/`localhost:port`),
a per-server 128-bit token must come along (`?kx=` or `X-Kinetix-Token`, which set a
`kx<port>` SameSite=Strict HttpOnly cookie for the page's own sub-requests; MCP: `Authorization:
Bearer`, token in `.kinetix-cache/mcp-http.token`), a write must say the token explicitly and carry no
foreign Origin, a read from another port's page (Sec-Fetch-Site same-site, not a navigation) needs it
explicitly too, and every reply >= 400 closes the connection. `LocalServer.url()` carries the token,
pages we make get it written in (`%%KX_TOKEN%%`). Paths are judged as text before any file system
call (no `\`, `:`, dotfile, 8.3 alias, trailing dot, device name; links followed must stay inside);
media outside the edit only when the edit's own data or code names that exact path. The sink takes
`segments/`, `frames/`, `lint-plates/` names only, 256 MB each; sockets time out after 15 s; 64 requests
at once, the next connection is closed. The Studio frames the edit from a second server, sandboxed,
under a hash-based CSP (`frame-src` the player only, `connect-src 'self'`, no unsafe-inline script);
seek/play/strict/reload/snapshot/keys/errors go by postMessage, and the ease math is shared (`ease.js`).
Why (measured 2026-11-27 on main 536846e, tests/test_locked_door.py red): Chrome on `evil.test` wrote
a marker into a running Studio by a no-cors POST whose body smuggled a second request; a rebound name
read any file; the sink took a foreign-Origin `index/sha256.json`; 150 half-open sockets held 150
threads; the edit's own code ran on the Studio's origin. Edit documents say CORP cross-origin and
`frame-ancestors` loopback: Chrome refuses a cross-port frame under COEP otherwise (ERR_BLOCKED_BY_RESPONSE).
Limit (measured in the Chrome test): "declared" includes the edit's own code, so a hostile edit.html can
still play media files it spells out (never non-media, never by UNC/stream/alias); an edit page has no
CSP of its own yet, so what it reads it could send on.
Revisit: if the Studio is ever served beyond loopback (then TLS and real sign-in), or a browser stops
sending Sec-Fetch-Site (then reads from another port need the explicit token always), or edits from
strangers become a use case (then a connect-src CSP on edit pages).

**ADR-112: Gemini hearing (2026-11-30, branch v1.1/gemini-hearing)**
Decision: when `GEMINI_API_KEY` is set, `lyrics.transcribe` (so `captions(song=true)` and the
Studio's WORDS) sends our vocal stem (16 kHz mono MP3) to Gemini 3.5 Transcribe with word
timestamps. Its words are shared out to our sung spans and timed by our aligner. Then `fuse`
keeps the aligner's time where Gemini's own time agrees within 0.15 s, and takes Gemini's where
they disagree. Models are tried in `gemini.MODELS` order; a 429, 5xx, timeout or unreadable
answer moves on and is named. With no key, or every model failing, we use the local Qwen3-ASR
and the note says what it fell back from. The cache key is (stem sha via song sha + VERSION,
model, PROMPT_VERSION), words only. The memo names the hearer. The key goes only in the
`x-goog-api-key` header. The request is stdlib `urllib` (no google-genai SDK, no dependency).
`gemini-api-cli` 0.5.0 (sha256-checked, in gitignored `tools/`) is for people and probes; the
editor never runs it. `doctor` lists the key's live models.
Why (BENCHMARKS "Gemini hearing", 44-word key):
- Fused: p90 22.0 -> 11.4 frames and worst word 53.6 -> 16.8. Qwen3-ForcedAligner, which is
  speech-only, slipped whole sung segments by 1-4 s.
- Text tied (WER 0.23-0.30).
- The stem beat the mix (0.25 vs 0.52).
- Cold 12.6 s vs 14.3 s.
- Snapping and a fixed bias did not hold out of sample.
- Free tier: neon/argon/carbon/Pro had 0 quota, and hydrogen and the Flash models answered 503
  all day, so only transcribe and flash-lite heard audio. The SDK and CLI would add a
  dependency or a subprocess for one POST.
Revisit: when V11-02's CTC aligner lands (Gemini becomes its slip guard and text proposal),
when hydrogen/neon answer on the key (rerun the bench), when a song with a second answer key
exists (one song is one song), or when Google changes the Interactions wire shape (the
loopback test pins it).

**ADR-113: Engineering standards by evidence, not by fashion (2026-11-30)**
Decision:
- **In:** SECURITY.md (threat model, reporting, data that leaves the machine); the living
  `EDIT_PLAN.md` with a `review` note when it is missing or older than edit.html /
  timeline.json; `tools/` gitignored.
- **Out for now:**
  - Hypothesis (no dependency): 5 properties x 2,000 cases over assign, tidy, segments,
    caption phrases and NMS found 0 bugs (`../kinetix-work/_gemini/fuzz_spike.py`, run with
    `uv run --with hypothesis`).
  - A GitHub CI workflow: the gate needs a GPU and Chrome; a lint-only CI cannot be proven
    green here.
  - A unified Chrome-trace waterfall: real value (stalls and overlap that `ms_per_frame`
    averages hide), but it touches `kinetix.js` and export. It goes with V12-20's profiler
    lane, spike first.
Why: AGENTS "masterclass, not bloat". A practice earns a file only with a measurement or a
real risk behind it.
- SECURITY.md: a public repo with a real loopback threat model, and now audio that leaves
  the machine.
- EDIT_PLAN.md: the KX-COLD-20 and SHOWCASE45 forensics show plans held in context and then
  lost.
- The consult (asked of hydrogen; served by gemini-3.6-flash after hydrogen's 503s), checked
  against our code: 4 of 8 suggestions already exist (parallel shader compile, zero-copy
  `VideoFrame(canvas)`, changed-layer snapshots, batched patch). One would weaken law 3
  (static checks instead of the purity probe). Its "+-1 frame" lyric recipe measured 25 %.
  Kept: R11F_G11F_B10F and half-resolution intermediates as V12-20 candidates to measure.
Revisit: when a bug escapes that a property test would have caught (then add Hypothesis with
that test), when a Linux runner can run the slow tier (then CI), or at V12-20.

**ADR-114: Agent diet: what an agent pays before and between calls (2026-11-30, V11-08)**
Decision:
- **Docs:** an editing agent's pre-read (AGENTS + HANDOFF + WORKFLOW + the PLAYBOOK Card + SKILL
  §2-3) is held under 30K chars by `tests/test_doc_budget.py` (`bench/preread.py`), with HANDOFF
  alone <= 4K. Engine-only rules moved verbatim to `ENGINE.md`; SKILL §2 is a signature card
  and the old §2 is §6, word for word; rules said twice were said once. 49,678 -> under 30K.
- **Calls:** the project `.mcp.json` points Claude Code at the shared HTTP server (one warm
  browser for every session), its bearer header printed by `python -m kinetix.mcp_auth`
  (stdlib, 0.19 s; Claude Code strips TOKEN-like env vars from helpers, so the token stays a
  file). Not stdio: that would start Chrome and the export canary in every session opened here.
  Shell users get `mcp_call.py --batch` (one client for N calls). 10 probes: 15.2 s -> 1.27 s.
- **Replies:** `ingest` answers with column-named rows, sheets as names in one `sheets` folder,
  and the full summary in a cached `details` file; rows stop at 3K chars with a note.
  10 real clips: 6,090 -> 1,769 chars; 300 clips stay < 4K.
Revisit: when KX-COLD-20 shows a pointer costs more turns than the chars it saved.

**ADR-115: Agent diet II: what an agent pays when a call fails, looks or repeats (2026-12-01, V11-08b)**
Decision:
- **Errors:** every tool error is `{message, fix}`, as structured content and as its text: a
  capability's KinetixError, an OSError/ValueError/LookupError/TypeError mapped by
  `errors.explained` (a locked file names the file and says close it), and the SDK's own schema
  and unknown-tool refusals (rewritten by a server middleware). Before, any non-Kinetix
  exception reached the agent as "Error executing tool X" and nothing else. The CLI uses the
  same mapping; Studio bodies are parsed once (`studio.read_object`), never a dropped socket.
- **Pictures:** `sheet.build` chooses the tile width (`sheet.fit`), so no sheet exceeds 1,000 px
  (48 frames: 1940x1468 -> 996x1700, ~3.8K -> ~2.3K tokens, est. at w*h/750); inspect/render
  default to 4 columns. inspect_frames, render_frames, review and variants return their PNGs
  inline (Capability.images): no Read turn after a look. review's map stays 1,600 px (a time axis).
- **Calls:** `batch` runs up to 12 calls in order in one turn; a failure is {message, fix} and
  the rest still run. tools/list is pinned byte for byte (prompt-cache prefix).
- **Data:** analyze/captions take audio-only files on the edit grid (1/60 s); depth replies
  far/mid/near/center for 8 frames, read back from the depth video; review writes type boxes
  (box, contrast, face cover per sampled frame) and the edit's state into README.md between
  markers. README.md and EDIT_PLAN.md are notes, not inputs: not fingerprinted.
- **Not done:** `run_script` (item 8) waits for KX-COLD-20 (the user's call, ~150K tokens);
  per-word type boxes and eye overlap need runtime measurement (future card).
Revisit: when KX-COLD-20 shows the turns these were meant to save were not saved.

**ADR-116: One writer (2026-12-02, V11-14a + part of 14b; realises ADR-106)**
Decision:
- **The log is the truth.** `timeline.append(file, ops, author, base_rev)` runs under an
  inter-process lock (an OS byte lock on `.kinetix/history/lock`, re-entrant per thread, 10 s
  deadline): recover (cut a torn last line; roll a file that lags its log forward; log a hand
  edit as kind "hand"), apply, append ONE fsynced line (rev, author, ops, inverse ops), then
  replace the file through a unique fsynced temp (replace and reads retried while Windows holds
  the file). `api.patch` holds the lock from its read to its write, so selectors expand on the
  data they land on. A stale `base_rev` rebases when no pointer overlaps (an add/remove in an
  array touches the whole array), else a conflict names pointer, rev and author.
- **Undo is a cursor, per author** ("agent", "you" = the Studio): it applies the inverse of
  that author's latest change still in effect; a later change to the same data is a conflict.
- **Cuts carry random ids** (drafts are born with them, the Studio adds them on open, a patch
  that adds a cut names it); the Studio names cuts by id, resolved under the lock, and queues
  its edits in order, choosing "the cut under the playhead" at each edit's turn.
- **SSE** `/__kinetix/studio/events` replaces the 300 ms poll (ADR-057): behind the ADR-111
  gate, 8 streams per server, a 300 s deadline (EventSource reconnects), 50 ms stat ticks.
- **Cache:** the hash memo is one small file per file state (no shared JSON); `kinetix cache
  --prune 10GB` drops least-recently-used entries (exports touch their segments), never the
  newest export's segments per output nor files younger than 2 minutes.
- Also: an open out.mp4 is named and the render kept; one YuNet per thread; images by bytes
  (non-ASCII folders); Studio input errors are 400s naming the field.
Why (PLAN.md F-10, F-11, F-17, F-18, F-19, F-30, F-36, F-44, F-51): 50 of 100 patches lost;
undo looped; 10 X presses deleted 1 cut; a shared memo lost 130 of 200 entries; 22 GB of cache.
Measured: 4 processes x 100 patches 400 of 400; 200 kill -9 mid-patch always readable and file
== log (524 patches, 123 s); 10 X presses 10 cuts; a patch reaches the Studio < 0.3 s (50 ms tick).
Rejected: a CRDT (one machine, one log suffices: ADR-106); counted ids (a deleted cut's id was
handed to a new one, so a stale name hit another cut); snapshot-restoring undo (F-11).
14b rest (same day): page readiness waits in Python with READY_S (180 s) and a hung tab is
recycled (F-16: the session renders the next edit); F-45: downloads held to Content-Length,
`feed` kills its child when the producer fails, pins keyed by identity, probe by absolute path,
CLI streams UTF-8 when piped. Mutants of lock, rebase, undo cursor and prune: 4 of 4 killed.
Revisit: several people editing offline (then a CRDT); ghost diffs by author (V13-09).

**ADR-117: Taste is measured too (2026-12-02, truth-bench self-diagnosis)**
Decision: an edit is judged on its decoded export for energy (picture events/s, peak-second
motion, luma span, the last section the most energetic) and for word coverage (every sung word
readable >= 0.3 s from its onset), beside sync. `bench/edit_meter.py` does it now; V11-21 moves
it into `review`. The on-screen word list is generated from the aligned lyrics by code. The
PLAYBOOK Card gains floors and a camera rule; EDIT_PLAN.md gains a camera/type column, an
effects ledger ("why this one here") and a words table. Floors are per genre (hype/AMV first).
Why: the truth-bench edit had a fine story, measured sync and lint 100, and was lifeless
(1.14 events/s vs 1.6-3.0 for two popular AMV shorts; D3
calmer than D2; 14 of 24 shots one slow push; 48 of 62 words readable). Every restraint rule
pushed one way with nothing pushing back. A coverage rule written in prose on 2026-11-24 was
broken again: prose does not hold, checks do.
Rejected: (1) splitting the playbook into one file per genre: more pre-read, and the craft
sections are shared; genres get floor rows instead. (2) Mandatory yt-dlp reference study per
edit: fragile (search quality, network, YouTube terms), it leaves copyrighted media around,
and the measured lesson (floors, a rising curve, whole readable lines) is general; a
reference the USER supplies is measured with the meter and deleted, numbers only. (3) Bigger
type everywhere: the references use small, complete lines; size is a ladder by meaning.
Floors come from external references only: our own past edits (MONSTERS, SHOWCASE45) were
rejected too and are never a yardstick (a first draft of this ADR calibrated on them: wrong).
Revisit: when a blind A/B shows an edit that passes the floors and still loses, or a genre
(calm lyric, ad) needs its own row.

**ADR-118: Beat truth = Beat This!, checked on the export (2026-12-02, proof edit)**
Decision: beats and downbeats come from Beat This! (CPJKU, MIT, already installed, final0);
librosa is a second opinion (agree within ~50 ms or investigate). Drops are downbeats confirmed
by the sub-band entry. Cuts are judged against Beat This! run on the delivered file's audio
(`edit_meter.py --sync --cuts`, >= 85 % within 1 frame). Inserts pre-lap with sound on the beat.
Why: the proof edit's comb-fit grid was half a beat out of phase (310 ms median) and passed lint,
meter and plan, because all three read the same grid; the user heard "random, off-beat". On Beat
This! beats the cuts went 37/45 within a frame; moving insert thumps to the beat: 85 -> 92 %.
Rejected: BeatScope's own tracker as truth (beat F 0.70 / downbeat 0.41 on Ballroom, librosa-
class; useful for bars/sections with imported Beat This! beats); a hand grid with corrections.
Revisit: when Beat This! and librosa disagree by > 50 ms on a song, or a tap test by the user
disagrees with both.

**ADR-119: 3D is one camera space (2026-12-13, V12-30)**
Decision: every layer can be placed in 3D (`z rx ry cull shade`) and seen through a per-scene
camera (`s.camera`, AE axes and lens). A projected plane is a homography, so it is the same one
quad per layer with `toClip` as a projective mat3 and w in `gl_Position`: no new pass, 2D
unchanged (z 0 at rest = the 2D pixels, tested). three.js joins through `k.world(THREE)`: its
camera is synced from `s.view`, it renders in a canvas layer's `paint` hook (after decode) and is
drawn with `camera: false`; its key is hashed from the scene graph. Pinned three r170 addons
(TextGeometry, FontLoader, TTFLoader + opentype.js 1.3.4 MIT, GLTFLoader, BufferGeometryUtils,
RoomEnvironment, RoundedBoxGeometry) under /lib/three/addons, resolved by an import map the
runtime inserts. Video into three goes up as RGBA8 then one pass into an sRGB mipmapped target.
Why: AMV 3D is cards, cubes, rings, fly-throughs and type in one camera; a separate three.js
scene cannot line footage up with it. Measured: the world layer lands within 1 px of the same
pose drawn natively; a footage + PBR-type world exports at 4.4 ms/frame (2D base 4.5); a
VideoFrame into three's SRGB8_ALPHA8 texture cost ~10 ms a frame, into RGBA8 ~1 ms.
Rejected: three.js for footage cards (no frame-exact decode, double context cost per card);
sharing one GL context with three (state leaks); a depth-buffered mix of layers and meshes
(painter's order + cull + `s.project` sorting covers AMV use).
Revisit: when layers must intersect meshes in depth, or when three is bumped past r170.

**ADR-120: Light is the 3D floor (2026-12-13, V12-30, the user's reference)**
Decision: `s.bloom` is a runtime pass (soft-knee threshold normalised over what lies above it,
6 half-float levels, tent upsample); `w.particles` are stateless GPU instances whose place is a
closed form of (seed, time), drawn as velocity streaks with depth-of-field and added as light
(alpha 0); `kx_rays` / `kx_anamorph` are toolkit functions returning light to add.
Why: frame by frame, the user's floor edit gets its depth from light (sparks, embers, shafts,
glow) around the footage, not from cards; the cube/ring demo was called slop. Stateless
particles keep frames pure and seekable (a frame drawn after a later one is identical: tested).
A plain subtracted threshold left a white dot 0.2 of its light in 8-bit (measured: no glow).
Rejected: three's UnrealBloomPass (world-only, breaks alpha); simulated (stateful) particles
(not seekable, every change re-renders all).
Revisit: an HDR/linear frame (V12) makes the threshold physical; >200K particles.

**ADR-121: Forms: flat footage made 3D, shattered, written in light (2026-12-13, V12-30)**
Decision: `w.footage` displaces a grid by the depth pass, cuts tears per pixel from the depth
image (not per grid cell: staircases) and fills them with a far, dilated, mip-blurred copy;
`w.shatter` builds a Voronoi fracture once (half-plane clipping, seeds biased to the impact)
and moves each extruded shard in closed form; `w.writeOn` traces glyph outlines (opentype via
TTFLoader) as capsule segments revealed by arc length; `w.letters` lays out one mesh a letter.
Every w.* form joins w.scene itself (`w.footage` did not: an edit drew six black shots). The
world decodes only clips a visible material samples (173 s -> 9.8 s on a 12 s, 8-clip edit).
Type contrast is measured only on glyph pixels (rendered over black and white): light the
type drives (bloom, rays) had been counted as dim type.
Why: the user's floor needs 3D that comes from the footage itself; research (3D Ken Burns,
Shih 2020 LDI) agrees on torn edges + a background layer and small eased moves.
Revisit: a learned inpainting (LaMa) for larger orbits; per-letter SDF glow; lint grid -> Beat This! (V11-03).

**ADR-122: A named vocabulary of moves and transitions; signatures from the depth pass (2026-12-14, V12-30)**
Decision: `fx.js` (served in /kinetix.js after space.js) adds `k.move(name, p)` (14 cameras),
`k.transition(s, name, q, a, b)` (19: 9 posed 3D, 9 lens shaders, and `depth`) and `k.cuts`
(the shot list -> the shot or transition owning a frame; the cut at q = 0.5, centred on the beat).
Every transition starts exactly on A and ends exactly on B (per-pixel test); shader transitions
make B's draw shader, so a per-draw grade on B is refused loudly (grade in s.post). Two signatures
use the depth pass no template has: `depth` (a light blade sweeping A's real depth, part screen
direction so flat backgrounds travel too) and `w.dust` (the shot as a point cloud in its depth,
released along a ragged front, coherent curl wind -> wisps, 14 % long-lived embers). The world
skips decoding a clip whose frame did not change: re-asking a decoder for the same frame restarts
it from the keyframe (a held depth shot exported at 117 fps; 224 after; FORGE 157 -> 177).
Canvas/world paint time now counts in the export's `video` phase (it was in none: a world edit
reported 2.3 of 7.8 ms a frame).
Why: the user asked for any 3D effect on the fly; names make the measured version the default,
and the user judged stock transitions generic, so the signatures are built on what only we have.
Revisit: true datamosh from flow passes; a subject-held transition from a roto matte; the lint's
beat grid (V11-03) still disagrees with Beat This! on half-beat cuts.

**ADR-123: Space and a signature are the floor of every music edit, unasked (2026-12-14, V12-30)**
Decision: PLAYBOOK Card 10 makes depth passes, a camera move per shot, light in depth and one
moment per section built from the edit's own passes the default; stock transitions only where the
story turns. Review enforces it on music edits (beats heard): `flat_edit` (no camera, no depth,
no world: 12) and `no_signature` (nothing from w.footage/dust/shatter/writeOn/letters, the depth
blade, a matte or kx_depth: 10), read from edit.html with comments stripped. `draft` gives every
shot a measured camera move (`/cuts/i/move`, amount 0.5 inside a 4 % overscan) and keeps its roto
and depth signature, so a draft still scores 100. `examples/ash` is the worked example, with the
judge-and-replace log in its EDIT_PLAN.
Why: the user wants ASH-level work from any agent with no reference; prose alone let agents fall
back to stock whips and flashes. A static scan is crude (it proves presence, not quality): the
Card's judge loop and the user's eye still decide.
Revisit: score signature quality from frames (novelty vs a stock-transition bank), not presence.

**ADR-124: Beat This! is what review, analysis and draft hear; drops are sub-bass entries (2026-12-14, V11-03 core)**
Decision: `ears.listen` runs Beat This! (final0, no DBN; loaded once per process) after the
librosa pass when beat_this is installed: beats and downbeats replace librosa's grid; drops are
downbeats where the 20-120 Hz band over the next 0.5 s is >= 3x the 2 s before it at >= 0.3 of the
clip's loudest sub (soft: 2x, plus the old energy drops as acceptable cut points); music = an
even pulse (median absolute interval deviation <= 15 % of the median). Review's music gate uses
that verdict instead of onset-on-grid share. Without beat_this the old path is unchanged.
Measured: ASH review 69 -> 95 (six false off-beat findings and a drop 0.8 s early gone); the cold
agent's edit was "no steady pulse" (sync never checked) and is now judged on 15 beats; speech
(TTS) gets no beats at all; true drops at rise 4.0-5.0, the next downbeat 2.3.
Also: `hold`, a transition from the roto matte (A's subject stays while the world becomes B, then
burns away along a noise front).
Why: a review that skips sync or names the wrong drop made 100 meaningless (cold-agent run).
Revisit: bars/sections and per-section tempo fits (rest of V11-03); flow datamosh (`mosh`) needs
the flow quadrant decoder in the transition shader.

**ADR-125: Any genre from a vague prompt (2026-12-14)**
Decision: (1) `music:<mood>?bpm&bars&drop&seed&key` (kinetix.music): offline, deterministic cues
resolved like `sfx:` names, with exact beats and a real drop (the low end held out of intro and
build, every bass root folded into 44-82 Hz). Measured: Beat This! hears every designed tempo,
the drop finder hears each drop within 2 frames of its bar and none in `chill`. (2) `mosh`: a
datamosh along the incoming shot's real optical flow (kinetix flow), per macroblock, tested with a
hand-encoded flow. (3) Photos are footage: a JPEG's proxy said transfer "bt470bg" (a matrix, not
a transfer) and VideoDecoder refused it; the fallback is now BT.601's curve. A still + `kinetix
depth` + `w.footage` = a shot the camera moves through. (4) Drops must hold 2 s (a lone kick
after a quiet bar is not one). (5) WORKFLOW routes any genre (AMV, podcast, photos, from
nothing) to its signature and sound; PLAYBOOK §21 holds the psychology and recipes; lyrics and
traps left the pre-read for on-demand sections (the budget pays for the router).
Why: the user wants a masterpiece from any vague prompt in any genre; each genre lacked either a
tool (no music, photos refused) or a recipe. Proof: cold agents on a stickman short (no media)
and a hospital promo (web photos).
Revisit: TTS voice-over (offline, licence-clean); a skeleton rig helper for 2D characters.

**ADR-126: The slop matrix: every genre from a lazy prompt, judged on the decoded file (2026-12-14)**
Decision: fresh agents got only the repo, a folder and a one-line sloppy prompt per genre (AMV, coffee ad,
travel photos, explainer, podcast, lyric video, stickman, "something cool"), media sourced fresh from the
web (Commons, Openverse, Archive; CC0/PD/CC BY), and every export was watched at 4 fps. Each weak second's
root cause was fixed in the editor: (1) `voice`: offline narration, Kokoro-82M (Apache-2.0 weights; misaki
G2P with spaCy's small English model pinned in the `voice` extra, so nothing installs at run time; its
espeak fallback is GPL, used as a library, never shipped), word times from synthesis (line starts within
40 ms of the waveform's onset; whisper was 0.42 s off after a pause), captions.json beside the WAV.
(2) `talk`: fillers, stutters and pauses cut from a talking clip, each cut snapped to the quietest 10 ms
near the word, captions re-timed. (3) `w.reel`: stills/clips in depth, moved and cut in one call (an ad
agent hand-wrote ~70 lines of it), flat stand-ins framed like the world (tested: no pop). (4) `K.rig`:
a joint-angle skeleton with a pose library, rubber-hose limbs and smear ghosts. (5) fetch tells the
truth: delivered size and type sniffed from the bytes, Openverse renditions sized from their URL, 500 px
Commons previews (400 px is not a standard width: HTTP 400, 7 of 12 cells black), no "python-urllib"
User-Agent (StockSnap 403), Archive mkv/webm, opt-in `attribution=true` for CC BY (never NC/ND/SA),
credited as owed. (6) Every second intended: EDIT_PLAN's `| s |` table; `edit_meter` judges each
second (activity = p98 pixel move, dead/flat runs, hook, unplanned seconds, repeated shots after cutting
away, a 4 fps watch sheet labelled with the intent), a structural cut detector (same-palette cuts: 7 ->
33 of 47 found, unchanged on 5 other edits), loudness (LUFS, true peak), provisional ad/talk/story
floors. (7) review: `tiny_type` (smallest line from its glyph rows, < 24/1080 of the short side),
unused CREDITS lines; `flat_edit` judges only edits with footage. (8) The mix ceiling is -1.5 dBFS
(every loud mix shipped at -0.4..-0.6 dBTP), generated sound at -2 dBFS.
(9) Second pass, from the later runs: `captions(song=true, lyrics=)` aligns the whole
confirmed lyric on the whole song at once (wav2vec2-large-960h-lv60-self, Apache-2.0, our Viterbi with
wildcards; a 1905 record: 39 -> 96 of 107 words within 0.15 s, median 1.0 -> 0.04 s); `talk` finds pauses in the audio (whisper stretches words over them: 6 -> 14 %
cut, no word lost); bars and `sections` from Beat This! downbeats and energy; a page waiting on a proxy is
waited for; `off_beat_cut` skips free time; `w.stage()` (the even studio room made 3D type flat white) and
lights in the world's key (a lamp patched brighter kept its old segments); bitrate by size and rate (12
Mbps blocked dark 1080p60 gradients); `kx_contrast` keeps light over 1; ten more OFL faces and a ban on
the look 8 of 10 cold edits shared (small italic serif + tracked mono label), which SKILL itself had
recommended.
Result, the same prompts with fresh agents before -> after: coffee ad ~5.5 -> ~9, travel photos ~6.5 ->
~8.7, lyric video ~6 -> ~8.8 (scores: this session's judge, from frames; sound never heard).
Why: lint 100 kept passing edits a viewer would scroll past (dead endings, repeated photos, unreadable
taglines); the fixes make those measurable on the export, and the tools remove the code agents wrote by
hand. Measured per run: bench/cold_edit/transcript.py; verdicts in ../kinetix-work/matrix/.
Revisit: an expressive voice (Kokoro reads flat); review's ~7 s per CLI call (process + browser start);
a world edit re-renders every second on a code change; judging a signature from frames rather than
code; external references for the provisional floors.

**ADR-127: Breathtaking is the floor: the idea comes first, the editor can hear, the judge is blind (2026-12-16)**
Decision: (1) `kinetix start "<ask>" <edit>` returns one brief and replaces ~30K characters of required
reading (plus ~60K on demand): how to find an idea (write the five obvious films and ban them; a real idea
is one sentence with a turn; a tired stranger on mute must get it), a hand of cards dealt by the OS's
randomness (4 of 32 lenses, 3 of 26 forms, 3 typefaces), the card for this kind of job, the SDK by
example, the loop. The words live in `src/kinetix/brief/*.md`; tests run every command, effect, score and
example in them. (2) `review` watches every second of the file (`kinetix.watch`, from the frames the lint
already decoded) and listens to it (`kinetix.hear`: each k.audio call rebuilt by the export's rules, the
rebuilt mix proven against the file, then words buried, hits off their picture, holes, clipping, joins).
(3) `score:tune.json`: music as data played by a 32 MB SoundFont (GeneralUser GS) through our own numpy
sampler, exact by construction; `music:` played wrong chords (the key's third on every chord) and is
rewritten; eight new effects. (4) `gather`: many wants, one call, one picture; sounds trimmed to their
attack at the level of `sfx:`. (5) `voice` places lines (`@7.2 words`) and keeps every line; `talk` joins
any moments in any order into a real clip. (6) `K.rig`: elbows bend forwards, figures stand on a floor,
flip and travel. (7) Removed: `flat_edit` and `no_signature` (regexes that docked any film without depth
blades or particles: they made every film look alike), the stale-plan nag, the unused-credits note (it
told agents to drop credits still owed), 5,177 lines of finished spikes.
Why: measured with a judge that never saw the code, the plan or which film was new (`bench/blind.py`,
`bench/judge.md`; it picked the intact film over a ruined copy 6 of 6). Its baseline for the old films was
56-80, where the session that made them had said 7-9 of 10. Pitches alone: the new brief won the top rank
13 of 15 times (mean 81.4 vs 71.5). Films, same words, fresh agents, new vs old: stickman 83-62, "something
cool" 88-56, black holes 83-68, podcast 85-58; prompts chosen in secret and run at the same time on both
editors: sourdough 80-69, dentist 81-77, monday 81-76,
and the old editor won the fourth, grandma Rosa, 84-79. Required reading 29,877 -> ~17,000 characters.
What it does not show: the margins on unseen prompts are smaller (4 to 11 points: the same model on the
old editor has good days); one judge per pair, from frames at 4 fps and a spectrogram; nobody has listened
to any of it. Audio-language models were not tested (the permission check refused their server).
Audiobox-aesthetics can rank a damaged copy under its clean twin but not one film against another.
ACE-Step 1.5 XL tied the new `music:` on MuQ and cannot place a drop: not shipped.
Alternatives: longer guidance (agents stopped reading it and wrote the same films); a recommended type
pairing (8 of 10 edits came out in it: choices are dealt now); a persistent daemon for the CLI (a warm
call saves ~5 s of ~15 min: not yet).
Revisit: when a person has listened; a judge that can hear; more than one judge per pair.

**ADR-128: Cuts in speech are placed by the sound; a word is a seed (2026-12-18)**
Decision: (1) `talk` cuts only where the recording is measurably quiet. The transcript says which words go
(fillers, stutters); the loudness curve says where each stretch of speech begins and ends; a filler that runs
into its neighbours stays; a window typed mid-word grows out to the nearest silence. (2) The loudness curve starts
every 10 ms step on its own sample: it stepped 220 for the 220.5 of 22,050 Hz and ran 0.4 s ahead by the third
minute. (3) `K.random('leaf', i)`: words are hashed; every word used to be NaN, so all gave the same numbers. An
undefined seed is an error. (4) `-` alone rests a bar in any meter. (5) The brief says to escalate (a thing shown a
third time must change) and to give the lead someone who minds. (6) TOOLBOX.md (every tool and licence), PROMPT.md.
(7) `api.py` keeps signatures and docs only (2,362 -> 385 lines); bodies live with their ideas; importing the
registry 0.80 -> 0.19 s; same 25 capabilities and 33 commands, compared by signature and help text.
(8) A fresh install is a first-class case: a `beats` tier (Beat This! had been installed by hand on one machine), the
README's three setup commands, NVIDIA named where it is needed, sam3 and SAM2Matting no longer cloned (unused).
(9) One process compiles librosa's numba functions, into our cache, while others wait (`ears._librosa`): four first
uses at once left files that crashed Python on every later run, 3 times of 3, and an agent's first calls are parallel.
Why: the user heard "astronaut" cut to "as" in a film `review` had scored 100. That film's agent cut by hand, but our
own `talk` was worse: on the same interview 13 of its 16 cuts were inside speech and "everybody" was gone. With
the clock fixed the old cutter still made 4 such cuts; the new one makes none but at windows typed in unbroken
speech, where it takes the dip between words. `tests/test_talk.py`: four minutes of words with known edges and a transcript up to 0.3 s
wrong; no cut inside a word, no word lost. The Rosa loss: the judge named eight seconds of one repeated action.
What it does not show: `review` still cannot hear a word clipped by a cut made outside `talk`. No film has been made
with the two new lines of the brief yet.
Alternatives: cutting on the wav2vec2 aligner's times (right to 20 ms, but needs the exact text and 1.3 GB).
Revisit: a clipped-word check in `hear` for recordings cut elsewhere.
