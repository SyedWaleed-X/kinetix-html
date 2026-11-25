"""An MP4's video timing, read from its index, and the check every export must pass.

Players time frames from the sample tables (stts durations, ctts offsets, the edit list), so
those tables are the truth an export is held to. Reading them skips every sample: a
20-minute export is checked in milliseconds, where ffprobe's packet listing took 1.4 s and
`-count_packets` (the old count-only check) 0.47 s. Cheap is the point: the check runs on
every export, every reuse of an out.mp4, every review and every inspected export (ADR-098).
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from itertools import accumulate, chain, repeat
from pathlib import Path

from kinetix.errors import KinetixError

# Boxes whose payload is more boxes, on the path to the video track's tables.
_CONTAINERS = frozenset({b"moov", b"trak", b"mdia", b"minf", b"stbl", b"edts"})
_HEADER = 16  # a box header with a 64-bit size


class BrokenTiming(KinetixError):
    """An export whose frames are not on its frame grid. ``frame`` is the first bad one."""

    def __init__(self, message: str, *, frame: int, fix: str) -> None:
        super().__init__(message, fix=fix)
        self.frame = frame


@dataclass(frozen=True, slots=True)
class VideoTiming:
    timescale: int  # ticks per second of the video track's clock
    starts: list[int]  # each frame's presentation time in ticks, in presentation order
    last: int  # the last frame's duration in ticks
    total: int  # the track's length in ticks: every frame's duration summed
    lead: float  # seconds of empty edit before the first frame (0 for an export)


def _boxes(data: bytes, start: int, end: int) -> Iterator[tuple[bytes, int, int]]:
    """(type, payload start, box end) of each box in data[start:end]."""
    at = start
    while at + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, at)
        head = 8
        if size == 1:  # a 64-bit size follows the type
            (size,) = struct.unpack_from(">Q", data, at + 8)
            head = 16
        elif size == 0:  # the box runs to the end of its parent
            size = end - at
        if size < head or at + size > end:
            raise KinetixError(f"corrupt MP4 index: box {kind!r} at byte {at}")
        yield kind, at + head, at + size
        at += size


def _moov(path: Path) -> bytes:
    """The movie box, found by walking the top-level boxes; mdat is skipped, never read."""
    with path.open("rb") as file:
        length = file.seek(0, 2)
        at = 0
        while at + 8 <= length:
            file.seek(at)
            head = file.read(_HEADER)
            size, kind = struct.unpack_from(">I4s", head)
            skip = 8
            if size == 1:
                (size,) = struct.unpack_from(">Q", head, 8)
                skip = 16
            elif size == 0:
                size = length - at
            if size < skip:
                break
            if kind == b"moov":
                file.seek(at + skip)
                return file.read(size - skip)
            at += size
    raise KinetixError(f"{path.name} has no MP4 index (moov box)", fix="export it again")


def _tables(data: bytes, start: int, end: int, into: dict[bytes, int]) -> None:
    """Payload offsets of the first box of each type under data[start:end]."""
    for kind, payload, stop in _boxes(data, start, end):
        if kind in _CONTAINERS:
            _tables(data, payload, stop, into)
        else:
            into.setdefault(kind, payload)


def _runs(data: bytes, at: int, signed: bool) -> list[int]:
    """A run-length table (stts, ctts) expanded to one value per sample."""
    (count,) = struct.unpack_from(">I", data, at + 4)
    layout = ">Ii" if signed else ">II"
    entries = struct.iter_unpack(layout, data[at + 8 : at + 8 + 8 * count])
    return list(chain.from_iterable(repeat(value, n) for n, value in entries))


def _timescale(data: bytes, at: int) -> int:
    """The timescale of an mvhd or mdhd box (both: version 1 has 64-bit times before it)."""
    return int(struct.unpack_from(">I", data, at + (20 if data[at] == 1 else 12))[0])


def _edit(data: bytes, at: int) -> tuple[int, int]:
    """(media time the presentation starts at, movie ticks of empty edit before it)."""
    version = data[at]
    (count,) = struct.unpack_from(">I", data, at + 4)
    layout, size = (">Qq", 20) if version == 1 else (">Ii", 12)
    lead = 0
    for i in range(count):
        duration, media_time = struct.unpack_from(layout, data, at + 8 + i * size)
        if media_time != -1:
            return media_time, lead
        lead += duration  # an empty edit: nothing is shown for this long
    return 0, lead


def samples(path: Path, handler: bytes) -> Iterator[bytes]:
    """The coded samples of the first ``handler`` track (b"vide", b"soun"), in file order."""
    moov = _moov(path)
    for kind, payload, stop in _boxes(moov, 0, len(moov)):
        found: dict[bytes, int] = {}
        if kind == b"trak":
            _tables(moov, payload, stop, found)
        hdlr = found.get(b"hdlr")
        if hdlr is None or moov[hdlr + 8 : hdlr + 12] != handler:
            continue
        at = found[b"stsz"]
        fixed, count = struct.unpack_from(">II", moov, at + 4)
        sizes = [fixed] * count if fixed else struct.unpack_from(f">{count}I", moov, at + 12)
        wide = b"co64" in found
        at = found[b"co64" if wide else b"stco"]
        (chunks,) = struct.unpack_from(">I", moov, at + 4)
        offsets = struct.unpack_from(f">{chunks}{'Q' if wide else 'I'}", moov, at + 8)
        at = found[b"stsc"]
        (runs,) = struct.unpack_from(">I", moov, at + 4)
        # (first chunk, 1-based; samples per chunk; description), each until the next one's first
        firsts = [struct.unpack_from(">III", moov, at + 8 + 12 * i) for i in range(runs)]
        ends = [first - 1 for first, _, _ in firsts[1:]] + [chunks]
        with path.open("rb") as file:
            n = 0
            for (first, per, _), end in zip(firsts, ends, strict=True):
                for offset in offsets[first - 1 : end]:
                    file.seek(offset)
                    for size in sizes[n : n + per]:
                        yield file.read(size)
                    n += per
        return
    raise KinetixError(f"{path.name} has no {handler.decode()} track", fix="export it again")


def video_timing(path: Path) -> VideoTiming:
    """The first video track's frame times, as a player reads them."""
    moov = _moov(path)
    top = list(_boxes(moov, 0, len(moov)))
    for kind, payload, stop in top:
        if kind != b"trak":
            continue
        found: dict[bytes, int] = {}
        _tables(moov, payload, stop, found)
        hdlr = found.get(b"hdlr")
        if hdlr is None or moov[hdlr + 8 : hdlr + 12] != b"vide":
            continue
        if b"mdhd" not in found or b"stts" not in found:
            raise KinetixError(f"{path.name}: its video track has no timing tables")
        durations = _runs(moov, found[b"stts"], signed=False)
        times = list(accumulate(durations, initial=0))[:-1]
        if b"ctts" in found:  # composition offsets: frames shown in another order
            offsets = _runs(moov, found[b"ctts"], signed=moov[found[b"ctts"]] == 1)
            times = [t + o for t, o in zip(times, offsets, strict=True)]
        shift, lead = _edit(moov, found[b"elst"]) if b"elst" in found else (0, 0)
        if lead:  # edit durations count in the movie's clock (mvhd), not the track's
            mvhd = next((at for box, at, _ in top if box == b"mvhd"), None)
            if mvhd is None:
                raise KinetixError(f"{path.name}: corrupt MP4 index (no movie header)")
            lead_s = lead / _timescale(moov, mvhd)
        return VideoTiming(
            timescale=_timescale(moov, found[b"mdhd"]),
            starts=sorted(t - shift for t in times),
            last=durations[-1] if durations else 0,
            total=sum(durations),
            lead=lead_s if lead else 0.0,
        )
    raise KinetixError(f"{path.name} has no video track", fix="pass a video file")


def check_grid(path: Path, frames: int, fps: Fraction, *, fix: str) -> VideoTiming:
    """Raise BrokenTiming unless ``path`` holds exactly ``frames`` frames, frame i shown at
    i / fps (to 1 tick of the file's clock: setts rounds each time once), the last one
    lasting one frame, and the whole track lasting frames / fps (± 1 frame)."""
    timing = video_timing(path)
    name, ticks, count = path.name, timing.timescale, len(timing.starts)
    num, den = fps.numerator, fps.denominator
    frame_ms = 1000 * den / num
    if count != frames:
        raise BrokenTiming(
            f"{name} has {count} frames, the edit declares {frames}",
            frame=min(count, frames),
            fix=fix,
        )
    if timing.lead:
        raise BrokenTiming(
            f"{name} shows nothing for its first {timing.lead:.3f} s (an empty edit)",
            frame=0,
            fix=fix,
        )
    # |start_i - i * den/num s| <= 1 tick, in integers: |start_i * num - i * den * ticks| <= num
    for i, start in enumerate(timing.starts):
        if abs(start * num - i * den * ticks) > num:
            step = 1000 * (start - timing.starts[i - 1]) / ticks if i else 0.0
            raise BrokenTiming(
                f"{name}: frame {i} plays at {start / ticks:.6f} s, not {i * den / num:.6f} s "
                f"({step:.3f} ms after the frame before it; one frame is {frame_ms:.3f} ms)",
                frame=i,
                fix=fix,
            )
    if abs(timing.last * num - den * ticks) > num:
        raise BrokenTiming(
            f"{name}: its last frame ({count - 1}) lasts {1000 * timing.last / ticks:.3f} ms, "
            f"not one frame ({frame_ms:.3f} ms)",
            frame=count - 1,
            fix=fix,
        )
    if abs(timing.total * num - frames * den * ticks) > den * ticks:
        raise BrokenTiming(
            f"{name} lasts {timing.total / ticks:.6f} s, its {frames} frames last "
            f"{frames * den / num:.6f} s",
            frame=count - 1,
            fix=fix,
        )
    return timing
