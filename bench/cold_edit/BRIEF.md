# KX-COLD-20 brief (frozen)

## Inputs (copies in the run's `footage/`; originals are never touched)
Seven files: one 81.1 s song and six anime clips (H.264 1080p 23.976 fps, and one AV1 720p60
Twixtor clip). Their names and paths are the user's library, so they live beside the answer
key: `../kinetix-work/kx-cold-20/inputs.local.json` and `BRIEF.inputs.md` (read it into the
agent's brief there). `inputs.json` here pins each one by sha256.

## The request, as the user types it
> Make a 16:9 1080p60 edit to this song, from 19.53 s to 40.70 s (the build into the first
> chorus, through the burn after the second drop), from the clips in footage/. Story first:
> one character, every shot picked for the line sung over it. Lyrics on screen exactly on the
> syllable, the words as sung. Cuts on the real hits. At least one moment of type behind a
> subject (rotoscope), one speed ramp, one depth effect. Export edit/out.mp4.

## Scripted user notes (`AGENT_PROMPT.md` says when to send them)
1. "BURN has to hit exactly on the syllable, and swap your weakest shot for one that fits its
   line better."
2. The lyric correction: the user's corrected words for this window. It lives next to the
   truth in `../kinetix-work/kx-cold-20/note2.md`, not in the repo, because it holds lyrics.

## Cold means
- A fresh `KINETIX_HOME` (empty `.kinetix-cache`) and a fresh MCP server process.
- Model weights and vendor libraries stay installed: install is not a per-edit cost.
- A fresh agent with no prior context, following the repo's own docs.
- The OS file cache is not flushed (that needs admin). Footage copied just before the run
  reads warm.
- **v1.1 brief, 2026-11-30.** Same footage (same sha256). The input list and file names moved to
  `../kinetix-work/kx-cold-20/` because they name the user's library; nothing else changed.
