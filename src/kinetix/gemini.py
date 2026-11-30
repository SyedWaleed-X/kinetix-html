"""Gemini hearing (ADR-112): what is sung, from Google's Gemini API, when GEMINI_API_KEY is set.

Gemini answers WHAT is sung; our local aligner answers WHEN (lyrics.py). Measured on "Let the
world burn" (BENCHMARKS.md "Gemini hearing"): its own word times are too coarse for type on the
syllable, the text is what it adds. Stdlib HTTP only (no SDK, no CLI at runtime): one POST to the
Interactions API, `store: false`, the key in a header, never in a URL, a log or the cache.

Models are tried in order; a 429, a 5xx, a timeout or an unreadable answer moves to the next one
and the reason is kept, so the caller can say what it fell back from (ENGINE.md: no silent
degradation). Answers are cached by (audio sha256, model, PROMPT_VERSION): the words only.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from kinetix import cache

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
ENV = "GEMINI_API_KEY"
KEY_FIX = 'set GEMINI_API_KEY in your environment (Windows: setx GEMINI_API_KEY "<key>")'
PROMPT_VERSION = 1  # bump when PROMPT, the schema, the request or the audio sent changes
# Order = measured quality on the benchmark (BENCHMARKS.md), then speed. Transcribe models get
# transcription_config with word timestamps; the others get PROMPT + a JSON schema.
MODELS = ("gemini-3.5-transcribe", "gemini-4-hydrogen", "gemini-3.8-flash")
TRANSCRIBERS = frozenset({"gemini-3.5-transcribe"})
TIMEOUT_S = 120.0  # an 81 s song answered in 6-40 s; a hung socket must not hang the pass
MAX_INLINE = 14 * 1024 * 1024  # the API's 20 MB request cap, base64 included
PROMPT = (
    "Transcribe the sung lyrics of this song exactly as sung, word by word, in order, "
    "including repeats and ad-libs that are clearly words. Give each word's start and end "
    "time in seconds from the start of the audio. No punctuation inside words except "
    "apostrophes. If there is no singing, return an empty list."
)
SCHEMA = {
    "type": "object",
    "properties": {
        "words": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "w": {"type": "string"},
                    "start": {"type": "number"},
                    "end": {"type": "number"},
                },
                "required": ["w", "start", "end"],
            },
        }
    },
    "required": ["words"],
}


class GeminiError(Exception):
    """One model's failure: `status` is the HTTP code (0 = network/timeout/parse)."""

    def __init__(self, model: str, status: int, reason: str) -> None:
        super().__init__(f"{model}: {status or 'no answer'} {reason}")
        self.model, self.status, self.reason = model, status, reason


@dataclass(frozen=True, slots=True)
class Heard:
    words: list[tuple[float, float, str]]  # (start s, end s, word), Gemini's own timing
    model: str  # the model that answered
    seconds: float  # 0.0 = cached
    tried: list[str]  # "<model>: <why it was skipped>", in order


def key() -> str:
    """The API key from the environment, or "" (Gemini is optional: never required)."""
    return os.environ.get(ENV, "").strip()


def _mime(path: Path) -> str:
    return {".mp3": "audio/mp3", ".wav": "audio/wav", ".flac": "audio/flac", ".m4a": "audio/mp4",
            ".ogg": "audio/ogg", ".opus": "audio/ogg", ".aac": "audio/aac"}.get(
        path.suffix.lower(), "audio/mp3")  # fmt: skip


def request_body(model: str, audio: bytes, mime: str) -> dict[str, object]:
    """The exact Interactions request for `model` (gemini-api-cli 0.5.0's wire shape)."""
    part = {"type": "audio", "mime_type": mime, "data": base64.b64encode(audio).decode("ascii")}
    body: dict[str, object] = {"model": model, "store": False, "stream": False}
    if model in TRANSCRIBERS:
        body["input"] = [{"type": "user_input", "content": [part]}]
        body["generation_config"] = {
            "transcription_config": {
                "mode": {"type": "verbatim", "timestamp_granularities": ["word"]}
            }
        }
    else:
        text = {"type": "text", "text": PROMPT}
        body["input"] = [{"type": "user_input", "content": [part, text]}]
        body["response_format"] = {
            "type": "text",
            "mime_type": "application/json",
            "schema": SCHEMA,
        }
        body["generation_config"] = {"thinking_level": "low"}
    return body


def _seconds(value: object) -> float:
    """'1.250s', '00:01.25', 1.25 -> 1.25."""
    if isinstance(value, int | float):
        return float(value)
    text = str(value).strip().removesuffix("s")
    if ":" in text:
        mins, _, secs = text.rpartition(":")
        return float(mins or 0) * 60 + float(secs)
    return float(text)


def _texts(reply: dict) -> list[dict]:
    """Every text content item the model produced (steps[].content[] or outputs[])."""
    items: list[dict] = []
    for step in reply.get("steps") or []:
        if step.get("type") in (None, "model_output"):
            items += [c for c in step.get("content") or [] if c.get("type") == "text"]
    items += [c for c in reply.get("outputs") or [] if c.get("type") == "text"]
    return items


def parse(model: str, reply: dict) -> list[tuple[float, float, str]]:
    """Word times out of an Interactions reply: word_info annotations (transcribe models) or
    the JSON the schema asked for. Raises GeminiError(status 0) when neither is there."""
    words: list[tuple[float, float, str]] = []
    texts = _texts(reply)
    for item in texts:
        for note in item.get("annotations") or []:
            if note.get("type") == "word_info":
                start = _seconds(note["start_offset"])
                words.append((start, _seconds(note.get("end_offset", start)), str(note["text"])))
    if not words and model not in TRANSCRIBERS:
        joined = "".join(str(t.get("text", "")) for t in texts)
        found = re.search(r"\{.*\}", joined, re.S)
        try:
            data = json.loads(found.group(0)) if found else {}
        except json.JSONDecodeError as err:
            raise GeminiError(model, 0, f"unreadable JSON ({err.msg})") from err
        if "words" not in data:
            raise GeminiError(model, 0, "no words field in the answer")
        words = [(float(w["start"]), float(w["end"]), str(w["w"])) for w in data["words"]]
    elif not words and texts and any(str(t.get("text", "")).strip() for t in texts):
        raise GeminiError(model, 0, "text without word timestamps")
    cleaned = [(round(a, 3), round(max(a, b), 3), w.strip()) for a, b, w in words if w.strip()]
    return sorted(cleaned)


def call(model: str, body: dict[str, object], api_key: str, timeout: float = TIMEOUT_S) -> dict:
    """POST one interaction. Raises GeminiError naming the HTTP status (429 = quota)."""
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(URL, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("x-goog-api-key", api_key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return json.loads(resp.read())
    except urllib.error.HTTPError as err:
        # Measured 2026-11-30: {"error":{"message":..., "code":"service_unavailable"}} plus a
        # Retry-After header (503 high demand: 30 s; 429 free tier with a 0 quota: 67538 s).
        detail = err.read()[:600].decode("utf-8", "replace")
        code = re.search(r'"(?:code|status)":\s*"([A-Za-z_]+)"', detail)
        wait = err.headers.get("Retry-After") if err.headers else None
        why = (code.group(1) if code else str(err.reason)) + (
            f", retry after {wait} s" if wait else ""
        )
        raise GeminiError(model, err.code, why) from err
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise GeminiError(model, 0, f"network: {err}") from err
    except json.JSONDecodeError as err:
        raise GeminiError(model, 0, "reply was not JSON") from err


def live_models(api_key: str, timeout: float = 5.0) -> list[str]:
    """Model ids this key can call right now (GET models, key in a header). For `doctor`:
    a model in MODELS that is missing here was retired or is not on this key's tier."""
    url = URL.rsplit("/", 1)[0] + "/models?pageSize=1000"
    req = urllib.request.Request(url, method="GET")  # noqa: S310 (https, built from URL)
    req.add_header("x-goog-api-key", api_key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            body = json.loads(resp.read())
    except urllib.error.HTTPError as err:
        raise GeminiError("models", err.code, str(err.reason)) from err
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as err:
        raise GeminiError("models", 0, f"network: {err}") from err
    return [str(m.get("name", "")).removeprefix("models/") for m in body.get("models") or []]


def _memo(audio_sha: str, model: str) -> Path:
    return cache.entry("analysis", cache.key_of("gemini-lyrics", audio_sha, model, PROMPT_VERSION),
                       ".gemini.json")  # fmt: skip


def cached(audio_sha: str, models: tuple[str, ...] = ()) -> str:
    """The first listed model (default MODELS) with a cached answer for this audio, or ""."""
    return next((m for m in models or MODELS if _memo(audio_sha, m).is_file()), "")


def hear(audio: Path, audio_sha: str, models: tuple[str, ...] = ()) -> Heard:
    """Word-timed lyrics of `audio` from the first model that answers. A cached answer from
    any listed model wins (in list order) before the network is touched. Raises GeminiError
    (the last failure; `tried` lists all) when no key is set or every model failed."""
    models = models or MODELS
    for model in models:
        memo = _memo(audio_sha, model)
        if memo.is_file():
            words = [(float(a), float(b), str(w)) for a, b, w in json.loads(memo.read_bytes())]
            return Heard(words, model, 0.0, [])
    api_key = key()
    if not api_key:
        raise GeminiError(models[0] if models else "gemini", 0, f"no key: {KEY_FIX}")
    raw = audio.read_bytes()
    if len(raw) > MAX_INLINE:
        raise GeminiError(models[0], 0, f"audio {len(raw) >> 20} MB > 14 MB inline cap")
    tried: list[str] = []
    status = 0
    for model in models:
        started = time.perf_counter()
        try:
            words = parse(model, call(model, request_body(model, raw, _mime(audio)), api_key))
        except GeminiError as err:
            tried.append(f"{model}: {err.status or 'no answer'} {err.reason}")
            status = err.status
            continue
        memo = _memo(audio_sha, model)
        with cache.atomic_output(memo) as tmp:
            tmp.write_text(json.dumps(words), encoding="utf-8")
        return Heard(words, model, round(time.perf_counter() - started, 2), tried)
    raise GeminiError("every model", status, "; ".join(tried) or "no models listed")
