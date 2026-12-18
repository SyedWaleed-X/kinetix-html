"""The artefact check: is the delivered MP4 black, frozen, silent or one-sided (law 1, F-06)?

The verdict is about the delivered bytes, at almost no cost: each segment's coded frames are
decoded small once, in the background while the GPU renders the next ones, and what was seen is
kept with the segment; after the mux the MP4 is proven to carry exactly those coded frames
(else the whole file is decoded). A stretch that looks wrong is only
suspicious: edits go black and hold still on purpose. It is a flaw when the plan's commands do
not ask for it AND the page, asked to draw a few of those frames again, draws something else
(law 3: render it two ways). So a fade to black never costs a point and a lost GPU always does.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from threading import Event

import cv2
import numpy as np

from kinetix import cache, mp4
from kinetix.errors import KinetixError
from kinetix.media import ffmpeg
from kinetix.proc import run_bytes, stream_stdout

WIDTH, HEIGHT = 160, 90
BATCH = 64  # frames per read: 0.9 MB
SEGMENTS = 16  # segments decoded per ffmpeg call: bounds the bytes held in memory
LOOK_VERSION = 1  # bump when what a segment's look holds or means changes
POLL_S = 0.05
DARK = 24  # a black frame's brightest thumb pixel (16 = limited-range black, plus noise)
STILL = 2  # thumb levels: an encoder repeating one picture stays within this of it
STILL_IDR = 6  # ... and within this of the same picture coded afresh by the next segment's IDR
FROZEN_S = 1.0  # shorter holds are animation on twos and threes
BLACK_S = 0.1  # a 1-3 frame black is an impact frame; first and last frames always count
PROBES = 8  # suspicious stretches proven per export, longest first (~70 ms each)
REDRAWN = 12  # thumb levels: the page's own frame differs from the file's by more than this
SILENT = 10 ** (-60 / 20)  # a channel whose loudest sample is under -60 dBFS is dead
LIVE = 10 ** (-40 / 20)  # ... next to one this loud

FIXES = {
    "black_frames": "export again; if it repeats: uv run kinetix doctor",
    "frozen_frames": "export again; if it repeats: uv run kinetix doctor",
    "dead_audio": "check the k.audio sources and their gain; a one-sided source needs "
    'ffmpeg -i in.wav -af "pan=stereo|c0=c0|c1=c0" out.wav',
}


@dataclass(frozen=True, slots=True)
class Flaw:
    rule: str  # black_frames | frozen_frames | dead_audio (taste.WEIGHTS)
    frame: int  # where it starts
    message: str
    broken: bool  # the file does not hold what the edit draws: never delivered silently


class BrokenPicture(KinetixError):
    """The MP4 on disk does not show what the edit draws."""

    def __init__(self, path: Path, flaws: list[Flaw], fps: Fraction) -> None:
        first = min((f for f in flaws if f.broken), key=lambda f: f.frame)
        at = f"{first.frame / float(fps):.2f} s"
        super().__init__(f"{path.name}: {first.message} (from {at})", fix=FIXES[first.rule])
        self.flaws = flaws


def _decoder(source: list[str], width: int, height: int) -> list[str]:
    """ffmpeg turning ``source`` (its input arguments) into small gray frames on stdout."""
    # No deblocking and a cheap scaler: the same verdicts for 1.4 s instead of 2.0 s on 2,700
    # 1080p frames. Hardware decode is slower here (NVDEC 3.4-4.2 s: one engine, read back).
    cmd = ffmpeg("-skip_loop_filter", "all", *source, "-map", "0:v:0")
    cmd += ["-vf", f"scale={width}:{height}:flags=fast_bilinear,format=gray"]
    return [*cmd, "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"]


def _batches(path: Path, width: int, height: int) -> Iterator[np.ndarray]:
    """Every frame of a file as a small gray thumb, (n, height, width) at a time."""
    frame = width * height
    with stream_stdout(_decoder(["-i", str(path)], width, height)) as pipe:
        while raw := pipe.read(frame * BATCH):
            yield np.frombuffer(raw, np.uint8).reshape(-1, height, width)


def thumbs(path: Path) -> np.ndarray:
    """All of a short video's thumbs, (n, HEIGHT, WIDTH) gray."""
    return np.concatenate(list(_batches(path, WIDTH, HEIGHT)))


@dataclass(frozen=True, slots=True)
class _Look:
    """What a run of frames looks like: enough to judge it, and to join it to the next run."""

    dark: np.ndarray  # (n,) is the frame black
    starts: np.ndarray  # first frame of each stretch holding one picture (the first is 0)
    head: np.ndarray  # the first stretch's picture
    tail: np.ndarray  # the last stretch's picture


def _look(batches: Iterable[np.ndarray]) -> _Look:
    dark: list[np.ndarray] = []
    starts: list[int] = []
    head = anchor = None  # the picture the current stretch holds: drift adds up
    count = 0
    for batch in batches:
        dark.append(batch.max(axis=(1, 2)) <= DARK)
        for thumb in batch:
            if anchor is None or cv2.norm(thumb, anchor, cv2.NORM_INF) > STILL:
                anchor = thumb
                head = thumb if head is None else head
                starts.append(count)
            count += 1
    if head is None or anchor is None:
        raise KinetixError("no frame decodes", fix="uv run kinetix doctor")
    return _Look(np.concatenate(dark), np.array(starts), head, anchor)


def _joined(looks: list[_Look]) -> tuple[np.ndarray, list[tuple[int, int]]]:
    """(is each frame black, every stretch [start, end) holding one picture)."""
    starts: list[int] = []
    base = 0
    tail: np.ndarray | None = None
    for look in looks:
        same = tail is not None and cv2.norm(look.head, tail, cv2.NORM_INF) <= STILL_IDR
        starts += [base + int(s) for s in look.starts[1 if same else 0 :]]
        # A stretch that runs through a whole segment keeps the picture it started with.
        tail = tail if same and len(look.starts) == 1 else look.tail
        base += len(look.dark)
    return np.concatenate([look.dark for look in looks]), list(pairwise([*starts, base]))


def look_path(segment: Path) -> Path:
    # A segment's file name is already the content key of its frames.
    return cache.entry("segment-looks", f"{segment.stem}-v{LOOK_VERSION}", ".u8")


def _save(look: _Look, path: Path) -> None:
    """Raw bytes (head, tail, dark flags, start flags): an .npz took 6 ms to open, 2 s of every
    export of a 5-minute edit."""
    begins = np.zeros(len(look.dark), np.uint8)
    begins[look.starts] = 1
    parts = (look.head.ravel(), look.tail.ravel(), look.dark.astype(np.uint8), begins)
    with cache.atomic_output(path) as tmp:
        tmp.write_bytes(np.concatenate(parts).tobytes())


def _load(path: Path, size: tuple[int, int]) -> _Look:
    w, h = _thumb_size(size)
    raw = np.frombuffer(path.read_bytes(), np.uint8)
    head, tail, flags = np.split(raw, [w * h, 2 * w * h])
    dark, begins = np.split(flags, 2)
    return _Look(
        dark.astype(bool),
        np.flatnonzero(begins),
        *(picture.reshape(h, w) for picture in (head, tail)),
    )


def _thumb_size(size: tuple[int, int]) -> tuple[int, int]:
    return WIDTH, max(16, round(WIDTH * size[1] / size[0] / 2) * 2)


def _watch(segments: list[tuple[Path, int]], size: tuple[int, int]) -> None:
    """Decode ``segments`` (path, frames) and keep what each looks like."""
    w, h = _thumb_size(size)
    for at in range(0, len(segments), SEGMENTS):
        chosen = segments[at : at + SEGMENTS]
        # One ffmpeg: segments concatenate byte for byte.
        stream = b"".join(path.read_bytes() for path, _ in chosen)
        raw = run_bytes(_decoder(["-f", "h264", "-i", "pipe:0"], w, h), stdin=stream)
        frames = np.frombuffer(raw, np.uint8).reshape(-1, h, w)
        if len(frames) != sum(count for _, count in chosen):
            raise KinetixError(
                f"{len(frames)} of {sum(count for _, count in chosen)} rendered frames decode",
                fix="uv run kinetix doctor",
            )
        first = 0
        for path, count in chosen:
            _save(_look([frames[first : first + count]]), look_path(path))
            first += count


def follow(segments: list[tuple[Path, int]], size: tuple[int, int], rendered: Event) -> None:
    """Watch segments as the browser delivers them, until ``rendered`` is set (`Source` takes
    the rest): on the CPU cores a GPU-bound render leaves idle."""
    waiting = list(segments)
    while waiting and not rendered.wait(POLL_S):
        ready = [item for item in waiting if item[0].is_file()]
        _watch(ready, size)
        waiting = [item for item in waiting if item not in ready]


_SLICES = range(1, 6)  # H.264 NAL types holding picture data (the mux rewrites parameter sets)


def _coded_in_segments(paths: Iterable[Path]) -> str:
    """Digest of the slices of Annex-B streams, in order."""
    digest = hashlib.blake2b()
    for path in paths:
        for unit in path.read_bytes().split(b"\0\0\1")[1:]:
            if unit[0] & 31 in _SLICES:
                digest.update(unit.rstrip(b"\0"))  # a zero before the next start code
    return digest.hexdigest()


def _coded_in_mp4(path: Path) -> str:
    """The same digest of an MP4's video track (length-prefixed NAL units)."""
    digest = hashlib.blake2b()
    for sample in mp4.samples(path, b"vide"):
        at = 0
        while at + 4 < len(sample):
            end = at + 4 + int.from_bytes(sample[at : at + 4])
            if sample[at + 4] & 31 in _SLICES:
                digest.update(sample[at + 4 : end].rstrip(b"\0"))
            at = end
    return digest.hexdigest()


def _audio_in_mp4(path: Path) -> str:
    digest = hashlib.blake2b()
    for sample in mp4.samples(path, b"soun"):
        digest.update(sample)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class Source:
    """What an export is spliced from, watched: ready before the splice is."""

    looks: list[_Look]
    coded: str  # digest of every segment's coded slices, in order
    audio: str  # digest of the mix's coded audio ("" for a silent edit)
    dead: list[Flaw]  # what is wrong with the mix
    full_range: bool  # the segments are full range, which `looks` read as limited (untagged)


def source(
    segments: list[tuple[Path, int]],
    size: tuple[int, int],
    mix: Path | None,
    watching: Future[None] | None,
    full_range: bool,
) -> Source:
    """Finish what `follow` (``watching``) began, hear the mix, and digest what the splice will
    carry: alongside the splice, so the check itself is two reads of the MP4."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        coded = pool.submit(_coded_in_segments, [path for path, _ in segments])
        hearing = pool.submit(_sound, mix) if mix else None
        if watching is not None:
            watching.result()
        _watch([item for item in segments if not look_path(item[0]).is_file()], size)
        return Source(
            looks=[_load(look_path(path), size) for path, _ in segments],
            coded=coded.result(),
            audio=_audio_in_mp4(mix) if mix else "",
            dead=hearing.result() if hearing else [],
            full_range=full_range,
        )


def _runs(flags: np.ndarray) -> list[tuple[int, int]]:
    """[start, end) of each stretch of True."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], flags.astype(np.int8), [0]))))
    return [(int(a), int(b)) for a, b in edges.reshape(-1, 2)]


def _mask(runs: list[list[int]], frames: int) -> np.ndarray:
    mask = np.zeros(frames, bool)
    for a, b in runs:
        mask[a:b] = True
    return mask


def _gray(shots: np.ndarray) -> np.ndarray:
    """The page's own frames (n, h, w, 3 BGR) as thumbs' gray."""
    return np.stack([cv2.cvtColor(s, cv2.COLOR_BGR2GRAY) for s in shots])


def _brightest(thumb: np.ndarray) -> int:
    """A thumb's brightest 4x4 patch. Not its brightest pixel: the page and ffmpeg shrink a frame
    differently, so in the last frames of a fade a glint read 37 here and 24 there, and a finished
    film scored 0 every other time."""
    h, w = thumb.shape
    return int(cv2.resize(thumb, (w // 4, h // 4), interpolation=cv2.INTER_AREA).max())


def _as_limited(level: int) -> float:
    """A full-range level as a decoder that takes it for limited range reads it. The looks were
    made that way: the last faint frame of a fade was 24 (black) to them and 38 on the page, so
    a finished film was refused every third export."""
    return (level - 16) * 255 / 219


def _picture(
    path: Path,
    *,
    made_of: Source,
    frames: int,
    fps: Fraction,
    size: tuple[int, int],
    black: list[list[int]],
    moved: list[list[int]],
    redraw: Callable[[list[int]], np.ndarray],
) -> list[Flaw]:
    watched = _coded_in_mp4(path) == made_of.coded
    # Not the frames that were watched: judge what the file really holds.
    looks = made_of.looks if watched else [_look(_batches(path, *_thumb_size(size)))]
    dark, held = _joined(looks)
    count = len(dark)
    if count != frames:
        raise KinetixError(
            f"{path.name}: {count} of its {frames} frames decode", fix="uv run kinetix doctor"
        )
    flaws: list[Flaw] = []
    asked, changes = _mask(black, frames), _mask(moved, frames)
    shortest = max(1, round(BLACK_S * float(fps)))
    blacks = [
        (a, b)
        for a, b in _runs(dark & ~asked)
        if b - a >= shortest or a == 0 or b == frames  # first and last frames always count
    ]
    # Of a held stretch, the part over which the commands kept changing the picture.
    hold = max(2, round(FROZEN_S * float(fps)))
    frozen = [
        (a, b)
        for a, b in held
        if b - a >= hold and changes[a + 1 : b].sum() >= hold - 1 and not dark[a:b].all()
    ]
    blacks = sorted(blacks, key=lambda r: r[0] - r[1])[:PROBES]
    frozen = sorted(frozen, key=lambda r: r[0] - r[1])[:PROBES]
    wanted = sorted(
        {f for a, b in blacks for f in (a, (a + b) // 2, b - 1)}
        | {f for a, b in frozen for f in (a, (a + b) // 2, b - 1)}
    )
    drawn = dict(zip(wanted, _gray(redraw(wanted)), strict=True)) if wanted else {}
    broken: list[tuple[int, int]] = []
    for a, b in blacks:
        page = max(_brightest(drawn[f]) for f in (a, (a + b) // 2, b - 1))
        if watched and made_of.full_range:
            page = _as_limited(page)
        if page > DARK + REDRAWN:
            broken.append((a, b))
            message = f"frames {a}-{b - 1} are black in the file but not in the edit"
            flaws.append(Flaw("black_frames", a, message, broken=True))
    if not broken and dark.all() and not asked.all():
        message = f"all {frames} frames are black, yet the edit draws layers"
        flaws.append(Flaw("black_frames", 0, message, broken=False))
    for a, b in frozen:
        shots = [drawn[f].astype(int) for f in (a, (a + b) // 2, b - 1)]
        if max(int(np.abs(x - y).max()) for x, y in pairwise(shots)) > REDRAWN:
            message = f"frames {a}-{b - 1} hold one picture while the edit moves"
            flaws.append(Flaw("frozen_frames", a, message, broken=True))
    return flaws


def _sound(path: Path) -> list[Flaw]:
    cmd = ffmpeg("-vn", "-i", str(path), "-map", "0:a:0", "-ac", "2")
    peak = np.zeros(2)
    with stream_stdout([*cmd, "-f", "s16le", "pipe:1"]) as pipe:
        while raw := pipe.read(1 << 20):
            block = np.abs(np.frombuffer(raw, np.int16).reshape(-1, 2).astype(np.int32))
            peak = np.maximum(peak, block.max(axis=0) / 32768)
    loud = float(peak.max())
    if loud < SILENT:
        message = "the audio track is silent from end to end"
    elif float(peak.min()) < SILENT and loud > LIVE:
        side = "left" if peak[0] > peak[1] else "right"
        message = f"the sound is in the {side} channel only"
    else:
        return []
    # Not `broken`: the mix is what the sources hold, so it is delivered, and said.
    return [Flaw("dead_audio", 0, message, broken=False)]


def check(
    path: Path,
    *,
    made_of: Source,
    frames: int,
    fps: Fraction,
    size: tuple[int, int],
    black: list[list[int]],
    moved: list[list[int]],
    audio: bool,
    redraw: Callable[[list[int]], np.ndarray],
) -> list[Flaw]:
    """Flaws of an export, from its own bytes. ``made_of``: what it was spliced
    from. ``black`` and ``moved``: runs [start, end) the
    plan knows about (frames whose commands can only be black; frames whose commands differ
    from the one before). ``redraw`` renders frames again, (n, h, w, 3) BGR in their order."""
    found = _picture(
        path,
        made_of=made_of,
        frames=frames,
        fps=fps,
        size=size,
        black=black,
        moved=moved,
        redraw=redraw,
    )
    if not audio:
        return found
    return found + (made_of.dead if _audio_in_mp4(path) == made_of.audio else _sound(path))
