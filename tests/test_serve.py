"""Loopback server: range requests, isolation headers, traversal safety."""

import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from kinetix.serve import parse_range, serve


@pytest.mark.parametrize(
    ("header", "size", "expected"),
    [
        ("bytes=0-3", 10, (0, 3)),
        ("bytes=4-", 10, (4, 9)),
        ("bytes=-3", 10, (7, 9)),
        ("bytes=0-99", 10, (0, 9)),
        ("bytes=10-", 10, None),
        ("bytes=-", 10, None),
        (None, 10, None),
        ("items=0-1", 10, None),
    ],
)
def test_parse_range(header: str | None, size: int, expected: tuple[int, int] | None) -> None:
    assert parse_range(header, size) == expected


def test_serves_routes_files_and_ranges(tmp_path: Path) -> None:
    (tmp_path / "clip.bin").write_bytes(bytes(range(100)))
    with serve(routes={"/": (b"<p>hi</p>", "text/html")}, root=tmp_path) as server:
        assert server.origin.startswith("http://127.0.0.1:")
        with urllib.request.urlopen(server.url("/")) as response:
            assert response.read() == b"<p>hi</p>"
            assert response.headers["Cross-Origin-Opener-Policy"] == "same-origin"
            assert response.headers["Cross-Origin-Embedder-Policy"] == "require-corp"
        request = urllib.request.Request(server.url("clip.bin"), headers={"Range": "bytes=10-19"})
        with urllib.request.urlopen(request) as response:
            assert response.status == 206
            assert response.headers["Content-Range"] == "bytes 10-19/100"
            assert response.read() == bytes(range(10, 20))


def test_blocks_path_traversal(tmp_path: Path) -> None:
    root = tmp_path / "public"
    root.mkdir()
    (tmp_path / "secret.txt").write_text("nope")
    with serve(root=root) as server, pytest.raises(urllib.error.HTTPError) as excinfo:
        urllib.request.urlopen(server.url("%2e%2e/secret.txt"))
    assert excinfo.value.code == 404


def test_closing_a_server_does_not_wait_out_a_poll() -> None:
    # A session closes its oldest tab (and that tab's server) for every new edit it opens;
    # at socketserver's default 0.5 s poll each close waited ~0.25 s (bench/bench_look.py).
    closes = []
    for _ in range(5):
        with serve(routes={"/a": (b"x", "text/plain")}) as server:
            with urllib.request.urlopen(server.url("a"), timeout=5) as reply:
                assert reply.read() == b"x"
            started = time.perf_counter()
        closes.append(time.perf_counter() - started)
    assert max(closes) < 0.15, closes
