---
name: kinetix
description: Make video edits with KinetixHTML — analyze clips, then write a bespoke edit.html (HTML, CSS, JS, GLSL) against the Kinetix SDK, look at your frames, and export a GPU-rendered MP4. Use for any video edit, AMV, motion-graphics, title or VFX task in this repo.
---

# KinetixHTML skill

**Making a film? Run `uv run --no-sync kinetix start "<their words>" <edit folder>` and work from its
reply.** This file is the full SDK reference: open the one section you need.

An edit is **code you write for this one video**: an `edit.html` with ordinary HTML/CSS
for type and layout, JS for timing, and GLSL for looks. There are no presets. The runtime
makes it deterministic, fast to render, and cheap to re-render after changes.

**Nothing here is a ceiling.** The toolkit, type library and `/lib` libraries are a fast,
offline head start, not a menu. Write any GLSL shader, any HTML/CSS/SVG, any JS; load any
font (`@font-face` with a file in the edit folder: preloaded before frame 0 like the
library's; a missing file fails with its family and path) or any library (a file in the edit
folder, or a CDN when online) — the runtime owns time for all of it. If something you need does not
work frame-exact and fast, that is a runtime bug to fix, not a limit to work around.

## 0. Work fast (your round trips are the bottleneck, not the GPU)
Machine time for a 5-minute edit is ~3-5 min; what is slow is calling tools one at a time
and rewriting files. Today:
1. `draft` the folder first (~2 s warm; the first run also computes flow for its slow
   motion, ~5-8 s a minute of edit, cached): you refine a working edit, never a blank page.
2. Change the draft's data, not its engine: `timeline.json` holds the cuts (edit seconds,
   clip, source seconds, speed stops, whip), drops, title and look values. Change it with
   `patch` ops (`[{"op":"replace","path":"/cuts/4/speed/0/1","value":0.3}]`, ~10 ms,
   `undo` walks back), not by rewriting files. Many cuts at once: a selector in the path,
   `/cuts/[drops]/whip`, `/cuts/[2-5,9]/speed/0/1`, `[all]`, `[every:4]`, `[section:run]`,
   `[clip:wolf.mp4]`, `[beats:4]` (cuts on every 4th beat): one op, one logged patch.
   Effects per shot: `/cuts/i/fx` is an ordered stack, e.g. `[{"fx":"kx_chroma","on":true,
   "amount":0.012}, {"fx":"kx_grain","on":true}]` (each a pass over the one before; missing
   values take the engine's defaults; names and values are the `FX` table in edit.html).
   Switch with `/cuts/[drops]/fx/0/on` = false: an effect that is off renders nothing, so
   it costs no re-render. Sound effects: `/sfx` = [{"src": "sfx:riser?seconds=2&seed=0",
   "at": <edit s>, "gain": 0.45}, ...]; kinds impact, sub, riser (place it to END on the
   hit), whoosh (centre it on the move), glitch, reverse (a swell: place it to END on the
   hit), braam (trailer brass: biggest hits, title slams), shing (a blade: sword moves,
   type slams); synthesised offline, same name = same
   sound, so patching a value needs no files. In your own code: `k.audio('sfx:...', {at})`.
   A recorded sound works the same way: `fetch` it (below) and put its `path` in `src`.
   Vertical: `draft(aspect="9:16")` reframes wider footage per shot: `/cuts/i/crop` =
   `[[0, x]]` (still, x = the subject's centre, 0..1 of the source width) or
   `[[0, x0], [n, x1, "inOutCubic"]]` (one pan). Without a face it takes the thickest dark
   mass on a light plain background (snow, sky, a wall), else motion, which can pick a
   moving hand over a still subject: look at the frames and patch the crop.
   Wide drafts show much taller clips (9:16 footage) whole over a blur of themselves:
   `/cuts/i/fit` = "blur" (remove it for a cover crop); don't whip into or out of them.
   Patching a cut's clip, src, speed or `at` re-crops it on what it now plays (the reply's
   `paths` show /cuts/i/crop); set the crop in the same patch to choose it yourself.
   A look to match: `draft(style=<reference video>)` sets pacing (its median shot vs the
   draft's), its palette, contrast and saturation (look.sat), and turns the draft's own
   halation and vignette off; the draft's notes say what was taken and what was kept.
   Unsure of the rhythm: `draft(takes=3)` writes A tight / B on the beat / C long takes
   (x0.5 / x1 / x2 shot length) into <out>/A.. and one `compare` sheet (each take's cut
   strip + frames at the same seconds); continue with the take that reads best.
   How hard a drop lands: `/cuts/i/hit` on a drop cut (0.3..1; drafts set it from the
   music's rise, lighter for a drop that follows another within 3 s): punch, shake and
   scale-in scale with it, only hits >= 0.75 get the negative frame. Do not hit every drop
   the same: a hierarchy (one big, a few strong, the rest light) reads as music.
   Type behind a subject: `rotoscope` the shot's source frames with
   `out="mattes/x.mp4"`, then `/cuts/i/matte` = `{"src": "mattes/x.mp4", "start": <start>}`.
   Rack focus and fog: `depth` with `out="depth/x.mp4"`, read its values at the subject and
   the background, then `/cuts/i/depth` = `{"src": "depth/x.mp4", "start": <start>, "focus":
   [[0, <far>], [20, <far>], [60, <subject>, "inOutCubic"]], "blur": 14, "fog": 0.45}`
   (range 0.1, near 0.6, far 0.1, haze light blue-grey by default; focus stops are shot frames).
   it costs no re-render. Eases: a name or CSS `cubic-bezier(x1, y1, x2, y2)` anywhere a
   stop takes one (speed curves, `K.key`).
   Unsure between values? `variants` shows 2-4
   of them side by side in one sheet; patch the winner.
3. Loop on `review`: ONE call exports (changed segments only), lints, and returns a sheet
   of the moments that matter (findings framed red, drops, cuts, type in/out) and a map of
   the whole edit; `changed_s` proves your last fix re-rendered where you meant. Read both
   images every time. ~2 s warm on a 5-minute edit; `start`/`end` (frames) to zoom in.
   A person's notes from the Studio (`directives` in the review, their frame first on the
   sheet with their box in amber) come before anything the lint found: do what they ask,
   then `patch` file="directives.json" `/notes/<i>/done` true and `/notes/<i>/reply`.
   Cuts are numbered by the data: review's "cut #40", each moment's `cut: 40` and the
   draft's `cut_list` "#40" all mean `/cuts/40` (cuts the export shows that the timeline
   does not have, e.g. inside a clip's own footage, are unnumbered).
4. While writing, before an export: `render_frames` (many frames in one grid, ~70 ms each;
   ONE frame comes back alone at full size). `inspect_frames` reads any video the same way.
5. Batch your fixes per review: one review per idea, not per line.
Your own edits can use the same loop: keep tweakable values in a JSON file and load it
with `<script src="/__kinetix/json?src=timeline.json&as=TIMELINE"></script>` (the data
exists before `K.edit`, so it can size the edit).

## 1. The loop
| Step | CLI (`--json` for machine output) | MCP tool |
|---|---|---|
| **See all footage at once** | `kinetix ingest <folder>` | `ingest` |
| **First draft from the clips** | `kinetix draft <folder> [--title T] [--seconds S]` | `draft` |
| Inspect / analyze one clip | `kinetix probe <clip>`, `kinetix analyze <clip> [--words]` | `probe`, `analyze` |
| Look at frames (grid, any video; one frame = full size) | `kinetix inspect-frames <clip> "40-60:4,90"` | `inspect_frames` |
| Start an edit | `kinetix new-edit <folder>` | `new_edit` |
| Cut a subject out (alpha matte) | `kinetix rotoscope <clip> "x,y;x,y" --start a --end b --out m.mp4` | `rotoscope` |
| Depth video (white = near) | `kinetix depth <clip> --start a --end b --out d.mp4` | `depth` |
| Flow for slow motion (warp, not blend) | `kinetix flow <clip> --start a --end b --out f.mp4` | `flow` |
| Match cuts (a move carried across a cut) | `kinetix match-cuts <folder> [--top 12]` | `match_cuts` |
| Look at YOUR frames (no export; one frame = full size) | `kinetix render-frames <folder> "0-300:30"` | `render_frames` |
| **Judge + look in one call** (score, fixes, sheet, map) | `kinetix review <folder> [--start a --end b]` | `review` |
| Change edit data (JSON Patch) / undo | `kinetix patch <folder> '<ops>'`, `kinetix undo <folder>` | `patch`, `undo` |
| Compare 2-4 values side by side | `kinetix variants <folder> /look/grain "[0,0.05]" "120,300"` | `variants` |
| Render MP4 (+audio), dirty segments only | `kinetix export <folder>` | `export` |
| What is said, as caption phrases (file) | `kinetix captions <clip> --out <edit>/captions.json` | `captions` |
| Where the faces are (boxes, 0..1) | `kinetix faces <clip> "0-300:30"` | `faces` |
| Stock footage / photos / sounds (free for commercial use, credited in CREDITS.txt; no key needed: Wikimedia Commons, Openverse, `--provider archive` for public-domain films; Pexels/Pixabay/Freesound with keys) | `kinetix fetch <folder> --query "ocean at dusk" --kind video`, then `--id <hit id>` | `fetch` |
| Live player / auto re-export on save | `kinetix preview <folder>`, `kinetix watch <folder>` | — |
| Studio: player + timeline a person edits (same timeline.json + patch log); N = a note for the agent; E = a shot's speed curve (drag stops and bezier handles) and effect stack; your last `review`'s findings show there as markers (F steps, R reviews); O = click the subject on a shot's first frame (mask in ~30 ms), Enter bakes its matte; C = a vertical shot's 9:16 window on its source frame (drag it; Shift+drag sets a pan's end); the sfx row shows /sfx (click one: its path; X removes it) | `kinetix studio <folder>`; no folder: the Home (edits, new draft, takes, export) | — |

1. Put the clips (and the music) in the edit's `clips/` folder and `ingest` it. Read every
   contact sheet image: that is how you see the footage. Per clip you get shot starts and
   impacts (clip frames), tempo, the **beat grid** (`first_beat_s`, `beat_period_s`) and
   **drops in seconds** (comparable across clips). Exact beat frames for a section:
   `analyze <clip> --start a --end b` (lists stop at 400 items; `truncated` says so).
   Fastest start: `draft` the folder. It writes a beat-cut edit: calm build, runs after
   drops that hang in slow motion on each cut (warped along optical flow, `flow/`) and
   accelerate out, a ramp into each drop, breath before them, impacts on drops with motion
   blur on the punch, whips only where the footage really moves (its own flow direction),
   a voice moment when a clip talks (its own line, 2.5-7 s of whole phrases, real time,
   music ducked to 0.25, word-timed captions from `captions.json`; `voice` in timeline.json;
   whisper on the GPU only, else a note says why not), a match cut where one clip's move
   continues in another (`match` in timeline.json, at
   most one per 20 s), mono-to-colour at the big drop into a split-tone from the footage's
   own palette (`look.lift`/`look.gain`, scaled by `look.tint`: try `variants /look/tint
   "[0, 0.5, 1]"`), a GSAP title. It lints 100.
   Export it (~10 s from clips to MP4), look, then rewrite what is generic: the idea, the
   title, the footage choices, the look. A draft is a floor.
2. Write `EDIT_PLAN.md` first: the idea in one sentence and a `| s | see | hear |` table that `review`
   checks every second against. Contrast before effects: where it breathes, where it hits.
3. Write `edit.html`. `render-frames` the frames that matter; for motion and timing,
   `export` then `inspect-frames out.mp4 "<hit-6>-<hit+20>:2"` and **look**.
4. Re-export after every change: only the 1-second segments whose draw commands changed
   re-render. Through MCP (or `kinetix watch`) the browser stays warm: a one-change re-export
   takes under a second; an unchanged edit re-exports in ~0.5 s without a browser.
   Long footage is fine: 20 minutes ingests in ~75 s and a full 1080p30 export of it
   renders at ~150 fps (~4.5 min). Look at any export with `inspect-frames` right away:
   a video without a proxy is read by seeking, not proxied first.
5. `review` before calling it done (0.3 s when unchanged). Its lint judges the MP4 the viewer gets, so it
   holds however you wrote the edit: cuts off the beat grid (beats, half-beats and drops
   count), drops where nothing happens (no cut and no visual hit: punch, flash, slam), 4+
   equal shot lengths, 1.5 s+ of frozen picture, default UI fonts, one easing for every
   tween, fade-only entrances, type under 3:1 contrast with the picture under it (measured:
   each sampled frame rendered with and without its HTML layers), and flashing that fails
   WCAG 2.3.1 (> 3 flashes a second in the frame or any quarter: a seizure risk, -30), and
   type covering >= 15 % of a face for half a second (faces found under the type).
   Each finding has a time and a fix. Fix the worst rule, re-run.
   A score of 100 is the floor, not the goal: then look at frames and judge taste.

## 2. SDK card (signatures; the full reference is §6: open the part your plan uses)
```html
<style> #title { width: 900px; font: 900 180px/0.85 "Archivo"; color: #f3efe8; } </style>
<div id="title">TITLE</div>
<script src="/kinetix.js"></script>
<script>
  const K = Kinetix;
  const k = K.edit({ size: [1920, 1080], fps: 60, frames: 600 });   // fps may be [24000, 1001]
  const clip = k.video('clips/a.mp4');      // paths are relative to the edit's folder
  k.audio('clips/a.mp4', { at: 0, gain: 1 });                        // mixed into the export
  const title = k.html('#title');           // a live DOM element as a texture
  const look = k.shader(`uniform float amt; vec4 pixel(vec2 uv) { return tex(uv) * amt; }`);
  k.scene('open', 0, 600, (s) => {          // [start, end) in edit frames
    s.draw(clip, { scale: K.key(s.frame, [[0, 1], [599, 1.08, 'inOutCubic']]) });
    s.draw(title, { x: 1300, y: 600, shader: look, uniforms: { amt: 1 }, blend: 'screen' });
  });
</script>
```
- Resources (§6.1): `k.video(src)`, `k.audio(src, {at, gain, from, length})` (gain: a number
  or `[[editFrame, gain], ...]`), `k.html(selectorOrElement)`, `k.canvas(anyCanvas)`,
  `k.shader(glsl)`, `k.data('file.json')` (`.value`), `k.ramp([[frame, speed, ease?], ...])`.
  Sound with no file: `k.audio('sfx:impact')` (§6.1) or `'music:dark?bpm=140&bars=16&drop=8'` (exact beats).
  **Declare every `k.video` / `k.audio` / `k.data` at the top**, never inside a scene.
- `k.scene(name, start, end, fn)`; in it `s.frame`, `s.globalFrame`, `s.t`, `s.progress`,
  `s.planning` and: `s.draw(res, {x, y, w, h, scale, rotation, opacity, fit, blend, shader,
  uniforms, frame|start|time, flow, key, motionBlur, textures})`, `s.fill(shader, uniforms)`,
  `s.post(shader, uniforms)`, `s.clear(r, g, b)`. Draw order = z-order; scenes may overlap.
  `motionBlur: true` on every fast move, whip, punch-in and flying title (§6.1).
- GLSL (§6.2): `vec4 pixel(vec2 uv)` returns **premultiplied** colour; `tex(uv)`, `texc(p)`
  (clamped: use it when sampling around the pixel), `texOf(name, uv)`, `screen`, `frame`,
  `time`, `resolution`. Toolkit `kx_*` (grade, grain, blur, halation, depth focus/fog, ink,
  halftone, transitions `kx_whip`/`kx_zoomthrough`/`kx_lumawipe`: §6.5) is included by use.
- Helpers (§6.2): `K.key(f, [[frame, value, ease?], ...])` (ease = how the move ARRIVES),
  `K.ease.*` or `'cubic-bezier(...)'`, `K.lerp`, `K.clamp`, `K.remap`, `K.random(...seed)`,
  `K.pulse(f, hits)`, `K.shake(f, px, seed)`, `K.beat(f, beats)`, `K.toFrame`.
- Captions (§6.3): `K.captionInto(el, K.caption(seconds, lines.value))`; style by
  `data-state` and `--p`/`--in`/`--out`; never CSS animations on the word spans.
- Time (§6.4): at real time draw whole frames (`start`/`frame`); `time:` or fractional
  `frame` only for retimed shots; below ~0.5x run `flow` once and pass `flow: [fl, START]`.
- **A scene is a function of its frame.** The runtime owns time: CSS, WAAPI, GSAP, rAF,
  Lottie, `performance.now`, `Date.now`, `Math.random` are frame-exact (§6.7). Never count up,
  accumulate on a canvas or start a CSS transition in a scene: the export refuses it.
  Pinned libraries load offline from `/lib/...`, AFTER `<script src="/kinetix.js">`.
- DOM/canvas (§6.6): a `<canvas>`/`<video>` inside `k.html()` re-snapshots every frame: draw
  it as its own `k.canvas`/`k.video` layer. A `k.canvas` needs `key: [what determines it]`.
- Type (§6.8): the library families by name, no `<link>`; two families, three weights max.
- Speed (§6.9): read the export's `ms_per_frame` and `notes`.
- 3D + light (§6.10; asked for 3D or cool effects: PLAYBOOK §20 first): `s.camera`, draws take `z rx ry cull shade`; `k.cube(p)`, `k.flip(p)`, `k.ring(i, n)`,
  `k.orbit({})`; `k.world(THREE)`; `k.camera()` = the default camera; `k.wait(promise)` holds
  frame 0. Named (§6.11): `k.move(name, p)`, `k.transition(s, name, q, a, b)`, `k.cuts(shots)`;
  `w.reel(shots)` = stills/clips in depth, moved and cut, in one call (photos, ads).

## 3. Taste rules — hard bans (each has a fix)
Motion
- BAN opacity 0→1 as the only entrance. Enter with position/scale/blur/mask *plus* opacity.
- BAN one easing for everything, and symmetric ease-in-out on entrances. Entrances decelerate
  hard (`outExpo`/`outQuint`, 6–12 frames at 60 fps); exits accelerate (`inCubic`, shorter
  than the entrance). Springs only where an object has weight; never the same spring twice.
- BAN motion without anticipation on hero moves: 2–4 frames of counter-movement first.
- BAN uniform stagger. Stagger offsets shrink or grow (e.g. 5,4,3,2 frames), never 100 ms each.
- BAN one move for most shots (a slow push on 14 of 24 = a slideshow): pick each (PLAYBOOK §17).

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
- BAN the AI house look: a small italic serif line low on the left with a tracked mono label
  (8 of 10 cold edits shipped it). Pick the face from the SUBJECT (§6.8), set it big.
- BAN more than 2 typefaces or 3 weights; BAN system fonts (Arial, Segoe, Inter, Roboto)
  for display type: the type library is always there; BAN word-by-word yellow karaoke captions.
- BAN effects stacked to hide a weak cut (shake + glow + RGB split + flash together).
  One strong idea per moment.

## 4. Craft toolkit — reach for these instead
- **Whip-in, silky settle:** 70% of travel in the first 30% of frames, long soft tail. Give
  the move real motion blur: `speed = |x(f) - x(f-1)|` -> `kx_dirblur(uv, vec2(speed/w, 0))`.
- **Impact frame:** on the drop: 1–2 frames of `kx_ink`/`kx_invert`, then
  `K.shake(f, 10 * K.pulse(f, hits, 14, 2))` and a `kx_zoomblur` punch on `K.pulse(f, hits,
  22)`, then stillness. The stillness is the effect. Type lands *after* the ink frames.
- **Directional blur from optical flow:** blur along the shot's real motion vector
  (`flow_dir_deg`, `flow_mag` from `analyze`); never a generic radial blur.
- **Depth-sandwiched typography (type behind the subject):** `rotoscope` the clip over the
  title's span (clicks as 0..1 fractions on frame `start`, read off an inspect image; click
  everything that should pass in front, e.g. the subject AND what it holds). Then: draw the
  footage, draw the title, draw the footage again with `textures: { matte: [matte,
  clip.frameAt(f) - start] }` and a shader returning `vec4(rgb * a, a)` where
  `a = texOf(matte, uv).r`. End the title before the subject fills the frame, or it
  vanishes. Known limit: objects entering later (a hand) can merge into the matte;
  exclude clicks only act on the first frame. ~8 fps at 720p, cached; roto only the span.
- **Long lens from a depth pass:** `kinetix depth` the clip once (~22 fps, cached), pass it
  as `textures: { depth: [d, clip.frameAt(f) - start] }`, then `kx_focus` for a rack focus
  (open on one depth, snap `focus` to the subject on a hit with `outExpo`) and
  `kx_depthfog` so the background sinks into the atmosphere. Read real depth values off
  the depth video first (inspect it); a ground plane is deep, so widen `band` to hold it.
  Depth is per shot, normalised over +-15 frames: compare values within a shot only.
  No per-pixel 2.5D warps: soft depth edges ghost silhouettes (measured). For parallax,
  move matte-cut layers instead.
- **Halation + grain:** warm bloom on highlights only, grain last, both subtle. Use
  `kx_grain`: grain one pixel across is erased by the export's encoder (6 % survives at
  12 Mbps); it draws smooth noise ~2.7 px across at 1080p (72 % survives), re-seeded by a
  *hashed* frame offset — adding `frame * c` directly makes visible diagonal bands.
- **Match cuts:** `match_cuts` lists where one clip's move continues in another (same
  direction and speed, scored 0.5..1). Cut out at `out_s`, in at `in_s`, same speed on both
  sides, no transition: the eye follows the motion through the cut. Best on camera moves;
  subject moves (a dancer's sway) match too but read weaker. Use one or two per minute.
- **Velocity (speed ramps on the beat):** on each hit snap to ~0.25x in 2 frames, hang,
  then accelerate (`inCubic`) to ~2.5x into the next hit; average ~1x so footage lasts.
  Let the LAST hit hang in slow motion: running fast past it uses up the clip and ends on
  a held frame. Build the stops from the beat list (`examples/velocity`, `velocity()`).
- **Captions as design (`examples/captions`):** the picture listens to the words: speed
  the footage on "faster", punch in on "tighter". Contrast for type comes from grading
  the plate under it (a soft falloff in the shader), never a box.
- **Contrast is the tool:** fast/slow, loud/quiet, dense/empty, colour/mono. Plan the
  contrast first, the effects second.
- **Type behind a subject on a bright plate:** dark ink on fog/snow/sky reads; white with
  `screen` washes out. Rotoscope from the title's FIRST frame, or the type crosses over the
  subject before the matte starts. Keep the title inside the frame at its widest spacing.
- Worked examples:
  - `examples/opener/edit.html`: GSAP letter stagger, CSS SVG line draw and typewriter, ink
    title behind a wolf rotoscoped from frame 0, rack focus, shader snow.
  - `examples/wolf/edit.html`: one clip, hits on analysed drops, velocity motion blur, rack
    focus + depth fog, title behind the rotoscoped wolf.
  - `examples/montage/edit.html`: three clips + music, beat-cut list as data, monochrome
    until the big drop, whip cuts, lower-third title, comedic punch-in.

## 5. Self-check before showing an edit
- `render-frames` every hit and every title landing; look at each image.
- Type never sits over a face; check the frames where it is on screen.
- Mute it: does the rhythm still read? Solo the audio: do cuts land on what you hear?
- Pause on 5 random frames: is each one a composed image?
- Remove one effect: if nothing is lost, it stays removed.

## 6. SDK reference (moved verbatim from §2 on 2026-11-30; open the part your plan uses)
The full example with a `s.post` grade pass is in `docs/archive/2026-11-30_pre-diet/SKILL.md`.

### 6.1 Resources, scenes, draw options
- **Sound with no file (offline, cached, the same bytes every time):**
  - `sfx:<kind>?seconds=&seed=`: `impact` (on the beat), `sub` (a drop), `riser` (place it to
    END on the hit: `at` is in FRAMES, so at = hitFrame - seconds * fps), `whoosh` (centre on a whip), `glitch`, `reverse` (swells
    into its end), `braam` (trailer brass), `shing` (a blade). No pitch control: vary `seed`.
  - `music:<mood>?bpm=&bars=&drop=&seed=&key=`: moods `dark` 140, `epic` 100, `bright` 118,
    `drive` 124, `chill` 84 (no drop). 4/4; the build is the 4 bars before `drop` (a snare roll,
    an arp, a riser landing on it); the drop brings the kit, a sidechained sub bass, a sub hit and
    a crash; the last 2 bars thin out; 1 s tail. **Beat i is at i * 60 / bpm s, the drop at
    drop * 4 beats: write the beat sheet from these, no tracking needed.**
- **Stills are footage:** `k.video('photo.jpg')`, `kinetix depth photo.jpg` (a 1-frame depth pass)
  and `w.footage('photo.jpg', {depth})` all take images: a photo becomes a shot the camera moves
  through (frame 0 of both: set `userData.frame = 0`).
- `k.video(src)`, `k.html(selectorOrElement)`, `k.canvas(anyCanvas)` (three.js, 2D, Pixi),
  `k.shader(glsl)`, `k.audio(src, {at, gain, from, length})` (at: edit frame; from: seconds
  into the file; length: edit frames; gain: a number or `[[editFrame, gain], ...]` joined
  linearly: duck music under a voice, fade out; the export mixes the same curve; where
  `from` cuts into a file or `length` cuts it off, and at the edit's last frame, the export
  fades 10 ms so a cut never clicks: no fades needed for that, the attack of a file played
  from its start is kept),
  `k.scene(name, start, end, fn)`.
- In a scene: `s.frame` (scene-local), `s.globalFrame`, `s.t` (seconds), `s.progress` 0..1,
  `s.duration`, `s.width`, `s.height`, `s.planning`.
  - `s.draw(resource, opts)` — opts: `x, y` (centre, px), `w, h`, `scale` (number or [x,y]),
    `rotation` (deg), `opacity`, `fit` (`cover`|`contain`|`stretch`), `blend` (`normal`|`add`|
    `screen`|`multiply`), `shader`, `uniforms`; video: `frame` (exact source frame) or `start`
    (source offset), `flow` (`[flowVideo, start]`: slow motion warps, see Time); canvas: `key`
    (see below). `motionBlur` (`true` = 180 degree shutter, or 0..1 of a frame): blur from the
    layer's OWN move since the last frame (x, y, scale, rotation), any shader included; free
    when the layer is still. Use it on every fast camera move, whip, punch-in and flying
    title: sharp fast motion strobes. Not for motion INSIDE footage (that blur is in the
    footage already).
  - `s.fill(shader, uniforms, opts)` — procedural full-frame layer (no source).
  - `s.post(shader, uniforms)` — full-frame pass; `tex(uv)` reads everything drawn so far.
  - `s.clear(r, g, b)`. Draw order = z-order. Several scenes may overlap (layers/transitions).
  - Extra textures on `draw`/`fill`: `textures: { name: resource }` (follows the scene's
    frame) or `{ name: [video, sourceFrame] }`; declare `uniform sampler2D name;` and read it
    with `texOf(name, uv)` (same fit as `tex`).
### 6.2 Shaders and helpers
- GLSL: write `vec4 pixel(vec2 uv)` returning **premultiplied** colour (`tex()` of a DOM or
  canvas layer is premultiplied too). Available: `tex(uv)`
  (the source, already fitted), `uv` (0..1 in the layer, origin top-left), `screen` (0..1 in
  the frame), `frame`, `time`, `resolution`, `opacity`. Uniforms: numbers or 2–4 numbers.
  Use `texc(p)` (clamped) when sampling around the pixel, or the frame edge goes dark.
- Helpers: `K.key(f, [[frame, value, ease?], ...])` (ease = how the move ARRIVES at that
  stop), `K.ease.*` (linear, in/out Quad/Cubic/Quint/Expo, inOutCubic, outBack, outElastic)
  or `'cubic-bezier(0.16, 1, 0.3, 1)'` (CSS; x1, x2 in 0..1; an unknown name throws),
  `K.lerp`, `K.clamp`, `K.remap(x, a, b, c, d)`, `K.random(...seed)` (deterministic 0..1),
  `K.pulse(f, hits, tail=12, power=3)` (1 on a hit, decays to 0), `K.shake(f, px, seed,
  speed=0.18)` -> [dx, dy] smooth ~11 Hz shake, `K.toFrame(clipFrame, clipFps, editFps)`,
  `K.beat(f, beats)` -> `{ index, phase 0..1, since, until, length }` (binary search).
### 6.3 Loading, data and captions
- Declare every `k.video` / `k.audio` / `k.data` at the top of the script, never inside a
  scene (they load before frame 0; a late one fails with that fix). Phone clips held upright
  come out portrait (their display rotation is applied); `fit: 'contain'` letterboxes them.
- `k.data('file.json')` loads JSON from the edit folder before frame 0; read `.value` in
  scenes. Anything too big to paste (captions of a long talk, a cut list) lives in a file.
- **Captions:** `captions` writes phrases (pause- and sentence-aware, balanced lines that
  break at punctuation, never ending on "and"/"the") to a file. Per frame:
  `K.captionInto(el, K.caption(seconds, lines.value))` writes `<span class="w"
  data-state="past|active|future" data-w="word" style="--p">` and `--in`/`--out` on `el`.
  The design is your CSS: `[data-state=future] { opacity: 0 }` (words arrive with the
  voice), motion from `calc(pow(1 - var(--p), 3) * 0.3em)`, exits from `var(--out)`.
  Choose emphasis by meaning and style it by word: `.w[data-w="never"]`. Keep weight and
  width equal across states, or the line shoves sideways as the voice moves on. Drive
  motion with these variables, never CSS animations on the spans (they start when the
  span is created, which differs between render orders).
### 6.4 Time: retiming, slow motion, flow
- **Time is a material.** `s.draw(clip, { time: seconds })` shows the source at any time,
  and `frame` may be fractional: between two frames `tex()` blends them, so slow motion
  and ramps never judder (exact for every shader, opacity and blend; free on whole frames).
  Use it for retimed shots only: a 30 fps clip at 1x in a 60 fps edit lands between frames
  every other frame, which blends into ghosting (and a source cut into a 1-frame dissolve);
  at real time draw with `start`/`frame` (whole frames, repeated).
  **Slow motion below ~0.5x: run `flow` on the source range once** (~20 frames/s, cached)
  and pass it to the draw: `s.draw(clip, { frame: x, flow: [fl, START] })` with
  `const fl = k.video('clip.flow.mp4')` and START = the result's `start`. In-betweens are
  then WARPED along the motion instead of cross-faded: measured on real 50 fps footage,
  +2.8 to +5.7 dB over blending and no double edges; where the flow is unsure (splashing
  water, occlusion) it fades to the blend by itself. Whole frames and frames outside the
  flow's range draw exactly as before; any shader that reads `tex()` gets the warp free.
  `const t = k.ramp([[frame, speed, ease?], ...])` is a speed curve (1 = real time, 0.25 =
  4x slow, 3 = fast; ease = how the speed arrives) integrated once: `t(f)` = source seconds
  by edit frame f, O(1). `s.draw(clip, { time: from + t(s.frame) })`.
### 6.5 Transitions and the GLSL toolkit
- **Transitions in one draw** (`kx_whip`, `kx_zoomthrough`, `kx_lumawipe`): draw the
  incoming clip with the shader, pass the outgoing one as `textures: { from: [clipA,
  frameA] }` (the toolkit declares `from` and fits it by its own aspect). `p` 0..1 across
  the transition, the cut at p = 0.5: put it on the beat. `kx_whip(uv, p, degrees, travel)`
  (`degrees` = where the content travels: pass the outgoing window's `flow_dir_deg`
  as is; a camera panning right moves content left, 180), `kx_zoomthrough(uv, p, center, depth)`,
  `kx_lumawipe(uv, p, soft, invert)`, `kx_from(uv)` to read the outgoing shot yourself.
  Any extra texture `name` gets its own cover fit as `uniform vec2 nameFit;` if declared.
- **Types:** a grade takes and returns `vec3` (`vec4 c = tex(uv); c.rgb = kx_contrast(c.rgb, 0.3); return c;`):
  `kx_anamorph`, `kx_depthfog`, `kx_grade`, `kx_contrast`, `kx_grain`, `kx_halation`, `kx_invert`, `kx_ink`, `kx_halftone`, `kx_rays`, `kx_vignette`.
  A sampler reads the picture itself and returns `vec4`: `kx_chroma`, `kx_focusfog`, `kx_focus`, `kx_dirblur`, `kx_dirblur_deg`, `kx_from`, `kx_whip`, `kx_zoomthrough`, `kx_lumawipe`, `kx_side`, `kx_glitch`, `kx_lens`, `kx_shockwave`, `kx_flash`, `kx_burn`, `kx_zoomblur`.
  `float`: `kx_depth`, `kx_coc`, `kx_grainNoise`, `kx_hash`, `kx_ign`, `kx_luma`, `kx_speedlines`, `kx_peak`.
- **GLSL toolkit** — call any `kx_*` function in a shader; it is included automatically
  (`runtime/glsl/*.glsl`, all measured at ~200 fps 1080p, i.e. free next to decode):
  `kx_dirblur(uv, dirUv)`, `kx_dirblur_deg(uv, deg, px)` (motion blur; use analyze's
  `flow_dir_deg`, or a layer's own velocity), `kx_zoomblur(uv, center, 0..1)`,
  `kx_chroma(uv, center, amt)`, `kx_halation(uv, threshold, radiusPx, tint)` (returns light
  to add), `kx_grade(c, lift, gamma, gain, sat)`, `kx_contrast(c, amt)` (amt 0..1: 0.2-0.4 is a grade),
  `kx_vignette(c, uv, amt, softness)`, `kx_grain(c, amt)`, `kx_invert(c, amt)`,
  `kx_ink(c, threshold, softness, amt)` (manga impact), `kx_halftone(c, cellPx, amt)`,
  `kx_speedlines(uv, center, density, amt)` (returns coverage), `kx_hash`, `kx_ign`, `kx_luma`.
  Depth (sampler from `kinetix depth`): `kx_depth(depth, uv)` (1 = near),
  `kx_focus(uv, depth, focus, band, maxPx)` (depth of field, no halos),
  `kx_depthfog(c, d, near, far, fogColor, amt)`, `kx_coc(d, focus, band, maxPx)`,
  `kx_focusfog(uv, depth, focus, band, maxPx, near, far, fogColor, amt)` (both at once:
  fog each tap before the blur; fogging the blurred picture rings an out-of-focus subject).
### 6.6 DOM, three.js and canvases
- DOM layers: any HTML/CSS/SVG (a full 1920x1080 composition is one layer); animate it with
  CSS, WAAPI, GSAP or in the callback. Only layers whose markup or animation progress
  changed re-upload.
- three.js: use `k.world(THREE)` (§6.10): same camera as your layers, footage as textures,
  cache key from the scene graph. By hand: renderer with `preserveDrawingBuffer: true`,
  `renderer.render(scene, camera)` unless `s.planning`, then
  `s.draw(k.canvas(renderer.domElement), { key: [anything that determines the image] })`.
  Put the timeline values it reads in the key too: the layer is bound to your scripts and the
  files they load, not to `timeline.json` / `k.data`. Without `key` it re-renders on any change.
  `k.canvas(el, { paint: async () => ... })` runs `paint` right before its pixels are read.

### 6.7 Web motion and libraries
**Write web motion the way you already do: the runtime owns time.** CSS `@keyframes` and
transitions, `element.animate()`, GSAP timelines, `requestAnimationFrame` loops, Lottie,
anime.js, `performance.now()`, `Date.now()` and `Math.random()` all run on a virtual clock
that reads the frame being rendered, so they are frame-exact in preview and export. Timers and
`new Date()` too. A scene must be a function of its frame: each export draws a few frames twice
and refuses one that counts up, accumulates on a canvas or starts a CSS transition in a scene.
- Pinned libraries load offline, no CDN: `<script src="/lib/gsap.min.js">`,
  `/lib/lottie.min.js`, `/lib/anime.min.js`; three.js in a `<script type="module">`:
  `import * as THREE from 'three'` (addons `'three/addons/...'`; §6.10).
  Put them AFTER `<script src="/kinetix.js">` (it installs the clock first).
- Prefer seekable motion (scene callbacks, CSS, WAAPI, GSAP, shaders): any frame renders
  alone and only changed 1 s segments re-render. Code that accumulates state in rAF (a
  particle sim) is exact too, but its frames are tied to the project files: any file change
  re-renders the whole edit. For particles, a shader of `time` is cached and faster.
- `Kinetix.time.{frame, seconds, planning}` for code outside callbacks; skip heavy work
  while `planning` (frames are only being hashed).
- An HTML layer that contains a `<canvas>` or `<video>` re-snapshots every frame.

### 6.8 Type library
**Type library — use it, by family name, no `<link>` needed.** `new_edit` lists it with the
axes you can animate. All load before frame 0, so late or JS-set text is never a fallback.
| Job | Family (axes) |
|---|---|
| Workhorse / kinetic width | `"Archivo"` (weight 100-900, width 62-125%, italic), `"Mona Sans"` (200-900, 75-125%) |
| Character display | `"Bricolage Grotesque"` (200-800, 75-100%), `"Unbounded"`, `"Syne"`, `"Space Grotesk"` |
| Condensed impact | `"Big Shoulders"` (100-900; its N has a deliberate ink-trap notch that can read as a glitch at 900: check it at size), `"Anton"`, `"Bebas Neue"` (caps) |
| Serif | `"Instrument Serif"` (+italic, editorial), `"Fraunces"` (100-900, SOFT/WONK, +italic), `"Playfair Display"` |
| Mono (data, code) | `"JetBrains Mono"` (100-800, +italic), `"Courier Prime"` (typewriter) |
| Hand / rounded | `"Caveat"` (400-700), `"Nunito"` (200-1000) |
| Era and scene | `"UnifrakturCook"` (blackletter), `"Limelight"` (deco), `"Monoton"` (neon), `"Pixelify Sans"` (pixel), `"Bungee"` (street sign) |
| Luxury / poster | `"Cormorant Garamond"` (300-700), `"Abril Fatface"` |
- **Pick by subject, then check it is not your last pick.** Say in EDIT_PLAN why this face
  belongs to THIS subject: coffee or food (Abril Fatface + Nunito), luxury or wedding (Cormorant
  Garamond, Caveat for vows), street or city (Bungee), games (Pixelify Sans), 80s night (Monoton),
  1920s or cinema (Limelight), metal or medieval (UnifrakturCook), archive or crime (Courier Prime),
  science (Space Grotesk, Unbounded), sport or fight (Anton, Big Shoulders), fashion (Playfair,
  Syne). One voice + one quiet partner. A label earns its place or goes: most do not.
- Animate the axes — the motion a title designer keys: `gsap.from(el, { fontStretch: '62%' })`,
  `fontWeight`, or `fontVariationSettings: '"SOFT" 100, "WONK" 1'` (Fraunces). Width/weight
  moves read as the type breathing, not as a fade.

### 6.9 Speed
**Speed: read the export, it tells you.** Every export returns `ms_per_frame` (record, video,
dom, draw, capture, wait) and `notes` with measured advice. At 1080p on this machine the
encode floor is ~3.5 ms/frame (~270-310 fps); everything above it is your edit's cost.
- A `<canvas>`/`<video>` inside a `k.html()` layer re-snapshots the whole layer every frame
  (10.5 ms/frame measured). Draw it as its own `k.canvas(el)` / `k.video(src)` layer
  instead: 88 -> ~170 fps. Keep `k.html()` for markup.
- `wait` high = GPU-bound: per-pixel cost of your shaders (`kx_focus` is 32 taps x 2 textures,
  `kx_halation`, many full-frame passes). Spend it where it shows; drop passes nobody sees.
- `dom` = HTML snapshots on frames where markup/animation changed (GSAP letters ~1-2.5 ms).
- `video` stays < 1 ms when frames are read in order; random jumps cost a decoder reset.
- A note "rendering on the CPU" means no usable GPU: every shader pass costs CPU time per
  pixel (simple 1080p edits 17-42 fps, blur/halation-heavy ~1.4 fps): preview at 720p,
  drop passes nobody sees. 4K exports work (encoder-bound: ~35 fps at 4K60 on NVENC).

### 6.10 3D and light: layers, camera, world, particles, bloom (ADR-119, ADR-120; example `examples/oath`)
One space for everything, After Effects' axes: x right, y down (px), z away from the viewer.
The default camera sees z 0 exactly as 2D, so 3D is opt-in per draw and costs nothing elsewhere.
- **3D layers:** any `s.draw` takes `z`, `rx`, `ry` (deg; `rotation` is z), plus `cull: true`
  (skip while its back faces the camera: cubes, flips) and `shade: 0..1` (darker as it turns
  away). `motionBlur` works in 3D. A layer crossing the camera is clipped, so fly-throughs work.
- **Camera:** `s.camera({ pos: [x, y, z], look: [x, y, z], roll, lens | zoom })` for the
  scene's later draws (default pos `[W/2, H/2, -zoom]`, look the frame's centre, lens 50 mm on
  36 mm film: `zoom = W * lens / 36` px). Key each number with `K.key`. `s.view` = the camera now;
  `s.project([x, y, z])` -> `[px, py, depth]` (sort cards far-first by depth; pin 2D type to a
  3D point). `camera: false` on a draw = frame pixels (a title over a 3D shot).
- **Poses** (spread into `s.draw` / `s.camera`): `k.cube(p, {dir, push, shade})` -> `{out, in}`
  (a quarter turn; p eased by you, midpoint on the beat); `k.flip(p, {axis})` -> `{front, back}`;
  `k.ring(i, n, {radius, angle, axis, center})` (carousel / wheel: six full-width cards need
  radius >= W / (2 tan 30deg)); `k.orbit({around, distance, yaw, pitch, roll})` -> a camera.
- **k.world(THREE, {light, antialias})** (`<script type="module">`, `import * as THREE from
  'three'`; addons resolve as `'three/addons/...'`): `w.scene`, then in the scene `w.draw(s, opts)`
  after setting the graph for the frame. Same lens, position, aim and roll as `s.camera`.
  World axes are three's: origin at the frame's centre, y up, +z towards you, 1 unit = 1 px at
  z 0; `w.at(x, y, z)` converts layer space. three's `rotation.y = +a` = a layer's `ry: a`.
  - `w.video(src, {start})` -> a texture following the scene frame-exact (any mesh, any map).
  - `w.text(str, {font, size, depth, bevel, color, metalness, roughness | material})`: extruded
    bevelled type, centred; library families (Anton, Bebas Neue: static fonts extrude best) or a
    `.ttf`. `w.model('x.glb')` + `w.pose(model, name, seconds)` (seeked, never played).
  - Default light: a studio environment (PBR looks right with no lights); `light: false` off.
  - Cache key = the scene graph (matrices, materials, uniforms, `DynamicDrawUsage` buffers,
    instances, camera, video frames). Any code change re-renders its segments.
- **Particles:** `w.particles(kind, {at, count, box, dir, spread, speed, gravity, drag, life,
  size, streak, turbulence, focus, blur, hot, cold, cooling, intensity, seed})`, kind `'sparks'`
  (a burst at `.time = 0`), `'embers'`, `'dust'`, `'bokeh'` (streams, full on frame 0). Set
  `.time` (s) each frame; closed form in time, so any frame renders alone. Additive light;
  `focus` = px from the camera (bokeh grows away from it). `.visible = false` outside its span.
  `at` is LAYER space like `s.draw` (px from the top-left, z > 0 away): over a `w.footage` shot
  use z < 0 (in front of its near depth, e.g. -300) or the footage hides them.
- **Forms** (all in `w.scene` already; `.visible` shows them; closed forms of time):
  - `w.footage(src, {depth, amount, cut, grid, overscan})`: a flat shot as REAL geometry from
    its `kinetix depth` pass; the camera dollies, orbits (<= 5 deg), dolly-zooms (`pos` back +
    `zoom` up) inside it. Tears at depth edges are cut per pixel and filled by a soft far copy.
    `.look({exposure, saturation, tint, rolloff})` grades it alone; set
    `g.userData.color.userData.frame = g.userData.depth.userData.frame = n` to pick frames.
  - `w.shatter(texture, {at, pieces, force, toward, spin, gravity, thickness, edge})`: Voronoi
    shards, denser at `at`, thrown from it at `.time` 0 (whole before). Show the next shot behind.
  - `w.writeOn(text, {font, size, width, color, intensity, tip})`: glyph outlines drawn in light,
    `.progress` 0..1, hot tip. Set `.material.depthTest = false` to float it over a mesh.
  - `w.letters(text, {font, size, depth, tracking, material})`: one mesh per letter
    (`children[i]`, `userData.home`): fly each in on its own beat.
  - Only clips a visible object samples are decoded each frame (8 idle clips cost 173 s -> 9.8 s).
- **Bloom:** `s.bloom({threshold, knee, intensity, radius, tint})` over what is drawn so far
  (6-level mip chain, ~1 ms). Keep the threshold above the type and the sky.
- **Light in post:** `kx_rays(uv, light, threshold, length, decay, tint)` (shafts from `light`,
  uv, may be off-frame) and `kx_anamorph(uv, threshold, widthPx, tint)` return light to ADD.
- **Speed (measured, 3060, 1080p):** a world with footage on a PBR mesh + 3D type 4.4 ms/frame
  (2D base 4.5). One `k.video` per simultaneous playhead: six cards from one clip 18.9 ms
  -> 2.0 ms/frame of decode. A world clip held on one frame decodes once (a depth shot 117 -> 224 fps).

### 6.11 Named moves, transitions and the cut list (ADR-122; example `examples/ash`)
The vocabulary, so an agent asks for an idea by name and gets the measured version. Every name
is a pure function of its progress; unknown names fail loudly with the list.
- **Moves** `k.move(name, p, {amount, at, seed})` -> a camera for `s.camera`; p 0..1 across the
  shot (linear: each move eases itself); amount 1 = the measured default, 0.5 gentle, 2 violent.
  `still push dolly pull rush orbit arc vertigo crane drop truck roll spiral float`. Defaults stay
  inside what flat footage survives (orbits ~5 deg, dollies a fifth of the camera distance);
  `vertigo` holds the subject's plane (zoom tracks distance) while the world behind swims.
- **Transitions** `k.transition(s, name, q, [resA, optsA], [resB, optsB], opts)`: both shots for
  one frame; q 0..1, **the cut (first frame of B) at q = 0.5: centre it on the beat**. q 0 is
  exactly A, q 1 exactly B (tested per pixel).
  - 3D (each draw keeps its own shader): `cube {dir}`, `flip {axis}`, `tunnel {depth}` (A flies
    past the lens, B was waiting far behind), `spin {dir, angle}`, `door`, `swing {dir}`, `drop`
    (A tips back on its bottom edge), `carousel {dir, radius}`, `slide {dir}`, `cut`.
  - Lens (one draw: B through the shader, A its `from` texture; b may not carry its own shader:
    grade in `s.post`): `whip {angle, travel}`, `zoom {at, amount}`, `luma {soft, invert}`,
    `glitch {amount}`, `lens {amount}`, `shockwave {at, width, amount}`, `flash {color}`,
    `burn {color}` (film burn from A's highlights).
  - **`depth {depth: k.video(A's depth pass), depthStart, color, near, soft, across, dir}`**: a
    blade of light travels through A's REAL depth; what is behind it is already B, so the world
    turns over first and the subject last (`near: true` reverses). Ours alone: no plugin has it.
  - **`hold {matte: k.video(A's rotoscope matte), matteStart, leave, color, rim}`**: A's subject
    stays (still moving) while the world behind it turns into B at the cut; from `leave - 0.25` to
    `leave` it burns away along a ragged glowing front. Needs the roto pass; tested per pixel.
  - **`mosh {flow: k.video(B's kinetix flow pass), flowStart, block, amount}`**: a real datamosh:
    A's pixels are dragged along B's optical flow per 16 px macroblock, accumulating since the
    cut, while B bleeds in where it moves (A's blocks slip just before the cut). Best when B has a
    strong move (a pan, a swing); `k.cuts` passes `len`. Tested: a known flow moves A exactly.
- **`k.cuts(shots, {end})`**: `shots = [{ at: editFrame, in: ['cube', {...}], len: 12, ...yours }]`;
  `.at(f)` -> `{i, shot, since, len, p, t}` (t = the transition owning f: `{name, q, a, b}`);
  `.draw(s, (shot, since, info) => [res, opts] | null)` draws the shot or the transition (null =
  you drew it, e.g. a `w.footage` shot; inside a transition, `info.transition` is set: return a
  flat stand-in so the transition has both sides).
- **`w.reel(shots, {end})`: photos or clips in depth, one call** (an ad, a wedding, a property, a
  hospital). Each shot is a `w.footage` on its depth pass, moved by `k.move` across its length, cut
  by `k.cuts`; transitions draw both sides flat at the same framing (tested: no pop at the seam);
  `in: ['depth']` finds the outgoing shot's own depth pass. Grade everything in ONE `s.post`.
  ```js
  const w = k.world(THREE);
  const reel = w.reel([   // at: edit frames (put cuts on beats: music: beat i = i*60/bpm s)
    { at: 0, src: 'stills/beans.jpg', depth: 'depth/beans.mp4', move: 'dolly', amount: 1.5 },
    { at: 96, src: 'stills/roast.jpg', depth: 'depth/roast.mp4', move: 'arc', in: ['depth'], len: 14 },
    { at: 192, src: 'clips/pour.mp4', from: 40, depth: 'depth/pour.mp4', move: 'vertigo', in: ['whip'], len: 8 },
  ]);
  const sparks = w.particles('sparks', { at: [960, 600, -400], count: 1200, seed: 3 });
  k.scene('ad', 0, N, (s) => {
    const x = reel.draw(s);   // { i, shot, since, len, p, t }: add your per-shot touches
    sparks.visible = x.i === 0; sparks.time = s.frame / FPS;
    s.post(grade, {}); s.draw(typeLayer, { camera: false });
  });
  ```
  Set particles, type and `visible` BEFORE `reel.draw` (it renders the world). Particles and 3D type
  sit at z < 0 (towards the camera): at z 0 they hide behind the footage's near depth. Shot keys:
  `move amount seed look` (camera), `from` + `depthFrom` (clips: first frame, depth pass start),
  `footage: {amount, cut, overscan}`. Depth passes of stills: `kinetix depth <still>`.
- **`w.dust(src, {depth, dir, wind, amount, glow, step, seed})`**: the shot as a point cloud in its
  own depth that lets go along `dir` (near things first) and blows away as ash wisps with ~14 %
  embers; `.progress` 0 = the whole picture (tested), 1 = gone. Draw the next shot BEFORE
  `w.draw`: it shows through. Signature moments only (an ending, a death, a memory).
- **Frames of world clips** (`w.footage`, `w.dust`, `w.video`): they follow the scene's local frame
  from `start`; in one long scene set `g.userData.color.userData.frame = g.userData.depth.userData.frame
  = sourceFrame` every frame (`w.dust`: the same two keys).
- **Overscan:** a 2D shot under `k.move` amount <= 1 needs `scale: 1.04-1.08`; amount 1.5-2 shows
  its edges unless scaled ~1.15 or a `w.footage` shot (which overscans itself).
- **One grade for every shot when shots meet in transitions:** `g.look()` grades a `w.footage`
  shot, but the flat stand-ins a transition draws are ungraded, so each transition pops (review
  then reads the pop as a cut). Grade in one `s.post` over everything, or give the flat draw the
  same look shader. `look({rolloff})` compresses highlights AND lifts everything below them by up
  to (1 + rolloff): lower `exposure` with it to keep the mids.
- **Camera cuts and motion blur:** motion blur includes the camera's move since the last frame:
  on the first frame after a hard camera cut set `motionBlur: false` (or it smears the jump).
- **`w.writeOn`** is centred on its own ink; `.userData.size` = [w, h] px once fonts load.

### 6.12 Known traps (moved from WORKFLOW, 2026-12-14)
- Swapped an image, SVG or font file, or changed the code behind a keyed `k.canvas`? The export
  keeps old pixels: rename the file, or put a version in the key (F-04).
- Drive layers on the element itself, never through `:root`, `body` or a stylesheet (F-05).
- No `setTimeout` / `setInterval` / `new Date()` animation; no own folder called `lib/` or `fonts/`.
- First audio track mono = the whole mix goes mono at its sample rate (F-20): put a stereo 48 kHz
  track first. Keep a gain curve under ~90 stops and under ~150 audio tracks.
- Do not patch one edit from two processes at the same time (F-10).

### 6.13 Figures: `K.rig` (ADR-126; a stickman, an explainer's character)
A figure is a skeleton of joint angles: write poses on beats and the runtime draws the in-betweens,
the bent limbs and the smears. Degrees: `spine` 0 = up, + leans forward; every other joint 0 = straight
down from its parent, + towards the front (it faces +x; `facing: -1` mirrors): **elbows bend with +,
knees with -**. Joints `spine, neck, armF/armB: [shoulder, elbow], legF/legB: [hip, knee]`; whole body
`rot` (a flip), `x` (px forward), `up` (px off the floor). Missing ones read as `stand`.
```js
const red = K.rig({ color: '#c8281e', width: 10, scale: 1.4 });   // ~265 px tall
const cv = document.createElement('canvas'); cv.width = 1920; cv.height = 1080;
const ink = k.canvas(cv);
const keys = [[0, 'guard'], [B(4) - 5, 'windup'], [B(4), { ...K.rig.poses.punch, x: 60 }, 'outExpo'], [B(4) + 12, 'guard']];
k.scene('fight', 0, N, (s) => {
  const c = cv.getContext('2d'); c.clearRect(0, 0, 1920, 1080);   // cleared: a function of f
  red.draw(c, K.rig.key(s.frame, keys), { x: 760, floor: 900, prev: K.rig.key(s.frame - 1, keys) });
  s.draw(ink, { key: [s.frame] });
});
```
- `K.rig.poses`: `stand walk1 walk2 run1 run2 jump crouch kneel sit cheer sad point wave guard windup punch
  cross uppercut chamber kick flykick sweep block dodge slash hit fall ko`; any object of joints works;
  `K.rig.blend(a, b, t)` mixes two.
- `K.rig.key(f, [[frame, pose, ease], ...])`: the ease is how a pose ARRIVES (hits: `outExpo` after a 3-6
  frame `windup` or `chamber`).
- `draw(ctx, pose, {x, floor, facing, prev, smear, bend})`: `floor` stands it on that line in every pose (`y`
  places the hips instead); `prev` adds `smear` (4) ghosts to fast limbs: pass it only while `facing` stays the
  same. `bend` 0.6 curves limbs (0 = sticks). `solve(pose, at)` returns the joints, to hang a sword or sparks on.

### 6.14 Starter: something from nothing (3D title, music, sparks; ADR-126)
Rendered as is, then made yours: change the word, the idea, the light, the cue. Not a template.
```html
<!doctype html><meta charset="utf-8">
<style>#line { width: 1920px; text-align: center; font: 400 92px/1 "Abril Fatface", "Playfair Display"; color: #f4efe6; }</style>
<div id="line">the quiet line</div>
<script src="/kinetix.js"></script>
<script type="module">
  import * as THREE from 'three';
  const K = Kinetix, FPS = 60, BPM = 120, B = (i) => Math.round(i * 60 / BPM * FPS), N = B(24);
  const k = K.edit({ size: [1920, 1080], fps: FPS, frames: N });
  k.audio(`music:dark?bpm=${BPM}&bars=6&drop=3`, { at: 0, gain: 0.9 });          // the drop: B(12)
  k.audio('sfx:impact', { at: B(12), gain: 0.8 });
  const w = k.world(THREE), line = k.html('#line');
  const word = w.letters('IGNITE', { font: 'Anton', size: 420, depth: 90 });       // hidden until its beat
  const light = w.stage();                                                        // sculpts the type
  const embers = w.particles('embers', { count: 400, seed: 2 });
  const burst = w.particles('sparks', { at: [960, 540, -200], count: 1400, seed: 5 });
  const hits = [12, 14, 16, 18, 20].map(B);
  k.scene('all', 0, N, (s) => {
    const f = s.frame, drop = f >= B(12);
    s.clear(0.015, 0.012, 0.02);
    embers.time = f / FPS;
    light.glow.intensity = light.glow.userData.base * (0.6 + 2.5 * K.pulse(f, hits, 14, 3));  // the sparks light it
    burst.visible = drop; burst.time = (f - B(12)) / FPS;
    word.visible = drop;
    word.children.forEach((m, i) => {                                            // a letter per 2 frames
      if (!m.userData.home) return;
      const p = K.key(f, [[B(12) + i * 2, 0], [B(12) + i * 2 + 14, 1, 'outExpo']]);
      m.position.set(m.userData.home.x, 0, (1 - p) * 900);
      m.rotation.y = (1 - p) * 1.4;
    });
    const cam = k.move(drop ? 'orbit' : 'push', drop ? (f - B(12)) / B(12) : f / B(12), { amount: 1 });
    cam.zoom = (cam.zoom ?? k.camera().zoom) * (1 + 0.05 * K.pulse(f, hits, 10, 3));
    s.camera(cam);
    w.draw(s, { motionBlur: f !== B(12) });
    s.bloom({ threshold: 0.7, intensity: 0.6, radius: 0.7 });
    if (!drop) s.draw(line, { y: 540, camera: false, opacity: K.key(f, [[B(4), 0], [B(5), 1, 'outCubic']]) });
  });
</script>
```
- **`w.stage({key, rim, glow, power, room})`** lights type and models: warm key, cool rim, a glow
  from below. Without it a front-on face under the default room is flat white. Colours 0xRRGGBB
  from the subject (ice: key `0xdfeeff`, glow `0x2a6bff`). It returns the three lights: animate
  `.intensity` around `.userData.base` on the hits.
- **Sizes:** `size` is the font's em: Anton caps draw ~1.2x `size` tall. `letters` children keep
  their place in `userData.home`; their UVs are in px and local to each letter (offset a texture
  by `home.x` to run it across the word). `w.shatter` takes any THREE texture, a CanvasTexture too.
- **White type goes AFTER `s.bloom`** (it would glow out), with `camera: false`; `s.fill` is always
  locked to the frame and takes no `camera`. `w.writeOn` needs `width` >= 5 to read on a phone.
- A title that only sits there after it lands is the weak stretch (4 s held in a cold run): give
  the second half its own event, or end.

