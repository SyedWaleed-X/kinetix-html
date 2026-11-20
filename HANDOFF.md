# HANDOFF (Last Updated: 2026-11-20 13:40)

- **Phase / Milestone:** Phases A-C done. D1 in progress: the audio half landed (ADR-067:
  10 ms fades where the mix cuts a waveform; music under a voice follows the words).
  Next: the 9:16 reframe (bench/reframe_spike.py written, not yet run).
- **Active Goal:** two equal doors over one timeline.json + patch log: agents (MCP/CLI) and
  people (`kinetix studio`); drafts that sound and hit like an editor made them.

- **Environment Status:** doctor OK. No provider keys are set on this machine
  (KINETIX_PEXELS_KEY / PIXABAY_KEY / FREESOUND_TOKEN): only Openverse ran live. Dogfood
  (gitignored) in `bench/media/a9/`: c3-fetch (C2 draft + a fetched CC0 whoosh in /sfx/1,
  synth.mp4 = the same edit without it), c3-hits (fresh MCP draft with hits, lint 100),
  clips2/ unchanged, c3-session.jsonl. No Studio, MCP server or worktree running; browser
  pane closed, viewport reset.

- **Last Verified Command & Result:**
  - Gate: ruff + format + ty clean; pytest 273 green, 142.6 s (earlier 135-139 s; a
    run with cold model loads took 168 s: roto 17.8 vs 9.1 s).
  - clicks: a sine cut mid-cycle stepped 9-10x its slope at the edges, now 0.2-0.3x.
  - duck: A9 draft (bench/media/a9/d1-duck) music back 0.4 s sooner, lint 100.
  - fetch (live, Openverse): search 7.5 s cold (Openverse itself 0.5-9 s; one 500, one
    504 seen), 0.49 s cached via MCP, ~1.2K-char replies; download 1.0 s, cached 0.8 s.
  - hits: A9 draft 7 full + 9 light; impacts -20..-23 vs -25..-29 dBFS; big drop -5 dBFS.
- **Files Changed This Turn (paths + 5-word role):**
  - `src/kinetix/fetch.py` — providers, search, download, credits
  - `src/kinetix/api.py` — fetch capability; longest audio = music
  - `src/kinetix/capabilities.py`, `mcp_server.py` — register fetch, instructions line
  - `src/kinetix/director.py` — drop_rises, drop_hits, hit on cuts
  - `src/kinetix/runtime/draft.html` — punch/shake/flash scale with hit
  - `src/kinetix/studio.py`, `runtime/studio.html` — sfx row, remove_sfx edit
  - tests/test_fetch.py + tests/fixtures/fetch/, test_director, test_studio
  - bench/fetch_record.py, hit_levels.py, repeat_count.py; docs + ADR-065/066
- **Locked Invariants / Gotchas Discovered:**
  - Every network byte in fetch goes through `fetch.request` / `fetch.save`: tests patch
    them. Keys never enter a cache key, a URL we keep, a reply or an error (Pixabay's key
    can only ride in the URL: never log or cache its URLs).
  - A download needs its hit remembered by a search in the last 24 h, or the file already
    in the content cache; otherwise the error says to search again (by design: no
    per-provider lookup endpoint).
  - Openverse audio `duration` is milliseconds; its `source` names the origin (credited
    "Freesound via Openverse"). Anonymous: 20/min, 200/day.
  - Dogfood caches can hold outputs of UNCOMMITTED code under the same version key: a C2
    mix cached before the limiter latency fix made an A/B look 238 samples off. When an
    A/B disagrees with a test, rebuild the cache entry before blaming the code.
  - Bash: `grep -l ... | xargs sed -i` with no match waits on stdin forever (hung once).
  - A draft keeps the engine it was made with: older drafts have no `hit` and hit every
    drop fully; copying the new runtime/draft.html in reads a missing hit as 1.

- **Exact Next 1–3 Steps:**
  1. With keys: `uv run python bench/fetch_record.py` to record live Pexels/Pixabay/
     Freesound fixtures (the current ones are built from the docs' examples); check
     Freesound's licence value in a real reply (ADR-065, resources.md "unchecked").
  2. Phase D1 (PLAN): 16:9 <-> 9:16 auto-reframe, speech ducking + 10 ms crossfades.
  3. Near-repeat shots (ADR-066 "Also seen"): measure `bench/repeat_count.py` on a folder
     with more footage than the edit needs before touching `director._pick`.
- **Open questions for the user:** none.

- **Read On Demand:** `DECISIONS.md` ADR-063..066 | `PLAN.md` Phase D | `resources.md`
