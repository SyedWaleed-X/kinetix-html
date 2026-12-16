"""`start`: one call that turns a lazy sentence into everything an agent needs to begin.

An editing agent used to read ~30K characters of rules before its first call and ~60K more on
demand (17 of 33 turns in one measured run), then invent the same film as the last agent. This
reply is the whole brief instead: how to find an idea, a hand of dealt cards (an agent left alone
returns the most likely film, so chance has to come from outside it), the card for this kind of
job, the SDK by example and the loop. The words live in `brief/*.md`, never in this file.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from pathlib import Path

from kinetix import media, vendor
from kinetix.errors import KinetixError

BRIEF = Path(__file__).parent / "brief"
VIDEO = frozenset({".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".ogv"})
AUDIO = frozenset({".mp3", ".wav", ".flac", ".m4a", ".ogg", ".opus", ".aac"})
PHOTO = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"})
LISTED = 24  # files named in the reply; the rest are counted

# What to do with a recording is in the ask's words ("lyric video" over a folder of clips is a lyric
# video); with none, they are just words (a dentist who promises "not to lecture you").
WORDS: tuple[tuple[str, str], ...] = (
    ("lyric", r"lyrics?|karaoke|sing[- ]?along"),
    ("talk", r"podcast|interview|talking|speech|vlog|testimonial|lecture|keynote"),
)


@dataclass(frozen=True, slots=True)
class Start:
    edit: str  # the edit's folder, made if missing; write edit.html there
    brief: str


def _part(name: str) -> str:
    return (BRIEF / f"{name}.md").read_text(encoding="utf-8").rstrip()


def _deck(name: str) -> list[str]:
    return [line[2:] for line in _part(name).splitlines() if line.startswith("- ")]


def route(ask: str, files: list[Path]) -> str:
    """Which card this job gets: its words first, then what is in the folder."""
    kinds = {path.suffix.lower() for path in files}
    for name, pattern in WORDS if kinds & (VIDEO | AUDIO) else ():
        if re.search(rf"\b(?:{pattern})\b", ask, re.IGNORECASE):
            return name
    if kinds & VIDEO:
        return "footage"
    return "photos" if kinds & PHOTO else "nothing"


def _library() -> str:
    """Every typeface by name: an agent guessed one that was not there and got Times."""
    families = dict.fromkeys(font.family for font in vendor.load_manifest().fonts)
    return f"The library, by exact name (CSS and `ctx.font` alike): {', '.join(families)}."


def _faces(rng: random.Random) -> list[str]:
    """Two display faces and what they are for. Dealt, because a recommended pairing becomes
    every film's pairing (8 of 10 edits came out in the one the docs named)."""
    named = {font.family: font.role for font in vendor.present_fonts() if font.role}
    chosen = rng.sample(sorted(named), min(3, len(named)))
    return [f'"{family}" ({named[family]})' for family in chosen]


def deal(rng: random.Random) -> str:
    """The hand: lenses for the idea, forms for the look, faces for the type."""
    rows = [
        "## Dealt to you (chance, so your film is not the last agent's; play a card or beat it)",
        *(f"- Lens. {card}" for card in rng.sample(_deck("lenses"), 4)),
        *(f"- Form: {card}" for card in rng.sample(_deck("forms"), 3)),
    ]
    if faces := _faces(rng):
        rows.append(f"- Faces: {'; '.join(faces)}. Keep one only if the subject would choose it.")
    return "\n".join(rows)


def _described(path: Path, root: Path) -> str:
    """One line per file: an agent plans from shapes and lengths before it looks."""
    name = path.relative_to(root).as_posix()
    if path.suffix.lower() not in VIDEO | AUDIO:
        return name
    try:
        info = media.probe(path)
    except KinetixError:
        return f"{name} (unreadable)"
    shape = f" {info.video.width}x{info.video.height}" if info.video else ""
    return f"{name} ({info.duration_s:.1f} s{shape})"


def _material(root: Path, files: list[Path]) -> str:
    if not files:
        return "## Your material\nNone was given: find, draw or build it."
    listed = "; ".join(_described(path, root) for path in files[:LISTED])
    more = f"; and {len(files) - LISTED} more" if len(files) > LISTED else ""
    return f"## Your material ({len(files)} files in {root.as_posix()}; read-only)\n{listed}{more}"


def start(ask: str, edit: str, media_folder: str = "") -> Start:
    """BEGIN EVERY VIDEO HERE. ask = the person's words as they said them, edit = the folder to
    make it in, media_folder = their clips, photos or song, if any. Returns the whole brief: how
    to find the idea, cards dealt by chance, the card for this kind of film, the SDK by example
    and the loop. It replaces reading the docs. ~50 ms.
    """
    if not ask.strip():
        raise KinetixError(
            "ask is empty", fix='kinetix start "<what they asked for>" <edit folder>'
        )
    root = Path(media_folder) if media_folder else None
    if root and not root.is_dir():
        raise KinetixError(f"no folder at {media_folder}", fix="pass the folder holding the media")
    known = VIDEO | AUDIO | PHOTO
    files = sorted(p for p in root.rglob("*") if p.suffix.lower() in known) if root else []
    folder = Path(edit)
    folder.mkdir(parents=True, exist_ok=True)
    kind = route(ask, files)
    parts = [
        _part("mind"),
        deal(random.SystemRandom()),
        _material(root, files) if root else _material(folder, []),
        _part(f"route_{kind}"),
        _part("sdk"),
        _library(),
        _part("world"),
        _part("sound"),
        _part("loop"),
    ]
    return Start(
        edit=str(folder.resolve()), brief=f"# The ask: {ask.strip()}\n" + "\n\n".join(parts)
    )
