"""Gemini hearing (ADR-112): wire shape, fallback on 429/503, the cache key, the local fallback.
A real loopback HTTP server stands in for Google, so status and header parsing are exercised;
no test touches the network or needs a key."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest

from kinetix import gemini, lyrics, paths

KEY = "test-key-never-on-disk"
WORDS = {"steps": [{"type": "model_output", "content": [{"type": "text", "text": "a b",
         "annotations": [{"type": "word_info", "text": "a", "start_offset": "1.250s",
                          "end_offset": "1.5s"},
                         {"type": "word_info", "text": "b", "start_offset": "2s",
                          "end_offset": "2.4s"}]}]}]}  # fmt: skip


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict]:
    """A fake Interactions endpoint: replies per model from `script`, logs every request."""
    seen: dict = {"requests": [], "script": {}}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen["requests"].append(
                (body, {k.lower(): v for k, v in self.headers.items()}, self.path)
            )
            status, reply, headers = seen["script"].get(body["model"], (200, WORDS, {}))
            data = json.dumps(reply).encode()
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(gemini, "URL", f"http://127.0.0.1:{server.server_port}/v1beta/interactions")
    monkeypatch.setenv(gemini.ENV, KEY)
    try:
        yield seen
    finally:
        server.shutdown()


def busy(code: str, wait: str) -> tuple[int, dict, dict]:
    status = 429 if code == "too_many_requests" else 503
    return status, {"error": {"message": "x", "code": code}}, {"Retry-After": wait}


def test_a_429_and_a_503_fall_through_to_the_next_model_and_say_why(
    google: dict, tmp_path: Path
) -> None:
    audio = tmp_path / "a.mp3"
    audio.write_bytes(b"ID3fake")
    google["script"] = {"m1": busy("too_many_requests", "67538"),
                        "m2": busy("service_unavailable", "30")}  # fmt: skip
    got = gemini.hear(audio, "sha-fallback", models=("m1", "m2", "m3"))
    assert got.model == "m3" and got.words == [(1.25, 1.5, "a"), (2.0, 2.4, "b")]
    assert got.tried == [
        "m1: 429 too_many_requests, retry after 67538 s",
        "m2: 503 service_unavailable, retry after 30 s",
    ]
    body, headers, _ = google["requests"][0]
    assert headers["x-goog-api-key"] == KEY and KEY not in json.dumps(body)
    assert body["store"] is False, "Google must not keep the song"


def test_the_answer_is_cached_by_sha_model_and_prompt_version_and_never_holds_the_key(
    google: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio = tmp_path / "a.mp3"
    audio.write_bytes(b"ID3fake")
    first = gemini.hear(audio, "sha-cache", models=("gemini-3.5-transcribe",))
    again = gemini.hear(Path("gone.mp3"), "sha-cache", models=("gemini-3.5-transcribe",))
    assert again.words == first.words and again.seconds == 0.0 and len(google["requests"]) == 1
    assert gemini.cached("sha-cache", ("gemini-3.5-transcribe",)) == "gemini-3.5-transcribe"
    assert gemini.cached("sha-other", ("gemini-3.5-transcribe",)) == ""
    monkeypatch.setattr(gemini, "PROMPT_VERSION", gemini.PROMPT_VERSION + 1)
    assert gemini.cached("sha-cache", ("gemini-3.5-transcribe",)) == "", "a new prompt asks again"
    # Only what this module writes (other workers hold the browser's lock files open).
    for path in (paths.cache_dir() / "analysis").rglob("*.gemini.json"):
        if path.is_file():
            assert KEY.encode() not in path.read_bytes(), path


def test_no_key_raises_naming_the_fix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(gemini.ENV, raising=False)
    with pytest.raises(gemini.GeminiError, match="GEMINI_API_KEY"):
        gemini.hear(Path("x.mp3"), "sha-nokey", models=("m",))


def test_chat_models_get_a_schema_and_their_json_is_parsed() -> None:
    body = gemini.request_body("gemini-4-hydrogen", b"x", "audio/mp3")
    fmt = body["response_format"]
    assert isinstance(fmt, dict) and fmt["mime_type"] == "application/json"
    text = '```json\n{"words": [{"w": "burn", "start": 25.86, "end": 26.2}]}\n```'
    reply = {"steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}]}
    assert gemini.parse("gemini-4-hydrogen", reply) == [(25.86, 26.2, "burn")]
    with pytest.raises(gemini.GeminiError, match="no words"):
        gemini.parse("gemini-4-hydrogen", {"outputs": [{"type": "text", "text": "{}"}]})
    assert gemini._seconds("01:02.5") == 62.5 and gemini._seconds("0.1s") == 0.1


def test_words_are_shared_out_to_the_sung_spans() -> None:
    spans = [(1.0, 4.0), (6.0, 9.0)]
    heard = [(0.7, 1.0, "early"), (3.2, 3.5, "a"), (4.3, 4.6, "slack"), (5.3, 5.5, "gap"),
             (8.9, 9.2, "b")]  # fmt: skip
    assert lyrics.assign(heard, spans) == ["early a slack", "gap b"]
    assert lyrics.assign(heard, []) == []


def test_a_gemini_failure_falls_back_to_the_local_hearer_and_says_so(
    google: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole lyrics door with the GPU models stubbed: Gemini first, Qwen3 on failure,
    each cached under its own hearer so a later working key asks Gemini again."""
    song = tmp_path / "song.wav"
    import soundfile as sf

    sr = lyrics.SR_SEP
    tone = (0.3 * np.sin(np.arange(sr * 4) / sr * 2 * np.pi * 220)).astype(np.float32)
    voice = np.concatenate([np.zeros(sr), tone, np.zeros(sr)])
    sf.write(str(song), np.stack([voice, voice]).T, sr)
    monkeypatch.setattr(lyrics, "separate", lambda _src: (song, 0.0))
    monkeypatch.setattr(lyrics, "_asr", lambda clips: [("local words", "English")] * len(clips))

    def fake_align(clips: list, spans: list, texts: list) -> list[tuple[float, float, str]]:
        return [(a, a + 0.3, w) for (a, _), (t, _) in zip(spans, texts, strict=True)
                for w in t.split()[:1]]  # fmt: skip

    monkeypatch.setattr(lyrics, "align", fake_align)
    monkeypatch.setattr(gemini, "MODELS", ("m1",))
    google["script"] = {"m1": busy("too_many_requests", "60")}
    down = lyrics.transcribe(song)
    assert down.words[0][2] == "local", down
    assert down.heard_by.startswith("qwen3-asr (gemini fell back:") and "429" in down.heard_by
    google["script"] = {}
    up = lyrics.transcribe(song)
    assert up.heard_by == "m1/p1" and up.words[0][2] == "a", up
    monkeypatch.delenv(gemini.ENV)
    assert lyrics.transcribe(song).heard_by == "m1/p1", "a cached answer needs no key"
