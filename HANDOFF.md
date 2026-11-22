# HANDOFF (Last Updated: 2026-11-22 20:30)

- **Phase / Milestone:** v1.0 polish done (PLAN "v1.0"): Studio Home + launchers (ADR-080),
  A/B/C takes (ADR-081, closes D1), zero-key Commons + Archive fetch (ADR-082), Manga
  example (ADR-083), public README, version 1.0.0. Phases A-D done.
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`); drafts that sound, hit and frame like an editor made them.

- **Environment Status:** doctor OK. No provider keys set (Openverse, Commons, Archive are
  live without them). `PROJECT_URL` = github.com/SyedWaleed-X/kinetix-html (the user chose
  it; sent in the fetch User-Agent, README, pyproject). Not pushed. No LICENSE file yet.
  Gitignored dev data: `starter-clips/` (+ `-draft/`, `-takes/`) from the Home's starter
  pack, `bench/media/d2/` (D2 flagship: `flag/`). No server or browser pane left running.

- **Last Verified Command & Result:**
  - Gate: ruff + ty clean; `pytest -n 3` 294 passed in 82.9 s (95.7 s on the run before).
  - Tool list + instructions: 14,969 chars (descriptions + input schemas + INSTRUCTIONS;
    15,023 before this session by the same count; the doc's old 14.6K was another count).
  - Home in the built-in browser: starter pack (4 Commons shots + Karl King march) -> 9:16
    draft -> Studio opened itself; folder picker -> 3 takes in 10.7 s, sheet + Open A/B/C;
    D2 flag opened from the Home, "← Home" link back.
  - Takes via MCP (d2 clips, 30 s): 14.0 s, reply 2.9K chars; 60 s: 22.2 s, 100/67/41 cuts,
    A and C lint 100.
  - Fetch live, no keys: Commons video/image/audio + Archive mp4 downloaded and probed;
    upload.wikimedia.org 429s 7/12 without a contact URL in the UA, 0/12 with one.
  - examples/manga: lint 100 (review 9.9 s), frames looked at end to end.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/home.py`, `runtime/home.html` — Studio Home: list, draft, export
  - `KinetixStudio.bat`, `KinetixStudio.command` — double-click launchers for the Home
  - `src/kinetix/cli.py` — studio: no edit = Home; --no-browser
  - `src/kinetix/serve.py` — POST: foreign Origin 403, OSError 500
  - `src/kinetix/runtime/studio.html` — "← Home" link from ?home=
  - `src/kinetix/api.py` — draft(takes), _draft_one, compare sheet
  - `src/kinetix/fetch.py` — Wikimedia + Archive adapters, UA
  - `src/kinetix/__init__.py` — 1.0.0, PROJECT_URL
  - `src/kinetix/mcp_server.py` — instructions: takes, keyless fetch
  - `bench/fetch_record.py`, `tests/fixtures/fetch/{wikimedia,archive}_*` — live fixtures
  - `tests/test_home.py`, `tests/test_fetch.py`, `tests/test_director.py` — known answers
  - `examples/manga/edit.html` — ink/screentone/speedlines/type-behind showcase
  - `README.md`, `SKILL.md`, `AGENTS.md`, `PLAN.md`, `ARCHITECTURE.md`, `DECISIONS.md`
    (ADR-080..083), `resources.md`, `.gitignore`, `pyproject.toml`, `uv.lock`
- **Locked Invariants / Gotchas Discovered:**
  - commons.wikimedia.org is reset at TLS on this network: search via api.wikimedia.org,
    file facts via en.wikipedia.org (shared repo). Info pages come back in another order
    than search: match by title.
  - Wikimedia throttles a UA without a contact URL (429 bursts): keep PROJECT_URL in it.
  - Every loopback POST refuses a foreign Origin; pages served by the same server pass.
  - Changing the package version makes `uv run` rebuild kinetix.exe: stop running
    `kinetix` servers first (Windows locks the exe).
  - Takes do not render ahead (queued exports would delay the sheet's render_frames).
  - The Home's recent list is `.kinetix-cache/home.json` (per checkout, never committed).
  - examples/* need `../wolf.mp4` beside the repo; manga reuses `examples/wolf/wolf.matte.mp4`.
  - Earlier: fog before the lens (kx_focusfog); edit.html is a COPY of draft.html; patch may
    add /cuts/i/crop ops on vertical drafts; never reorder draw-object keys.

- **Exact Next 1–3 Steps:**
  1. User: pick a LICENSE before publishing (none in the repo); then push to GitHub.
  2. Real actor retakes (best read of a line) when such footage exists.
  3. A demo clip the examples can fetch (zero-key) so a fresh clone renders them too.
- **Open questions for the user:** licence choice.

- **Read On Demand:** `DECISIONS.md` ADR-080..083 | `PLAN.md` v1.0 | `resources.md` | `BENCHMARKS.md`
