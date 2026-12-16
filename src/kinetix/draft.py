"""A first edit from a folder of clips: gathers what the planner (`director`) needs (analysis,
a voice moment, the palette or a reference's style, flow, crops) and writes the draft's
timeline.json and edit.html."""

from __future__ import annotations

import itertools
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from kinetix import (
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
from kinetix.analysis import Analysis, analyze
from kinetix.errors import KinetixError
from kinetix.inventory import ClipSummary
from kinetix.timeline import DATA_FILE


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


DRAFT_LISTED = 60


# Rough cuts to choose from (D1): the same footage and music at three paces, so a person
# picks a rhythm instead of describing one. The multiplier scales every shot's length in
# beats (director.cut_times), on top of a style reference's own pace.
TAKES = (("A", "tight", 0.5), ("B", "on the beat", 1.0), ("C", "long takes", 2.0))


COMPARE_MOMENTS = 6  # frames per take on the sheet: the same edit seconds in every take


RHYTHM_STRIP_PX = 46  # cut_list lines (~45 chars each): a 5-minute draft has ~300 cuts


GENERIC_FOLDER_NAMES = frozenset({"clips", "footage", "media", "video", "videos", "src", "input"})


def _footage(summary: ClipSummary) -> director.Footage:
    full = json.loads(Path(summary.analysis).read_text(encoding="utf-8"))
    return director.Footage(
        name=summary.name,
        fps=Fraction(int(full["fps"][0]), int(full["fps"][1])),
        frames=int(full["frames"]),
        shots=tuple((int(s["start"]), int(s["end"])) for s in full["shots"]),
        impacts=tuple(int(i) for i in full["impacts"]),
        motion=tuple(float(m) for m in full["motion"]),
        flow=tuple((int(f), float(dx), float(dy)) for f, dx, dy in full.get("flow", [])),
    )


def _music(clips: list[ClipSummary]) -> director.Music | None:
    """The beat source: the longest music file if there is one, else the video with the most
    beats. Longest, not first: a sound effect fetched into the folder (assets/... sorts
    before music.m4a) would otherwise become the edit's clock."""
    tracks = [c for c in clips if c.kind == "audio" and c.analysis and c.beat_count]
    if tracks:
        clip = max(tracks, key=lambda c: c.duration_s)
        full = json.loads(Path(clip.analysis).read_text(encoding="utf-8"))
        beats, drops = tuple(full["beats_s"]), tuple(full["drops_s"])
        rises = director.drop_rises(full["energy"], float(full["grid_hz"]), drops)
        return director.Music(clip.name, clip.duration_s, beats, drops, rises)
    videos = sorted(
        (c for c in clips if c.kind == "video" and c.beat_count), key=lambda c: -c.beat_count
    )
    if not videos:
        return None
    clip = videos[0]
    full = json.loads(Path(clip.analysis).read_text(encoding="utf-8"))
    rate = float(Fraction(int(full["fps"][0]), int(full["fps"][1])))
    audio = full["audio"]
    beats = tuple(b / rate for b in audio["beat_frames"])
    drops = tuple(d / rate for d in audio["drop_frames"])
    rises = director.drop_rises(audio["energy"], rate, drops)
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


MIN_VOICE_WORDS = 6  # fewer is a shout or a stray word, not something said


PALETTE_FRAMES = 8  # per clip, evenly spaced: the palette of the footage, not of one shot


Rgb = tuple[float, float, float]


def palette(sources: list[Path]) -> tuple[Rgb, Rgb]:
    """Chroma (rgb / luma - 1, RGB order) of the footage's darkest and brightest quarter,
    from PALETTE_FRAMES small frames of each clip's proxy (cached decodes, ~0.1 s a clip).
    Near-black and clipped pixels carry no hue and are left out."""
    built = [proxies.build_proxy(media.probe(src)) for src in sources]
    memo = cache.entry("palette", cache.key_of("palette", 1, PALETTE_FRAMES,
                                               [b.path for b in built]), ".json")  # fmt: skip
    if memo.is_file():
        (r0, g0, b0), (r1, g1, b1) = json.loads(memo.read_text(encoding="utf-8"))
        return (r0, g0, b0), (r1, g1, b1)
    found = style.palette_of(_samples(sources))
    with cache.atomic_output(memo) as tmp:
        tmp.write_text(json.dumps(found), encoding="utf-8")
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
    look: dict[str, float | list[float]]
    note: str


def _draft_style(
    reference: Path, sources: list[Path], music: director.Music, length: float
) -> _Styled:
    """A reference clip's look as draft defaults (kinetix.style): its pacing, palette,
    contrast and saturation, measured against the footage the draft cuts."""
    if not reference.is_file():
        raise KinetixError(f"no style reference at {reference}", fix="style= a video file")
    ref_rgb, footage_rgb = _samples([reference]), _samples(sources)
    ref, own = style.stats(ref_rgb), style.stats(footage_rgb)
    look: dict[str, float | list[float]] = dict(director.palette_look(ref.shadow, ref.highlight))
    contrast = style.contrast_for(footage_rgb, ref.spread)
    if contrast is not None:
        look["contrast"] = contrast
    look["sat"] = style.saturation_for(own.chroma, ref.chroma)
    # The default draft's own glow and vignette are not the reference's: whatever the
    # reference has of them is already in its measured spread and palette. Kept on, they
    # flattened a round trip twice (a draft's own export as the style read contrast -0.5).
    look["halation"], look["vignette"] = 0.0, 0.0
    info = media.probe(reference)
    shots = analyze(str(reference)).shots
    pace, pacing = 1.0, "pacing kept (it has under 3 cuts)"
    if info.video is not None and len(shots) >= style.MIN_REFERENCE_SHOTS:
        fps = info.video.fps_num / info.video.fps_den
        shot_s = float(np.median([(s.end - s.start) / fps for s in shots]))
        pace = style.pace_for(shot_s, director.median_shot_s(music, length))
        pacing = f"shots x{pace} (its median shot {shot_s:.2f} s)"
    toned = (
        f"contrast {contrast}"
        if contrast is not None
        else "contrast kept (these clips' tones barely respond to a contrast curve)"
    )
    note = f"style from {reference.name}: {pacing}, {toned}, saturation {look['sat']}, its palette"
    return _Styled(pace, look, note)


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
    best: tuple[int, ClipSummary, Analysis] | None = None
    with ears.whisper_loaded():  # one model load for every talking clip
        for clip in talking:
            heard = analyze(str(root / clip.name), words=True)
            if best is None or heard.word_count > best[0]:
                best = (heard.word_count, clip, heard)
    if best is None or best[0] < MIN_VOICE_WORDS:
        return None, [], ""
    _, clip, heard = best
    full = json.loads(Path(heard.path).read_text(encoding="utf-8"))
    fps = Fraction(int(full["fps"][0]), int(full["fps"][1]))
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
    wanted: dict[str, set[int]] = {}
    for clip, at_s in director.title_looks(made):
        shot = next(f for f in footage if f.name == clip)
        wanted.setdefault(clip, set()).add(min(round(at_s * float(shot.fps)), shot.frames - 1))
    return [
        face
        for clip, frames in wanted.items()
        for seen in look.faces(str(root / clip), ",".join(map(str, sorted(frames)))).frames
        for face in seen.faces
    ]


ASPECTS = {"16:9": (1920, 1080), "9:16": (1080, 1920)}


# A clip taller than the edit whose cover fit would keep less than this of its picture is
# shown whole over a blurred fill of itself: a 9:16 clip in a 16:9 edit kept 0.32, a band
# across the middle upscaled ~3x (a bunny's eye, a strip of bark: D2 mixed-folder sheet).
# 4:3 in 16:9 keeps 0.75 and still fills the frame.
FILL_BELOW = 0.5


def _fills(root: Path, clips: list[str], size: tuple[int, int]) -> frozenset[str]:
    """Clips much taller than the edit (FILL_BELOW): drawn whole over a blur of themselves."""
    edit_aspect = size[0] / size[1]
    tall: set[str] = set()
    for name in clips:
        video = media.probe(root / name).video
        if video is None:
            continue
        aspect = video.width / video.height
        if aspect < edit_aspect and aspect / edit_aspect < FILL_BELOW:
            tall.add(name)
    return frozenset(tall)


def _draft_crops(root: Path, made: director.Plan, size: tuple[int, int]) -> dict[int, reframe.Crop]:
    """Cut index -> its crop stops, for clips wider than the edit."""
    paths: dict[Path, list[float]] = {}
    crops: dict[int, reframe.Crop] = {}
    for i, cut in enumerate(made.cuts):
        crop = reframe.clip_crop(root / cut.clip, cut.src_s, cut.speed, cut.length_s, size, paths)
        if crop is not None:
            crops[i] = crop
    return crops


def _draft_flows(
    root: Path, edit_dir: Path, made: director.Plan, footage: list[director.Footage]
) -> dict[str, tuple[str, list[tuple[int, int, int]]]]:
    """One flow video per clip over the source frames the draft plays below 0.5x, copied
    into the edit's flow/ folder: clip -> (path relative to the edit, ranges)."""
    spans = director.slow_spans(made, {f.name: f.fps for f in footage})
    flows: dict[str, tuple[str, list[tuple[int, int, int]]]] = {}
    for clip in dict.fromkeys(name for name, _, _ in spans):
        cuts_of = [shot.start for shot in analyze(str(root / clip)).shots[1:]]
        ranges = [(a, b) for name, a, b in spans if name == clip]
        made_flow = flow.flow_ranges(root / clip, ranges, cuts_of, fast=True)
        stem = Path(clip).with_suffix("").as_posix().replace("/", "__")
        flow_out = edit_dir / "flow" / f"{stem}.flow.mp4"
        flow_out.parent.mkdir(exist_ok=True)
        cache.copied(made_flow.path, str(flow_out))
        flows[clip] = (flow_out.relative_to(edit_dir).as_posix(), made_flow.ranges)
    return flows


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
    if takes == 1:
        return _draft_one(folder, out, title, seconds, aspect, style, 1.0, ahead=True)
    started = time.perf_counter()
    root = Path(folder).resolve()
    base = Path(out) if out else root.parent / f"{root.name}-takes"
    made = []
    for letter, _, scale in TAKES[:takes]:
        # No render ahead: three exports queued on the session would hold up the sheet's
        # frames behind ~60 s of rendering nobody asked for yet.
        made.append(_draft_one(folder, str(base / letter), title, seconds, aspect, style, scale))
    compare = _compare_takes([Path(m.path) for m in made], base / "compare.png")
    lines = []
    for (letter, name, _), one in zip(TAKES, made, strict=False):
        shots = _shot_lengths(Path(one.path).parent)
        lines.append(f"{letter} {name}: {Path(one.path).parent.as_posix()} {one.cuts} cuts, "
                     f"median {float(np.median(shots)):.2f} s")  # fmt: skip
    first = made[min(1, len(made) - 1)]  # B, on the beat, when there is one: the default cut
    return replace(
        first,
        takes=lines,
        compare=str(compare),
        seconds=round(time.perf_counter() - started, 3),
        notes=[*first.notes, f"pick a take: open {compare.name}; each is a normal draft"],
    )


def _shot_lengths(edit_dir: Path) -> list[float]:
    doc = json.loads((edit_dir / DATA_FILE).read_text(encoding="utf-8"))
    starts = [*sorted(float(c["at"]) for c in doc["cuts"]), doc["frames"] / director.EDIT_FPS]
    return [b - a for a, b in itertools.pairwise(starts)]


def _compare_takes(pages: list[Path], target: Path) -> Path:
    """One sheet for choosing: per take, a strip of its cuts over the whole edit (the rhythm
    at a glance) above its frames at the same edit seconds (what each take shows there)."""
    docs = [json.loads((p.parent / DATA_FILE).read_text(encoding="utf-8")) for p in pages]
    frames = min(int(d["frames"]) for d in docs)
    moments = [round(frames * (k + 0.5) / COMPARE_MOMENTS) for k in range(COMPARE_MOMENTS)]
    spec = ",".join(str(f) for f in moments)
    rows = []
    for (letter, name, _), page, doc in zip(TAKES, pages, docs, strict=False):
        grid = sheet.read_image(Path(look.render_frames(str(page), spec, COMPARE_MOMENTS).path))
        if grid is None:
            raise KinetixError(f"no frames rendered for {page}", fix=f'kinetix review "{page}"')
        width = grid.shape[1]
        strip = np.full((RHYTHM_STRIP_PX, width, 3), 24, np.uint8)
        total = doc["frames"] / director.EDIT_FPS
        for cut in doc["cuts"]:
            x = round(float(cut["at"]) / total * (width - 1))
            color = (60, 180, 255) if cut.get("drop") else (200, 200, 200)
            cv2.line(strip, (x, 26), (x, RHYTHM_STRIP_PX - 4), color, 2 if cut.get("drop") else 1)
        for f in moments:  # where the frames below come from
            x = round(f / doc["frames"] * (width - 1))
            cv2.line(strip, (x, RHYTHM_STRIP_PX - 6), (x, RHYTHM_STRIP_PX - 1), (90, 120, 230), 3)
        label = f"{letter}  {name}  {len(doc['cuts'])} cuts, median shot " + (
            f"{float(np.median(_shot_lengths(page.parent))):.2f} s"
        )
        cv2.putText(strip, label, (10, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (235, 235, 235), 1,
                    cv2.LINE_AA)  # fmt: skip
        rows.append(np.vstack([strip, grid]))
    width = max(r.shape[1] for r in rows)
    sheet_img = np.vstack([cv2.copyMakeBorder(r, 0, 8, 0, width - r.shape[1],
                                              cv2.BORDER_CONSTANT, value=(17, 17, 17))
                           for r in rows])  # fmt: skip
    target.parent.mkdir(parents=True, exist_ok=True)
    sheet.write_image(target, sheet_img)
    return target.resolve()


def _draft_one(
    folder: str,
    out: str,
    title: str,
    seconds: float,
    aspect: str,
    style: str,
    pace_scale: float,
    *,
    ahead: bool = False,
) -> Draft:
    started = time.perf_counter()
    if aspect not in ASPECTS:
        raise KinetixError(f"aspect {aspect!r}", fix="aspect is one of: " + ", ".join(ASPECTS))
    size = ASPECTS[aspect]
    root = Path(folder).resolve()
    ingested = inventory.ingest(str(root))
    videos = [c for c in ingested.clips if c.kind == "video"]
    if not videos:
        raise KinetixError(f"no video clips in {folder}", fix="add video files to the folder")
    music = _music(ingested.clips)
    notes = list(ingested.notes)
    if music is None:
        notes.append("no beats found (no music, or audio tier missing): cut on a 120 BPM grid")
        longest = max(videos, key=lambda c: c.duration_s)
        music = director.Music(longest.name, longest.duration_s, (), ())
    target = Path(out) if out else root.parent / f"{root.name}-draft"
    page = project.locate(target) if target.suffix == ".html" else target / project.EDIT_FILE
    if page.exists():
        raise KinetixError(f"{page} already exists", fix="pass out= a new folder, or delete it")
    footage = [_footage(c) for c in videos]
    styled = None
    if style:
        length = min(music.duration_s, seconds) if seconds > 0 else music.duration_s
        styled = _draft_style(Path(style), [root / c.name for c in videos], music, length)
        notes.append(styled.note)
    edit_dir = page.parent
    edit_dir.mkdir(parents=True, exist_ok=True)
    # The passes overlap where they are independent (A9: 9.1 s -> see ADR-056): the palette
    # (ffmpeg decodes) with whisper (GPU), then the flow (DIS on 8 CPU threads) with the
    # faces under the title (one ffmpeg + YuNet call per clip). The plan needs the voice;
    # flow and faces need the plan.
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="kinetix-draft") as pool:
        toning = pool.submit(palette, [root / c.name for c in videos])
        voice, voice_phrases, voice_note = _voice(root, videos, music.name)
        pace = (styled.pace if styled else 1.0) * pace_scale
        made = director.plan(footage, music, seconds, voice, pace)
        flowing = pool.submit(_draft_flows, root, edit_dir, made, footage)
        band = director.title_band(_faces_under_title(root, made, footage))
        crops = _draft_crops(root, made, size) if size[1] > size[0] else {}
        flows = flowing.result()
        shadow, highlight = toning.result()
    if voice_note:
        notes.append(voice_note)
    if band != "low":
        notes.append("title in the upper third: faces fill the lower third under it")

    def rel(name: str) -> str:
        return Path(os.path.relpath(root / name, edit_dir)).as_posix()

    named = root.name if root.name.lower() not in GENERIC_FOLDER_NAMES else root.parent.name
    clips = {f.name: (rel(f.name), f.fps) for f in footage}
    captions_file = ""
    if made.voice is not None and voice is not None:
        captions_file = "captions.json"
        chosen = [asdict(p) for p in voice_phrases if p.start_s < voice.src_s + voice.length_s]
        (edit_dir / captions_file).write_bytes(json.dumps(chosen, separators=(",", ":")).encode())
    tone: dict[str, float | list[float]] = (
        styled.look if styled else dict(director.palette_look(shadow, highlight))
    )
    effects = director.sound_effects(made, director.beat_period(music))
    spoken = [(w.start_s, w.end_s) for p in voice_phrases for w in p.words]
    data = director.timeline_json(
        made, clips, rel(music.name), title or named, band, flows, captions_file, tone,
        effects, spoken, size, crops, _fills(root, [f.name for f in footage], size),
    )  # fmt: skip
    born = json.loads(data)  # every cut is born with its stable id (F-51)
    if id_ops := timeline.cut_id_ops(born):
        data = timeline.dumps(timeline.apply(born, id_ops))
    notes += vendor.ensure_assets()  # the draft loads GSAP and library type
    # Bytes: text mode on Windows would write CRLF, and patches rewrite the file as LF.
    (edit_dir / DATA_FILE).write_bytes(data.encode("utf-8"))
    page.write_bytes(director.DRAFT_HTML.read_text(encoding="utf-8").encode("utf-8"))
    # The agent's next call is `review`, whose first export is the longest wait of a session
    # (ADR-056): in the MCP server it starts now, while the agent reads this reply.
    if ahead and session.ACTIVE is not None:
        session.ACTIVE.ahead_of_time(export.render, page, edit_dir / "out.mp4")
    listed = [
        f"#{i} {c.at_s:.2f}s {c.section} {c.clip} @{c.src_s:.2f}s ({c.length_s:.2f}s)"
        + (" DROP" if c.on_drop else "")
        for i, c in enumerate(made.cuts[:DRAFT_LISTED])
    ]
    if len(made.cuts) > DRAFT_LISTED:
        notes.append(f"cut_list shows {DRAFT_LISTED} of {len(made.cuts)} cuts: the rest are "
                     f"/cuts/{DRAFT_LISTED}.. in {DATA_FILE}")  # fmt: skip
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
