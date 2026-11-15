---
name: kinetix
description: Drive the KinetixHTML editor end to end (analyze footage, cut to the beat, build a TIMELINE, preview, export) and make edits that look directed, not generated. Use for any video edit, AMV, motion-graphics or roto task in this repo.
---

# KinetixHTML skill

Status: skeleton. Sections marked (M2+) describe contracts that are fixed but not yet built.

## 1. Drive the editor
Every capability is the same function behind two doors; outputs are identical JSON.

| Capability | CLI | MCP tool | Since |
|---|---|---|---|
| Inspect a file | `kinetix probe <src> --json` | `probe` | M1 |
| All-intra scrub proxy | `kinetix preview-proxy <src> --json` | `preview_proxy` | M1 |
| Cuts, motion, flow, beats, words | `kinetix analyze <src> --json` | `analyze` | M1 |
| Look at one frame (PNG path) | `kinetix inspect-frame <src> <frame> --json` | `inspect_frame` | M1 |
| Timeline -> edit.html (engine + player) | `kinetix build-edit <timeline.json> --json` | `build_edit` | M2 |
| Render to MP4, dirty segments only | `kinetix export <timeline.json> --json` | `export` | M3 |
| Roto / depth | `rotoscope`, `depth` | same | M4 |

MCP: `uv run kinetix mcp` (stdio) or `uv run kinetix mcp --http --port 8765` (Streamable HTTP).
Results are cached by content hash: calling twice is free, so call instead of guessing.

## 2. The workflow that produces good edits
1. `analyze` every source. Read `shots`, `impacts`, `beat_frames`, `drop_frames` before placing anything
   (per-frame `motion`/`energy` curves are in the returned `path`).
2. Pick a **spine**: the audio. Mark drops (energy jumps), calm bars, and the final hit.
3. Place cuts on beats; place the strongest `impacts` on the drops. Calm shots get calm bars.
4. `inspect_frame` the frames you cut on. If you have not looked, you are guessing.
5. Write the TIMELINE as data (schema: `ARCHITECTURE.md`; examples: `examples/*.json`).
   `export` it, then `inspect_frame` the MP4 at your cut frames. Re-export after each
   change: only the segments you touched re-render. (`kinetix lint-edit` arrives in M2.)

## 3. Taste rules — hard bans (each has a fix)
Motion
- BAN opacity 0→1 as the only entrance. Enter with position/scale/blur/mask *plus* opacity.
- BAN one easing for everything, and symmetric ease-in-out on entrances. Entrances decelerate
  hard (`outExpo`/`outQuint`, 6–12 frames at 60 fps); exits accelerate (`inCubic`, shorter
  than the entrance). Springs only where an object has weight; never the same spring twice.
- BAN motion without anticipation on hero moves: 2–4 frames of counter-movement first.
- BAN uniform stagger. Stagger offsets shrink or grow (e.g. 5,4,3,2 frames), never 100 ms each.
- BAN constant-speed Ken Burns on stills and constant-speed zoom on every shot.

Cutting
- BAN cuts off the beat grid by more than ±1 frame, unless it is a deliberate 2–3 frame
  pre-lap (cutting *before* the beat so the hit lands on new footage).
- BAN equal shot lengths in a row (>3). Vary: long, long, short-short-short, hold.
- BAN wall-to-wall intensity. A drop only hits after a breath: go calmer (longer shots,
  less motion, lower contrast) for 1–2 bars before it.
- BAN transitions as decoration. A whip/zoom/flash transition needs motivating motion in
  the outgoing shot (match its `flow_dir_deg`) and must land on a beat.

Colour, type, layout
- BAN the default palette: purple→cyan/indigo→pink gradients, neon-on-black glow, rainbow.
  Sample the palette from the footage; one accent maximum.
- BAN boxes over footage: glass cards, rounded rectangles, drop-shadowed lower thirds,
  pill badges, progress bars, emoji. Type sits on the image or *in* it (behind the subject).
- BAN centre-everything. Use thirds, edges, deliberate negative space; leave 30%+ of the
  frame quiet in calm shots.
- BAN more than 2 typefaces or 3 weights; BAN default Inter/Roboto/Arial for display type;
  BAN word-by-word yellow karaoke captions.
- BAN effects stacked to hide a weak cut (shake + glow + RGB split + flash together).
  One strong idea per moment.

## 4. Craft toolkit — reach for these instead
- **Whip-in, silky settle:** 70% of travel in the first 30% of frames, long soft tail.
- **Impact frame:** on the drop: 1–2 frame invert/threshold/flash, 3–6 px shake decaying
  over ~8 frames, then stillness. The stillness is the effect.
- **Directional blur from optical flow:** blur along the shot's real motion vector, scaled by
  flow magnitude; never a generic radial blur.
- **Depth-sandwiched typography:** large type between background and roto subject.
- **Halation + grain:** warm bloom on highlights only, fine grain last, both subtle.
- **Beat-bound uniforms:** bind shader parameters to `energy`/`beats`, do not hand-keyframe.
- **Speed ramps:** slow into the hit, snap out; ramp boundaries on beats.
- **Contrast is the tool:** fast/slow, loud/quiet, dense/empty, colour/mono. Plan the
  contrast first, the effects second.

## 5. Self-check before showing an edit
- Mute it: does the rhythm still read? Solo the audio: do cuts land on what you hear?
- Pause on 5 random frames: is each one a composed image?
- Remove one effect: if nothing is lost, it stays removed.
