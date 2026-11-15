# DECISIONS (ADRs — 3 lines each: Decision / Why / Revisit when)

**ADR-001 — Python 3.12 + uv, tiered extras (core / roto / audio / all)**
Decision: `requires-python >=3.12,<3.13`; default `uv sync` has no torch; AI lives in extras.
Why: librosa 1.0 and sam3 both need >=3.12; core must install in seconds on any machine.
Revisit: when torch + all vendor repos are proven on 3.13.

**ADR-002 — Why we can beat hyperframes / Remotion (sources read 2026-11-15; speed unmeasured until M5)**
Decision: constrain the renderer to one WebGL2 canvas + declarative TIMELINE instead of arbitrary DOM/CSS, and build everything on that constraint:
1. *Capture.* They render general HTML, so each frame = layout + paint + screenshot + IPC (hyperframes: CDP `HeadlessExperimental.beginFrame` screenshots piped to ffmpeg; Remotion: N browser tabs each screenshotting, PNG/JPEG, PNG documented as slower). Ours: the frame is already a GPU texture -> `VideoFrame(canvas)` -> hardware WebCodecs/NVENC. No screenshot, no image codec, no per-frame IPC.
2. *GPU.* Remotion docs: headless Chromium disables the GPU by default (needs `--gl`), cloud boxes have none. Ours: GPU verified by `kinetix doctor` (ANGLE on RTX 3060, hardware H.264) and warned when software.
3. *Video inputs.* `<video>` seeking is async and stalls (Remotion ships three video tags and a "slow method to extract frame" warning; hyperframes pre-extracts frames). Ours: NVDEC-built all-intra proxy, so any frame is one independent decode via WebCodecs.
4. *Re-edits.* They re-render the timeline (parallel workers shorten it, nothing is reused). Ours: closed-GOP segments keyed by content hash; an edit re-renders only dirty segments and splices with `ffmpeg -c copy` in < 1 s.
5. *Intelligence.* Neither analyses footage. Ours caches cuts/flow/beats and MatAnyone2/SAM mattes + depth as assets: beat sync, optical-flow blur, depth-sandwiched type become data lookups at render time.
Why: the bottleneck is architectural (CPU capture of a general page), not tuning. Credit where due: hyperframes already streams frames (no PNGs on disk) and has a macOS in-page fast path; the gap is real but must be measured.
Revisit: M5 benchmark on the same clip/hardware. If we are not >= 5x on a 60 s 1080p60 edit, this ADR is wrong and gets rewritten.

**ADR-003 — Matting = MatAnyone2; tracking = SAM2.1 B+; text grounding = SAM 3.1 on keyframes only**
Decision: prompt (box/point, or text via SAM 3.1 image mode on 1 keyframe) -> SAM2.1 B+ mask -> MatAnyone2 propagates alpha. SAM 3.1 never tracks whole clips.
Why: MatAnyone2 + SAM2.1 B+ weights are already on disk, sha-verified, proven in 12 GB. SAM 3.1 weights are gated on HF and its video-mode VRAM on 12 GB is unverified; using it for one frame sidesteps both.
Revisit: M4 bake-off (below) on a real anime fast-motion clip.

**ADR-004 — SAM2Matting is a bake-off candidate, not the default**
Decision: vendor it pinned; benchmark SAM2Matting-SAM2.1B+ vs ADR-003 in M4 (quality, fps, peak VRAM).
Why: it explicitly targets anime + rapid motion and unifies tracking+matting, but pins torch 2.8 / torch-tensorrt and is unproven here.
Revisit: winner of the M4 benchmark becomes default; loser is removed from vendor.toml.

**ADR-005 — Depth = Depth-Anything-V2-Small via `transformers`, no vendored repo**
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

**ADR-008 — Export primary = WebGL2 -> WebCodecs -> Mediabunny (in-page), fallback = raw frames -> ffmpeg pipe**
Decision: render and encode inside system Chrome/Edge (H.264 WebCodecs), mux with Mediabunny 1.66 inlined into the HTML (no CDN); ffmpeg does audio mux + segment concat. Fallback pipes raw RGBA to the probed encoder.
Why: frames stay in the GPU process (zero PNG); Chrome ships the H.264 encoder, bundled Chromium does not.
Revisit: M3 measures both paths; fastest correct one wins. Hardware WebCodecs in headless is unverified until then.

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
Decision: `SKILL.md` states concrete bans; the measurable ones (off-beat cuts, uniform easing, opacity-only entrances, banned palettes, equal shot lengths) become `kinetix lint-edit` over the TIMELINE in M2.
Why: "avoid slop" as prose gets agreed with and ignored; a failing lint does not.
Revisit: when a ban blocks a deliberate, good edit — add an explicit per-layer waiver with a reason, never loosen the rule.

**ADR-016 — Source identity = full SHA-256, memoised by (path, size, mtime)**
Decision: cache keys use the real content hash; the hash is computed once per file state and remembered in `.kinetix-cache/index/`.
Why: partial-file fingerprints are faster but silently collide on in-place edits; a memo gives the same speed on every later call.
Revisit: if first-touch hashing of multi-GB sources becomes the bottleneck (then hash in parallel with the proxy decode).

