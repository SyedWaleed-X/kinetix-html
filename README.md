<h1 align="center">KinetixHTML</h1>

<p align="center"><b>A local-first video editor where an edit is code.</b><br>
Drop clips in a folder, get a beat-cut draft in seconds, then refine it yourself in the Studio
or let an AI agent drive it. Rendered frame-exact on your GPU.</p>

<p align="center">
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-2ea44f"></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-3776ab?logo=python&logoColor=white">
  <img alt="Local first" src="https://img.shields.io/badge/runs-100%25%20local-8a2be2">
  <img alt="MCP server" src="https://img.shields.io/badge/agents-MCP%20server-f97316">
  <img alt="GPU rendered" src="https://img.shields.io/badge/render-WebGL2%20%2B%20WebCodecs-0ea5e9">
</p>

<p align="center">
  <a href="docs/media/astronaut.mp4"><img src="docs/media/astronaut.webp" width="880" alt="Before and after: on the left a raw interview with an astronaut on the Space Station; on the right the same seconds as a paper cut-out film where his homework, a spark, an x-ray and a wall of NO signs tear away to show that he is floating"></a>
</p>

<p align="center"><sub><b>Raw clip on the left, the edit on the right, in sync.</b> An AI agent made it with KinetixHTML from the ask
<i>"podcast clip, make it viral"</i>, then recut it after one round of notes.
<a href="docs/media/astronaut.mp4"><b>▶ Watch all 35 seconds with sound</b></a><br>
Footage: NASA, public domain; no endorsement implied. Lines are joined from different answers.
<a href="docs/media/CREDITS.md">Credits</a></sub></p>

<p align="center">
  <img src="docs/media/burn.webp" width="880" alt="LET THE WORLD BURN, an anime edit made with KinetixHTML: the sung words LET IT ALL BURN land on their beats, the Colossal Titan burns, and a figure turns to ash">
</p>

<p align="center"><sub><b>LET THE WORLD BURN</b>, 6 s of a 45 s edit. Fan edit of <i>Attack on Titan</i> and
<i>Mushoku Tensei</i> for demonstration; the anime belongs to its owners and no footage is in this
repository beyond the loop above.</sub></p>

<p align="center">
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-what-you-get">What you get</a> ·
  <a href="#-fast-measured">Benchmarks</a> ·
  <a href="#-for-ai-agents-mcp">AI agents</a> ·
  <a href="#-how-it-works">How it works</a>
</p>

---

## 💡 The idea

Every edit is an `edit.html`: HTML, CSS, JS and GLSL, with GSAP, three.js and Lottie built in.
`timeline.json` next to it holds the cut list, the speeds and the look. A person in the Studio
and an agent over MCP change that same file through the same operations, and the exporter
re-renders only the 1-second segments that changed.

**No cloud. No account. No API keys.**

## 🚀 Quick start

**1. Install the two tools it needs** (plus Chrome or Edge, which you probably have):

| Windows | macOS | Linux |
|---|---|---|
| `winget install astral-sh.uv Gyan.FFmpeg` | `brew install uv ffmpeg` | `curl -LsSf https://astral.sh/uv/install.sh \| sh`<br>`sudo apt install ffmpeg` |

**2. Get the code and open the Studio:**

```bash
git clone https://github.com/SyedWaleed-X/kinetix-html
cd kinetix-html
uv sync --extra audio
uv run kinetix studio
```

On Windows you can double-click **`KinetixStudio.bat`** instead (macOS: **`KinetixStudio.command`**).

**3. Make your first edit.** In the Studio Home, pick a folder of clips (or let it download a
free public-domain starter pack), choose 16:9 or 9:16, and press **Draft**. You get a cut on
the music's beats and drops in seconds. Press **Space** to play and **Export** for an MP4.

> 🩺 Something off? `uv run kinetix doctor` checks your GPU, encoder, browser and models and
> prints a one-line fix for each problem.

<p align="center">
  <img src="docs/media/studio.webp" width="880" alt="The Studio: playing a draft, O click-to-roto with the SAM2 mask, E speed curve and effect stack, A apply to many cuts">
</p>

## ✨ What you get

| | |
|---|---|
| 🥁 **Drafts that cut like an editor** | On beats and drops, speed ramps that hang on the hit, whips only where the footage moves, flow-warped slow motion, a spoken line with the music ducked under it, a title kept off faces. |
| 🎯 **Type behind the subject** | Rotoscoping (SAM 2.1 + MatAnyone2) and depth (Video Depth Anything) as cached passes: click the subject in the Studio (**O**), get a matte, put the title behind it, pull focus through fog. |
| 🎨 **Any look you can write** | Transitions, grades and impact frames are GLSL in the edit (the red-ink manga frame is 12 lines); type is HTML/CSS animated per frame. |
| 🔊 **Sound made here** | 16 effects synthesised by name (`sfx:braam?seconds=3`), a score the agent writes and 128 sampled instruments play, an offline narrator placed to the second. |
| ⏱️ **Web motion, frame-exact** | The runtime owns time: GSAP, CSS `@keyframes`, `element.animate()`, rAF loops and `Math.random` all follow the frame being rendered. Preview equals export. |
| 🔍 **A review loop that looks at the real file** | `review` exports only what changed, lints the MP4 a viewer gets (rhythm, dead drops, frozen or black picture, flashes, type contrast, type over faces) and hands back one sheet of the frames that matter. |
| 📱 **Vertical from horizontal** | 9:16 drafts follow faces (else the subject) shot by shot. |
| 🆓 **Free stock, zero keys** | `kinetix fetch` searches Openverse, Wikimedia Commons and the Internet Archive, many things in one call (`gather`). Licences allow commercial use; every file goes into `CREDITS.txt`, and CC BY files must be credited where you publish. |
| 🤝 **People and agents on one timeline** | One locked, revisioned change log: both can edit at once, nothing is lost, and each one's undo only undoes their own changes. |

## ⚡ Fast, measured

One composition (a graded 1080p30 clip, an animated title, a per-frame DOM progress bar)
rendered by each tool's own CLI on one machine (RTX 3060 12 GB, Windows 11), checked
frame-exact on every frame by a frame counter burned into the clip.

| 60 s, 1080p30 | cold | full re-render | change one fade |
|---|---|---|---|
| **KinetixHTML** | **20.1 s** | **12.8-13.6 s** | **3.4 s** (2 of 60 segments) |
| HyperFrames 0.9.9 | 134.2 s | 122.4 s | 123.3 s |
| Remotion 4.0.540 | 261.7 s | 244.3 s | 240.6 s |

Like for like that is 5.6-9x faster than HyperFrames and 11-18x faster than Remotion; after a
change KinetixHTML re-renders only the segments whose draw commands changed. Rival numbers are
from 2026-11-18 with the versions above. Method and caveats: [BENCHMARKS.md](BENCHMARKS.md).

<details>
<summary><b>🎬 An agent-made edit, end to end</b> (MONSTERS: 47.5 s, 1080p60, 69 cuts from 15 clips, every step an MCP call)</summary>

| Step | Time |
|---|---|
| ingest 6 new clips (82 s of 1080p: proxies, shots, beats, contact sheets), cold | 13.7 s |
| optical flow, 6 clips (1,977 frames) | 46.9 s |
| rotoscope the Colossal Titan, 118 frames (SAM 2.1 + MatAnyone2, warm) | 19.0 s (8.4 fps) |
| depth for a rack focus, 60 frames | 4.5 s |
| review (export + lint + sheet), full / after a change | 22-39 s / 5.2 s |
| full render, all 2,848 frames | 21.7 s (142 fps) |
| change one word's angle (`patch`), re-export | 0.1 s + 2.3 s (2 of 48 segments) |

The edit is code: [examples/monsters](examples/monsters).
</details>

## 🤖 For AI agents (MCP)

```bash
claude mcp add kinetix -- uv run kinetix mcp       # stdio
uv run kinetix mcp --http --port 8765              # or one warm server for many sessions
```

**Making a video? Start here and read nothing else:**

```bash
uv run kinetix start "what they asked for, in their words" my-edit --media-folder their-clips
```

The reply is the whole brief: how to find an idea worth watching, the SDK by example, and the loop
(`gather` what it needs, write `edit.html`, `render-frames`, `review`). `review` exports the film,
watches every second of the file and says what is dead, repeated, off the beat or unreadable.
**Never used it before?** Copy [PROMPT.md](PROMPT.md), write what you want in its last part, and send it to your agent.
[TOOLBOX.md](TOOLBOX.md) lists every model, voice, effect and library inside, with licences.

Every capability is an MCP tool too; errors come back as `{message, fix}` and pictures inline.

## 🧰 CLI cheat sheet

```bash
uv run kinetix draft clips/ --aspect 9:16          # first cut, written to clips-draft/
uv run kinetix draft clips/ --takes 3              # three paces + one comparison sheet
uv run kinetix review clips-draft                  # export what changed, lint, one sheet
uv run kinetix studio clips-draft                  # the Studio on one edit
uv run kinetix export clips-draft                  # out.mp4
uv run kinetix fetch clips/ --query "ocean waves"  # free stock (then --id <hit>)
uv run kinetix cache --prune 10GB                  # keep the cache in a budget
uv run kinetix --help                              # everything else
```

## 🧠 Optional AI tiers

The core editor needs no models. Add them for the bigger looks:

```bash
uv sync --extra all                  # every tier below
uv run kinetix setup-vendor          # the AI code they run on, typefaces, web libraries
uv run kinetix models --download     # model weights and the 128 instruments, sha256-verified
uv run kinetix doctor                # what works on this machine, and a fix for what does not
```

| Tier (`--extra`) | Unlocks | Needs | Without it |
|---|---|---|---|
| `audio` | beats, drops, energy, word-timed captions | any machine; a GPU is faster | drafts still cut, but not to the music |
| `voice` | an offline narrator, six voices | any machine | record your own |
| `beats` | exact beats and bar lines (Beat This!) | any machine | simpler beats, sometimes a little off |
| `roto` | type behind a subject (SAM 2.1 + MatAnyone2), depth fog and rack focus | an NVIDIA GPU | everything else works |
| `lyrics` | sung words timed, vocals separated | an NVIDIA GPU | captions for speech still work |

No usable GPU? `KINETIX_BROWSER_ARGS=--disable-gpu` renders on the CPU: the same picture, slower.

## 🏗️ How it works

```
clips/ ─► ingest once, cached by content: proxies, shots, motion, beats, drops, words
          AI passes on chosen ranges only: rotoscope · depth · optical flow
                         │
edit.html  (your code: HTML/CSS/JS/GLSL; timeline.json is the data agents patch)
   └─ kinetix.js owns time ─► record draw commands ─► decode + DOM snapshot ─► one WebGL2 canvas
                         │  same frame => same pixels
export: hash each frame's commands ─► re-render dirty 1 s segments only
        ─► in-page hardware H.264 (WebCodecs) ─► byte concat ─► ffmpeg -c copy + audio mix
```

Every capability is one typed Python function in `kinetix.api`, registered once: the registry
generates both the CLI command and the MCP tool, so they never drift apart. More:
[ARCHITECTURE.md](ARCHITECTURE.md) and [DECISIONS.md](DECISIONS.md) (every decision with the
measurement behind it).

## 🖼️ Examples

`examples/` holds hand-written edits: `monsters` (made only through MCP), `manga` (screentone
panels, impact frames, speed lines), `opener` and `wolf` (titles behind a rotoscoped subject,
rack focus), `velocity` (speed ramps on the beat), `montage`, `captions` (word-timed kinetic
captions). They expect a clip at `../wolf.mp4`: use any clip of your own.

<p align="center">
  <img src="docs/media/manga.webp" width="436" alt="examples/manga: ink and screentone impact frame">
  <img src="docs/media/wolf.webp" width="436" alt="examples/wolf: title behind the rotoscoped wolf, rack focus">
</p>

## ⚠️ Honest caveats

- Developed and measured on one Windows 11 machine (RTX 3060 12 GB). macOS and Linux paths
  exist (VideoToolbox, VAAPI/QSV probes, MPS/CPU torch) but are not tested here.
- Export needs system Chrome or Edge: bundled Chromium has no H.264 encoder.
- The taste linter skips its beat rules when the mix has no steady pulse (speech, free-time
  music); a score of 100 then means "no frozen picture, flashes or unreadable type".
- KinetixHTML is MIT. The models it downloads keep their own licences: **MatAnyone2 is
  non-commercial**; the vocal separation weights (BS-RoFormer ep_317) state no licence; SAM 2.1 and Video Depth
  Anything Small are Apache-2.0. The whole list: [TOOLBOX.md](TOOLBOX.md).

## 🛠️ Develop

```bash
uv run ruff check . && uv run ruff format --check . && uv run ty check && uv run pytest -n 3
```

Over 740 tests with real browser and GPU checks (about 8 minutes on 3 workers). Start with
[AGENTS.md](AGENTS.md); engine work also [ENGINE.md](ENGINE.md). Security notes:
[SECURITY.md](SECURITY.md).
