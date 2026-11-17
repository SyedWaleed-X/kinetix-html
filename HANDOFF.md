# HANDOFF (Last Updated: 2026-11-17 23:40)

- **Phase / Milestone:** M0-M4, long footage, time ownership, type library, speed-of-light
  profiling, lint v1/v2 (ADR-031/037), recipes part 1 (ADR-033), captions (ADR-034), suite
  speed (ADR-035), director v2 (ADR-036), chaos parts 1-2 (ADR-038/039) done.
  Face pass still BLOCKED on the user's explicit OK to download YuNet (they replied
  "continue" without answering; not treated as consent). Next: benchmark vs HyperFrames/
  Remotion (needs installs: ask), preview==export check, recipes part 3.
- **Active Goal:** Agent drops clips in a folder -> `ingest`/`draft` -> writes edit.html in
  any web code (nothing built in is a ceiling) -> looks at frames -> `lint_edit` -> exports
  fast. The editor must never be the creativity bottleneck (AGENTS.md rule).

- **Environment Status:** `kinetix doctor` all tiers OK. `KINETIX_BROWSER_ARGS` adds Chrome
  flags (`--disable-gpu` = CPU rendering). opencv headless has no Haar cascades; YuNet
  (`face_detection_yunet_2023mar.onnx`, ~230 KB, opencv_zoo, MIT) not downloaded. `gh` CLI
  absent. Whisper on CPU. `.kinetix-cache` is 21 GB (20-min clip proxies; PLAN P4 disk
  budget). Media: `../wolf.mp4`, `examples/montage/clips/`, `examples/captions/clips/`
  (gitignored), `bench/media/` (gitignored: pan/, 4k/uhd60.mp4, drafts).

- **Last Verified Command & Result:**
  - Gate: ruff/ty clean, **168 passed in 113 s** (close to the 2-min budget: watch it).
  - `bench/chaos_kill_spike.py 3|11|15`: resume renders 27/3/0 of 30 segments, 1800/1800
    frames decode, no partial files in the cache.
  - No GPU (`--disable-gpu`): same picture (< 1 level on a smooth gradient), export note
    "rendering on the CPU"; simple 1080p 17-42 fps, velocity example 1.4 fps.
  - 4K60 source: analyze 4.4 s / 10 s, 1080p edit 228-249 fps; 4K60 export 35.5 fps (was
    failing: H.264 level fixed at 4.2).
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/runtime/kinetix.js` — H.264 level by size, CPU note
  - `src/kinetix/browser.py` — KINETIX_BROWSER_ARGS extra Chrome flags
  - `bench/chaos_kill_spike.py` — kill export, verify resume
  - `tests/test_chaos.py` — no-GPU parity, 4K60 export
  - docs: ADR-039, PLAN, README (no-GPU escape hatch), SKILL speed notes
- **Locked Invariants / Gotchas Discovered:**
  - The page's performance.now is the VIRTUAL clock: time page code with a fresh iframe's
    `contentWindow.performance`.
  - GPU work is async: per-pixel shader cost shows up at the first sync (canvas capture).
  - Chaos/cache spikes need unique content per run, or they measure a cache hit.
  - VideoStream width/height are display size; rotated sources skip CUDA decode; VFR uses
    the capture-rate grid; proxy cache hits are integrity-checked.
  - Run ruff AFTER the last docs edit.

- **Exact Next 1–3 Steps:**
  1. Ask again (clearly) for the YuNet download; if yes: face pass -> lint v3 + director v3.
  2. Preview == export check (live player frame hashes vs export, sampled) — no installs.
  3. Benchmark vs HyperFrames/Remotion (needs npm installs: ask), recipes part 3.
- **Open questions for the user:** OK to download YuNet (~230 KB, MIT)? OK to install
  HyperFrames and Remotion (npm) for the benchmark?

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
