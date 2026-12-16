# KinetixHTML

A local-first video editor where **an edit is code**: one `edit.html` (HTML, canvas, GLSL, three.js)
rendered frame-exact on the GPU, with AI passes (depth, cut-outs, flow, beats, words, voice) as files.

## Door 1: someone wants a video (or a change to one)
Run this first, with their words exactly as they said them:
```
uv run --no-sync kinetix start "<what they asked for>" "<edit folder>" [--media-folder "<their media>"]
```
Its reply is the whole brief: how to find the idea, the SDK by example, the loop. **Read nothing else
before your first render**: not this repo's other docs, not its source, not old edits.
- The person outranks every rule in it. A vague ask is an ask for your best film, not for questions.
- Changing an existing edit: read its `EDIT_PLAN.md` and `edit.html`, change them, `kinetix review`.
- Not a whole film (split these clips, give me the lyrics, cut him out): the recipe is in `WORKFLOW.md`.

## Door 2: changing the editor itself
Read `HANDOFF.md` (where things stand), then `ENGINE.md` (laws, bans, commands, gate, which doc to open
when). Nothing in Door 1 applies to you except the rules below.

## Rules for everyone
- **Source media is read-only.** Never write, move or rename inside the person's folders.
- Write only in this project, the edit folder and `../kinetix-work/`. Stop what you start, kill nothing else.
- Never commit media or lyrics. Media credited CC BY ships with its `CREDITS.txt` line.
- Windows: `python` on PATH is not Python (use `uv run --no-sync`); paths are `C:/...`; an MP4 open in a
  player cannot be overwritten (export to a new name).
