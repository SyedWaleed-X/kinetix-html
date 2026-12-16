"""Stock fetch (C3): each provider's reply -> licence-checked hits, keys that never leave the
environment, a 24 h search cache, downloads cached by content and credited once. Replies are
recorded fixtures (tests/fixtures/fetch; Openverse ones are live recordings): `request` and
`save` are replaced, so no test touches the network."""

import dataclasses
import json
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pytest

from kinetix import api, capabilities, draft, fetch, hear, inventory, paths, sfx
from kinetix.errors import KinetixError

FIXTURES = Path(__file__).parent / "fixtures" / "fetch"
KEYS = (
    "KINETIX_PEXELS_KEY",
    "KINETIX_PIXABAY_KEY",
    "KINETIX_FREESOUND_TOKEN",
    "KINETIX_OPENVERSE_TOKEN",
)
SECRET = "sekr1t-key-xyz"  # noqa: S105 (a fake key the test hunts for in every file)


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class Net:
    """Recorded network: answers `request` from fixtures, `save` with fixed bytes, and
    remembers every call so a test can count them."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.reply = fetch.Reply(200, {}, b"{}")
        self.queue: list[fetch.Reply] = []  # answered first, in order (two-call providers)
        self.requests: list[tuple[str, dict[str, str]]] = []
        self.saved: list[str] = []
        monkeypatch.setattr(fetch, "request", self._request)
        monkeypatch.setattr(fetch, "save", self._save)

    def answer(self, name: str, status: int = 200, headers: dict[str, str] | None = None) -> None:
        self.reply = fetch.Reply(status, headers or {}, (FIXTURES / name).read_bytes())

    def answer_each(self, *docs: dict) -> None:
        self.queue = [fetch.Reply(200, {}, json.dumps(d).encode()) for d in docs]

    def _request(self, url: str, headers: dict[str, str]) -> fetch.Reply:
        self.requests.append((url, headers))
        return self.queue.pop(0) if self.queue else self.reply

    def _save(self, url: str, dest: Path) -> int:
        self.saved.append(url)
        dest.write_bytes(b"MEDIA:" + url.encode())
        return dest.stat().st_size


@pytest.fixture
def net(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Net:
    monkeypatch.setenv(paths.ENV_HOME, str(tmp_path / "home"))  # a fresh cache per test
    (tmp_path / "home").mkdir()
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    return Net(monkeypatch)


def test_each_provider_reply_becomes_licence_checked_hits() -> None:
    video = fetch.hits_of("pexels", "video", _fixture("pexels_video.json"))
    # The largest mp4 with a short side <= 1080, never the 4K original or the HLS stream.
    assert [(h.id, h.width, h.height) for h in video] == [
        ("pexels:video/1093662", 1920, 1080),
        ("pexels:video/2499611", 1080, 1920),
    ]
    assert video[0].title == "Waves crashing on rocks" and video[0].seconds == 12
    assert video[0].author == "Ana Rocha" and video[0].licence == "pexels"
    photo = fetch.hits_of("pexels", "image", _fixture("pexels_image.json"))[0]
    assert photo.url.endswith("dpr=2&h=650&w=940") and photo.ext == "jpeg"
    pix = fetch.hits_of("pixabay", "video", _fixture("pixabay_video.json"))
    assert [(h.id, h.width, h.url.rsplit("_", 1)[-1]) for h in pix] == [
        ("pixabay:video/125", 1920, "medium.mp4"),  # large is empty: medium
        ("pixabay:video/126", 1280, "small.mp4"),  # medium empty too: small
    ]
    assert pix[0].title == "flowers, yellow, blossom" and pix[0].licence == "pixabay"
    assert fetch.hits_of("pixabay", "image", _fixture("pixabay_image.json"))[0].width == 4000
    # Freesound: the CC-BY sound in the reply is refused, whatever the filter asked for.
    sounds = fetch.hits_of("freesound", "audio", _fixture("freesound_audio.json"))
    assert [h.id for h in sounds] == ["freesound:audio/351256", "freesound:audio/582411"]
    assert sounds[0].url.endswith("-hq.mp3") and sounds[0].licence == "cc0"
    # Openverse (live recordings): milliseconds -> seconds; the origin kept for the credit.
    doc = _fixture("openverse_audio.json")
    audio = fetch.hits_of("openverse", "audio", doc)
    assert audio[0].title == "Deep Whoosh #1" and audio[0].seconds == 3.15  # 3155 ms
    assert audio[0].via == "freesound" and audio[0].ext == "mp3"
    doc["results"][0]["license"] = "by"  # CC BY is parsed as "by" (search drops it by default)
    assert fetch.hits_of("openverse", "audio", doc)[0].licence == "by"
    doc["results"][0]["license"] = "by-nc"  # never usable: refused at the parser
    assert fetch.hits_of("openverse", "audio", doc)[0].id != audio[0].id
    images = fetch.hits_of("openverse", "image", _fixture("openverse_image.json"))
    assert {h.licence for h in images} <= {"cc0", "pdm"} and images[0].width == 697


def test_keys_travel_in_headers_and_never_reach_a_file_or_reply(
    net: Net, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("KINETIX_PEXELS_KEY", SECRET)
    net.answer("pexels_video.json")
    result = api.fetch(str(tmp_path), query="ocean   waves", kind="video")
    url, headers = net.requests[0]
    assert headers == {"Authorization": SECRET} and SECRET not in url
    assert urlsplit(url).path == "/v1/videos/search"  # /videos/ is being deprecated
    assert parse_qs(urlsplit(url).query)["query"] == ["ocean waves"]
    assert result.provider == "pexels" and [f.size for f in result.found] == [
        "1920x1080",
        "1080x1920",
    ]
    monkeypatch.setenv("KINETIX_FREESOUND_TOKEN", SECRET)
    net.answer("freesound_audio.json")
    api.fetch(str(tmp_path), query="whoosh", kind="audio", seconds=2)
    url, headers = net.requests[-1]
    assert headers == {"Authorization": f"Token {SECRET}"} and SECRET not in url
    assert parse_qs(urlsplit(url).query)["filter"] == [
        'license:"Creative Commons 0" duration:[0 TO 2]'
    ]
    # Pixabay only takes the key in the URL: it must still never be written anywhere.
    monkeypatch.setenv("KINETIX_PIXABAY_KEY", SECRET)
    net.answer("pixabay_image.json")
    found = api.fetch(str(tmp_path), query="flower", kind="image", provider="pixabay")
    api.fetch(str(tmp_path), id=found.found[0].id)
    written = [p for p in (tmp_path / "home").rglob("*") if p.is_file()]
    written += [p for p in tmp_path.rglob("*") if p.is_file()]
    assert written and not [p for p in written if SECRET.encode() in p.read_bytes()]
    assert SECRET not in json.dumps(capabilities.to_jsonable(found))


def test_a_search_is_cached_for_a_day_then_asked_again(net: Net, tmp_path: Path) -> None:
    net.answer(
        "openverse_audio.json",
        headers={
            "x-ratelimit-available-anon_burst": "19",
            "x-ratelimit-available-anon_sustained": "199",
        },
    )
    first = api.fetch(str(tmp_path), query="whoosh", kind="audio")
    # No keys set: Openverse answers, and the reply says which keys would pick another.
    assert first.provider == "openverse" and not first.cached
    assert "KINETIX_FREESOUND_TOKEN not set" in first.notes[0]
    assert first.notes[1] == "openverse: 19 this minute, 199 today"
    again = api.fetch(str(tmp_path), query=" Whoosh ", kind="audio")
    assert again.cached and again.found == first.found and len(net.requests) == 1
    short = api.fetch(str(tmp_path), query="whoosh", kind="audio", seconds=1)
    assert len(net.requests) == 2 and short.found and all(0 < f.seconds <= 1 for f in short.found)
    for entry in (tmp_path / "home").rglob("*.json"):  # age every stored search past 24 h
        doc = json.loads(entry.read_text(encoding="utf-8"))
        doc["at"] -= fetch.SEARCH_TTL_S + 1
        entry.write_text(json.dumps(doc), encoding="utf-8")
    assert not api.fetch(str(tmp_path), query="whoosh", kind="audio").cached
    assert len(net.requests) == 3


def test_provider_errors_say_what_happened_and_never_retry(
    net: Net, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with pytest.raises(KinetixError, match="KINETIX_PIXABAY_KEY"):
        api.fetch(str(tmp_path), query="ocean", kind="image", provider="pixabay")
    with pytest.raises(KinetixError, match="has no video"):
        api.fetch(str(tmp_path), query="ocean", kind="video", provider="openverse")
    net.reply = fetch.Reply(429, {"x-ratelimit-reset": "41"}, b"API rate limit exceeded")
    with pytest.raises(
        KinetixError, match=r"rate limit reached: API rate limit exceeded \(reset 41\)"
    ):
        api.fetch(str(tmp_path), query="whoosh", kind="audio")
    assert len(net.requests) == 1, "a 429 is reported, not retried"
    monkeypatch.setenv("KINETIX_FREESOUND_TOKEN", "wrong")
    net.reply = fetch.Reply(401, {}, b'{"detail": "Invalid token."}')
    with pytest.raises(KinetixError, match="refused the key in KINETIX_FREESOUND_TOKEN"):
        api.fetch(str(tmp_path), query="whoosh", kind="audio")
    net.reply = fetch.Reply(504, {}, b"error code: 504")  # what Openverse sent once, live
    with pytest.raises(KinetixError, match="having trouble") as error:
        api.fetch(str(tmp_path), query="forest", kind="image", provider="openverse")
    assert "try again" in error.value.fix
    with pytest.raises(KinetixError, match="not from a recent search"):
        api.fetch(str(tmp_path), id="pexels:video/123")
    with pytest.raises(KinetixError, match="not a fetch id"):
        api.fetch(str(tmp_path), id="../../etc/passwd")


def test_a_download_lands_in_assets_cached_and_credited_once(net: Net, tmp_path: Path) -> None:
    edit, other = tmp_path / "edit", tmp_path / "other"
    edit.mkdir()
    other.mkdir()
    net.answer("openverse_audio.json")
    hit = api.fetch(str(edit), query="whoosh", kind="audio").found[0]
    got = api.fetch(str(edit), id=hit.id)
    assert got.path == f"assets/openverse/audio-{hit.id.split('/')[-1]}.mp3" and not got.cached
    assert (
        edit / got.path
    ).read_bytes() == b"MEDIA:https://cdn.freesound.org/previews/351/351256_2247456-hq.mp3"
    assert got.credit == (
        f'{got.path}: "Deep Whoosh #1" by Kinoton, Freesound via Openverse, CC0 1.0, '
        "https://freesound.org/people/Kinoton/sounds/351256"
    )
    again = api.fetch(str(edit), id=hit.id)
    elsewhere = api.fetch(str(other), id=hit.id)  # another edit: bytes from the content cache
    assert again.cached and elsewhere.cached and len(net.saved) == 1
    assert (edit / "CREDITS.txt").read_text(encoding="utf-8") == got.credit + "\n"
    assert (other / "CREDITS.txt").read_text(encoding="utf-8") == got.credit + "\n"
    assert (other / got.path).read_bytes() == (edit / got.path).read_bytes()


def test_a_fetched_sound_in_a_clips_folder_never_becomes_the_music(tmp_path: Path) -> None:
    def audio(name: str, seconds: float, beats: int) -> inventory.ClipSummary:
        analysis = tmp_path / f"{seconds}.json"
        analysis.write_text(
            json.dumps({"beats_s": [0.5] * beats, "drops_s": [], "energy": [0.0], "grid_hz": 100}),
            encoding="utf-8",
        )
        return inventory.ClipSummary(
            name,
            "audio",
            seconds,
            0,
            0,
            0,
            0,
            0,
            0,
            [],
            [],
            120.0,
            beats,
            0.5,
            0.5,
            [],
            "",
            str(analysis),
        )

    # ingest lists files sorted by path, and assets/... sorts before music.m4a.
    clips = [audio("assets/openverse/audio-x.mp3", 0.8, 1), audio("music.m4a", 60.0, 120)]
    music = draft._music(clips)
    assert music is not None and music.name == "music.m4a"


def test_keyless_commons_and_archive_replies_become_licence_checked_hits() -> None:
    doc = _fixture("wikimedia_video.json")  # live: REST search + the files' facts
    video = fetch.hits_of("wikimedia", "video", doc)
    # The largest transcode with a short side <= 1080; the original only when none fits.
    assert [(h.id, h.width, h.height, h.seconds) for h in video[:2]] == [
        ("wikimedia:video/164721485", 640, 480, 2.8),
        ("wikimedia:video/164373662", 1920, 1080, 9.21),
    ]
    assert video[1].url.endswith(".webm.1080p.vp9.webm") and video[1].ext == "webm"
    assert all("?" not in h.url and h.licence == "pdm" for h in video)  # no utm_* queries
    assert video[0].author == "GOES imagery: CSU/CIRA & NOAA"  # HTML stripped, &amp; undone
    first = doc["search"]["pages"][0]["title"]  # info pages come back in another order
    page = next(p for p in doc["info"]["query"]["pages"] if p["title"] == first)
    info = page["videoinfo"][0]["extmetadata"]
    info["License"]["value"], info["LicenseShortName"]["value"] = "cc-by-sa-4.0", "CC BY-SA 4.0"
    assert fetch.hits_of("wikimedia", "video", doc)[0].id != video[0].id  # refused
    image = fetch.hits_of("wikimedia", "image", _fixture("wikimedia_image.json"))
    assert (image[0].licence, image[0].width, image[0].ext) == ("cc0", 1600, "jpg")
    assert image[1].width == 1920 and "/1920px-" in image[1].url  # 2560 px original: rendition
    audio = fetch.hits_of("wikimedia", "audio", _fixture("wikimedia_audio.json"))
    assert audio and all(h.url.endswith(".mp3") and h.seconds > 0 for h in audio)
    films = fetch.hits_of("archive", "video", _fixture("archive_video.json"))
    assert films[0].id == "archive:video/CEP_00_021_WS" and films[0].seconds == 26  # ":26"
    assert films[0].url == "https://archive.org/metadata/CEP_00_021_WS"  # resolved on download
    assert {h.licence for h in films} <= {"cc0", "pdm"}
    assert [fetch._runtime_s(v) for v in ("10:22", "1:02:03", "95", "", "2 min")] == [
        622,
        3723,
        95,
        0,
        0,
    ]


def test_video_needs_no_key_commons_first_archive_on_request(net: Net, tmp_path: Path) -> None:
    doc = _fixture("wikimedia_video.json")
    net.answer_each(doc["search"], doc["info"])
    found = api.fetch(str(tmp_path), query="ocean waves", kind="video")
    assert found.provider == "wikimedia" and found.found[0].size == "640x480"
    assert "also provider=archive" in found.notes[0] and "KINETIX_PEXELS_KEY" in found.notes[0]
    (search, _), (info, _) = net.requests
    # Licence first in the query itself: CC0 (P275) or public domain (P6216) statements.
    assert "haswbstatement:P275=Q6938433|P6216=Q19652" in parse_qs(urlsplit(search).query)["q"][0]
    assert urlsplit(info).netloc == "en.wikipedia.org"  # Commons files via the shared repo
    net.answer("archive_video.json")
    films = api.fetch(str(tmp_path), query="city traffic", kind="video", provider="archive")
    assert "title:(city traffic)" in parse_qs(urlsplit(net.requests[-1][0]).query)["q"][0]
    net.answer("archive_item.json")  # the item's file list, asked only on download
    got = api.fetch(str(tmp_path), id=films.found[0].id)
    assert net.saved == ["https://archive.org/download/CEP_00_021_WS/CEP_00_021_WS_512kb.mp4"]
    assert got.path == "assets/archive/video-CEP_00_021_WS.mp4"
    assert got.credit.endswith(
        "Internet Archive, Public Domain Mark 1.0, https://archive.org/details/CEP_00_021_WS"
    )
    item = _fixture("archive_item.json")
    item["metadata"]["licenseurl"] = "https://creativecommons.org/licenses/by/4.0/"
    net.answer_each(item)
    with pytest.raises(KinetixError, match="no longer public domain"):
        api.fetch(str(tmp_path), id=films.found[1].id)


def test_a_search_comes_with_a_contact_sheet_of_its_previews(
    net: Net, monkeypatch: pytest.MonkeyPatch
) -> None:
    import cv2
    import numpy as np

    colours = {"red": (0, 0, 255), "green": (0, 255, 0), "blue": (255, 0, 0)}
    pngs = {
        n: cv2.imencode(".png", np.full((90, 160, 3), c, np.uint8))[1].tobytes()
        for n, c in colours.items()
    }
    hits = [
        fetch.Hit(
            f"wikimedia:image/{n}",
            n,
            "",
            "cc0",
            0.0,
            1920,
            1080,
            "u",
            "p",
            "jpg",
            thumb=f"https://t/{n}.png",
        )
        for n in colours
    ] + [
        fetch.Hit(
            "wikimedia:image/gone",
            "gone",
            "",
            "cc0",
            0.0,
            10,
            10,
            "u",
            "p",
            "jpg",
            thumb="https://t/x",
        )
    ]

    def answer(url: str, headers: dict[str, str]) -> fetch.Reply:
        name = url.rsplit("/", 1)[-1].removesuffix(".png")
        return fetch.Reply(200, {}, pngs[name]) if name in pngs else fetch.Reply(404, {}, b"")

    monkeypatch.setattr(fetch, "request", answer)
    made = fetch.contact_sheet(hits)
    assert made is not None and made.is_file()
    image = cv2.imread(str(made))
    assert image is not None
    # Four tiles in one row; each preview in its own tile, in the search's order.
    w = image.shape[1] // 4
    centres = [image[image.shape[0] // 2, i * w + w // 2] for i in range(4)]
    for (name, bgr), pixel in zip(colours.items(), centres[:3], strict=True):
        assert np.abs(pixel.astype(int) - np.array(bgr)).max() < 40, (name, pixel)
    assert centres[3].max() < 40  # an unreachable preview is an empty tile, not an error


def test_a_hit_says_the_size_its_url_really_delivers() -> None:
    # Openverse lists the original; StockSnap and rawpixel urls are downscaled renditions
    snap = "https://cdn.stocksnap.io/img-thumbs/960w/LIB0TB3A8K.jpg"
    raw = "https://images.rawpixel.com/editor_1024/czNmcy1wcml2.jpg"
    assert fetch.delivered_size(snap, 5356, 2752) == (960, 493)
    assert fetch.delivered_size(raw, 5184, 3456) == (1024, 683)
    assert fetch.delivered_size(raw, 800, 600) == (800, 600)  # already smaller: as listed
    assert fetch.delivered_size("https://live.staticflickr.com/1/2_b.jpg", 1024, 768) == (1024, 768)


def test_a_file_is_named_by_its_bytes_not_its_url() -> None:
    assert fetch.sniffed_ext(b"RIFF\x00\x00\x00\x00WEBPVP8 ", "jpg") == "webp"
    assert fetch.sniffed_ext(b"\xff\xd8\xff\xe0\x00\x10JFIF", "png") == "jpg"
    assert fetch.sniffed_ext(b"\x89PNG\r\n\x1a\n", "jpg") == "png"
    assert fetch.sniffed_ext(b"\x00\x00\x00\x18ftypmp42", "mkv") == "mp4"
    assert fetch.sniffed_ext(b"\x00\x00\x00\x14ftypqt  ", "mp4") == "mov"
    assert fetch.sniffed_ext(b"\x1aE\xdf\xa3\x9fB\x86", "mkv") == "mkv"
    assert fetch.sniffed_ext(b"\x1aE\xdf\xa3\x9fB\x86", "webm") == "webm"
    assert fetch.sniffed_ext(b"\x1aE\xdf\xa3\x9fB\x86", "mp4") == "mkv"
    assert fetch.sniffed_ext(b"ID3\x04", "wav") == "mp3"
    assert fetch.sniffed_ext(b"unknown!", "jpg") == "jpg"


def test_an_archive_item_gives_its_sharpest_video_that_fits_mkv_included(net: Net) -> None:
    item = {
        "metadata": {"licenseurl": "http://creativecommons.org/publicdomain/mark/1.0/"},
        "files": [
            {"name": "film.mkv", "width": "2048", "height": "858", "size": "81782463"},
            {"name": "film.mp4", "width": "1146", "height": "480", "size": "48274047"},
            {"name": "film 4k.mkv", "width": "4096", "height": "1716", "size": "900000000"},
        ],
    }
    net.answer_each(item)
    hit = fetch.Hit("archive:video/film", "Film", "", "pdm", 0.0, 0, 0, "https://a/m", "p", "mp4")
    got = fetch.archive_file(hit)
    assert got.url.endswith("/film.mkv") and (got.width, got.height) == (2048, 858)


def test_the_user_agent_never_names_python_urllib() -> None:
    # StockSnap's CDN answers 403 to any agent with that token (measured 2026-12-14)
    assert "urllib" not in fetch.USER_AGENT.lower() and "https://" in fetch.USER_AGENT


def test_cc_by_only_with_attribution_and_credited_as_owed(net: Net, tmp_path: Path) -> None:
    doc = _fixture("openverse_audio.json")
    doc["results"][0]["license"] = "by"
    net.answer_each(doc)
    plain = fetch.search("whoosh", "audio", "openverse")
    assert "license=cc0%2Cpdm&" in net.requests[-1][0] or "license=cc0,pdm&" in net.requests[-1][0]
    assert all(h.licence != "by" for h in plain.hits)
    net.answer_each(doc)
    wide = fetch.search("whoosh", "audio", "openverse", attribution=True)
    assert "cc0,pdm,by" in net.requests[-1][0].replace("%2C", ",")
    assert wide.hits[0].licence == "by"
    assert "credit owed" in fetch.credit_line("a.mp3", wide.hits[0])
    # every provider's own licence text: CC BY yes, its share-alike / non-commercial kin no
    assert fetch._archive_licence("http://creativecommons.org/licenses/by/3.0/") == "by"
    assert fetch._archive_licence("http://creativecommons.org/licenses/by-sa/3.0/") == ""
    assert fetch._archive_licence("http://creativecommons.org/licenses/by-nc/4.0/") == ""
    meta = {"License": {"value": "cc-by-4.0"}, "LicenseShortName": {"value": "CC BY 4.0"}}
    assert fetch._wiki_licence(meta) == "by"
    meta = {"License": {"value": "cc-by-sa-4.0"}, "LicenseShortName": {"value": "CC BY-SA 4.0"}}
    assert fetch._wiki_licence(meta) == ""
    wiki = fetch.search_url(fetch.PROVIDERS["wikimedia"], "image", "x", 0, "", attribution=True)[0]
    assert "P275%3DQ20007257" in wiki and "P275%3DQ6938433" in wiki


def _hit(name: str, short: int) -> fetch.Hit:
    return dataclasses.replace(
        fetch.hits_of("openverse", "image", _fixture("openverse_image.json"))[0],
        id=name, url=f"https://x/{name}", width=short * 2, height=short,
    )  # fmt: skip


def test_gather_takes_the_sharp_ones_alternates_its_sources_and_survives_a_dead_want(
    net: Net, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = {
        "openverse": [_hit("openverse:image/o1", 300), _hit("openverse:image/o2", 1000)],
        "wikimedia": [_hit("wikimedia:image/1", 1000), _hit("wikimedia:image/2", 1200)],
    }

    def search(want: str, _kind: str, provider: str, **_: object) -> fetch.Search:
        if want == "nothing":
            return fetch.Search(provider, [], False, [])
        if want == "down":
            raise KinetixError("the network is down")
        return fetch.Search(provider, found[provider], False, [])

    monkeypatch.setattr(fetch, "search", search)
    monkeypatch.setattr(fetch, "image_size", lambda _: (2000, 1000))
    for hit in (*found["openverse"], *found["wikimedia"]):
        entry = fetch._hit_entry(hit.id)
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(
            json.dumps({"at": time.time(), "hit": dataclasses.asdict(hit)}), encoding="utf-8"
        )
    edit = tmp_path / "edit"
    got = api.gather(str(edit), " Tin robot!; nothing ;down", take=2)
    # o1 is soft (300 px), so the two sharp ones that come first are Commons' 1 and Openverse's 2
    assert net.saved == ["https://x/wikimedia:image/1", "https://x/openverse:image/o2"]
    assert [f.split(" (")[0] for f in got.files] == [
        "#1 assets/tin-robot-1.jpg", "#2 assets/tin-robot-2.jpg",
    ]  # fmt: skip
    assert (edit / "assets" / "tin-robot-1.jpg").is_file()
    assert len((edit / "CREDITS.txt").read_text(encoding="utf-8").splitlines()) == 2
    assert any("nothing found" in n for n in got.notes) and any("down" in n for n in got.notes)
    with pytest.raises(KinetixError, match="0 wants"):
        api.gather(str(edit), " ; ")


def test_a_found_sound_starts_on_its_attack_at_the_level_of_an_effect(tmp_path: Path) -> None:
    rate = 48000
    noise = np.random.default_rng(1).normal(0, 1e-4, (2, rate))  # a second of quiet room...
    noise[:, rate // 2 :] += 0.02 * np.sin(np.arange(rate // 2) * 0.1)  # ...then a faint hit
    raw = tmp_path / "door-1.wav"
    sfx.write_wav(raw, noise)
    folder = tmp_path
    (folder / "CREDITS.txt").write_text("door-1.wav: someone\n", encoding="utf-8")
    out, seconds = fetch.ready_sound(raw)
    heard = np.abs(hear.decode(out)).max(axis=0)
    assert out == raw and seconds == pytest.approx(0.505, abs=0.002)
    assert heard.max() == pytest.approx(fetch.LEVEL, abs=0.02)
    assert int(np.argmax(heard > 0.2)) < 0.008 * rate  # it begins at once
    sfx.write_wav(raw, np.zeros((2, 100)))
    with pytest.raises(KinetixError, match="silent"):
        fetch.ready_sound(raw)
