"""Studio Home (ADR-080): `kinetix studio` with no edit, or a double-click on KinetixStudio.

One local page lists the edits under a folder (examples included) and the ones made here,
browses to a clips folder, drafts it (16:9 or 9:16, an optional style clip), opens any edit
in the Studio and exports it. No new capability: every button calls the same `api`
function an agent calls (draft, export, fetch), so the Home is a door, not a second engine.
The pure parts (scanning, browsing, the starter pack's picks) are plain functions; `hosted`
serves the page and starts one Studio server per edit opened from it.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Generator
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import quote

import cv2

from kinetix import (
    api,
    cache,
    director,
    fetch,
    inventory,
    media,
    paths,
    project,
    sheet,
    studio,
    timeline,
)
from kinetix import draft as draft_pass
from kinetix.errors import KinetixError
from kinetix.serve import CSP_SCRIPTS, LocalServer, Route, serve

HOME_PAGE = Path(__file__).parent / "runtime" / "home.html"
RECENT_FILE = "home.json"  # in the cache: edits drafted or opened here, newest first
RECENT_MAX = 12
SCAN_DEPTH = 4  # root/bench/media/d2/flag is 4 deep: the deepest edit a repo checkout keeps
SCAN_MAX = 60  # cards on one page; a folder of hundreds of edits is not a home screen
BROWSE_MAX = 300  # sub-folders listed per folder
# Never descended into: tooling, caches and derived media hold no edits, and walking a
# .venv or node_modules costs seconds for nothing.
SKIP = frozenset(
    {".git", ".venv", "node_modules", "vendor", "models", "src", "tests", "assets", "__pycache__"}
)
POSTER_WIDTH = 480
STARTER_CLIPS = 4  # enough shots for a draft to cut between; each a few seconds of b-roll
STARTER_SHOT_S = (2.0, 40.0)  # shorter is a flash, longer a whole film to download
STARTER_MUSIC_S = (45.0, 240.0)  # a draft runs as long as its music


@dataclass(frozen=True, slots=True)
class Card:
    name: str
    folder: str
    studio: bool  # has timeline.json: opens in the Studio (else the plain player)
    out: bool  # has out.mp4
    aspect: str  # "16:9", "9:16" or "" (hand-written edits declare their own size)
    seconds: float
    modified: float  # epoch seconds, newest first
    group: str  # "recent" (drafted or opened here), "example", "draft", "code": the page's sections


def card(folder: Path, root: Path, recent_here: bool = False) -> Card:
    data = folder / timeline.DATA_FILE
    aspect, seconds = "", 0.0
    if data.is_file():
        try:
            doc, _ = timeline.read(data)
            width, height = doc.get("size", [0, 0])
            aspect = "9:16" if height > width else "16:9"
            seconds = round(int(doc.get("frames", 0)) / director.EDIT_FPS, 1)
        except (KinetixError, ValueError, TypeError):
            aspect = ""  # a hand-broken timeline still lists; the Studio will say what is wrong
    edit = folder / project.EDIT_FILE
    out = folder / "out.mp4"
    stamp = max(edit.stat().st_mtime, out.stat().st_mtime if out.is_file() else 0.0)
    try:
        example = folder.resolve().relative_to(root.resolve()).parts[:1] == ("examples",)
    except ValueError:
        example = False
    group = (
        "recent" if recent_here else "example" if example else "draft" if data.is_file() else "code"
    )
    return Card(folder.name, str(folder.resolve()), data.is_file(), out.is_file(), aspect,
                seconds, round(stamp, 1), group)  # fmt: skip


def scan(root: Path) -> list[Path]:
    """Folders holding an edit.html under `root`, breadth first, at most SCAN_DEPTH deep."""
    found: list[Path] = []
    level = [root]
    for _ in range(SCAN_DEPTH + 1):
        below: list[Path] = []
        for folder in level:
            if (folder / project.EDIT_FILE).is_file():
                found.append(folder)
                continue  # an edit's own sub-folders (clips, renders) hold no other edits
            try:
                below += [
                    p for p in sorted(folder.iterdir())
                    if p.is_dir() and p.name not in SKIP and not p.name.startswith(".")
                ]  # fmt: skip
            except OSError:
                continue  # unreadable folder (permissions): skipped, the rest still lists
        if len(found) >= SCAN_MAX:
            break
        level = below
    return found[:SCAN_MAX]


def recent_path() -> Path:
    return paths.cache_dir() / RECENT_FILE  # with the cache: per checkout, never committed


def recent() -> list[str]:
    try:
        stored = json.loads(recent_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return [str(p) for p in stored if isinstance(p, str)] if isinstance(stored, list) else []


def remember(folder: Path) -> None:
    entries = [str(folder.resolve())] + [p for p in recent() if p != str(folder.resolve())]
    target = recent_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(entries[:RECENT_MAX]), encoding="utf-8")


def cards(root: Path) -> list[Card]:
    """Edits made or opened here (most recent first), then the ones under root (newest
    first), each folder once."""
    mine = [Path(p) for p in recent() if (Path(p) / project.EDIT_FILE).is_file()]
    seen = {str(f.resolve()).lower() for f in mine}
    found = [f for f in scan(root) if str(f.resolve()).lower() not in seen]
    listed = sorted((card(f, root) for f in found), key=lambda c: -c.modified)
    return [card(f, root, recent_here=True) for f in mine] + listed


@dataclass(frozen=True, slots=True)
class Folder:
    name: str
    path: str
    videos: int  # media files in it and two levels down
    audios: int


@dataclass(frozen=True, slots=True)
class Listing:
    path: str
    parent: str  # "" at a drive or filesystem root
    videos: int
    audios: int
    dirs: list[Folder]
    files: list[str]  # video files in it, full paths: the style clip is picked from these


def browse(path: str, root: Path) -> Listing:
    """One folder for the picker: its sub-folders with their media counts, and its own."""
    folder = Path(path).expanduser() if path else root
    if not folder.is_dir():
        raise KinetixError(f"no folder at {folder}", fix="type or paste a folder path")
    folder = folder.resolve()

    def counts(where: Path) -> tuple[int, int]:
        # Two levels: a folder whose clips sit in a sub-folder (a fetched starter pack's
        # assets/<provider>/) drafts fine, and "0 videos" there sent people elsewhere.
        names: list[str] = []
        level = [where]
        for _ in range(3):
            below = []
            for folder in level:
                try:
                    entries = list(folder.iterdir())
                except OSError:
                    continue
                names += [p.suffix.lower() for p in entries if p.is_file()]
                below += [p for p in entries if p.is_dir() and not p.name.startswith(".")]
            level = below[:BROWSE_MAX]
        return (sum(s in inventory.VIDEO_SUFFIXES for s in names),
                sum(s in inventory.AUDIO_SUFFIXES for s in names))  # fmt: skip

    try:
        subs = sorted(
            (p for p in folder.iterdir() if p.is_dir() and not p.name.startswith(".")),
            key=lambda p: p.name.lower(),
        )[:BROWSE_MAX]
    except OSError as exc:
        raise KinetixError(f"cannot read {folder}: {exc}", fix="pick another folder") from exc
    videos, audios = counts(folder)
    files = sorted(p.name for p in folder.iterdir() if p.suffix.lower() in inventory.VIDEO_SUFFIXES)
    return Listing(
        path=str(folder),
        parent=str(folder.parent) if folder.parent != folder else "",
        videos=videos,
        audios=audios,
        dirs=[Folder(p.name, str(p), *counts(p)) for p in subs],
        files=[str(folder / f) for f in files[:BROWSE_MAX]],
    )


def poster(folder: Path) -> Route | None:
    """A still from the edit's out.mp4 (a third of the way in), cached by the file's state."""
    out = folder / "out.mp4"
    if not out.is_file():
        return None
    stat = out.stat()
    entry = cache.entry("home", cache.key_of("poster", str(out), stat.st_size, stat.st_mtime_ns),
                        ".jpg")  # fmt: skip
    if not entry.is_file():
        # ffmpeg, not cv2.VideoCapture: OpenCV cannot open a non-ASCII path on Windows (F-36).
        video = media.probe(out).video
        if video is None:
            return None
        size = (video.width, video.height)
        small = sheet.seek_tiles(out, video.fps, size, [video.frames // 3], POSTER_WIDTH)[0]
        with cache.atomic_output(entry) as tmp:
            tmp.write_bytes(cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 82])[1])
    return entry.read_bytes(), "image/jpeg"


def starter_picks(videos: list[fetch.Hit], music: list[fetch.Hit]) -> list[fetch.Hit]:
    """The starter pack: a few short shots and one music bed long enough to cut to."""
    low, high = STARTER_SHOT_S
    shots: list[fetch.Hit] = []
    for hit in videos:
        # Commons often holds one clip twice ("... - labels" / "... - nolabels"): one each.
        stem = hit.title[:24].lower()
        if low <= hit.seconds <= high and all(s.title[:24].lower() != stem for s in shots):
            shots.append(hit)
    shots = shots[:STARTER_CLIPS]
    low, high = STARTER_MUSIC_S
    bed = [h for h in music if low <= h.seconds <= high][:1]
    if not shots or not bed:
        raise KinetixError(
            "the free libraries returned too little for a starter pack",
            fix="try other words, or fetch clips yourself: uv run kinetix fetch <folder> ...",
        )
    return shots + bed


def starter(folder: str, words: str) -> dict[str, object]:
    """Free (CC0 / public domain) clips + a music bed into `folder`, ready to draft. The same
    `fetch` an agent calls: Wikimedia Commons video, Commons audio (march, a steady beat)."""
    target = Path(folder).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    videos = fetch.search(words, "video", "wikimedia", STARTER_SHOT_S[1]).hits
    music = fetch.search("march", "audio", "wikimedia", STARTER_MUSIC_S[1]).hits
    got = [api.fetch(str(target), id=h.id) for h in starter_picks(videos, music)]
    return {"folder": str(target.resolve()), "files": [g.path for g in got]}


Post = Callable[[dict[str, object]], dict[str, object]]


def _body(raw: bytes) -> dict[str, object]:
    try:
        value = json.loads(raw or b"{}")
    except json.JSONDecodeError as exc:
        raise KinetixError(f"home request is not JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise KinetixError("home request must be a JSON object")
    return value


def _json(value: object) -> Route:
    return json.dumps(value, separators=(",", ":")).encode("utf-8"), "application/json"


def _edit_folder(request: dict[str, object]) -> Path:
    folder = Path(str(request.get("edit", "")))
    if not (folder / project.EDIT_FILE).is_file():
        raise KinetixError(f"no edit at {folder}", fix="pick an edit from the list")
    return folder.resolve()


# The Home page's policy (ADR-111): its own scripts by hash, its own server for data and pictures.
HOME_CSP = (
    f"default-src 'none'; script-src 'self' {CSP_SCRIPTS}; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self'; media-src 'self'; object-src 'none'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


@contextmanager
def hosted(root: Path) -> Generator[LocalServer]:
    """Serve the Home. Each edit opened from it gets its own Studio (or player) server,
    kept until the Home stops: reopening an edit returns the same URL."""
    root = root.resolve()
    home_origin = ""  # set once the Home's own server is up: the Studio links back to it
    open_edits: dict[Path, LocalServer] = {}
    lock = threading.Lock()  # page clicks arrive on server threads

    with ExitStack() as stack:

        def server_for(folder: Path) -> LocalServer:
            with lock:
                if folder not in open_edits:
                    source = project.locate(folder)
                    host = (
                        studio.hosted(source)
                        if (folder / timeline.DATA_FILE).is_file()
                        else project.hosted(source)
                    )
                    open_edits[folder] = stack.enter_context(host)
                return open_edits[folder]

        def page_of(folder: Path) -> str:
            server = server_for(folder)
            if (folder / timeline.DATA_FILE).is_file():
                return server.url(f"__kinetix/studio?home={home_origin}")
            return project.page_url(server, folder / project.EDIT_FILE)

        def open_edit(request: dict[str, object]) -> dict[str, object]:
            folder = _edit_folder(request)
            remember(folder)
            return {"url": page_of(folder)}

        def draft(request: dict[str, object]) -> dict[str, object]:
            clips = str(request.get("clips", "")).strip()
            if not clips or not Path(clips).is_dir():
                raise KinetixError(f"no clips folder at {clips!r}", fix="browse to a folder")
            takes = int(str(request.get("takes", 1) or 1))
            done = api.draft(
                clips,
                out=str(request.get("out", "") or ""),
                title=str(request.get("title", "") or ""),
                seconds=float(str(request.get("seconds", 0) or 0)),
                aspect=str(request.get("aspect", "16:9")),
                style=str(request.get("style", "") or ""),
                takes=takes,
            )
            folder = Path(done.path).parent
            answer: dict[str, object] = {
                "edit": str(folder), "cuts": done.cuts, "duration_s": done.duration_s,
                "seconds": done.seconds, "notes": done.notes[:3], "url": page_of(folder),
            }  # fmt: skip
            if done.takes:
                base = Path(done.compare).parent  # takes live in <base>/A, <base>/B, ...
                rows = []
                for (letter, name, _), line in zip(draft_pass.TAKES, done.takes, strict=False):
                    remember(base / letter)
                    about = " ".join(line.split(" ")[-5:])  # "41 cuts, median 0.75 s"
                    rows.append({"label": f"{letter} {name}", "edit": str(base / letter),
                                 "about": about})  # fmt: skip
                answer["takes"] = rows
                answer["compare"] = f"/__kinetix/home/compare?folder={quote(str(base))}"
            else:
                remember(folder)
            return answer

        def export(request: dict[str, object]) -> dict[str, object]:
            folder = _edit_folder(request)
            done = api.export(str(folder))
            out = Path(done.path)
            opened = server_for(folder)
            files = opened.player or opened  # a Studio serves the edit's files on its player
            return {"path": str(out), "seconds": done.seconds, "frames": done.frames,
                    "url": files.url(out.name)}  # fmt: skip

        def start_pack(request: dict[str, object]) -> dict[str, object]:
            return starter(str(request.get("folder", "")), str(request.get("words", "")))

        def post(action: Post) -> Callable[[dict[str, str], bytes], Route]:
            return lambda _q, body: _json(action(_body(body)))

        def compare_route(query: dict[str, str]) -> Path:
            sheet = Path(query.get("folder", "")) / "compare.png"  # only this file name
            if not sheet.is_file():
                raise KinetixError("no compare.png there", fix="draft with takes=3")
            return sheet

        def poster_route(query: dict[str, str]) -> Route:
            got = poster(Path(query.get("edit", "")))
            if got is None:
                raise KinetixError("no out.mp4 yet", fix="export the edit")
            return got

        def page(_query: dict[str, str]) -> Route:
            return HOME_PAGE.read_bytes(), "text/html; charset=utf-8"

        server = stack.enter_context(
            serve(
                handlers={
                    "/": page,
                    "/__kinetix/home": page,
                    "/__kinetix/home/state": lambda _q: _json(
                        {
                            "root": str(root),
                            "edits": [asdict(c) for c in cards(root)],
                            "starter": str(root / "starter-clips"),
                        }
                    ),
                    "/__kinetix/home/browse": lambda q: _json(
                        asdict(browse(q.get("path", ""), root))
                    ),
                    "/__kinetix/home/poster": poster_route,
                    "/__kinetix/home/compare": compare_route,
                },
                posts={
                    "/__kinetix/home/open": post(open_edit),
                    "/__kinetix/home/draft": post(draft),
                    "/__kinetix/home/export": post(export),
                    "/__kinetix/home/starter": post(start_pack),
                },
                csp=HOME_CSP,
            )
        )
        home_origin = server.origin
        yield server
