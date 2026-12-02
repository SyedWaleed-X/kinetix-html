"""V11-14b: F-45's five items, each with a known answer."""

import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from kinetix import fetch, media, pins, proc
from kinetix.errors import KinetixError


def test_a_download_cut_short_is_an_error_not_a_cached_file(tmp_path: Path) -> None:
    class Short(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", "1000")
            self.end_headers()
            self.wfile.write(b"x" * 400)  # then the connection closes

        def log_message(self, *_args: object) -> None:
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), Short)
    threading.Thread(target=server.handle_request, daemon=True).start()
    with pytest.raises(KinetixError, match="cut short"):
        fetch.save(f"http://127.0.0.1:{server.server_address[1]}/v.mp4", tmp_path / "v.mp4")
    server.server_close()


def test_feed_stops_its_child_when_the_producer_fails() -> None:
    started: list[int] = []

    def chunks():
        yield b"x"
        raise KinetixError("the model failed")

    real = subprocess.Popen

    def spy(*args: object, **kwargs: object) -> subprocess.Popen:
        child = real(*args, **kwargs)  # type: ignore[call-overload]
        started.append(child.pid)
        spy.child = child  # type: ignore[attr-defined]
        return child

    sleeper = [sys.executable, "-c", "import sys, time; sys.stdin.read(); time.sleep(60)"]
    proc.subprocess.Popen = spy  # type: ignore[assignment]
    try:
        with pytest.raises(KinetixError, match="model failed"):
            proc.feed(sleeper, chunks())
    finally:
        proc.subprocess.Popen = real  # type: ignore[assignment]
    assert spy.child.poll() is not None, "the child is not left running"  # type: ignore[attr-defined]


def test_pins_are_known_by_what_they_say_not_their_index() -> None:
    a = {"frame": 10, "text": "hold"}
    b = {"frame": 50, "text": "cut here"}
    seen: set[str] = set()
    assert pins.fresh_pins([a, b], seen) == [0, 1]
    assert pins.fresh_pins([b], seen) == [], "removing a pin re-announces nothing"
    c = {"frame": 90, "text": "cut here"}
    assert pins.fresh_pins([b, c], seen) == [1], "a new pin at a reused index is announced"


def test_a_file_whose_name_starts_with_a_dash_is_a_file(
    clip: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "-dash.mp4").write_bytes(clip.read_bytes())
    monkeypatch.chdir(tmp_path)
    assert media.probe(Path("-dash.mp4")).video is not None


def test_emoji_through_a_pipe_does_not_crash_the_cli(tmp_path: Path, clip: Path) -> None:
    named = tmp_path / "clip 🎬.mp4"
    named.write_bytes(clip.read_bytes())
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env["PYTHONIOENCODING"] = "cp1252"  # what a Windows pipe gets by default
    for extra in ([], ["--json"]):  # the human table printed the name and raised
        done = subprocess.run([sys.executable, "-m", "kinetix.cli", "probe", str(named), *extra],
                              capture_output=True, env=env, timeout=60)  # fmt: skip
        assert done.returncode == 0, done.stderr.decode("utf-8", "replace")[-400:]
    assert "🎬" in json.loads(done.stdout.decode("utf-8"))["path"]
