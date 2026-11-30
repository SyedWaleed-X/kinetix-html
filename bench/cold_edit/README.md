# KX-COLD-20: the cold-agent benchmark (ADR-095)

A fresh agent makes the same ~21 s lyric edit from cold footage. Run it at version milestones
only: it costs ~150K agent output tokens and ~30 minutes. Results go in `BENCHMARKS.md`.

## What is frozen
- **Inputs:** `inputs.json` pins 7 files by sha256 and size. Their names and paths under the
  user's arsenal root live in `../kinetix-work/kx-cold-20/inputs.local.json` (the user's library
  stays off GitHub).
- **The brief:** `BRIEF.md`.
- **The agent's prompt and the two scripted user notes:** `AGENT_PROMPT.md`.
- **The answer key:** `truth.json`, in song seconds: the user-corrected word onsets, the
  measured grid and the drops. It holds lyrics, so it is **not** in the repo. It lives in
  `../kinetix-work/kx-cold-20/` next to `note2.md` (the lyric correction note); its `notes`
  field says how it was derived.

## Run
1. **Prepare the run folder:** `uv run python bench/cold_edit/prepare.py --root "<arsenal root>"`.
   This creates `../kinetix-work/kx-cold-20/runs/<date>/` with:
   - `footage/`: copies, sha256-checked;
   - `home/`: an empty cache + vendor.toml;
   - `edit/` and `logs/`;
   - `env.sh`, which defines `stage` and `kx`.
2. **Start telemetry** in the background (PowerShell):
   - `nvidia-smi --query-gpu=timestamp,utilization.gpu,utilization.memory,utilization.encoder,utilization.decoder,utilization.ofa,memory.used,power.draw,clocks.sm --format=csv,noheader -lms 500 -f <run>\logs\gpu.csv`
   - `typeperf "\Processor(_Total)\% Processor Time" "\Memory\Available MBytes" "\PhysicalDisk(_Total)\% Disk Time" -si 1 -o <run>\logs\cpu.csv -y`
3. **Start the server** in the background, from the repo:
   `source <run>/env.sh && uv run kinetix mcp --http --port 8766`.
4. **Start a fresh agent** (no prior context) with `AGENT_PROMPT.md`, run path filled in.
   - Send note 1 when it reports its first export.
   - Send note 2 together with note 1, or once note 1 is done.
5. **Measure:**
   - `uv run python bench/cold_edit/analyze.py <run>`: stages, tool time, agent gaps, GPU/CPU.
   - `uv run python bench/cold_edit/score.py <run>/edit --truth ../kinetix-work/kx-cold-20/truth.json`:
     sync vs truth.
   - Agent tokens: from the harness's usage report, or by summing `message.usage` in the
     agent's transcript.
   - Check that the export plays at its length: `ffprobe -show_entries stream=duration`.
6. **Clean up:** delete `<run>/home` and `<run>/footage`. Keep the logs, the reports,
   edit.html and its data, FRICTION.md and out.mp4.

An interrupted run (a usage limit, a crash) logs `<epoch> outage start` and
`<epoch> outage end` in `logs/stages.log`; analyze.py subtracts the outage.

## History
- **v1, 2026-11-24.**
  - The brief quoted a mishearing from the engine's raw lyrics (a mishearing), which the
    user had corrected in SHOWCASE45. From v1.1 on, the brief names the window by time only,
    and note 2 brings the correction.
  - Results and the export bug it found: BENCHMARKS.md "KX-COLD-20 v1".
