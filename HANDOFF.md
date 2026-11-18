# HANDOFF (Last Updated: 2026-11-18 03:30)

- **Phase / Milestone:** PLAN Phase A. Done: A1 review (ADR-042), A2 data + patch
  (ADR-043), A3 GOP-8 proxies (ADR-044), A6 GPU whisper (ADR-045), **A7 proof
  (ADR-046)**: `BENCHMARKS.md` head-to-head vs HyperFrames 0.9.9 and Remotion 4.0.540 +
  `bench/stress_spike.py`. Left in Phase A: A4 recipes 3, A5 director 4, A8 suite health.
- **Active Goal:** the speed-of-light loop (PLAN): a 5-min edit in ~3-5 min of agent time.

- **Environment Status:** doctor OK incl. whisper on CUDA. Rivals installed in
  `bench/rivals/{remotion,hyperframes}/node_modules` (gitignored; Remotion's headless
  shell fetched by `npx remotion browser ensure`; HyperFrames reuses the user's cached
  chrome-headless-shell). `bench/rivals/media/clip60.mp4` = test clip with a burned-in
  12-bit frame counter (recipe in `bench/rivals/README.md`). Agent shells disable .pyc
  writes: venv was compileall'd. No MCP server left running.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest **196 passed, 138 s** wall (123-138 s range).
  - `uv run python bench/rivals/run.py 10 60` (~25 min) -> `bench/rivals/results.json`:
    one change 2.9/3.1 s vs HyperFrames 27.9/123.3 s, Remotion 43.9/240.6 s; cold
    9.8/19.2 vs 24.7/134.2 vs 55.5/261.7 s; forced full re-render (Kinetix, proxy
    cached) 3.9/13.4 s; all outputs frame-exact on every frame; pictures agree within
    0.6-0.7 of 255.
  - `bench/stress_spike.py`: 9:16 + 640x360 OK; odd size -> exact fix; offline -> one note
    + "/lib/gsap.min.js is not on this machine"; 4 hard-kill variants -> 0 orphans.
- **Files Changed This Turn (paths + 5-word role):**
  - `BENCHMARKS.md` (new) — the claims, with caveats
  - `bench/rivals/{make,run}.py`, `README.md`, pins + lockfiles, `results.json` (new)
  - `bench/stress_spike.py` (new) — sizes, offline, kill
  - `src/kinetix/runtime/kinetix.js` — odd-size error names sizes
  - `src/kinetix/vendor.py` — one grouped offline note
  - `src/kinetix/errors.py` — missing /lib file detected
  - `tests/test_edit.py` — odd-size fix test
  - `pyproject.toml` (E501 off for make.py templates), `.gitignore`, ADR-046, PLAN, AGENTS
- **Locked Invariants / Gotchas Discovered:**
  - Frame-exactness across tools is checked with the burned-in counter, never by eye.
  - Kinetix "warm" with no change is a cache hit, not a render: quote full re-render too.
  - Rival caches/temps live in `bench/rivals/*/.cache` (TEMP/TMP pointed there): cold
    runs never touch anything outside the project.
  - Hard kills leave no orphans here (Chrome/Node/ffmpeg all exit with the parent).

- **Exact Next 1–3 Steps:** (PLAN.md Phase A, in order)
  1. A4 Recipes 3, flow slow motion first. Started (read only, no code yet):
     - Today: runtime `between()` (kinetix.js ~652) turns a fractional source frame into
       `srcNext` + `srcMix`; HEAD's `tex()` mixes them (plain blend = ghosting).
     - Spike first, known truth: 60 fps source (bench/media/4k/uhd60.mp4 scaled to 1080),
       keep every other frame, synthesise the dropped one by blend vs DIS-flow warp
       (cv2 remap), score PSNR/SSIM vs the real frame; pick flow res/preset by cost.
     - Likely design: a cached `flow` pass per range (like roto/depth) storing dx|dy side
       by side in ONE gray all-intra MP4 (luma only, no 4:2:0 chroma loss; reuse
       proxy.gray_video_command), read via k.video; the warp in GLSL where `tex()` mixes
       (or a `kx_flowmix` + draw option). Then auto motion blur, then match cuts.
  2. A5 Director 4: captions when a clip's own speech is the audio (ducked music), more
     than one look (palette from footage), match cuts; drafts still lint 100.
  3. A8 suite < 120 s; then Phase B (Studio) per PLAN.
- **Open questions for the user:** none.

- **Read On Demand:** `BENCHMARKS.md` | `PLAN.md` | `DECISIONS.md` ADR-042..046 |
  `bench/rivals/README.md`
