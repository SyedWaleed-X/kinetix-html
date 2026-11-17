# HANDOFF (Last Updated: 2026-11-17 23:40)

- **Phase / Milestone:** PLAN Phase A. Done: A1 review loop (ADR-042), A2 edit data +
  patch/undo/variants (ADR-043), **A3 proxies (ADR-044)**: GOP-8 proxies with an
  offsets + keyframes index replace all-intra; 6x smaller, seeks as fast or faster.
- **Active Goal:** the speed-of-light loop (PLAN): a 5-min edit in ~3-5 min of agent time.

- **Environment Status:** `kinetix doctor` OK (not re-run); whisper on CPU (cublas64_12.dll
  missing). `gh` absent. Media: `../wolf.mp4`, `examples/*/clips/`, `bench/media/`
  (gitignored; `review5/`, `patch-a2/`, `seek/` scratch edit, `long/long20.mp4`).
  `.kinetix-cache/proxy` still holds ~17 GB of pre-ADR-044 (v5) proxies nothing uses any
  more: deleting them is safe (derived) but was left for the user to OK. No MCP server
  left running.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **195 passed**, 135 s wall.
  - `bench/bench_proxy_size.py` (3 sources): GOP 8 QP 24 = 0.77-1.95 GB / 20 min at
    46.9-50.7 dB; shipped QP 22 for margin.
  - `bench/bench_seek.py`: random seek 20-min clip 24 -> 13.9 ms, 4K source 10.4 -> 10.4,
    10 s clip 3.3 -> 4.0; in-order 0.85-1.43 ms.
  - Via MCP on the 20-min clip: ingest 68.6 s (was 75.6), proxies 0.69 + 1.17 GB (were
    4.14 + 7.05), cold 20-min export 234 s at 188 fps (was 259 s); inspect_frame of a
    mid-GOP frame looked at: clean.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/hardware.py` — PROXY_GOP=8, proxy_args, QP 22
  - `src/kinetix/proxy.py` — AUD scan, FrameIndex, `decodable`, rgb_blocks
  - `src/kinetix/runtime/kinetix.js` — decode from keyBefore; post-flush keyframe
  - `src/kinetix/sheet.py`, `api.py` (inspect_frame), `project.py` (manifest keys)
  - `tests/test_m1.py` (keyframe contract, NVENC + x264), `tests/test_chaos.py`
  - `bench/bench_proxy_size.py`, `bench/bench_seek.py` (new); ADR-044, PLAN, ARCH, AGENTS
- **Locked Invariants / Gotchas Discovered:**
  - Proxy frames are AUD-delimited; keyframes = frames with an SPS; no B-frames, so the
    k-th decode output is frame k. Every reader goes through `proxy.decodable`.
  - Chrome's VideoDecoder refuses a delta chunk after `flush()`: restart at the keyframe.
  - x264 restarts its GOP at scene cuts: assert max key gap, not fixed positions.
  - In-page `performance.now()` is the runtime's virtual clock: time benches from Python.
  - `bench/roto_spike.py`, `bench/eyes_parallel_spike.py` read the old index (historical).

- **Exact Next 1–3 Steps:** (PLAN.md Phase A, in order)
  1. A6 whisper on GPU: CUDA 12 cuBLAS for ctranslate2 (pinned, sha256, isolated folder,
     DLL dir), CPU fallback with a note; measure on the 20-min clip and the speech test
     (the suite's slowest, 22 s).
  2. A7 BENCHMARKS.md vs HyperFrames/Remotion (pinned in gitignored `bench/rivals/`) +
     stress (9:16, offline `/lib` missing, zero zombies after a hard kill).
  3. A4 recipes 3 / A5 director 4, then A8 suite health.
- **Open questions for the user:** OK to delete the ~17 GB of stale v5 proxies?

- **Read On Demand:** `PLAN.md` | `DECISIONS.md` ADR-042/043/044 | `ARCHITECTURE.md` |
  `bench/bench_seek.py`, `bench/bench_proxy_size.py`
