"""Stock media (C3): search Pexels, Pixabay, Freesound, Openverse, Wikimedia Commons and the
Internet Archive, download into a folder's assets/, credit every file. Provider facts and rules
live in resources.md (checked 2026-11-22). The last three need no key: video, photos and
sounds work out of the box; a key only upgrades to Pexels/Pixabay/Freesound.

Two calls an agent makes: `search` (<= 12 hits, cached 24 h by query: Pixabay requires it and
it keeps agents from spending quota on repeats) and `download` (by a hit's id, cached by
content forever, copied into `<folder>/assets/<provider>/`, a line appended to CREDITS.txt).
Keys come from the environment only and never reach a cache file, an error or a reply.
Every network byte goes through `request` and `save`, which the tests replace with
recorded responses: no test touches the network.
"""

from __future__ import annotations

import html
import http.client
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from itertools import zip_longest
from pathlib import Path

import numpy as np

from kinetix import PROJECT_URL, cache, hear, sfx
from kinetix.errors import KinetixError

FETCH_VERSION = 4  # part of every fetch cache key: bump when a hit's fields or renditions change
KINDS = ("video", "image", "audio")
RESULTS = 12  # resources.md: a search returns at most 12 hits (bounded replies)
SEARCH_TTL_S = 24 * 3600  # Pixabay: "requests must be cached for 24 hours"
TIMEOUT_S = 30
# Wikimedia's robot policy wants a contact URL: without one, 7 of 12 back-to-back downloads
# from upload.wikimedia.org were 429; with it, 12 of 12 were 200 (measured 2026-11-22).
# No "python-urllib" token: StockSnap's CDN answers 403 to any agent naming it (every one of 3
# picks in a cold run; the same agent without it: 200, measured 2026-12-14).
USER_AGENT = f"KinetixHTML/0.1 (open-source local video editor; {PROJECT_URL})"
CREDITS = "CREDITS.txt"
# Asking for more than we return leaves room for the licence and length filters below.
ASK = {
    "pexels": 40,
    "pixabay": 40,
    "freesound": 30,
    "openverse": 20,
    "wikimedia": 20,
    "archive": 30,
}


@dataclass(frozen=True, slots=True)
class Provider:
    name: str
    kinds: tuple[str, ...]
    env: str  # the key's environment variable
    key_page: str  # where a person gets a free key
    needs_key: bool


PROVIDERS = {
    p.name: p
    for p in (
        Provider(
            "pexels", ("video", "image"), "KINETIX_PEXELS_KEY", "https://www.pexels.com/api/", True
        ),
        Provider(
            "pixabay",
            ("video", "image"),
            "KINETIX_PIXABAY_KEY",
            "https://pixabay.com/api/docs/",
            True,
        ),
        Provider(
            "freesound",
            ("audio",),
            "KINETIX_FREESOUND_TOKEN",
            "https://freesound.org/apiv2/apply",
            True,
        ),
        # Anonymous works (20/min, 200/day, measured from its headers); a token raises it.
        Provider(
            "openverse",
            ("image", "audio"),
            "KINETIX_OPENVERSE_TOKEN",
            "https://api.openverse.org/v1/#tag/auth",
            False,
        ),
        # Keyless. CC0 / public domain only (structured-data licence statements, then checked
        # again on each file's own licence fields). Videos are WebM/Ogg: ingest proxies them.
        Provider("wikimedia", KINDS, "", "https://api.wikimedia.org/", False),
        # Keyless. Public-domain movies (CC0, PDM, the retired CC PD dedication) with an mp4.
        Provider("archive", ("video",), "", "https://archive.org/advancedsearch.php", False),
    )
}
# Which provider answers a kind when the caller names none: the first with a key set, then
# the first that needs none. Openverse's Freesound mirror gives CC0 effects with no key at all;
# Commons' videos are short shots (b-roll), the Archive's are mostly whole films: Commons first.
ORDER = {
    "video": ("pexels", "pixabay", "wikimedia", "archive"),
    "image": ("pexels", "pixabay", "openverse", "wikimedia"),
    "audio": ("freesound", "openverse", "wikimedia"),
}


@dataclass(frozen=True, slots=True)
class Hit:
    """One search result with everything a download and its credit line need."""

    id: str  # "<provider>:<kind>/<native id>": what `download` takes
    title: str
    author: str
    licence: str  # "pexels", "pixabay", "cc0", "pdm", "by" (CC BY: only with attribution=True)
    seconds: float  # 0 for images
    width: int
    height: int
    url: str  # the rendition we download (never hotlinked into an edit)
    page: str  # the provider's page for this item: the credit's link
    ext: str
    via: str = ""  # where an aggregator (Openverse) found it: "freesound", "flickr"
    thumb: str = ""  # a small preview (<= ~640 px) for the search's contact sheet


@dataclass(frozen=True, slots=True)
class Reply:
    status: int
    headers: dict[str, str]
    body: bytes


def request(url: str, headers: dict[str, str]) -> Reply:
    """The one HTTP GET for API calls. An HTTP error is a Reply (callers read 429 vs 401)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as response:  # noqa: S310
            return Reply(
                response.status,
                {k.lower(): v for k, v in response.headers.items()},
                response.read(),
            )
    except urllib.error.HTTPError as error:
        return Reply(error.code, {k.lower(): v for k, v in error.headers.items()}, error.read())
    except urllib.error.URLError as error:
        raise KinetixError(
            f"cannot reach {urllib.parse.urlsplit(url).netloc}: {error.reason}",
            fix="check the network; sfx:<kind> names synthesise effects offline",
        ) from error


def save(url: str, dest: Path) -> int:
    """Stream one file to `dest` (videos are tens of MB: never held in memory). Bytes written."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as response, dest.open("wb") as out:  # noqa: S310
            shutil.copyfileobj(response, out, 1 << 20)
            promised = response.headers.get("Content-Length")
        # A connection cut mid-body ends the copy early with no error: the half file was
        # cached as good (F-45). The server said how long it is: hold it to that.
        got = dest.stat().st_size
        if promised is not None and promised.isdigit() and got != int(promised):
            raise KinetixError(
                f"download cut short: {got} of {promised} bytes from "
                f"{urllib.parse.urlsplit(url).netloc}",
                fix="download the same id again",
            )
    except http.client.IncompleteRead as error:
        raise KinetixError(
            f"download cut short after {len(error.partial)} bytes", fix="download the same id again"
        ) from error
    except urllib.error.HTTPError as error:
        # upload.wikimedia.org answered 429 to a first download right after a search burst
        # (live, 2026-11-22): a rate limit is waited out, not fixed by a new link.
        fix = (
            "the host is rate limiting: wait a minute, then download the same id again"
            if error.code == 429
            else "this host refuses automated downloads: pick a hit from another source"
            if error.code == 403
            else "search again (provider links expire) and download the new id"
        )
        raise KinetixError(
            f"download failed: HTTP {error.code} from {urllib.parse.urlsplit(url).netloc}",
            fix=fix,
        ) from error
    except urllib.error.URLError as error:
        raise KinetixError(
            f"cannot reach {urllib.parse.urlsplit(url).netloc}: {error.reason}",
            fix="check the network",
        ) from error
    return dest.stat().st_size


def api_key(provider: Provider) -> str:
    value = os.environ.get(provider.env, "").strip()
    if provider.needs_key and not value:
        raise KinetixError(
            f"{provider.name} needs an API key in {provider.env}",
            fix=f"get a free key at {provider.key_page}, then set {provider.env}",
        )
    return value


def choose(kind: str, provider: str) -> tuple[Provider, str]:
    """The provider for this search and, when it was picked for the caller, why."""
    if kind not in KINDS:
        raise KinetixError(f"unknown kind {kind!r}", fix="kind is one of: " + ", ".join(KINDS))
    if provider:
        chosen = PROVIDERS.get(provider)
        if chosen is None or kind not in chosen.kinds:
            able = ", ".join(p for p in ORDER[kind])
            raise KinetixError(f"{provider!r} has no {kind}", fix=f"provider is one of: {able}")
        return chosen, ""
    names = ORDER[kind]
    for name in names:
        env = PROVIDERS[name].env
        if env and os.environ.get(env, "").strip():
            return PROVIDERS[name], ""
    # Every kind has a keyless provider (ORDER ends with them).
    free = [n for n in names if not PROVIDERS[n].needs_key]
    unset = ", ".join(PROVIDERS[n].env for n in names if PROVIDERS[n].needs_key)
    also = "".join(f"; also provider={n}" for n in free[1:])
    return PROVIDERS[free[0]], f"{free[0]} (no key needed{also}); {unset} not set"


def _quota(reply: Reply) -> str:
    """What is left of the provider's limit, from its own headers (names differ per provider)."""
    h = reply.headers
    if "x-ratelimit-remaining" in h:  # Pexels (monthly), Pixabay (per 60 s)
        return f"{h['x-ratelimit-remaining']}/{h.get('x-ratelimit-limit', '?')} requests left"
    burst = h.get("x-ratelimit-available-anon_burst")
    if burst is not None:  # Openverse anonymous: per minute and per day
        day = h.get("x-ratelimit-available-anon_sustained", "?")
        return f"{burst} this minute, {day} today"
    return ""


def _checked(provider: Provider, reply: Reply) -> object:
    if reply.status == 429:
        wait = reply.headers.get("retry-after") or reply.headers.get("x-ratelimit-reset", "")
        detail = reply.body[:200].decode("utf-8", "replace").strip()
        raise KinetixError(
            f"{provider.name} rate limit reached: {detail}" + (f" (reset {wait})" if wait else ""),
            fix="searches are cached 24 h: reuse a query, wait, or pass another provider",
        )
    if reply.status in (401, 403):
        raise KinetixError(
            f"{provider.name} refused the key in {provider.env} (HTTP {reply.status})",
            fix=f"check the key at {provider.key_page}",
        )
    if reply.status >= 500:  # Openverse answered 504 to a live image search while testing
        raise KinetixError(
            f"{provider.name} is having trouble (HTTP {reply.status})",
            fix="try again in a minute; nothing was cached",
        )
    if reply.status != 200:
        detail = reply.body[:200].decode("utf-8", "replace").strip()
        raise KinetixError(
            f"{provider.name} answered HTTP {reply.status}: {detail}", fix="try another query"
        )
    try:
        return json.loads(reply.body)
    except json.JSONDecodeError as error:
        raise KinetixError(
            f"{provider.name} sent something that is not JSON", fix="try again later"
        ) from error


# CC BY (any version; never NC, ND or SA): free for commercial use with a credit line. Opt-in
# (attribution=True): Blender's open movies and most good Commons photography are CC BY, and
# the default CC0/PD pool returned 480p films and 1024 px photos (cold runs, 2026-12-14).
WIKI_BY = "Q20007257|Q14947546|Q19125117"  # P275 = CC BY 4.0 | 3.0 | 2.0


def search_url(
    provider: Provider, kind: str, text: str, seconds: float, key: str, attribution: bool = False
) -> tuple[str, dict[str, str]]:
    """URL and headers of one search. Keys travel in headers where the provider allows it."""
    q = urllib.parse.quote_plus
    n = ASK[provider.name]
    if provider.name == "pexels":
        base = (
            "https://api.pexels.com/v1/videos/search"
            if kind == "video"
            else "https://api.pexels.com/v1/search"
        )
        return f"{base}?query={q(text)}&per_page={n}", {"Authorization": key}
    if provider.name == "pixabay":  # the key can only be a query parameter here
        base = "https://pixabay.com/api/videos/" if kind == "video" else "https://pixabay.com/api/"
        extra = "" if kind == "video" else "&image_type=photo"
        return f"{base}?key={q(key)}&q={q(text[:100])}&per_page={n}&safesearch=true{extra}", {}
    if provider.name == "freesound":
        fields = "id,name,username,license,duration,previews,url"
        # Licence first: CC0 only (no attribution owed); the field table names this value.
        filt = 'license:"Creative Commons 0"' + (f" duration:[0 TO {seconds:g}]" if seconds else "")
        url = (
            f"https://freesound.org/apiv2/search/?query={q(text)}&filter={q(filt)}"
            f"&fields={fields}&page_size={n}"
        )
        return url, {"Authorization": f"Token {key}"}
    if provider.name == "wikimedia":
        # Commons search through the Wikimedia API gateway: commons.wikimedia.org itself is
        # reset at TLS on some networks (measured here), api.wikimedia.org answers. Licence
        # first: only files whose structured data says CC0 (P275) or public domain (P6216).
        by = f"|P275={WIKI_BY.replace('|', '|P275=')}" if attribution else ""
        filt = f" filetype:{WIKI_FILETYPE[kind]} haswbstatement:P275=Q6938433|P6216=Q19652{by}"
        url = f"https://api.wikimedia.org/core/v1/commons/search/page?q={q(text[:200] + filt)}"
        return f"{url}&limit={n}", {}
    if provider.name == "archive":
        # No Lucene syntax from users. Full text matched council meetings for "city traffic";
        # title/subject matched street footage.
        words = re.sub(r"[^\w\s]", " ", text).strip() or "film"
        query = (
            f"(title:({words}) OR subject:({words})) AND mediatype:movies"
            + (
                # "/" escaped: unescaped, Lucene matched nothing (Sintel's CC BY item missed)
                " AND licenseurl:(*publicdomain* OR *licenses\\/by\\/*)"
                if attribution
                else " AND licenseurl:(*publicdomain*)"
            )
            + " AND format:(MPEG4 OR h.264)"
        )
        fields = "".join(
            f"&fl%5B%5D={f}" for f in ("identifier", "title", "creator", "licenseurl", "runtime")
        )
        url = f"https://archive.org/advancedsearch.php?q={q(query)}{fields}&rows={n}&output=json"
        return url, {}
    base = f"https://api.openverse.org/v1/{'audio' if kind == 'audio' else 'images'}/"
    licences = "cc0,pdm,by" if attribution else "cc0,pdm"
    url = f"{base}?q={q(text[:200])}&license={licences}&page_size={n}"
    return url, ({"Authorization": f"Bearer {key}"} if key else {})


def _ext(url: str, fallback: str) -> str:
    suffix = Path(urllib.parse.urlsplit(url).path).suffix.lower().lstrip(".")
    return suffix if re.fullmatch(r"[a-z0-9]{2,4}", suffix) else fallback


def _pexels(kind: str, doc: dict) -> list[Hit]:
    if kind == "image":
        return [
            Hit(
                id=f"pexels:image/{p['id']}",
                title=p.get("alt") or f"Pexels photo {p['id']}",
                author=p.get("photographer", ""),
                licence="pexels",
                seconds=0.0,
                width=int(p["width"]),
                height=int(p["height"]),
                url=p["src"]["large2x"],
                page=p["url"],
                ext=_ext(p["src"]["large2x"], "jpg"),
                thumb=p["src"].get("medium", ""),
            )
            for p in doc.get("photos", [])
        ]
    hits = []
    for v in doc.get("videos", []):
        files = [
            f
            for f in v.get("video_files", [])
            if f.get("file_type") == "video/mp4" and f.get("width")
        ]
        if not files:
            continue
        # The largest mp4 whose short side is at most 1080: edits render from 1080p proxies,
        # and a 4K original costs 4x the download for pixels the proxy throws away.
        fit = [f for f in files if min(f["width"], f["height"]) <= 1080]
        best = (
            max(fit, key=lambda f: f["width"] * f["height"])
            if fit
            else min(files, key=lambda f: f["width"])
        )
        hits.append(
            Hit(
                id=f"pexels:video/{v['id']}",
                title=_slug_title(v.get("url", ""), f"Pexels video {v['id']}"),
                author=v.get("user", {}).get("name", ""),
                licence="pexels",
                seconds=float(v.get("duration") or 0),
                width=int(best["width"]),
                height=int(best["height"]),
                url=best["link"],
                page=v["url"],
                ext="mp4",
            )
        )
    return hits


def _slug_title(page: str, fallback: str) -> str:
    """Pexels videos have no title; the page URL carries one ("/video/surfer-at-dusk-123/")."""
    slug = urllib.parse.urlsplit(page).path.rstrip("/").rsplit("/", 1)[-1]
    words = re.sub(r"-?\d+$", "", slug).replace("-", " ").strip()
    return words.capitalize() if words else fallback


def _pixabay(kind: str, doc: dict) -> list[Hit]:
    hits = []
    for h in doc.get("hits", []):
        title = (
            ", ".join(t.strip() for t in str(h.get("tags", "")).split(",")[:3])
            or f"Pixabay {h['id']}"
        )
        if kind == "image":
            hits.append(
                Hit(
                    id=f"pixabay:image/{h['id']}",
                    title=title,
                    author=h.get("user", ""),
                    licence="pixabay",
                    seconds=0.0,
                    width=int(h.get("imageWidth", 0)),
                    height=int(h.get("imageHeight", 0)),
                    url=h["largeImageURL"],
                    page=h["pageURL"],
                    ext=_ext(h["largeImageURL"], "jpg"),
                    thumb=h.get("webformatURL", ""),
                )
            )
            continue
        # medium is usually 1920x1080 (1280x720 for older uploads); large is 4K or empty.
        rendition = next(
            (
                h["videos"][s]
                for s in ("medium", "small", "tiny")
                if h["videos"].get(s, {}).get("url")
            ),
            None,
        )
        if rendition is None:
            continue
        hits.append(
            Hit(
                id=f"pixabay:video/{h['id']}",
                title=title,
                author=h.get("user", ""),
                licence="pixabay",
                seconds=float(h.get("duration") or 0),
                width=int(rendition["width"]),
                height=int(rendition["height"]),
                url=rendition["url"],
                page=h["pageURL"],
                ext="mp4",
            )
        )
    return hits


def _freesound(doc: dict) -> list[Hit]:
    hits = []
    for s in doc.get("results", []):
        licence = str(s.get("license", ""))
        # Licence first: the filter asks for CC0, and anything else that comes back is refused.
        if "publicdomain/zero" not in licence and licence != "Creative Commons 0":
            continue
        preview = s.get("previews", {}).get("preview-hq-mp3")
        if not preview:
            continue
        hits.append(
            Hit(
                id=f"freesound:audio/{s['id']}",
                title=s.get("name", f"Freesound {s['id']}"),
                author=s.get("username", ""),
                licence="cc0",
                seconds=round(float(s.get("duration") or 0), 2),
                width=0,
                height=0,
                # The HQ preview (~128 kbps mp3) needs no OAuth2; originals do (resources.md).
                url=preview,
                page=s.get("url", f"https://freesound.org/s/{s['id']}/"),
                ext="mp3",
            )
        )
    return hits


# Openverse lists an image's ORIGINAL size, but some sources' `url` is a downscaled rendition:
# StockSnap ".../img-thumbs/960w/...", rawpixel ".../editor_1024/..." (a cold agent downloaded
# "5184x3456" hits as 1024x683 WebP, 2026-12-14). The rendition's width is in its URL.
RENDITION = re.compile(r"/(?:img-thumbs/(\d+)w|editor_(\d+))/")


def delivered_size(url: str, width: int, height: int) -> tuple[int, int]:
    """The size a hit's url really delivers: the listed one, or scaled to its rendition."""
    found = RENDITION.search(url)
    if not found or not width:
        return width, height
    shown = int(found.group(1) or found.group(2))
    if shown >= width:
        return width, height
    return shown, round(height * shown / width)


def _openverse(kind: str, doc: dict) -> list[Hit]:
    hits = []
    for r in doc.get("results", []):
        if r.get("license") not in ("cc0", "pdm", "by") or not r.get("url"):
            continue
        audio = kind == "audio"
        size = delivered_size(r["url"], int(r.get("width") or 0), int(r.get("height") or 0))
        hits.append(
            Hit(
                id=f"openverse:{kind}/{r['id']}",
                title=r.get("title") or f"Openverse {r['id']}",
                author=r.get("creator") or "",
                licence=str(r["license"]),
                # Openverse gives audio duration in milliseconds (a 3.155 s whoosh is 3155).
                seconds=round((r.get("duration") or 0) / 1000, 2) if audio else 0.0,
                width=size[0],
                height=size[1],
                url=r["url"],
                page=r.get("foreign_landing_url") or r["url"],
                via=str(r.get("source") or ""),
                ext=_ext(r["url"], r.get("filetype") or ("mp3" if audio else "jpg")),
                thumb="" if audio else str(r.get("thumbnail") or ""),
            )
        )
    return hits


WIKI_FILETYPE = {"video": "video", "image": "bitmap", "audio": "audio"}
WIKI_MEDIATYPE = {"video": "VIDEO", "image": "BITMAP", "audio": "AUDIO"}
WIKI_FIELDS = "url|size|mime|mediatype|extmetadata|derivatives"


def wikimedia_info_url(titles: list[str]) -> str:
    """File facts (renditions, licence, author) for a search's titles in one call. Wikipedia's
    API serves Commons files (the shared repository) with the same fields, and it answers
    where commons.wikimedia.org does not."""
    q = urllib.parse.quote
    return (
        "https://en.wikipedia.org/w/api.php?action=query&format=json&formatversion=2"
        f"&prop=videoinfo&viprop={q(WIKI_FIELDS)}&viurlwidth=1920&titles={q('|'.join(titles))}"
    )


def _plain(markup: str) -> str:
    """Commons' Artist field is HTML ('<a href=...>Name</a>'): the credit wants the name."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def _wiki_licence(meta: dict) -> str:
    def field(name: str) -> str:
        return str((meta.get(name) or {}).get("value", "")).strip().lower()

    code, short = field("License"), field("LicenseShortName")
    if code in ("cc0", "cc-zero") or short.startswith("cc0"):
        return "cc0"
    if code.startswith("pd") or short.startswith("public domain"):
        return "pdm"
    if re.fullmatch(r"cc-by-[234]\.0", code) or re.fullmatch(r"cc by [234]\.0", short):
        return "by"  # kept only when the search asked for attribution
    return ""  # anything else (BY-SA, NC, GFDL...) is refused even when the search let it in


def _wikimedia(kind: str, doc: dict) -> list[Hit]:
    info = {p.get("title"): p for p in doc.get("info", {}).get("query", {}).get("pages", [])}
    hits = []
    for found in doc.get("search", {}).get("pages", []):
        page = info.get(found.get("title"))
        facts = (page or {}).get("videoinfo") or [{}]
        f = facts[0]
        licence = _wiki_licence(f.get("extmetadata") or {})
        if not licence or f.get("mediatype") != WIKI_MEDIATYPE[kind] or not f.get("url"):
            continue
        url, width, height = (
            f["url"].split("?", 1)[0],
            int(f.get("width") or 0),
            int(f.get("height") or 0),
        )
        derived = f.get("derivatives") or []
        if kind == "video":
            # A transcode with a short side <= 1080 (the proxy throws the rest away), the
            # largest; the original only when no transcode fits (short or old uploads).
            fit = [
                d
                for d in derived
                if str(d.get("type", "")).startswith("video/")
                and 0 < min(d.get("width") or 0, d.get("height") or 0) <= 1080
            ]
            if fit:
                best = max(fit, key=lambda d: d["width"] * d["height"])
                url, width, height = best["src"], int(best["width"]), int(best["height"])
        elif kind == "audio":
            mp3 = [d for d in derived if str(d.get("type", "")).startswith("audio/mpeg")]
            url = mp3[0]["src"] if mp3 else url
        elif f.get("thumburl") and int(f.get("thumbwidth") or 0) < width:
            # Originals run to 6000+ px; a 1920 px rendition is what an edit can show.
            url, width, height = f["thumburl"], int(f["thumbwidth"]), int(f["thumbheight"])
        # A 500 px rendition for the contact sheet. Commons serves STANDARD widths only (330,
        # 500, 960, 1280, 1920...): 400px answered HTTP 400 and 7 of 12 cells were black.
        thumb = (
            re.sub(r"/\d+px-", "/500px-", f["thumburl"])
            if kind == "image" and f.get("thumburl")
            else ""
        )
        url = url.split("?", 1)[0]  # renditions carry utm_* tracking queries: not part of the file
        meta = f.get("extmetadata") or {}
        name = str(found["title"]).removeprefix("File:")
        hits.append(
            Hit(
                id=f"wikimedia:{kind}/{found['id']}",
                title=_plain(str((meta.get("ObjectName") or {}).get("value", "")))
                or name.rsplit(".", 1)[0],
                author=_plain(str((meta.get("Artist") or {}).get("value", "")))[:80],
                licence=licence,
                seconds=round(float(f.get("duration") or 0), 2) if kind != "image" else 0.0,
                width=width if kind != "audio" else 0,
                height=height if kind != "audio" else 0,
                url=url,
                page=str(
                    f.get("descriptionurl")
                    or f"https://commons.wikimedia.org/wiki/{found.get('key', '')}"
                ),
                ext=_ext(url, "webm" if kind == "video" else "jpg" if kind == "image" else "ogg"),
                thumb=thumb,
            )
        )
    return hits


def _archive_licence(url: object) -> str:
    text = str(url).lower()
    if "publicdomain/zero" in text:
        return "cc0"
    if "publicdomain/mark" in text or "licenses/publicdomain" in text:
        return "pdm"
    if "/licenses/by/" in text:  # by-sa, by-nc, by-nd are other paths: refused
        return "by"
    return ""


def _runtime_s(value: object) -> float:
    """The Archive's free-text runtime: "10:22", "1:02:03", "95" (seconds); else unknown (0)."""
    parts = [p or "0" for p in str(value or "").strip().split(":")]  # ":26" is 26 s
    if not all(p.isdigit() for p in parts) or parts == ["0"]:
        return 0.0
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + int(part)
    return float(seconds)


def _names(value: object) -> str:
    return ", ".join(value) if isinstance(value, list) else str(value or "")


def _archive(doc: dict) -> list[Hit]:
    hits = []
    for item in doc.get("response", {}).get("docs", []):
        ident = str(item.get("identifier", ""))
        licence = _archive_licence(item.get("licenseurl"))
        if not licence or not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", ident):
            continue
        hits.append(
            Hit(
                id=f"archive:video/{ident}",
                title=_names(item.get("title")) or ident,
                author=_names(item.get("creator"))[:80],
                licence=licence,
                seconds=_runtime_s(item.get("runtime")),
                width=0,
                height=0,
                # Which file to take needs the item's file list: one more call, made only for
                # the item that is downloaded (archive_file), never for twelve search hits.
                url=f"https://archive.org/metadata/{ident}",
                page=f"https://archive.org/details/{ident}",
                ext="mp4",
            )
        )
    return hits


VIDEO_EXTS = (".mp4", ".mkv", ".webm", ".mov")


def archive_file(hit: Hit) -> Hit:
    """The hit with its video file: the largest whose short side is <= 1080 (else the smallest
    mp4), after the item's own licence is checked again. Matroska/WebM count: Spring's Archive
    item holds 2048x858 only as .mkv beside a 1146x480 .mp4 (2026-12-14); ingest proxies both."""
    doc = _checked(PROVIDERS["archive"], request(hit.url, {}))
    if not isinstance(doc, dict) or not doc.get("files"):
        raise KinetixError(f"the Archive has no files for {hit.id}", fix="pick another id")
    if _archive_licence(doc.get("metadata", {}).get("licenseurl")) != hit.licence:
        raise KinetixError(f"{hit.id} is no longer public domain", fix="pick another id")
    videos = [f for f in doc["files"] if str(f.get("name", "")).lower().endswith(VIDEO_EXTS)]
    mp4 = [f for f in videos if str(f["name"]).lower().endswith(".mp4")]
    if not mp4:
        raise KinetixError(f"{hit.id} has no mp4 file", fix="pick another id")

    def short(f: dict) -> int:
        return min(int(f.get("width") or 0), int(f.get("height") or 0))

    fit = [f for f in videos if 0 < short(f) <= 1080]
    best = (
        max(fit, key=lambda f: int(f["width"]) * int(f["height"]))
        if fit
        else min(mp4, key=lambda f: int(f.get("size") or 0))
    )
    ident = hit.id.split("/", 1)[1]
    return replace(
        hit,
        url=f"https://archive.org/download/{ident}/{urllib.parse.quote(best['name'])}",
        width=int(best.get("width") or 0),
        height=int(best.get("height") or 0),
        seconds=round(float(best.get("length") or hit.seconds or 0), 2),
    )


def hits_of(provider: str, kind: str, doc: dict) -> list[Hit]:
    """A provider's search response -> hits, licence-checked."""
    if provider == "wikimedia":
        return _wikimedia(kind, doc)
    if provider == "archive":
        return _archive(doc)
    if provider == "pexels":
        return _pexels(kind, doc)
    if provider == "pixabay":
        return _pixabay(kind, doc)
    if provider == "freesound":
        return _freesound(doc)
    return _openverse(kind, doc)


@dataclass(frozen=True, slots=True)
class Search:
    provider: str
    hits: list[Hit]
    cached: bool
    notes: list[str]


def search(
    query: str, kind: str, provider: str = "", seconds: float = 0.0, attribution: bool = False
) -> Search:
    """Up to RESULTS hits for `query`; `seconds` > 0 keeps only media at most that long;
    attribution=True also takes CC BY (credited)."""
    text = " ".join(query.split())
    if not text:
        raise KinetixError("empty query", fix='e.g. query="ocean waves at dusk"')
    chosen, why = choose(kind, provider)
    notes = [f"provider: {why}"] if why else []
    entry = cache.entry(
        "fetch",
        cache.key_of(
            "search", FETCH_VERSION, chosen.name, kind, text.lower(), seconds, attribution
        ),
        ".json",
    )
    if entry.is_file():
        stored = json.loads(entry.read_text(encoding="utf-8"))
        if time.time() - stored["at"] < SEARCH_TTL_S:
            return Search(chosen.name, [Hit(**h) for h in stored["hits"]], True, notes)
    url, headers = search_url(chosen, kind, text, seconds, api_key(chosen), attribution)
    reply = request(url, headers)
    doc = _checked(chosen, reply)
    if not isinstance(doc, dict):
        raise KinetixError(f"{chosen.name} sent an unexpected reply", fix="try another query")
    if chosen.name == "wikimedia":
        doc = wikimedia_doc(doc)
    found = [h for h in hits_of(chosen.name, kind, doc) if attribution or h.licence != "by"]
    hits = [h for h in found if not seconds or kind == "image" or 0 < h.seconds <= seconds][
        :RESULTS
    ]
    if quota := _quota(reply):
        notes.append(f"{chosen.name}: {quota}")
    if kind == "image" and hits and max(min(h.width, h.height) for h in hits) < 1080:
        # Quality first: a hero shot wants >= 1080 px on its short side.
        notes.append(
            f"{chosen.name}: largest here is {max(max(h.width, h.height) for h in hits)} px; "
            "provider=wikimedia serves 1920 px renditions (Pexels/Pixabay keys: originals)"
        )
    if not hits:
        notes.append(
            "no hits" + (f" at most {seconds:g} s long" if seconds else "") + ": try other words"
        )
    with cache.atomic_output(entry) as tmp:
        tmp.write_text(
            json.dumps({"at": time.time(), "hits": [asdict(h) for h in hits]}), encoding="utf-8"
        )
    # Each hit is remembered by id so `download` needs no second API call (and no lookup
    # endpoint per provider); the link inside expires with the search (Pixabay's do in 24 h).
    for hit in hits:
        with cache.atomic_output(_hit_entry(hit.id)) as tmp:
            tmp.write_text(json.dumps({"at": time.time(), "hit": asdict(hit)}), encoding="utf-8")
    return Search(chosen.name, hits, False, notes)


def wikimedia_doc(search_doc: dict) -> dict:
    """A Commons search reply + its files' facts (second call), as `hits_of` reads them."""
    titles = [str(p["title"]) for p in search_doc.get("pages", []) if p.get("title")]
    info = (
        _checked(PROVIDERS["wikimedia"], request(wikimedia_info_url(titles), {})) if titles else {}
    )
    return {"search": search_doc, "info": info}


def _hit_entry(hit_id: str) -> Path:
    return cache.entry("fetch", cache.key_of("hit", FETCH_VERSION, hit_id), ".json")


ID_RE = re.compile(
    r"^(pexels|pixabay|freesound|openverse|wikimedia|archive):(video|image|audio)/"
    r"([A-Za-z0-9-][A-Za-z0-9._-]{0,99})$"
)


@dataclass(frozen=True, slots=True)
class Download:
    path: Path  # inside the folder's assets/
    hit: Hit
    cached: bool  # the bytes came from the content cache, not the network
    credit: str
    width: int = 0  # an image's real decoded size (0: not an image)
    height: int = 0


# What the bytes are, whatever the URL said: a WebP served from a .jpg link kept a .jpg name
# and broke ffprobe ("invalid TIFF header"), 2026-12-14.
MAGIC = (
    (b"\xff\xd8\xff", "jpg"), (b"\x89PNG", "png"), (b"GIF8", "gif"),
    (b"ID3", "mp3"), (b"OggS", "ogg"), (b"fLaC", "flac"),
)  # fmt: skip


def sniffed_ext(head: bytes, fallback: str) -> str:
    """The file type from its first bytes (RIFF/ftyp containers by their brand)."""
    if head[:4] == b"RIFF" and head[8:12] in (b"WEBP", b"WAVE", b"AVI "):
        return {b"WEBP": "webp", b"WAVE": "wav", b"AVI ": "avi"}[head[8:12]]
    if head[4:8] == b"ftyp":
        return (
            "mov"
            if head[8:10] == b"qt"
            else ("avif" if head[8:12] in (b"avif", b"avis") else "mp4")
        )
    if head.startswith(b"\x1aE\xdf\xa3"):  # EBML: Matroska and WebM share it
        return fallback if fallback in ("mkv", "webm") else "mkv"
    for magic, ext in MAGIC:
        if head.startswith(magic):
            return ext
    return fallback


def image_size(path: Path) -> tuple[int, int]:
    """Decoded width, height of an image file (0, 0 if it does not decode)."""
    import cv2

    image = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_UNCHANGED)
    return (0, 0) if image is None else (int(image.shape[1]), int(image.shape[0]))


SHOWN = {"wikimedia": "Wikimedia Commons", "archive": "Internet Archive"}


def credit_line(rel: str, hit: Hit) -> str:
    licence = {
        "pexels": "Pexels License",
        "pixabay": "Pixabay Content License",
        "cc0": "CC0 1.0",
        "pdm": "Public Domain Mark 1.0",
        "by": "CC BY (credit owed: where the video is published, e.g. its description)",
    }[hit.licence]
    provider = SHOWN.get(hit.id.split(":", 1)[0], hit.id.split(":", 1)[0].capitalize())
    if hit.via:
        provider = f"{hit.via.capitalize()} via {provider}"
    by = f" by {hit.author}" if hit.author else ""
    return f'{rel}: "{hit.title}"{by}, {provider}, {licence}, {hit.page}'


_CREDITS_LOCK = threading.Lock()  # `gather` downloads in parallel into one CREDITS.txt


def download(hit_id: str, folder: Path, name: str = "") -> Download:
    """The file for a search hit, as `folder/assets/<name>` (default: by provider and id),
    credited in CREDITS.txt."""
    match = ID_RE.match(hit_id.strip())
    if not match:
        raise KinetixError(
            f"not a fetch id: {hit_id!r}",
            fix='use an id from a search, e.g. "openverse:audio/<uuid>"',
        )
    provider, kind, native = match.groups()
    hit_id = hit_id.strip()
    content = cache.entry("fetch", cache.key_of("file", FETCH_VERSION, hit_id), ".bin")
    meta = content.with_suffix(".json")
    if content.is_file() and meta.is_file():
        hit, cached = Hit(**json.loads(meta.read_text(encoding="utf-8"))), True
    else:
        remembered = _hit_entry(hit_id)
        if not remembered.is_file():
            raise KinetixError(
                f"{hit_id} is not from a recent search",
                fix="search first (fetch with query=...), then download one of its ids",
            )
        hit = Hit(**json.loads(remembered.read_text(encoding="utf-8"))["hit"])
        if provider == "archive":
            hit = archive_file(hit)
        if not hit.url.startswith("https://"):
            raise KinetixError(
                f"{provider} gave a non-https link for {hit_id}", fix="pick another id"
            )
        with cache.lock(content.stem), cache.atomic_output(content) as tmp:
            if save(hit.url, tmp) == 0:
                raise KinetixError(
                    f"{provider} sent an empty file for {hit_id}", fix="pick another id"
                )
        with cache.atomic_output(meta) as tmp:
            tmp.write_text(json.dumps(asdict(hit)), encoding="utf-8")
        cached = False
    with content.open("rb") as head:
        ext = sniffed_ext(head.read(16), hit.ext)
    rel = f"assets/{name or f'{provider}/{kind}-{native}'}.{ext}"
    target = folder / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file() or target.stat().st_size != content.stat().st_size:
        shutil.copyfile(content, target)
    line = credit_line(rel, hit)
    credits = folder / CREDITS
    with _CREDITS_LOCK:
        existing = credits.read_text(encoding="utf-8") if credits.is_file() else ""
        if f"{rel}:" not in existing:
            # Appended even where no attribution is owed: Pexels asks for credit when possible,
            # and a person shipping the edit needs to know where every file came from.
            with credits.open("a", encoding="utf-8", newline="\n") as out:
                out.write(line + "\n")
    width, height = image_size(target) if kind == "image" else (0, 0)
    return Download(target, hit, cached, line, width, height)


def contact_sheet(hits: list[Hit]) -> Path | None:
    """One labelled PNG of the hits' previews (12 thumbnails, fetched in parallel, ~0.5 s):
    look before downloading. None when no hit has a preview (audio, most videos)."""
    shown = [h for h in hits if h.thumb][:RESULTS]
    if not shown:
        return None
    import cv2

    from kinetix import sheet

    def grab(hit: Hit) -> np.ndarray:
        # A dead or empty preview is an empty tile, never a failed search (imdecode throws on
        # an empty buffer: a 404 did).
        blank = np.zeros((9, 16, 3), np.uint8)
        try:
            reply = request(hit.thumb, {})
        except KinetixError:
            return blank
        if reply.status != 200 or not reply.body:
            return blank
        image = cv2.imdecode(np.frombuffer(reply.body, np.uint8), cv2.IMREAD_COLOR)
        return image if image is not None else blank

    with ThreadPoolExecutor(max_workers=6, thread_name_prefix="kinetix-thumbs") as pool:
        images = list(pool.map(grab, shown))

    def tiles(width: int) -> np.ndarray:
        height = round(width * 9 / 16)
        out = np.zeros((len(images), height, width, 3), np.uint8)
        for i, image in enumerate(images):  # letterboxed: the whole picture, its own aspect
            h, w = image.shape[:2]
            s = min(width / w, height / h)
            fitted = cv2.resize(
                image, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA
            )
            y, x = (height - fitted.shape[0]) // 2, (width - fitted.shape[1]) // 2
            out[i, y : y + fitted.shape[0], x : x + fitted.shape[1]] = fitted
        return out

    # #n = found[n - 1]; a preview that did not load says so (a black cell read as a black photo)
    labels = [
        f"#{hits.index(h) + 1} {h.width}x{h.height}" + (" NO PREVIEW" if im.shape[0] == 9 else "")
        for h, im in zip(shown, images, strict=True)
    ]
    return sheet.build(
        cache.key_of("fetch-sheet", *[h.id for h in shown]),
        list(range(len(shown))),
        labels,
        tiles,
        columns=4,
    )


WANTS = 12  # things asked for in one `gather`
SHARP = 680  # px on the short side: softer than this reads as blurred in a 1080p frame


def _best(want: str, kind: str, take: int, attribution: bool) -> list[Hit]:
    """Sharp hits first, in relevance order (unknown sizes pass). Pictures alternate between
    Commons (1920 px, but its search reads descriptions: "black cat" found a portrait on black)
    and Openverse (1024 px, closer matches), so one look shows both kinds of wrong."""
    asked = ("openverse", "wikimedia") if kind == "image" else ("",)
    found = [search(want, kind, provider, attribution=attribution).hits for provider in asked]
    mixed = [hit for pair in zip_longest(*found) for hit in pair if hit]
    return sorted(mixed, key=lambda h: 0 < min(h.width, h.height) < SHARP)[:take]


def _playable(file: Download, folder: Path) -> Download:
    """The download as `ready_sound` leaves it, its CREDITS line following the new name."""
    path, seconds = ready_sound(file.path)
    old, new = (p.relative_to(folder).as_posix() for p in (file.path, path))
    with _CREDITS_LOCK:
        credits = folder / CREDITS
        text = credits.read_text(encoding="utf-8")
        credits.write_bytes(text.replace(f"{old}:", f"{new}:").encode("utf-8"))
    return replace(file, path=path, hit=replace(file.hit, seconds=round(seconds, 2)))


ATTACK = 0.05  # of the peak: where a found sound really begins
LEVEL = 0.7  # its peak afterwards (-3 dBFS), like sfx: so a gain means the same for both


def ready_sound(file: Path) -> tuple[Path, float]:
    """A downloaded sound as `<name>.wav`: from its attack, at LEVEL. (Found recordings open with
    0-140 ms of room and peak anywhere from -3 to -49 dB: hits landed late and gains were guesses.)
    Returns the WAV and its length in seconds."""
    sound = hear.decode(file)
    loud = np.abs(sound).max(axis=0)
    peak = float(loud.max()) if loud.size else 0.0
    if peak <= 0:
        raise KinetixError(f"{file.name} is silent", fix="gather another")
    first = max(0, int(np.argmax(loud >= ATTACK * peak)) - round(0.005 * hear.RATE))
    out = file.with_suffix(".wav")
    sfx.write_wav(out, sound[:, first:] * (LEVEL / peak))
    if out != file:
        file.unlink()
    return out, (sound.shape[1] - first) / hear.RATE


def collect(
    wants: list[str], kind: str, folder: Path, take: int, attribution: bool
) -> tuple[list[Download], list[str]]:
    """The best ``take`` files for every want, downloaded as `<want>-1..`, and what went missing.
    One want failing never costs the others."""

    def one(want: str) -> tuple[list[Download], list[str]]:
        got: list[Download] = []
        missing: list[str] = []
        try:
            hits = _best(want, kind, take, attribution)
        except KinetixError as exc:
            return [], [f"{want}: {exc}"]
        slug = re.sub(r"[^a-z0-9]+", "-", want.lower()).strip("-")[:40] or kind
        for n, hit in enumerate(hits, 1):
            try:
                file = download(hit.id, folder, f"{slug}-{n}")
                got.append(_playable(file, folder) if kind == "audio" else file)
            except KinetixError as exc:
                missing.append(f"{want}: {exc}")
        return got, missing if got else [*missing, f"{want}: nothing found, try plainer words"]

    with ThreadPoolExecutor(max_workers=WANTS, thread_name_prefix="kinetix-gather") as pool:
        rows = list(pool.map(one, wants))
    return [file for got, _ in rows for file in got], [m for _, missing in rows for m in missing]


@dataclass(frozen=True, slots=True)
class Found:
    id: str  # pass to fetch(id=...) to download
    title: str
    seconds: float  # 0 for images
    size: str  # "1920x1080" ("" for audio)
    licence: str  # pexels | pixabay | cc0 | pdm: free, no credit owed; by: CC BY, credit owed
    author: str


@dataclass(frozen=True, slots=True)
class Fetched:
    provider: str
    found: list[Found]  # a search's hits (empty after a download)
    path: str  # a download: relative to the folder, use it as-is in the edit
    credit: str  # the line appended to the folder's CREDITS.txt
    cached: bool
    notes: list[str]
    seconds: float
    sheet: str = ""  # a search's previews as one labelled PNG: LOOK, then download the best


def fetch(
    edit: str,
    query: str = "",
    kind: str = "video",
    id: str = "",
    provider: str = "",
    seconds: float = 0.0,
    attribution: bool = False,
) -> Fetched:
    """See `api.fetch`."""
    started = time.perf_counter()
    root = Path(edit)
    folder = root.parent if root.is_file() else root
    if not folder.is_dir():
        raise KinetixError(f"no folder at {edit}", fix="pass an edit's folder or a clips folder")
    if id:
        got = download(id, folder.resolve())
        notes = []
        if got.width:
            listed = f" (listed {got.hit.width}x{got.hit.height})" if (got.width, got.height) != (
                got.hit.width, got.hit.height) else ""  # fmt: skip
            notes.append(f"delivered {got.width}x{got.height}{listed}")
            if min(got.width, got.height) < 1080:
                notes.append("under 1080 px on its short side: soft as a full 1080p frame; "
                             "use it small or in depth, or fetch a sharper one")  # fmt: skip
        return Fetched(
            provider=got.hit.id.split(":", 1)[0],
            found=[],
            path=got.path.relative_to(folder.resolve()).as_posix(),
            credit=got.credit,
            cached=got.cached,
            notes=notes,
            seconds=round(time.perf_counter() - started, 3),
        )
    result = search(query, kind, provider, seconds, attribution)
    found = [
        Found(
            id=h.id,
            title=h.title[:60],
            seconds=h.seconds,
            size=f"{h.width}x{h.height}" if h.width else "",
            licence=h.licence,
            author=h.author[:40],
        )
        for h in result.hits
    ]
    previews = contact_sheet(result.hits)
    return Fetched(
        provider=result.provider,
        found=found,
        path="",
        credit="",
        cached=result.cached,
        notes=result.notes,
        seconds=round(time.perf_counter() - started, 3),
        sheet=str(previews) if previews else "",
    )


@dataclass(frozen=True, slots=True)
class Gathered:
    files: list[str]  # "#n path (size)", n as on the sheet; paths relative to the edit
    sheet: str  # PNG of every file that has a picture: look, keep what earns its place
    notes: list[str]
    seconds: float


def gather(
    edit: str, wants: str, kind: str = "image", take: int = 2, attribution: bool = True
) -> Gathered:
    """See `api.gather`."""
    started = time.perf_counter()
    asked = [want.strip() for want in wants.split(";") if want.strip()]
    if not 0 < len(asked) <= WANTS:
        raise KinetixError(
            f"{len(asked)} wants", fix=f'1 to {WANTS}, e.g. "tin robot; alarm clock"'
        )
    folder = Path(edit).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    got, notes = collect(asked, kind, folder, max(1, min(take, 4)), attribution)
    pictures = contact_sheet([file.hit for file in got])
    return Gathered(
        files=[
            f"#{n} {file.path.relative_to(folder).as_posix()}"
            + (f" ({file.width}x{file.height})" if file.width else "")
            + (f" ({file.hit.seconds:g} s)" if file.hit.seconds else "")
            for n, file in enumerate(got, 1)
        ],
        sheet=str(pictures) if pictures else "",
        notes=notes,
        seconds=round(time.perf_counter() - started, 3),
    )
