"""Words on the Studio's timeline: faster-whisper over any source of an edit (its music, one
of its clips, or its last export), placed in EDIT seconds, kept in `.kinetix/words.json`, and
written out as SRT / JSON / TXT wherever the person wants it (ADR-089).

Transcription is `ears.transcribe` (CTranslate2 faster-whisper, GPU first), cached by the
file's content, so a second click or another edit over the same file is free.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path

from kinetix import cache, director, ears, lyrics, media
from kinetix.errors import KinetixError
from kinetix.timeline import Json

GRID = Fraction(100)  # word times on a 10 ms grid: finer than any frame rate we edit at
WORDS_FILE = Path(".kinetix") / "words.json"
FORMATS = ("srt", "json", "txt")
WORDS_VERSION = 1


@dataclass(frozen=True, slots=True)
class Spoken:
    t0: float  # edit seconds
    t1: float
    w: str


LYRICS = "lyrics"  # the engine name of kinetix.lyrics: vocals separated, Qwen3-ASR, aligned
ENGINES = (LYRICS, "small", "medium", "large-v3-turbo")  # whisper sizes after the first


def _heard(src: Path, model_name: str) -> list[tuple[float, float, str]]:
    """(start s, end s, word) in the file's own seconds, once per file content. `lyrics`:
    songs (ADR-092: whisper heard "Thank you." on a loud phonk mix); a whisper size: speech."""
    if model_name == LYRICS:
        return lyrics.transcribe(src).words
    if model_name not in ENGINES:
        raise KinetixError(f"no engine {model_name!r}", fix=f"one of {', '.join(ENGINES)}")
    info = media.probe(src)
    key = cache.key_of("studio-words", WORDS_VERSION, info.sha256, model_name)
    out = cache.entry("analysis", key, ".words.json")
    if out.is_file():
        return [
            (float(a), float(b), str(w)) for a, b, w in json.loads(out.read_text(encoding="utf-8"))
        ]
    said = ears.transcribe(src, GRID, model_name=model_name)
    found = [(w.start_frame / 100, w.end_frame / 100, w.text.strip()) for w in said.words]
    with cache.atomic_output(out) as tmp:
        tmp.write_text(json.dumps(found), encoding="utf-8")
    return found


def sources(folder: Path, doc: Json) -> list[str]:
    """What can be transcribed: "music", "clip:<name>" per clip, "export" if out.mp4 exists."""
    found = ["music"] if doc.get("music") else []
    found += [f"clip:{name}" for name in (doc.get("clips") or {})]
    return found + (["export"] if (folder / "out.mp4").is_file() else [])


def transcribe(folder: Path, doc: Json, source: str, model_name: str = LYRICS) -> list[Spoken]:
    """Words of `source` (see `sources`) on the edit's clock. Music: shifted by the edit's
    `musicFrom` (bespoke engines; drafts start the music at 0). A clip: every word inside
    a stretch some cut plays, placed through that cut (its speed curve averaged over the cut:
    a ramp moves words by a few frames at most). Export: as heard."""
    if source == "export":
        return [Spoken(a, b, w) for a, b, w in _heard(folder / "out.mp4", model_name)]
    if source == "music":
        music = doc.get("music")
        if not isinstance(music, str) or not music:
            raise KinetixError("this edit names no music", fix='set "music" in timeline.json')
        shift = float(doc.get("musicFrom", 0) or 0)
        heard = _heard((folder / music).resolve(), model_name)
        placed = [Spoken(round(a - shift, 2), round(b - shift, 2), w) for a, b, w in heard]
        return sorted((s for s in placed if s.t1 > 0), key=lambda s: s.t0)
    name = source.removeprefix("clip:")
    entry = (doc.get("clips") or {}).get(name)
    if not source.startswith("clip:") or not entry:
        raise KinetixError(f"no source {source!r}", fix=f"one of {', '.join(sources(folder, doc))}")
    heard = _heard((folder / entry[0]).resolve(), model_name)
    frames = int(doc["frames"])
    cuts = sorted((c for c in doc["cuts"] if isinstance(c, dict)), key=lambda c: c["at"])
    out: list[Spoken] = []
    for k, cut in enumerate(cuts):
        if cut.get("clip") != name:
            continue
        at = float(cut["at"])
        end = float(cuts[k + 1]["at"]) if k + 1 < len(cuts) else frames / 60
        speed = cut.get("speed") or [[0, 1.0, "linear"]]
        stops = tuple(
            (int(s[0]), float(s[1]), str(s[2]) if len(s) > 2 else "linear") for s in speed
        )
        src0 = float(cut.get("src", 0))
        used = director.consumed_s(stops, round((end - at) * 60))
        rate = used / max(end - at, 1e-6)  # source seconds per edit second
        for a, b, w in heard:
            if src0 <= a < src0 + used:
                out.append(
                    Spoken(round(at + (a - src0) / rate, 2), round(at + (b - src0) / rate, 2), w)
                )
    return sorted(out, key=lambda s: s.t0)


def source_file(folder: Path, doc: Json, source: str) -> Path:
    """The file behind a source name (see `sources`)."""
    if source == "export":
        return folder / "out.mp4"
    if source == "music" and isinstance(doc.get("music"), str):
        return (folder / doc["music"]).resolve()
    entry = (doc.get("clips") or {}).get(source.removeprefix("clip:"))
    if not source.startswith("clip:") or not entry:
        raise KinetixError(f"no source {source!r}", fix=f"one of {', '.join(sources(folder, doc))}")
    return (folder / entry[0]).resolve()


def export_vocals(folder: Path, doc: Json, source: str, target: str, name: str) -> Path:
    """The source's isolated vocals (BS-RoFormer, cached) as a WAV in `target`: the editor as
    a vocal remover. ~14 s per minute the first time, a file copy after."""
    stem, _ = lyrics.separate(source_file(folder, doc, source))
    out = Path(target).expanduser()
    if not out.is_absolute():
        raise KinetixError(f"{target!r} is not a full folder path", fix="e.g. C:/Users/me/Music")
    out.mkdir(parents=True, exist_ok=True)
    safe = "".join(ch for ch in name if ch.isalnum() or ch in "-_ ").strip() or "vocals"
    path = out / f"{safe}.wav"
    shutil.copyfile(stem, path)
    return path


def save(folder: Path, source: str, spoken: list[Spoken]) -> Path:
    path = folder / WORDS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"source": source, "words": [asdict(s) for s in spoken]}
    path.write_text(json.dumps(body, separators=(",", ":")), encoding="utf-8")
    return path


def load(folder: Path) -> dict:
    path = folder / WORDS_FILE
    if not path.is_file():
        return {"source": "", "words": []}
    return json.loads(path.read_text(encoding="utf-8"))


def _stamp(t: float) -> str:
    ms = max(0, round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def lines(spoken: list[Spoken], max_chars: int = 32, gap_s: float = 0.6) -> list[list[Spoken]]:
    """Words grouped into subtitle lines: a new line past max_chars or after a pause."""
    out: list[list[Spoken]] = []
    for s in spoken:
        line = out[-1] if out else None
        if (
            line
            and len(" ".join(x.w for x in line)) + 1 + len(s.w) <= max_chars
            and s.t0 - line[-1].t1 < gap_s
        ):
            line.append(s)
        else:
            out.append([s])
    return out


def export(spoken: list[Spoken], fmt: str, folder: str, name: str) -> Path:
    """Write the words as `fmt` into `folder` (created if missing) as `<name>.<fmt>`."""
    if fmt not in FORMATS:
        raise KinetixError(f"no format {fmt!r}", fix=f"one of {', '.join(FORMATS)}")
    target = Path(folder).expanduser()
    if not target.is_absolute():
        raise KinetixError(f"{folder!r} is not a full folder path", fix="e.g. C:/Users/me/Videos")
    target.mkdir(parents=True, exist_ok=True)
    stem = "".join(ch for ch in name if ch.isalnum() or ch in "-_ ").strip() or "words"
    path = target / f"{stem}.{fmt}"
    if fmt == "json":
        text = json.dumps([asdict(s) for s in spoken], indent=1)
    elif fmt == "txt":
        text = "\n".join(" ".join(s.w for s in line) for line in lines(spoken)) + "\n"
    else:
        blocks = []
        for n, line in enumerate(lines(spoken), 1):
            said = " ".join(s.w for s in line)
            blocks.append(f"{n}\n{_stamp(line[0].t0)} --> {_stamp(line[-1].t1)}\n{said}\n\n")
        text = "".join(blocks)
    path.write_text(text, encoding="utf-8")
    return path
