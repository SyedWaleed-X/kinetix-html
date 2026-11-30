# HANDOFF (Last Updated: 2026-12-01)

- **Phase:** **V11-08b Agent diet II** done on branch `v1.1/V11-08b` (from main @ff4dd50), local
  commits only: NOT merged, NOT pushed (the user decides). Item 8 (`run_script`) not done: it needs
  KX-COLD-20 (~150K tokens; ask the user first).
- **Gate:** green 2026-12-01 (ruff, format, ty, pytest -n 3); wolf one-change warm 0.946 s
  (<= 1.0 s), cold 1.84 s.
- **What landed (ADR-115):**
  - Errors: every MCP/CLI error is `{message, fix}` (`errors.explained`; SDK refusals via a
    middleware in `mcp_server`); a locked file is named (`cache.atomic_output`); Studio bodies via
    `studio.read_object` (a bad body is a named 400).
  - Pictures: `sheet.build(tiles(width), columns, widest)` picks the width, sheets <= 1,000 px
    (`sheet.fit`); inspect/render default 4 columns. `Capability.images`: inspect_frames,
    render_frames, review, variants return PNGs inline.
  - `batch` capability (<= 12 calls, in order, failures as {message, fix}); tools/list pinned.
  - analyze/captions take audio-only files (edit grid 1/60 s); depth `levels` far/mid/near/center
    read back from the depth video; review writes `type` (type boxes JSON) and a state block in the
    edit's README.md. README.md and EDIT_PLAN.md are no longer fingerprinted (`project.NOTES`).
  - SKILL: neutral pairings (F-47); `test_doc_budget` holds SDK card == runtime exports.
- **Numbers:** sheet 48 frames 1940x1468 -> 996x1700 (~3.8K -> ~2.3K tokens est.); error kinds
  with a fix 1/4 -> 4/4; Read turns after a look -> 0.
- **Scratch:** `../kinetix-work/_v11_08b/` (home/ = its KINETIX_HOME with vendor.toml; wolf copy;
  gate.log; v11_14_prompt.txt).
- **Branches:** leave `v1.1/V11-hear` alone. V11-14 touches `studio.py`, `cache.py`, `api.py`, all
  changed here: branch it from `v1.1/V11-08b` (or from main once 08b is merged).
- **Gotchas:** a bash heredoc with `'EOF'` inside a Python heredoc turns `\\n` into real newlines;
  write such files with the edit tools. KINETIX_HOME needs a vendor.toml in it.
- **Next:** 1. The user: merge 08b into main? push? 2. V11-14 One writer (prompt:
  `git show fa3fe87:HANDOFF.md`, last section; base it as above). 3. V11-15.
- **Read On Demand:** PLAN.md protocol + V11-08 / V11-14 cards | ADR-114, 115
