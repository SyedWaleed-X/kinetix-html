# HANDOFF (Last Updated: 2026-12-02)

- **Phase:** V11-08b (ADR-115) and **V11-14 One writer** (ADR-116, all of it) are on `main` and pushed.
  README rewritten (hero = LET THE WORLD BURN, badges, per-OS quick start).
- **Gate:** green 2026-12-02: 505 tests, 189 s (over the 150 s budget: the new process/kill tests add
  ~30 s; trim later). test_edit (dom phase 0.0) can flake under -n 3 load; passes alone.
  Wolf one-change warm 0.81 s.
- **What landed (ADR-116):** locked revisioned authored log (`timeline.append`), per-author undo by
  inverse ops, base_rev rebase or named conflict, random cut ids + ordered Studio edit queue, SSE
  `/__kinetix/studio/events`, `cache --prune` (LRU, current export kept), per-state hash memo, readiness
  deadline `export.READY_S` with tab recycling, F-45 five, images by bytes, 400s naming fields.
  Mutants: 4 of 4 killed (`bench/mutants.py`).
- **Numbers:** 4x100 patches 400/400; 200 kill -9 file == log (`bench/v11_14_chaos.py`, 123 s);
  10 X presses = 10 cuts; patch -> Studio < 0.3 s.
- **Branches:** leave `v1.1/V11-hear` alone.
- **Gotchas:** shell heredocs feeding Python mangle `\n`: write files with the edit tools. Windows can
  refuse a READ of a file being replaced: `timeline.read_bytes` retries.
- **Next:** 1. V11-20 "Run me" installer (prompt below). 2. V11-15 Sound truth.
- **Read On Demand:** PLAN.md protocol | ADR-115, 116 | `kinetix doctor`, `vendor.py`, `vendor.toml`

## Exact prompt for V11-20 "Run me"
Build V11-20 in kinetix-html/: one file a person double-clicks after cloning (`RunMe.bat` on
Windows, `RunMe.command` macOS, `run-me.sh` Linux), and it sets everything up, step by step. Read
CLAUDE.md, AGENTS.md, ENGINE.md, HANDOFF.md, PLAN.md's protocol, resources.md, SECURITY.md,
`doctor.py`, `vendor.py`, `vendor.toml`, KinetixStudio.bat. Branch v1.1/V11-20 from main; add a
PLAN card and an ADR. The launcher stays tiny: it gets uv (official installer, after asking) and
hands over to `uv run kinetix setup` (a new capability), where the logic lives, tested.
`setup` must: inspect the machine (OS, CPU, RAM, free disk, GPU + VRAM + driver, CUDA/MPS, Chrome or
Edge, ffmpeg, network) and say what it found; install what is missing, asking Y/N for each with
what it is, its size and time, and what works with and without it (core editor; audio tier =
beats/captions; roto tier = rotoscope + depth; whisper GPU; lyrics models), recommending per
machine (no CUDA: skip GPU torch, say why); create the folders; download each model with sha256
checks and resume; respect licences (MatAnyone2 non-commercial: say so before download); end with
`doctor` green and a 10 s demo draft + export, then offer to open the Studio. Safe to rerun
(idempotent, picks up where it stopped), works offline for what is present, `--yes` for
unattended, never needs admin, never writes outside the project or the uv/cache dirs it names.
Known answers: a fresh clone in a temp dir on this machine reaches a working export; a dry run on
a simulated no-GPU machine skips GPU tiers and says why; a killed download resumes. No push: ask.
