# HANDOFF (Last Updated: 2026-11-15 18:25)

- **Phase / Milestone:** M0 + M1 complete. Next: M2 (single-HTML WebGL2 engine + live player).
- **Active Goal:** Build `edit.html`: TIMELINE v1 + WebGL2 compositor + frame-exact WebCodecs
  video layers over the all-intra proxy, with `seekFrame(f)` determinism.

- **Environment Status:**
  - Windows 11, RTX 3060 12 GB (driver 610.88), ffmpeg 8.1, Chrome 157, Python 3.12.14 (uv-managed).
  - `kinetix doctor`: core OK, export OK (hardware H.264 WebCodecs in headless Chrome), gpu OK,
    vendor repos pinned, weights linked.
  - **PENDING:** `uv sync --extra all` (torch 2.11.0+cu130) was still downloading at handoff
    (slow PyTorch CDN; first attempt timed out). Until it finishes the project `.venv` has
    core only, and `mcp` (added to core deps + `uv.lock`) is not installed in `.venv` yet.
    Finish with: `$env:UV_HTTP_TIMEOUT='300'; uv sync --extra all --managed-python`
  - torch-in-venv CUDA check NOT yet run. ctranslate2 CUDA for whisper NOT yet verified.

- **Last Verified Command & Result:**
  - `uv run --no-sync --with "mcp>=2.3" --with "librosa>=1.0" pytest` -> **42 passed** (31.7 s),
    incl. real NVENC encode + ffprobe, browser probe, MCP in-memory + Streamable HTTP.
  - 60 s 1080p30 H.264 -> 720p all-intra proxy: **2.71 s = 22.1x realtime**, GPU decode;
    ffprobe: 1800 packets, 1800 keyframes, CFR 30/1.
  - `analyze` on the same clip: 10.9 s cold (librosa dominates), **0.07 s cached**; tempo
    129.2 vs true 128 BPM; all real cuts found.
  - `ruff check` + `ruff format --check` clean. `ty check`: only 3 `import-not-found` for
    `mcp` (resolves once the sync above completes) — re-run the full gate after syncing.

- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/api.py` — capability functions, the product surface
  - `src/kinetix/capabilities.py` — registry generating CLI + MCP
  - `src/kinetix/mcp_server.py` — MCP stdio/HTTP from registry
  - `src/kinetix/proxy.py` — all-intra GPU scrub proxy
  - `src/kinetix/eyes.py`, `ears.py`, `peaks.py` — cuts/flow, beats/energy, top-k
  - `src/kinetix/cache.py`, `media.py`, `errors.py` — content cache, probe, errors
  - `AGENTS.md`, `SKILL.md`, `DECISIONS.md`, `PLAN.md` — rules, taste bans, ADRs
  - `tests/test_m1.py`, `test_mcp.py`, `conftest.py` — synthetic-truth clip tests

- **Locked Invariants / Gotchas Discovered:**
  - NVENC rejects `-g 1` under `-tune hq`; all-intra needs `-tune ll` (see
    `EncoderSpec.intra_args`). Doctor's probe now tests both arg sets.
  - NVDEC needs `-threads 1` before `-i`: 16 CPU threads ask for 39 > 32 decode surfaces and
    `cuvidCreateDecoder` fails. Without it every 1080p proxy silently fell back to CPU decode.
  - ffmpeg's *first* error line is the cause; the last is generic fallout (`Result.error_line`).
  - MCP SDK is v2: `from mcp.server import MCPServer`; only `ToolError` messages reach the
    agent — any other exception becomes an opaque "Error executing tool".
  - The `uv` on PATH lives inside Sammie-Roto-2 and `python` on PATH is LibreOffice's:
    always `uv run` / `--managed-python`; never bare `python` for project code.

- **Exact Next 1–3 Steps:**
  1. Finish the sync above; run the full gate + `uv run kinetix doctor`; confirm torch CUDA row
     is OK and check `ctranslate2.get_cuda_device_count()`; run `analyze --words` once.
  2. M2 step 1: `kinetix/timeline.py` (TIMELINE v1 dataclasses + validation, layers-at-frame via
     sorted starts + bisect) and `engine/` WebGL2 compositor skeleton exposing
     `window.__kinetix.{ready,seekFrame,renderAtTime,frameHash}`; test: same frame twice ->
     identical `frameHash` in headless Chrome over `kinetix.serve`.
  3. M2 step 2: WebCodecs `VideoDecoder` over the all-intra proxy (demux with Mediabunny
     1.66, inlined — search its current docs first), then `kinetix lint-edit` (ADR-015).

- **Open questions for the user:** proxy quality is `-qp 20` (~29 Mbps at 720p, 218 MB/min);
  drop to qp 24 if disk matters. Bunny-loop cut at frame ~1009 of the bench clip was not
  flagged (visually near-identical frames) — acceptable, noted for the M5 chaos set.

- **Read On Demand:** `ARCHITECTURE.md` | `PLAN.md` | `DECISIONS.md` | `SKILL.md`
