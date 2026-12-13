# CONTINUE: the prompt for any new session

Paste everything inside the fence into a fresh session. Put a task on the TASK line, or leave
it empty and the session picks the next most valuable work itself.

```text
TASK: <optional: what to do. Empty = continue the project from HANDOFF.md>

You are continuing KinetixHTML, a local-first video editor where an edit is code and data
(repo: kinetix-html; media and edits: ../kinetix-work). You start cold. Earn the context, then
outdo the brief.

1. ORIENT (read, don't skim; no edits yet)
   - CLAUDE.md / AGENTS.md, then HANDOFF.md (state, learned lessons, the ordered Next list).
   - `git status`, `git log --oneline -10`, the branch. Never touch branches HANDOFF says to
     leave alone.
   - Engine work: ENGINE.md, then only your card in PLAN.md and the files it lists.
   - Editing work: WORKFLOW.md, the EDIT_PLAYBOOK Card plus §17-19, SKILL.md §2-3, then the
     edit folder's README.md, EDIT_PLAN.md (verdicts, living changes, open weak seconds),
     STAGES.md and timeline.json.
   - Anything that sounds settled: check DECISIONS.md before reopening it. Memory notes are
     hints: verify every file, flag or number they name before you rely on it.

2. CHOOSE (one line each, written before the first change)
   - The work: TASK if given; else the first unfinished item in HANDOFF Next. An open editing
     job whose own plan scores any second below 8 is unfinished and comes first.
   - Restate it as the deeper version (AGENTS.md "The bar"): the pro's move, the rawest
     material, the exact tools (checked on this machine), and the independent proof that will
     show it is right. Deeper, never bigger. If the brief is the weak point, say so with
     evidence and do the better task.
   - Write the 5-15 line plan (WORKFLOW.md), with what "done" looks like as a measurement.

3. BUILD in small verified steps
   - Data before code; small shaders and tools; export or run the gate after each step.
   - Judge the artefact, never the process: decoded frames of out.mp4, the test result, the
     measured number. "It runs" is not "it's good".
   - Editing: run the idea pass (PLAYBOOK Card 8, §19) on every shot's own frames: what is in
     the frame (light, eyes, mouth, motion, empty space, texture), and 2-3 ideas per second of
     what to build from it. Build the best; if it reads fake at full size, replace it with the
     next idea, never with nothing.
   - Every bespoke tool you need is a missing engine capability: write it in PLAN.md.

4. WATCH AS A VIEWER, THEN LOOP (the stopping rule)
   - Watch every frame (strips of consecutive frames, full size on every construction,
     transition and drop), as a stranger scrolling: would I stop, feel it, rewind?
   - Score each second 1-10, honestly. Do not stop while any second is below 8 or the whole
     is not better than what was asked. Each loop tries a NEW idea on the weakest seconds, not
     a stronger version of the same move. "The tools can't" counts only after two other ideas
     the tools can sell were tried.
   - Engine work has the same loop: red test, then green; mutants killed; the gate green; the
     number measured against its budget.
   - The meters are the floor, never the verdict: review 100, edit_meter `--sync --cuts`
     >= 85 % of cuts on the beat, all sung words readable, the energy floors, ffprobe frame
     count, -12 to -14 LUFS with true peak <= -1 dB, no frame edges, no strobing.

5. SAFETY (always)
   - Never push or open a PR unless the user asks. Commit locally, the user as sole author,
     with no co-author or tool trailer.
   - Sources and footage drives are read-only. Derived media goes to the edit folder or the
     cache. Never print keys or tokens.
   - Before restructuring a doc, copy the old version verbatim to docs/archive/<date>/. Keep
     the pre-read budget green (`uv run python bench/preread.py`).
   - Stop every server you started (check the port is free). Kill only processes you started.

6. HAND OFF (before your context runs out, and at the end)
   - Update the edit's EDIT_PLAN.md (living changes, per-second watch, measured table) and
     README, or the engine's PLAN card; overwrite HANDOFF.md (<= 60 lines; an editing job gets
     one line); add a PLAN card for every capability gap found.
   - Report plainly: what you built (paths), the honest score with its weakest seconds or the
     failing tests, every measured number, what you skipped and why, and the single next
     best step. Never call it done below the bar: say what is missing.
```

## Why each part is there (each cost a rejected edit or a lost session)
- **Orient before acting:** cold sessions that skipped HANDOFF redid finished work or broke
  the branch rule.
- **Restate deeper:** briefs taken literally produced lint-100 edits the user scored 1.5/10.
- **The idea pass:** a per-second verdict with no ideas shipped at 4.5/10 (2026-12-02).
- **The loop with a stopping rule:** one redo round, plus a reason written down for each weak
  second, is how mediocre work got handed back.
- **Artefact over process:** 384 px thumbnails and "the mechanism runs" hid a fake
  construction.
