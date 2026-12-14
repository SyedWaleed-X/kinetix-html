# KinetixHTML: Agent Rules

KinetixHTML is a local-first video editor where **an edit is code and data**: an `edit.html`
(HTML/CSS/JS/GLSL, rendered frame-exact on the GPU) reading `timeline.json`, fed by cached AI
passes.

**North star:** drop clips in a folder and an agent, or a person, makes an After-Effects-grade
edit fast. Its sync is right by construction and its quality is verified, not hoped. The
editor is never the bottleneck. Every decision should raise UX, DX and AX together.

## Start of every session
1. Read `HANDOFF.md`.
2. Pick the path for this session:
   - Engine work: read `ENGINE.md` (laws, code bans, runtime and test rules), then your
     chunk's card in `PLAN.md` (the protocol is at its top) and only the files it lists.
   - A job done WITH the editor (an edit, lyrics, split, roto): read `WORKFLOW.md` and write
     your plan before the first tool call.
3. Everything else is on demand:

| Doc | Read when | Update when |
|---|---|---|
| `HANDOFF.md` | always, first | every turn (overwrite, <= 60 lines, <= 4K chars) |
| `ENGINE.md` | before any engine work | a law, ban or runtime/test rule changes |
| `PLAN.md` | engine work: the protocol + your card only | a card starts, lands or moves |
| `WORKFLOW.md` | before any job done with the editor | a stage, recipe or folder rule changes |
| `EDIT_PLAYBOOK.md` | its Card before making or judging an edit; sections on demand | a craft rule earns or loses its place |
| `SKILL.md` | writing edit code: §2 SDK card + §3 bans; §6 reference on demand | SDK or taste rules change |
| `ARCHITECTURE.md` | before touching a module you don't know | data flow, module or format changes |
| `DECISIONS.md` | its index (top) before relitigating anything | a decision, dependency or pin changes |
| `BENCHMARKS.md` | before claiming speed; the full budget table | a budget or render-path number changes |
| `resources.md` | before any network fetch | a provider, rule or licence fact changes |
| `SECURITY.md` | keys, tokens, servers, anything that leaves the machine | a secret or door changes |
| `docs/archive/` | history: earlier plans and docs, word for word | before restructuring a doc (copy it there first) |

## Commands
- **Install:** `uv sync`. AI tiers: `uv sync --extra roto|audio|all`. GPU whisper on Windows:
  `uv run kinetix models --download`.
- **People:** `uv run kinetix studio`, or `KinetixStudio.bat` / `.command`.
- **Health:** `uv run kinetix doctor [--quick] [--json]`. Capabilities: `uv run kinetix --help`.
- **Vendor and weights:** `uv run kinetix setup-vendor`, then
  `uv run kinetix models --from <dir>` or `--download`.
- **Gate:** `uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run pytest -n 3`
  (~2.7 min; real GPU and browser tests). For one test, drop `-n 3`.
- **Dogfood as an agent:** start `uv run kinetix mcp --http --port 8765` (restart it after code
  changes). Claude Code connects natively through the project `.mcp.json`; from a shell,
  `uv run python bench/mcp_call.py <tool> '<json>'` (`--describe`, `--batch`, `--json`).
- **Cold agent benchmark (milestones only):** `bench/cold_edit/README.md` (KX-COLD-20).

## The bar: god-tier is the floor
- **The ask is the floor: deliver the deeper version, not a bigger one.** Before the first tool call
  of any non-trivial task, answer four questions in your plan (a line each), then restate the task
  as what they imply and do that:
  1. **The pro's move:** what would the best person in this field do here that was not asked for?
     (The editor who checks the delivered file, the security engineer who attacks from a raw socket.)
  2. **The rawest material:** start from the primary source (the code, the decoded frames, the
     waveform, the spec, the API's own docs), not from a summary of it, ours included.
  3. **The exact methods and tools:** name them (a known-answer test, a profiler trace, a frame
     diff, a second independent model), and check this machine has them (`Best tool first`).
  4. **The independent proof:** what, other than the agent's or the user's say-so, shows the result
     is right? A measurement, a red-then-green test, a killed mutant, the decoded artefact.
  Deeper, never bigger: no extra scope, files or abstractions the outcome does not need. If the
  user's framing is the weak point, say so with evidence, propose the better task, and do that.
- **Best tool first.** Inventory what is already here (this editor, `models/`,
  `~/.cache/huggingface`, `.kinetix-cache/`), pick by measured quality, fetch something clearly
  better (`resources.md`) and say so. When two tools disagree, reconcile against known truth.
- **The user's ear and eye outrank every model.** When they say a word or a timing is wrong,
  find out why the tool missed it and fix the method.
- **Masterclass, not bloat.** The simplest correct approach, done exactly. An unmeasured number
  is a guess: label it.
- **Twelve laws** (`ENGINE.md`; each paid for by a green light that was lying): judge the
  artefact, not the process; identity is the whole closure; purity is proven; correct or loud,
  never quietly wrong; one writer, one log, one clock; mechanical sympathy; data before code;
  bounded by construction; loopback is a public address; a human's latency is a frame budget;
  tokens are frames (cost = context x turns); anti-fragile tests.

## Invariants (each is checked by a test or by `review`)
- **Sync.** Type is visible on its word's vowel onset, ±1 frame. Cuts land within ±1 frame of
  the edit's measured grid. Words on screen are the confirmed lyrics, never unchecked ASR.
  `review` reports all three (V11-01).
- **Source safety.** Never write into a user's source folders (their footage drives). Derived
  media goes to the cache or the edit folder (ADR-094). Originals are never moved, renamed,
  re-encoded or deleted.
- **Bounded context.** Capability replies stay under 4K chars. The docs an agent must read
  before its first editing call stay under 30K chars (`bench/preread.py`, a test guards it).
  Images are sized for tokens: a 1080p image costs ~2.7K tokens.
- **Speed claims carry numbers** (budgets: `ENGINE.md`, `BENCHMARKS.md`).

## Taste and creative licence
- `SKILL.md` bans and `EDIT_PLAYBOOK.md` §15-17 are requirements. The lint enforces some;
  `bench/edit_meter.py` the energy floors and word coverage that lint 100 misses. When a rule
  flags what a viewer would not notice, fix the rule with a measurement, not the edit.
- Be bold where it is a real visual win and the lyric, story or beat motivates it: type behind
  the subject, rack focus, flow blur, impact frames, 3D type. Per-shot gimmicks are banned;
  signatures built from the edit's own passes are required (PLAYBOOK Card 10).

## Environment gotchas (this machine; the full list: `ENGINE.md`)
- `python` on PATH is LibreOffice's: always `uv run`. Windows Python cannot open `/c/...`
  paths: pass `C:/...`. Python on Windows writes CRLF: keep files LF.
- Open files lock exports on Windows (WinError 5): export to a new path.

## Safety
- Stop the Studio/Home servers you start when you finish. Every server needs its token
  (ADR-111): open the URL it prints, never strip its `kx=`; MCP HTTP takes
  `Authorization: Bearer` + `.kinetix-cache/mcp-http.token` (`bench/mcp_call.py` sends it).
- Never modify or delete anything outside this project folder and `../kinetix-work/`.
  External checkpoint folders and the user's footage drives are read-only.
- Never kill processes this project did not start.
- Never commit copyrighted media or lyrics.
- AI-tier model licences are non-commercial (ADR-006). Libraries in `[libs]` are MIT or the
  GSAP standard licence.

## Handoff rule
- **Engine work:** at the end of every turn overwrite `HANDOFF.md` in place (fixed schema,
  <= 60 lines, no history) so a fresh session resumes with zero guesswork. Update `PLAN.md` when
  a card's state changes.
- **An editing job:** its state lives in its edit folder's `README.md`; HANDOFF.md gets one line.
- **A benchmark run** touches neither.
