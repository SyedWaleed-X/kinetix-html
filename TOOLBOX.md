# The toolbox: everything KinetixHTML can do, and what does it

For people choosing what to ask for, and for anyone checking a licence. An agent making a film does not need
this page: `kinetix start` gives it the parts it needs. Everything here is in the code today; what was
tested and left out is listed at the end.

**Runs locally, free, no account.** The only network use is fetching stock media and, once, models. Two
things are optional and off until you add a key: Gemini as a second listener, and keyed stock sites.

| I want | Jump to |
|---|---|
| a person cut out, depth, slow motion | [See](#1-see-ai-that-understands-the-picture) |
| words, lyrics, beats | [Hear](#2-hear-ai-that-understands-the-sound) |
| a narrator, music, sound effects | [Make sound](#3-make-sound) |
| movement, 3D, particles, characters | [Animate](#4-animate) |
| looks, grades, transitions | [Looks](#5-looks-and-transitions) |
| type | [Typefaces](#6-typefaces) |
| photos, clips, sounds I do not have | [Find](#7-find-what-you-do-not-have) |
| to know whether it is good | [Judge](#8-judge-the-finished-file) |
| every command | [Commands](#10-every-command) |

## 1. See: AI that understands the picture
| Job | Command | Powered by | Licence | Cost (RTX 3060) |
|---|---|---|---|---|
| Cut a subject out of moving footage (rotoscope) | `rotoscope` | SAM 2.1 Base+ finds it from a click, MatAnyone 2 makes the soft-edged matte | Apache-2.0 / **non-commercial** | 4-10 frames/s |
| Depth of every pixel | `depth` | Video Depth Anything, Small | Apache-2.0 | ~22 frames/s |
| Smooth slow motion | `flow` | OpenCV DIS optical flow, warped on the GPU | Apache-2.0 | ~20 frames/s, CPU |
| Find faces | `faces` | YuNet | MIT | milliseconds |
| Follow the subject into 9:16 | `draft --aspect 9:16` | faces first, else motion | ours | in the draft |
| Shots, motion, impacts | `ingest`, `analyze` | OpenCV and our own measures | ours | 1-8 s per short clip |
| Cuts where a movement carries across | `match-cuts` | optical flow | ours | after ingest |

What those make possible: titles behind a person, backgrounds replaced, a subject that stays while the
world changes, focus pulls, fog, a flat photo you can move a camera through.

## 2. Hear: AI that understands the sound
| Job | Command | Powered by | Licence |
|---|---|---|---|
| Speech to words with times | `captions`, `analyze --words` | Whisper through faster-whisper (small; larger sizes by name) | MIT |
| Sung lyrics | `captions --song` | Qwen3-ASR 1.7B hears, Qwen3-ForcedAligner 0.6B times | Apache-2.0 |
| Lyrics you already have, put on the syllable | `captions --song --lyrics` | wav2vec2 large, aligned letter by letter | Apache-2.0 |
| Vocals separated from music | Studio, WORDS page | BS-RoFormer | code MIT; the weights state **no licence** |
| Beats, bars, tempo | `analyze`, `ingest` | Beat This!, with librosa behind it | MIT / ISC |
| Drops, sections, energy | `analyze` | our own measures | ours |
| A second opinion on hard lyrics (optional key) | automatic | Google Gemini | Google's terms |
| A talking recording made tight | `talk` | word times + the silence between them: air, fillers and stutters go, any moments in any order | ours |

## 3. Make sound
- **Narration (text to speech): Kokoro-82M**, offline, Apache-2.0. Six voices: `af_heart` warm, `af_bella`
  bright, `am_michael` calm, `am_fenrir` deep, `bm_george` documentary, `bf_emma` crisp. A line starting
  `@7.2` starts at 7.2 s, and every word comes back timed.
- **A score written for the film:** `score:tune.json`. The agent writes notes; **128 General MIDI instruments and
  drum kits** play them from real recordings (GeneralUser GS). Beats land exactly.
- **Instant music:** `music:dark|epic|bright|drive|chill`, with tempo, length, drop and seed.
- **16 sound effects made from nothing:** impact, sub, riser, whoosh, reverse, braam, shing, glitch, click, pop,
  bonk, chirp, squelch, horn, powerup, powerdown. Every seed sounds different.
- **Real recordings**, found and trimmed to their attack by `gather --kind audio`.
- **Mixing:** gain curves, ducking under speech, loudness and true-peak limiting (ffmpeg).

## 4. Animate
- **Anything a browser can draw:** HTML, CSS, SVG, canvas 2D, WebGL2. The film is code, so the list has no end.
- **Libraries, offline and pinned:** GSAP 3.12 (timelines), three.js 0.170 (3D, GLB models), Lottie 5.12
  (After Effects exports), anime.js 3.2. CSS keyframes and the Web Animations API work too. All frame-exact.
- **Easing:** 15 named curves, linear to `outElastic`, and any `cubic-bezier`.
- **Characters:** `K.rig`, a drawn figure with 28 poses (walk, run, jump, sit, cheer, wave, punch, kick, fall...),
  jointed limbs and smears.
- **Camera:** 14 named moves: still, push, dolly, pull, rush, orbit, arc, vertigo, crane, drop, truck, roll, spiral, float.
- **3D:** studio lighting, shadows, extruded type, footage as real geometry from its depth, shattering glass, writing in
  light, a shot that blows away as ash, particles (sparks, embers, dust, bokeh).
- **Time:** speed ramps, freeze, reverse, flow-warped slow motion, real motion blur.

## 5. Looks and transitions
- **Shaders:** write any GLSL, or call the toolkit: colour grade, contrast, film grain, vignette, halation, chromatic
  aberration, anamorphic streaks, light rays, bloom, zoom and directional blur, depth focus and fog, ink, halftone,
  invert, speed lines.
- **21 transitions.** 3D: cut, cube, flip, tunnel, spin, door, swing, drop, carousel, slide. Lens: whip, zoom, luma,
  glitch, lens, shockwave, flash, burn. Ones that use the AI passes: **depth** (light sweeps through the real scene),
  **hold** (the person stays, the world changes), **mosh** (true datamosh).

## 6. Typefaces
All open licence (OFL), used by name, offline:
**work** Archivo, Mona Sans · **character** Bricolage Grotesque, Unbounded, Syne, Space Grotesk · **impact** Big Shoulders, Anton,
Bebas Neue, Abril Fatface · **serif** Fraunces, Instrument Serif, Playfair Display, Cormorant Garamond · **mono** JetBrains Mono,
Courier Prime · **hand and round** Caveat, Nunito · **era** UnifrakturCook, Limelight, Monoton, Pixelify Sans, Bungee.
Your own font files work as well.

## 7. Find what you do not have
`kinetix gather <edit> "tin robot; alarm clock; door creak"` finds, downloads and shows many things in one call.

| Source | Gives | Key |
|---|---|---|
| Openverse (with Flickr, NASA, Freesound) | photos, sounds | no |
| Wikimedia Commons | photos, clips, sounds | no |
| Internet Archive | public-domain films | no |
| Pexels, Pixabay | photos, clips | free key |
| Freesound | sounds | free key |

Every file is written into `CREDITS.txt` with its author and licence. CC BY files must be credited where you publish.

## 8. Judge the finished file
`kinetix review` exports, then checks **the MP4 itself**:
- **Watches** every second: dead, frozen, black or repeated stretches, strobing, whether the opening holds.
- **Reads:** type too faint against its background, or over a face. A typeface that did not load stops the export.
- **Listens:** words buried by music, hits off their picture, holes, clipping, bad joins, loudness.
- **Keeps time:** cuts against the measured beat.

It finds faults. It does not decide whether the film is moving: that takes eyes and ears.

## 9. Render, edit, connect
- **Render:** one WebGL2 canvas in headless Chrome, encoded in hardware (WebCodecs, H.264), up to the size and frame rate you
  ask for. Only the seconds that changed render again. ffmpeg joins and mixes.
- **The Studio:** a visual editor in the browser: timeline, speed curves, effects, click-to-cut-out, words, notes to the agent.
- **Agents:** every command is also an MCP tool, over stdio or HTTP. Any agent that can run a shell works too.
- **Built on:** Python 3.12, uv, PyTorch 2.11, NumPy, OpenCV, Playwright, Typer, FFmpeg.

## 10. Every command
| Make | Understand | Find and speak | Run |
|---|---|---|---|
| `start` the whole brief for an ask | `ingest` a folder, one row a clip | `gather` many things at once | `doctor` what is missing |
| `new-edit` an empty film | `analyze` `probe` one file | `fetch` one thing, chosen | `models` get the weights |
| `draft` a first cut from clips | `inspect-frames` look at a video | `voice` narration | `studio` `preview` `watch` |
| `render-frames` look at your film | `rotoscope` `depth` `flow` | `captions` words and lyrics | `mcp` serve agents |
| `review` export and judge | `faces` `match-cuts` | `talk` tighten speech | `cache` `setup-vendor` `version` |
| `export` `patch` `undo` `variants` `batch` | | | |

`kinetix <command> --help` says when to use each one and what it costs.

## Limits worth knowing
- **MatAnyone 2 is non-commercial.** Rotoscoping for paid work needs its authors' permission or another matte.
- Kokoro speaks clearly but does not act. Anger, tears and whispers need a recorded voice.
- No picture or video generator is built in. Agents draw, build in 3D, or find real media. Files you generate elsewhere work.
- Measured on Windows 11 with an RTX 3060. macOS and Linux paths exist but are untested.

## Tried and left out
| Tool | Why |
|---|---|
| Qwen3-TTS 1.7B | more expressive than Kokoro; not the default until a person has listened and chosen it |
| ACE-Step 1.5 (music generation) | not shipped; written scores land on the frame and follow the picture |
| SAM 3 | weights behind a sign-up |
| SAM2Matting | non-commercial, and not needed |
| Audiobox Aesthetics | cannot score a film's mix without a clean copy to compare |
