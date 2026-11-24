# KX-COLD-20 brief (frozen)

## Inputs (copies in the run's `footage/`; originals are never touched)
- `clip-A (5).mp4` (10.1 s) and `(15).mp4` (5.5 s): H.264 1080p, 23.976 fps.
- `clip-B (100).mp4` (6.5 s), `(120).mp4` (5.8 s, ~6 hard cuts) and `(32).mp4`
  (3.0 s): H.264 1080p, 23.976 fps.
- `clip-C.mp4`: 52.9 s, AV1 720p60, Twixtor-blended cuts; the name says 4K, but it is
  720p.
- `song.mp3`: 81.1 s.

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
