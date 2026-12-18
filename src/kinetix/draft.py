"""A first edit from a folder of clips: gathers what the planner (`director`) needs (analysis,
a voice moment, the palette or a reference's style, flow, crops) and writes the draft's
timeline.json and edit.html."""

from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from kinetix import (
    analysis,
    cache,
    captions,
    director,
    ears,
    export,
    faces,
    flow,
    inventory,
    look,
    media,
    project,
    reframe,
    session,
    sheet,
    style,
    timeline,
    vendor,
)
from kinetix import proxy as proxies
from kinetix.analysis import analyze
from kinetix.errors import KinetixError
from kinetix.inventory import ClipSummary
from kinetix.timeline import DATA_FILE, EDIT_FPS


@dataclass(frozen=True, slots=True)
class Draft:
    path: str  # the generated edit.html (refuses to overwrite an existing one)
    duration_s: float
    music: str  # the audio bed, relative to the ingested folder
    drops_s: list[float]
    big_drop_s: float  # colour floods in and the title lands (0 = no drops found)
    cuts: int
    cut_list: list[str]  # "#i edit_s section clip @src_s (len)": #i is /cuts/i; first 60
    export: str  # the command that renders it
    seconds: float
    notes: list[str]
    takes: list[str]  # takes > 1: "A tight: <folder> 41 cuts, median 0.75 s", one per take
    compare: str  # takes > 1: one PNG, per take its cut rhythm + frames at the same moments


DRAFT_LISTED = 60  # cut_list lines (~45 chars each): a 5-minute draft has ~300 cuts
# Rough cuts to choose from: the same footage and music at three paces, so a person picks a
# rhythm instead of describing one. The multiplier scales every shot's length in beats
# (director.cut_times), on top of a style reference's own pace.
TAKES = (("A", "tight", 0.5), ("B", "on the beat", 1.0), ("C", "long takes", 2.0))
COMPARE_MOMENTS = 6  # frames per take on the sheet: the same edit seconds in every take
RHYTHM_STRIP_PX = 46
GENERIC_FOLDER_NAMES = frozenset({"clips", "footage", "media", "video", "videos", "src", "input"})
ASPECTS = {"16:9": (1920, 1080), "9:16": (1080, 1920)}
MIN_VOICE_WORDS = 6  # fewer is a shout or a stray word, not something said
PALETTE_FRAMES = 8  # per clip, evenly spaced: the palette of the footage, not of one shot
# A clip taller than the edit whose cover fit would keep less than this of its picture is
# shown whole over a blurred fill of itself: a 9:16 clip in a 16:9 edit keeps 0.32, a band
# across the middle upscaled ~3x. 4:3 in 16:9 keeps 0.75 and still fills the frame.
FILL_BELOW = 0.5


def _footage(summary: ClipSummary) -> director.Footage:
    full = cache.read_json(Path(summary.analysis))
    return director.Footage(
        name=summary.name,
        fps=Fraction(*full["fps"]),
        frames=full["frames"],
        shots=tuple((s["start"], s["end"]) for s in full["shots"]),
        impacts=tuple(full["impacts"]),
        motion=tuple(full["motion"]),
        flow=tuple((f, dx, dy) for f, dx, dy in full["flow"]),
    )


def _music(clips: list[ClipSummary]) -> director.Music | None:
    """The beat source: the longest music file if there is one, else the video with the most
    beats. Longest, not first: a sound effect fetched into the folder (assets/... sorts
    before music.m4a) would otherwise become the edit's clock."""
    heard = [c for c in clips if c.beat_count]
    if tracks := [c for c in heard if c.kind == "audio"]:
        clip = max(tracks, key=lambda c: c.duration_s)
        full = cache.read_json(Path(clip.analysis))
        hz, energy = float(full["grid_hz"]), full["energy"]
        beats, drops = tuple(full["beats_s"]), tuple(full["drops_s"])
    elif heard:
        clip = max(heard, key=lambda c: c.beat_count)
        full = cache.read_json(Path(clip.analysis))
        hz, energy = float(Fraction(*full["fps"])), full["audio"]["energy"]
        beats, drops = (
            tuple(f / hz for f in full["audio"][name]) for name in ("beat_frames", "drop_frames")
        )
    else:
        return None
    rises = director.drop_rises(energy, hz, drops)
    return director.Music(clip.name, clip.duration_s, beats, drops, rises)


@dataclass(frozen=True, slots=True)
class MatchCuts:
    folder: str
    matches: list[director.Match]  # best first; at most `top`
    clips: int
    seconds: float


def match_cuts(folder: str, top: int = 12) -> MatchCuts:
    """See `api.match_cuts`."""
    started = time.perf_counter()
    ingested = inventory.ingest(folder)
    videos = [c for c in ingested.clips if c.kind == "video"]
    found = director.match_cuts([_footage(c) for c in videos], top)
    return MatchCuts(ingested.folder, found, len(videos), round(time.perf_counter() - started, 3))


Rgb = tuple[float, float, float]


def palette(sources: list[Path]) -> tuple[Rgb, Rgb]:
    """Chroma (rgb / luma - 1, RGB order) of the footage's darkest and brightest quarter,
    from PALETTE_FRAMES small frames of each clip's proxy (cached decodes, ~0.1 s a clip).
    Near-black and clipped pixels carry no hue and are left out."""
    built = [proxies.build_proxy(media.probe(src)) for src in sources]
    memo = cache.entry("palette", cache.key_of("palette", 1, PALETTE_FRAMES,
                                               [b.path for b in built]), ".json")  # fmt: skip
    if memo.is_file():
        (r0, g0, b0), (r1, g1, b1) = cache.read_json(memo)
        return (r0, g0, b0), (r1, g1, b1)
    found = style.palette_of(_samples(sources))
    cache.write_json(memo, found)
    return found


def _samples(sources: list[Path]) -> np.ndarray:
    """RGB pixels (N x 3, 0..1) of PALETTE_FRAMES small frames of each clip's proxy."""
    samples: list[np.ndarray] = []
    for src in sources:
        proxy = proxies.build_proxy(media.probe(src))
        picks = sorted(
            {round(i * (proxy.frames - 1) / (PALETTE_FRAMES - 1)) for i in range(PALETTE_FRAMES)}
        )
        tiles = sheet.proxy_tiles(proxy, picks, 160)
        samples.append(tiles[..., ::-1].reshape(-1, 3).astype(np.float64) / 255)  # BGR -> RGB
    return np.concatenate(samples)


@dataclass(frozen=True, slots=True)
class _Styled:
    pace: float
    look: director.Look
    note: str


def _draft_style(
    reference: Path, sources: list[Path], music: director.Music, length: float
) -> _Styled:
    """A reference clip's look as draft defaults (kinetix.style): its pacing, palette,
    contrast and saturation, measured against the footage the draft cuts."""
    if not reference.is_file():
        raise KinetixError(f"no style reference at {reference}", fix="style= a video file")
    footage = _samples(sources)
    theirs, ours = style.stats(_samples([reference])), style.stats(footage)
    # The default draft's own glow and vignette are not the reference's: whatever the
    # reference has of them is already in its measured spread and palette. Kept on, they
    # flattened a round trip twice (a draft's own export as the style read contrast -0.5).
    defaults: director.Look = {
        **director.palette_look(theirs.shadow, theirs.highlight),
        "sat": style.saturation_for(ours.chroma, theirs.chroma),
        "halation": 0.0,
        "vignette": 0.0,
    }
    contrast = style.contrast_for(footage, theirs.spread)
    toned = "contrast kept (these clips' tones barely respond to a contrast curve)"
    if contrast is not None:
        defaults["contrast"], toned = contrast, f"contrast {contrast}"
    shots = analyze(str(reference)).shots
    pace, pacing = 1.0, "pacing kept (it has under 3 cuts)"
    if len(shots) >= style.MIN_REFERENCE_SHOTS:
        fps = float(media.probe(reference).picture().fps)
        shot_s = float(np.median([(s.end - s.start) / fps for s in shots]))
        pace = style.pace_for(shot_s, director.median_shot_s(music, length))
        pacing = f"shots x{pace} (its median shot {shot_s:.2f} s)"
    look = f"{pacing}, {toned}, saturation {defaults['sat']}, its palette"
    return _Styled(pace, defaults, f"style from {reference.name}: {look}")


def _voice(
    root: Path, videos: list[ClipSummary], music: str
) -> tuple[director.Voice | None, list[captions.Phrase], str]:
    """The clip with the most speech (not the one carrying the music), the run of phrases a
    draft gives a voice moment, and those phrases (clip seconds); or a note saying why not.
    Whisper runs only on the GPU here: on the CPU (~1x real time) a draft would wait minutes
    on every clip, so it says so instead."""
    talking = [c for c in videos if c.name != music and media.probe(root / c.name).audio]
    if not talking:
        return None, [], ""
    why = ears.whisper_off_gpu() if ears.available() else "the audio tier is not installed"
    if why:
        return None, [], f"no voice moment: whisper would run on the CPU ({why.split(' (fix')[0]})"
    with ears.whisper_loaded():  # one model load for every talking clip
        heard = [(analyze(str(root / c.name), words=True), c) for c in talking]
    most, clip = max(heard, key=lambda pair: pair[0].word_count)
    if most.word_count < MIN_VOICE_WORDS:
        return None, [], ""
    full = cache.read_json(Path(most.path))
    fps = Fraction(*full["fps"])
    said = captions.phrases([ears.Word(**w) for w in full["words"]], fps)
    shots = [(s["start"] / float(fps), s["end"] / float(fps)) for s in full["shots"]]
    run = director.voice_run([(p.start_s, p.until_s, p.text) for p in said], shots)
    if run is None:
        return None, [], f"no voice moment: {clip.name} has no 2.5-7 s run of whole phrases"
    start, length = run
    inside = [p for p in said if start <= p.start_s and p.until_s <= start + length + 1e-6]
    return director.Voice(clip.name, start, length), inside, ""


def _faces_under_title(
    root: Path, made: director.Plan, footage: list[director.Footage]
) -> list[faces.Face]:
    """Faces in the frames the title sits over: one `faces` call per clip."""
    clip_of = {f.name: f for f in footage}
    wanted: dict[str, set[int]] = {}
    for name, at_s in director.title_looks(made):
        clip = clip_of[name]
        wanted.setdefault(name, set()).add(min(round(at_s * float(clip.fps)), clip.frames - 1))
    return [
        face
        for name, frames in wanted.items()
        for seen in look.faces(str(root / name), ",".join(map(str, sorted(frames)))).frames
        for face in seen.faces
    ]


def _fills(root: Path, clips: list[str], size: tuple[int, int]) -> frozenset[str]:
    """Clips much taller than the edit (FILL_BELOW): drawn whole over a blur of themselves."""
    edit_aspect = size[0] / size[1]

    def kept(name: str) -> float:  # share of its height a cover fit shows
        video = media.probe(root / name).picture()
        return video.width / video.height / edit_aspect

    return frozenset(name for name in clips if kept(name) < FILL_BELOW)


def _draft_crops(root: Path, made: director.Plan, size: tuple[int, int]) -> dict[int, reframe.Crop]:
    """Cut index -> its crop stops, for clips wider than a vertical edit."""
    if size[0] >= size[1]:
        return {}
    paths: dict[Path, list[float]] = {}
    crops = {
        i: reframe.clip_crop(root / c.clip, c.src_s, c.speed, c.length_s, size, paths)
        for i, c in enumerate(made.cuts)
    }
    return {i: crop for i, crop in crops.items() if crop is not None}


def _draft_flows(
    root: Path, edit_dir: Path, made: director.Plan, footage: list[director.Footage]
) -> dict[str, director.FlowFile]:
    """One flow video per clip over the source frames the draft plays below 0.5x, copied
    into the edit's flow/ folder."""
    slow: dict[str, list[tuple[int, int]]] = {}
    for clip, a, b in director.slow_spans(made, {f.name: f.fps for f in footage}):
        slow.setdefault(clip, []).append((a, b))
    flows: dict[str, director.FlowFile] = {}
    for clip, ranges in slow.items():
        warped = flow.flow_ranges(root / clip, ranges, analysis.cuts(str(root / clip)), fast=True)
        stem = Path(clip).with_suffix("").as_posix().replace("/", "__")
        src = f"flow/{stem}.flow.mp4"
        cache.copied(warped.path, str(edit_dir / src))
        flows[clip] = src, warped.ranges
    return flows


@dataclass(frozen=True, slots=True)
class _Ask:
    """What a draft was asked for."""

    root: Path  # the clips folder
    title: str
    seconds: float  # 0 = all the music
    size: tuple[int, int]
    style: str  # a reference clip ("" = none)
    pace: float  # scales every shot's length


def draft(
    folder: str,
    out: str = "",
    title: str = "",
    seconds: float = 0.0,
    aspect: str = "16:9",
    style: str = "",
    takes: int = 1,
) -> Draft:
    """See `api.draft`: one draft, or one per take and a sheet comparing them."""
    if not 1 <= takes <= len(TAKES):
        raise KinetixError(f"takes={takes}", fix=f"takes is 1..{len(TAKES)}")
    if aspect not in ASPECTS:
        raise KinetixError(f"aspect {aspect!r}", fix="aspect is one of: " + ", ".join(ASPECTS))
    root = Path(folder).resolve()
    ask = _Ask(root, title, seconds, ASPECTS[aspect], style, 1.0)
    if takes == 1:
        return _draft_one(ask, Path(out) if out else root.parent / f"{root.name}-draft", ahead=True)
    started = time.perf_counter()
    base = Path(out) if out else root.parent / f"{root.name}-takes"
    # No render ahead: three exports queued on the session would hold up the sheet's frames
    # behind ~60 s of rendering nobody asked for yet.
    made = [
        _draft_one(replace(ask, pace=scale), base / letter, ahead=False)
        for letter, _, scale in TAKES[:takes]
    ]
    compare = _compare_takes([Path(m.path) for m in made], base / "compare.png")
    lines = [
        f"{letter} {name}: {Path(one.path).parent.as_posix()} {one.cuts} cuts, "
        f"median {_median_shot(Path(one.path)):.2f} s"
        for (letter, name, _), one in zip(TAKES, made, strict=False)
    ]
    first = made[1]  # B, on the beat: the default cut
    return replace(
        first,
        takes=lines,
        compare=str(compare),
        seconds=round(time.perf_counter() - started, 3),
        notes=[*first.notes, f"pick a take: open {compare.name}; each is a normal draft"],
    )


def _median_shot(page: Path) -> float:
    """The median shot of a draft, in seconds."""
    doc = cache.read_json(page.parent / DATA_FILE)
    starts = [*sorted(float(c["at"]) for c in doc["cuts"]), doc["frames"] / EDIT_FPS]
    return float(np.median(np.diff(starts)))


def _rhythm_strip(doc: timeline.Json, label: str, moments: list[int], width: int) -> np.ndarray:
    """A take's cuts as ticks over the whole edit (drops thick), and under them where the
    sheet's frames come from."""
    strip = np.full((RHYTHM_STRIP_PX, width, 3), 24, np.uint8)
    foot = RHYTHM_STRIP_PX

    def x(frame: float) -> int:
        return round(frame / doc["frames"] * (width - 1))

    for cut in doc["cuts"]:
        color, thick = ((60, 180, 255), 2) if cut.get("drop") else ((200, 200, 200), 1)
        at = x(float(cut["at"]) * EDIT_FPS)
        cv2.line(strip, (at, 26), (at, foot - 4), color, thick)
    for frame in moments:
        cv2.line(strip, (x(frame), foot - 6), (x(frame), foot - 1), (90, 120, 230), 3)
    font, ink = cv2.FONT_HERSHEY_SIMPLEX, (235, 235, 235)
    cv2.putText(strip, label, (10, 19), font, 0.55, ink, 1, cv2.LINE_AA)
    return strip


def _compare_takes(pages: list[Path], target: Path) -> Path:
    """One sheet for choosing: per take, its rhythm strip above its frames at the same edit
    seconds (what each take shows there)."""
    docs = [cache.read_json(p.parent / DATA_FILE) for p in pages]
    frames = min(d["frames"] for d in docs)
    moments = [round(frames * (k + 0.5) / COMPARE_MOMENTS) for k in range(COMPARE_MOMENTS)]
    rows = []
    for (letter, name, _), page, doc in zip(TAKES, pages, docs, strict=False):
        shown = look.render_frames(str(page), ",".join(map(str, moments)), COMPARE_MOMENTS)
        grid = sheet.read_image(Path(shown.path))
        if grid is None:
            raise KinetixError(f"no frames rendered for {page}", fix=f'kinetix review "{page}"')
        cuts = f"{len(doc['cuts'])} cuts, median shot {_median_shot(page):.2f} s"
        strip = _rhythm_strip(doc, f"{letter}  {name}  {cuts}", moments, grid.shape[1])
        rows.append(np.vstack([strip, grid]))
    target.parent.mkdir(parents=True, exist_ok=True)
    below, colour = 8, (17, 17, 17)  # px under each take
    sheet.write_image(
        target,
        np.vstack([cv2.copyMakeBorder(r, 0, below, 0, 0, cv2.BORDER_CONSTANT, value=colour)
                   for r in rows]),
    )  # fmt: skip
    return target.resolve()


def _dress(
    ask: _Ask, edit_dir: Path, footage: list[director.Footage], music: director.Music,
    videos: list[ClipSummary],
) -> tuple[director.Plan, director.Dressing, list[str]]:  # fmt: skip
    """The plan, everything it needs to become an edit, and notes."""
    root, sources = ask.root, [ask.root / f.name for f in footage]
    styled = None
    if ask.style:
        length = min(music.duration_s, ask.seconds) if ask.seconds > 0 else music.duration_s
        styled = _draft_style(Path(ask.style), sources, music, length)
    edit_dir.mkdir(parents=True, exist_ok=True)
    # The passes overlap where they are independent: the palette (ffmpeg decodes) with whisper
    # (GPU), then the flow (DIS on 8 CPU threads) with the faces under the title (one ffmpeg +
    # YuNet call per clip). The plan needs the voice; flow and faces need the plan.
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="kinetix-draft") as pool:
        toning = pool.submit(palette, sources)
        voice, phrases, voice_note = _voice(root, videos, music.name)
        pace = (styled.pace if styled else 1.0) * ask.pace
        made = director.plan(footage, music, ask.seconds, voice, pace)
        flowing = pool.submit(_draft_flows, root, edit_dir, made, footage)
        band = director.title_band(_faces_under_title(root, made, footage))
        crops = _draft_crops(root, made, ask.size)
        flows = flowing.result()
        toned = director.palette_look(*toning.result())
    caption_file = ""
    if made.voice is not None:
        caption_file = "captions.json"
        cache.write_json(edit_dir / caption_file, [asdict(p) for p in phrases])
    named = root.name if root.name.lower() not in GENERIC_FOLDER_NAMES else root.parent.name
    dressing = director.Dressing(
        title=ask.title or named,
        band=band,
        flows=flows,
        captions=caption_file,
        words=[(w.start_s, w.end_s) for p in phrases for w in p.words],
        look=styled.look if styled else toned,
        sfx=director.sound_effects(made, director.beat_period(music)),
        size=ask.size,
        crops=crops,
        fills=_fills(root, [f.name for f in footage], ask.size),
    )
    high = "title in the upper third: faces fill the lower third under it" if band != "low" else ""
    notes = [styled.note if styled else "", voice_note, high]
    return made, dressing, [note for note in notes if note]


def _draft_one(ask: _Ask, target: Path, *, ahead: bool) -> Draft:
    started = time.perf_counter()
    root = ask.root
    ingested = inventory.ingest(str(root))
    notes = list(ingested.notes)
    videos = [c for c in ingested.clips if c.kind == "video"]
    if not videos:
        raise KinetixError(f"no video clips in {root}", fix="add video files to the folder")
    music = _music(ingested.clips)
    if music is None:
        notes.append("no beats found (no music, or audio tier missing): cut on a 120 BPM grid")
        longest = max(videos, key=lambda c: c.duration_s)
        music = director.Music(longest.name, longest.duration_s, (), ())
    page = project.locate(target) if target.suffix == ".html" else target / project.EDIT_FILE
    if page.exists():
        raise KinetixError(f"{page} already exists", fix="pass out= a new folder, or delete it")
    edit_dir = page.parent
    footage = [_footage(c) for c in videos]
    made, dressing, remarks = _dress(ask, edit_dir, footage, music, videos)
    notes += remarks

    def rel(name: str) -> str:
        return Path(os.path.relpath(root / name, edit_dir)).as_posix()

    clips = {f.name: (rel(f.name), f.fps) for f in footage}
    doc = director.timeline_doc(made, clips, rel(music.name), dressing)
    doc = timeline.apply(doc, timeline.cut_id_ops(doc))  # every cut is born with its stable id
    notes += vendor.ensure_assets()  # the draft loads GSAP and library type
    (edit_dir / DATA_FILE).write_bytes(timeline.dumps(doc).encode("utf-8"))
    page.write_bytes(director.DRAFT_HTML.read_bytes().replace(b"\r\n", b"\n"))
    # The agent's next call is `review`, whose first export is the longest wait of a session:
    # in the MCP server it starts now, while the agent reads this reply.
    if ahead and session.ACTIVE is not None:
        session.ACTIVE.ahead_of_time(export.render, page, edit_dir / "out.mp4")
    listed = [
        f"#{i} {c.at_s:.2f}s {c.section} {c.clip} @{c.src_s:.2f}s ({c.length_s:.2f}s)"
        + (" DROP" if c.on_drop else "")
        for i, c in enumerate(made.cuts[:DRAFT_LISTED])
    ]
    if len(made.cuts) > DRAFT_LISTED:
        rest = f"the rest are /cuts/{DRAFT_LISTED}.. in {DATA_FILE}"
        notes.append(f"cut_list shows {DRAFT_LISTED} of {len(made.cuts)} cuts: {rest}")
    return Draft(
        path=str(page.resolve()),
        duration_s=made.duration_s,
        music=music.name,
        drops_s=list(made.drops_s),
        big_drop_s=made.big_drop_s,
        cuts=len(made.cuts),
        cut_list=listed,
        export=f'uv run kinetix export "{edit_dir.resolve().as_posix()}"',
        seconds=round(time.perf_counter() - started, 3),
        notes=notes,
        takes=[],
        compare="",
    )
