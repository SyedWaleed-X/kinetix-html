# HANDOFF (Last Updated: 2026-11-18 01:10)

- **Phase / Milestone:** PLAN Phase A. Done: A1 review loop (ADR-042), A2 edit data +
  patch/undo/variants (ADR-043), A3 GOP-8 proxies (ADR-044), **A6 whisper on the GPU
  (ADR-045)**: pinned CUDA 12 cuBLAS runtime (2 DLLs, sha256) preloaded; batched on CUDA.
- **Active Goal:** the speed-of-light loop (PLAN): a 5-min edit in ~3-5 min of agent time.

- **Environment Status:** `kinetix doctor` all OK incl. `whisper device: CUDA float16`.
  `models/cuda12/` holds cublas64_12 + cublasLt64_12 (fetched by `kinetix models
  --download`, wheel deleted). System CUDA 13.3, torch cu130. Agent shells set
  PYTHONDONTWRITEBYTECODE=1: the venv was compileall'd once (redo after `uv sync`).
  Media: `../wolf.mp4`, `examples/*/clips/`, `bench/media/` (gitignored). No MCP server
  left running.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **195 passed, 123 s wall**.
  - `kinetix models` (no download) -> FAIL with fix; `--download` -> fetched, verified,
    2 DLLs kept, wheel deleted (481 s, mostly the 553 MB download).
  - `bench/whisper_gpu_spike.py`: 12 s clip CPU 7.0 s -> CUDA 1.0 s, same words.
  - `bench/whisper_batch_spike.py talk.mp4 50`: 10 min of speech: CPU 857 s, CUDA
    sequential 141 s (94.6 % words, start p95 65 ms), CUDA batched 6.7 s (89.4 %,
    p95 94 ms; misses are neighbour-word timing slips, sequential misheard a word 11x).
- **Files Changed This Turn (paths + 5-word role):**
  - `vendor.toml` — `[runtimes.cuda12_cublas]` pinned wheel + files
  - `src/kinetix/vendor.py` — RuntimeSpec, fetch_runtime, load_runtime
  - `src/kinetix/ears.py` — preload runtime; batched on CUDA
  - `src/kinetix/doctor.py` — whisper device check
  - `src/kinetix/cli.py` — `models` also fetches runtimes
  - `bench/whisper_gpu_spike.py`, `bench/whisper_batch_spike.py` (new); ADR-045, PLAN,
    ARCHITECTURE (fallback matrix), AGENTS (install line, two gotchas)
- **Locked Invariants / Gotchas Discovered:**
  - ctranslate2 loads cuBLAS by bare name: preload by full path (`vendor.load_runtime`);
    PATH / add_dll_directory are not enough. cuDNN sub-libraries were not needed.
  - Scoring transcripts of a looped clip: by position or difflib is nonsense (autojunk,
    loop k vs k+n); score against the clip's own transcript at time mod the loop.
  - A slow test may be bytecode, not code: profile before blaming the change.

- **Exact Next 1–3 Steps:** (PLAN.md Phase A, in order)
  1. A7 Proof: BENCHMARKS.md, head-to-head vs HyperFrames and Remotion on this machine
     (same composition, clip, output; pinned versions in gitignored `bench/rivals/`;
     cold + warm + one-change re-render) + stress: 9:16 and odd sizes end to end,
     offline with `/lib` missing, zero zombie Chrome/ffmpeg after a hard kill.
  2. A4 recipes 3 (flow-interpolated slow motion, auto motion blur, match cuts).
  3. A5 director 4; A8 suite health (123 s now; target < 120 s).
- **Open questions for the user:** none.

- **Read On Demand:** `PLAN.md` | `DECISIONS.md` ADR-042..045 | `ARCHITECTURE.md` |
  `bench/whisper_batch_spike.py`
