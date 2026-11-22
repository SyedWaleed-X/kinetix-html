"""Record live provider replies as test fixtures (C3). The tests never touch the network;
this script is the only thing that does, run by hand when a provider's reply shape changes.

    uv run python bench/fetch_record.py

Openverse, Wikimedia Commons and the Internet Archive need no key, so their fixtures are
real replies (trimmed to 5 results; Commons' second call and one Archive item's file list
recorded too). Pexels/Pixabay/Freesound fixtures are recorded too when their keys are set;
otherwise the hand-built ones (from each provider's documented example) stay.
"""

import json
import sys
import time
from pathlib import Path

from kinetix import fetch

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "fetch"
CASES = [
    ("openverse", "audio", "whoosh"),
    ("openverse", "image", "foggy forest"),
    ("wikimedia", "video", "ocean waves"),
    ("wikimedia", "image", "foggy forest"),
    ("wikimedia", "audio", "thunder"),
    ("archive", "video", "city traffic"),
    ("pexels", "video", "ocean waves"),
    ("pexels", "image", "city night"),
    ("pixabay", "video", "ocean waves"),
    ("pixabay", "image", "city night"),
    ("freesound", "audio", "whoosh"),
]
LISTS = ("results", "photos", "videos", "hits", "pages")


def main() -> None:
    for name, kind, query in CASES:
        provider = fetch.PROVIDERS[name]
        try:
            key = fetch.api_key(provider)
        except fetch.KinetixError as error:
            print(f"skip {name} {kind}: {error}")
            continue
        url, headers = fetch.search_url(provider, kind, query, 0.0, key)
        started = time.perf_counter()
        reply = fetch.request(url, headers)
        took = time.perf_counter() - started
        if reply.status != 200:
            print(f"{name} {kind}: HTTP {reply.status} in {took:.2f} s", file=sys.stderr)
            continue
        doc = json.loads(reply.body)
        for field in LISTS:
            if isinstance(doc.get(field), list):
                doc[field] = doc[field][:5]
                for item in doc[field]:
                    item.pop("tags", None) if name == "openverse" else None
        if name == "archive":
            doc["response"]["docs"] = doc["response"]["docs"][:5]
        if name == "wikimedia":
            doc = fetch.wikimedia_doc(doc)
        if name == "archive" and doc["response"]["docs"]:
            first = fetch.hits_of("archive", kind, doc)[0]
            files = json.loads(fetch.request(first.url, {}).body)
            item = {"metadata": {"licenseurl": files["metadata"].get("licenseurl")}}
            item["files"] = [f for f in files["files"] if f.get("format") != "Thumbnail"]
            (OUT / "archive_item.json").write_bytes(json.dumps(item, indent=1).encode())
        doc["_source"] = f"live reply, {time.strftime('%Y-%m-%d')}, query {query!r}"
        path = OUT / f"{name}_{kind}.json"
        path.write_bytes(json.dumps(doc, indent=1).encode())
        print(f"{name} {kind}: {len(reply.body)} bytes in {took:.2f} s -> {path.name}")


if __name__ == "__main__":
    main()
