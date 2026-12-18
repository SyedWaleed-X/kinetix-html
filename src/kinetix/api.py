"""The capability functions. This module IS the product surface.

Each function: primitives in, frozen dataclass out, no printing, idempotent through the
content-addressed cache. `kinetix.capabilities` turns each one into both a CLI command and
an MCP tool, so the docstrings below are what humans read in `--help` and what agents read
as tool descriptions. Write them for someone who has never seen the code.

Each body lives in the module that owns the idea, imported when it is called: naming every
command costs milliseconds, and a command loads only what it uses (OpenCV, torch...).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from kinetix.timeline import DATA_FILE

if TYPE_CHECKING:
    from kinetix.analysis import Analysis
    from kinetix.cache import CacheReport
    from kinetix.captions import Captions
    from kinetix.depth import Depth
    from kinetix.draft import Draft, MatchCuts
    from kinetix.export import Export
    from kinetix.fetch import Fetched, Gathered
    from kinetix.flow import Flow
    from kinetix.inventory import Inventory
    from kinetix.look import Faces, FrameSheet
    from kinetix.media import MediaInfo
    from kinetix.patching import Patched, Undone, Variants
    from kinetix.project import NewEdit
    from kinetix.review import Review
    from kinetix.roto import Matte
    from kinetix.talk import Talk
    from kinetix.voice import Voice


def _delivered[T: (Matte, Depth, Flow)](made: T, out: str) -> T:
    """A cached video, copied to ``out`` when given: an edit folder that holds its own assets
    can be moved or shared."""
    from kinetix import cache

    return replace(made, path=cache.copied(made.path, out)) if out else made


def probe(src: str) -> MediaInfo:
    """Codec, size, exact rational fps, frame count, VFR flag and audio of one media file.
    When: checking a file you did not ingest (an export, a downloaded asset). ~50 ms.
    """
    from kinetix import media

    return media.probe(Path(src))


def analyze(
    src: str, words: bool = False, height: int = 720, start: int = 0, end: int = 0
) -> Analysis:
    """Exact numbers for one clip or audio file: shots, impacts, tempo, beat and drop frames, word
    count (words=True transcribes; audio counts frames at 1/60 s). When: you cut a section of one
    clip and need its exact frames; `ingest` already gives the overview. All positions are clip
    frames; lists cover [start, end) (end 0 = to the end), cap at 400 (`truncated`): window long
    footage. Cost: cached (ms); cold = the ingest pass (~70 s for 20 min). `path` has per-frame
    curves.
    """
    from kinetix import analysis

    return analysis.analyze(src, words, height, start, end)


def ingest(folder: str, words: bool = False) -> Inventory:
    """Start here with a folder of clips: probes, proxies and analyses every video and
    audio file (cached by content). Returns ONE ROW per clip, named by `columns`: duration,
    fps, size, shots, tempo, beats and drops (seconds), and its contact sheet PNG (a file in
    `sheets`: look at it). Shot starts, impacts and the full analysis paths are in the
    `details` JSON. Cost: cold ~1-8 s per short clip (~70 s for 20 minutes), cached ~50 ms.
    `name` is the k.video()/k.audio() path relative to the folder.
    """
    from kinetix import inventory

    return inventory.rows_of(inventory.ingest(folder, words))


def inspect_frames(src: str, frames: str, columns: int = 4) -> FrameSheet:
    """Look at frames of any video (a clip or an export) as one labelled grid
    PNG. frames: '12,40-60:5,90' (clip frames; ranges inclusive, optional step, max 48). ONE
    frame comes back alone at full size, unlabelled, with its width/height: read positions
    off it (rotoscope points, where a face is). Use it to choose in-points and check motion
    around a hit before cutting. ~0.4 s, cached.
    """
    from kinetix import look

    return look.inspect_frames(src, frames, columns)


def faces(src: str, frames: str) -> Faces:
    """Where faces are in chosen frames of any video: boxes in 0..1 (x, y = top-left),
    largest first, with a confidence. frames: '0-300:30,450' (max 60). When: keeping titles
    and captions off faces (review flags type over a face), framing a punch-in on one.
    ~30 ms a frame (CPU), cached.
    """
    from kinetix import look

    return look.faces(src, frames)


def match_cuts(folder: str, top: int = 12) -> MatchCuts:
    """Where to cut from one clip into another so a move carries across (a pan
    right into a pan right, a fall into a fall), best first, one per clip pair; drafts
    place some already. Score = cos(angle) x slower/faster speed (1 = same move; >= 0.5
    listed); directions in degrees, 0 = content moving right, 90 = down. Cost: ~0.5 s for
    20 clips (ingests if needed). In the edit: end the outgoing shot at `out_s`, enter the
    incoming at `in_s` (source seconds), same speed across the cut.
    """
    from kinetix import draft

    return draft.match_cuts(folder, top)


def rotoscope(
    src: str, include: str, start: int = 0, end: int = 0, exclude: str = "", out: str = ""
) -> Matte:
    """Alpha matte of a subject over a clip range, for type behind a person or
    effects on the background. include/exclude: points on/off the subject in frame `start`,
    'x,y;x,y' as 0..1 fractions (read them off a one-frame inspect_frames). start/end: clip
    frames (end 0 = to the end). Cost: ~10 fps at 720p (GPU), cached. out: copy next to
    edit.html. In a draft: patch /cuts/i/matte = {"src": out, "start": start}: the subject is
    drawn over the title/captions. Own code: k.video(matte); `textures: { matte: [m, f - start] }`.
    """
    from kinetix import roto

    points, off = roto.parse_points(include), roto.parse_points(exclude)
    return _delivered(roto.rotoscope(Path(src), start, end, points, off), out)


def depth_pass(src: str, start: int = 0, end: int = 0, out: str = "") -> Depth:
    """Depth video of a clip range (white = near), steady over time, reset at cuts.
    When: depth fog, focus pulls (blur by distance from a focus depth), near/far parallax
    layers. start/end: clip frames (end 0 = to the end). Cost: ~22 fps at 720p (GPU),
    cached. out: copy next to edit.html. In a draft: patch /cuts/i/depth = {"src": out,
    "start": start, "focus": 0.8, "blur": 12, "fog": 0.5} (focus may be k.key stops: a rack
    focus). `levels`: far/mid/near/center (0..1) of 8 frames: focus = center keeps the
    subject sharp. Own code: k.video(depth) and `textures: { depth: [d, f - start] }`.
    """
    from kinetix import analysis, depth

    return _delivered(depth.depth(Path(src), start, end, analysis.cuts(src)), out)


def flow(src: str, start: int = 0, end: int = 0, out: str = "") -> Flow:
    """Optical flow for a clip range so slow motion below ~0.5x WARPS frames into the
    in-betweens instead of cross-fading (ghosts). Drafts already do this for their own slow
    parts; use it for slow motion you write. Cover the source frames the slow part reads.
    Cost: ~20 fps at 720p (CPU), cached. In the edit: `const fl = k.video('x.flow.mp4')`;
    `s.draw(clip, { frame: x, flow: [fl, START] })` with START = this result's `start`.
    """
    from kinetix import analysis
    from kinetix import flow as flow_pass

    return _delivered(flow_pass.flow(Path(src), start, end, analysis.cuts(src)), out)


def captions(
    src: str, out: str = "", start: int = 0, end: int = 0, max_chars: int = 32,
    song: bool = False, lyrics: str = "",
) -> Captions:  # fmt: skip
    """What a clip or audio file (a vocal stem too) says, as readable caption phrases (balanced
    lines <= max_chars, no line ending on "and"/"the"), each word timed in clip SECONDS. All phrases
    go to a JSON file (`out`, e.g. "my-edit/captions.json"); the reply previews a few. start/end:
    clip frames. Cost: whisper, ~1 min of speech/s on the GPU, then cached. song=true: lyrics of
    music, even loud (vocals separated; heard by Gemini when GEMINI_API_KEY is set, else Qwen3-ASR;
    ~14 s/min first; `notes` says who heard them). lyrics="<confirmed text or .txt path>" (with
    song=true): THOSE words, force-aligned on the vocal stem (the published text you checked;
    `notes` names any word the aligner could not place). In the edit: `const lines =
    k.data('captions.json')`; per frame `K.captionInto(el, K.caption(seconds, lines.value))`.
    """
    from kinetix import captions as captions_pass

    return captions_pass.captions(src, out, start, end, max_chars, song, lyrics)


def voice(
    text: str, out: str, voice: str = "af_heart", speed: float = 1.0, gap: float = 0.3,
    max_chars: int = 32,
) -> Voice:  # fmt: skip
    """Voice-over spoken offline (Kokoro-82M) from a script (`text`: the words themselves, or a
    .txt file's path): one breath per line, `gap` s after each (a blank line = one more gap), or
    "@7.2 Now, squeeze the Earth." to have that line's first word at 7.2 s: the whole narration in
    one call, already on its pictures.
    Writes `out` (e.g. "my-edit/vo.wav") and its words beside it (`vo.captions.json`, word times
    exact from synthesis, no ASR). Voices: af_heart (warm
    woman), af_bella (bright: ads), am_michael (calm man: explainers), am_fenrir (deep: trailers),
    bm_george (British narrator), bf_emma. Cost: ~1 s per 10 s of speech, then cached. In the edit:
    `k.audio('vo.wav', { at })`, cut on `lines` (+ at), `K.caption(s - at, k.data(...).value)`."""
    from kinetix import voice as voice_pass

    return voice_pass.voice(text, out, voice, speed, gap, max_chars)


def talk(
    src: str, out: str, windows: str = "", max_gap: float = 0.3, pad: float = 0.08,
    max_chars: int = 32,
) -> Talk:  # fmt: skip
    """A talking recording (podcast, interview, vlog) cut tight into one clip: windows =
    "40-52.5; 12-18" (source seconds, in the order to PLAY them: open on the best line; "" = all);
    pauses over `max_gap` s, fillers (um, uh) and stutters go, every cut in the quietest 10 ms
    within `pad` of a word. Writes `out` (talk.mp4; .wav for a
    sound-only source) and talk.json beside it: the segments and the
    captions in the CUT clip's seconds. In the edit: `k.video('talk.mp4')` + `k.audio('talk.mp4')`,
    `K.caption(s.t, data.value.captions)`; `segments[i].at` are the jump cuts (punch in on
    alternate ones, or cover them). `rotoscope` and `depth` take the clip as is. Cost: whisper
    once per recording (cached), then ~1 s per 5 s of clip."""
    from kinetix import talk as talk_pass

    return talk_pass.talk(src, out, windows, max_gap, pad, max_chars)


def fetch(
    edit: str,
    query: str = "",
    kind: str = "video",
    id: str = "",
    provider: str = "",
    seconds: float = 0.0,
    attribution: bool = False,
) -> Fetched:
    """Stock footage, photos and sound effects. query -> up to 12 hits (kind video|image|audio,
    seconds = at most this long); then id=<a hit's id> downloads it into edit's folder (or a
    clips folder before `draft`) as assets/<provider>/..., credited in CREDITS.txt. CC0, PD,
    Pexels/Pixabay licences only. No key needed (Wikimedia Commons, Openverse,
    provider=archive); KINETIX_PEXELS_KEY etc. add Pexels... Image searches return `sheet`:
    the previews in one PNG, look before downloading (largest wins only if it is the best
    picture). attribution=true adds CC BY (Blender films, most good Commons photos; the credit
    must ship with the video). Cached 24 h; prefer sfx:<kind> / music:<mood> for sound (offline).
    """
    from kinetix import fetch as fetch_pass

    return fetch_pass.fetch(edit, query, kind, id, provider, seconds, attribution)


def gather(
    edit: str, wants: str, kind: str = "image", take: int = 2, attribution: bool = True
) -> Gathered:
    """Everything a film needs from the world, in ONE call: wants = things separated by ";"
    ("tin robot; alarm clock; crumpled paper texture"), kind image|video|audio. Finds and
    downloads the best `take` of each (Wikimedia, Openverse, Archive; CC0, PD and CC BY, all
    credited in CREDITS.txt) into <edit>/assets/ and returns one picture of them all. Sounds come
    as .wav from their attack, at the same level as `sfx:`. Plain two
    word wants find most. attribution=false: only what needs no credit. `fetch` searches one
    thing at a time, with a choice of hits. ~1-3 s a want, then cached.
    """
    from kinetix import fetch

    return fetch.gather(edit, wants, kind, take, attribution)


def new_edit(folder: str) -> NewEdit:
    """An empty edit to write by hand: a folder with edit.html (HTML/CSS/JS/GLSL
    against the Kinetix SDK; SKILL.md is the reference). Returns the pinned libraries'
    <script src> paths and the type library by family name. For footage cut to music,
    `draft` is faster to start from. ~ms.
    """
    from kinetix import project

    return project.new_edit(folder)


def draft(
    folder: str,
    out: str = "",
    title: str = "",
    seconds: float = 0.0,
    aspect: str = "16:9",
    style: str = "",
    takes: int = 1,
) -> Draft:
    """First edit from a folder of clips in one call: ingests (cached), cuts to the
    music's beats and drops, ramps, whips, flow slow motion, a voice moment if someone talks,
    the footage's palette, a title off faces. Writes timeline.json (the data you `patch`) and
    edit.html to `out` (default <folder>-draft). ~4-8 s cold, ~0.3 s cached. cut_list "#i"
    is /cuts/i. Next: `review`. seconds: cap the length (0 = all the music). aspect "9:16":
    wider footage reframed per shot on faces, else motion (/cuts/i/crop). style: a video
    whose pacing, palette, contrast, saturation to take. takes 3: A tight / B on the beat /
    C long takes in <out>/A.., + `compare` sheet.
    """
    from kinetix import draft as draft_pass

    return draft_pass.draft(folder, out, title, seconds, aspect, style, takes)


def render_frames(edit: str, frames: str, columns: int = 4) -> FrameSheet:
    """Look at an edit's frames WITHOUT exporting, from the same render path as
    export. frames: '12,40-60:5,90' (edit frames, max 48) -> one labelled grid; ONE frame
    comes back alone at full output size. When: while writing code, before an export
    exists; once it exports, `review` shows the frames that matter. ~70 ms a frame warm.
    """
    from kinetix import look

    return look.render_frames(edit, frames, columns)


def export(edit: str, out: str = "", bitrate_mbps: float = 0.0) -> Export:
    """Render the final MP4 (H.264 on the GPU, with its audio) to `out` (default
    out.mp4 next to edit.html). Only 1 s segments whose draw commands changed re-render;
    `review` already exports, so after a review this is ~0.1 s. Cost cold: ~150-290
    frames/s at 1080p. When: the deliverable, or a different bitrate/path (0 = by size and
    rate: 25 Mbps at 1080p60, 12 at 1080p30).
    """
    from kinetix import export as export_pass
    from kinetix import project

    source = project.locate(Path(edit))
    target = Path(out) if out else source.parent / "out.mp4"
    return export_pass.export(source, target, bitrate=round(bitrate_mbps * 1_000_000))


def review(edit: str, start: int = 0, end: int = 0) -> Review:
    """Export, watch, listen and judge in ONE call (only changed 1 s segments render; out.mp4 is
    the deliverable). Look at every picture in `watched.sheets`: the whole film, each second under
    what EDIT_PLAN.md promised there; `watched` also names dead, flat, repeated and unplanned
    seconds and the loudness fix. `heard` is your ears: words buried by music, a hit off its
    picture, a join off the beat, holes, clipping, each with the change to make. `findings`:
    off-beat cuts, dead drops, unreadable type, type over faces, strobing, each with a fix;
    `sheet` shows them framed red. `map`: the edit on one axis. "cut #i" and each moment's `cut`
    are /cuts/i in timeline.json. `directives`: what a person asked for in the Studio (their
    frame first on the sheet, their box outlined): do it, then patch file="directives.json"
    /notes/<i>/done = true and /notes/<i>/reply. `changed_s`: what re-rendered. start/end: edit
    frames to focus on. Cost: first = a full export; after a patch ~2-6 s.
    """
    from kinetix import review as review_pass

    return review_pass.review(edit, start, end)


def patch(
    edit: str, ops: str, file: str = DATA_FILE, author: str = "agent", base_rev: int = -1
) -> Patched:
    """Change an edit's data instead of rewriting files: ops is a JSON Patch list,
    e.g. [{"op": "replace", "path": "/cuts/3/src", "value": 2.5}, {"op": "remove", "path":
    "/drops/2"}]; add/remove/replace (keeps the JSON type)/test (fails if the value is not
    what you read). Many items at once: a [selector] in the path, e.g. "/cuts/[drops]/whip",
    "/cuts/[2-5,9]/speed/0/1", [all], [every:4], [section:run], [clip:x.mp4], [beats:4].
    All ops apply or none; logged with an author ("agent"/"you"; `undo` walks back your
    own). base_rev: the `rev` you read; later changes elsewhere are rebased over, the same
    data is a conflict. ~10 ms; then `review`. A vertical draft's cut whose
    clip/src/speed/length changes gets its crop recomputed (in `paths`).
    """
    from kinetix import patching

    return patching.patch(edit, ops, file, author, base_rev)


def undo(edit: str, file: str = DATA_FILE, redo: bool = False, author: str = "agent") -> Undone:
    """Undo YOUR latest change to an edit's data file (default timeline.json; author
    "agent", the Studio's person is "you"): a person's later edits stay. Call again to go
    further back; redo=True re-applies your latest undo. If someone changed the same data
    since, it is a conflict naming it. ~ms; then `review`.
    """
    from kinetix import patching

    return patching.undo(edit, file, redo, author)


def variants(edit: str, path: str, values: str, frames: str, file: str = DATA_FILE) -> Variants:
    """Decide in one look instead of patching and reviewing in turn: renders 2-4
    values of ONE data path side by side. path: a JSON pointer ("/look/grain",
    "/cuts/4/src"); values: a JSON list ("[0.02, 0.06]"); frames: edit frames ('120,300')
    (values x frames <= 48). Writes nothing: `patch` the row you pick. ~0.3 s a value +
    ~70 ms a tile, warm.
    """
    from kinetix import patching

    return patching.variants(edit, path, values, frames, file)


def cache_budget(prune: str = "") -> CacheReport:
    """The content cache (.kinetix-cache): size per kind. prune="10GB" deletes the least
    recently used entries until it fits, never a current export's segments (the next
    one-change re-export stays fast) nor anything written in the last 2 minutes. Every
    entry is rebuilt on demand, so pruning loses time, never work. ~1 s per 10K files.
    """
    from kinetix import cache

    return cache.report(prune)
