"""Gemini hearing shootout (ADR-112): which model hears a loud song best, and does its own
timing, our aligner, or a snap to vocal onsets put the words on the frame?

    uv run python bench/gemini_lyrics_bench.py --song <song.mp3> --truth <truth.json> --out <dir>
        [--models gemini-3.5-transcribe,gemini-4-hydrogen,...] [--inputs mix,stem]

truth.json is the KX-COLD-20 answer key (../kinetix-work/kx-cold-20/, never committed): words
with onsets in song seconds over a window. Prints and writes numbers only (results.json/.md);
heard words go to <out>/heard/ next to the key, outside the repo (copyright: AGENTS.md).

Variants per (model, input):
  raw     Gemini's own word times
  hybrid  Gemini's words, timed by our Qwen3 forced aligner on the vocal stem
  snap    hybrid onsets moved to the nearest vocal onset peak within SNAP_S
and the local baseline (Qwen3-ASR + the same aligner) once.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import time
from pathlib import Path

import numpy as np

from kinetix import gemini, lyrics, media
from kinetix.proc import require, run_bytes

SNAP_S = 0.06  # a vowel onset this close to an aligner time is the same event (3.6 frames)
RETRIES = 4  # a 503 "high demand" says retry after 30 s; a 429 with a 0 quota never clears


def norm(word: str) -> str:
    return re.sub(r"[^a-z0-9']", "", word.lower().replace(chr(0x2019), "'"))


def edit_ops(
    ref: list[tuple[float, str]], hyp: list[tuple[float, str]], within_s: float = 1.0
) -> tuple[int, int, int, list[tuple[int, int]]]:
    """Levenshtein alignment of (onset s, word) lists: (substitutions, deletions, insertions,
    matched index pairs). A word matches only when it is the same word within `within_s`: a
    right word sung a line later is an error, and a repeated chorus word cannot pair with the
    wrong repeat (that artefact gave a 229-frame "error" before this rule)."""

    def same(i: int, j: int) -> bool:
        return ref[i][1] == hyp[j][1] and abs(ref[i][0] - hyp[j][0]) <= within_s

    n, m = len(ref), len(hyp)
    d = np.zeros((n + 1, m + 1), dtype=np.int32)
    d[:, 0], d[0, :] = np.arange(n + 1), np.arange(m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if same(i - 1, j - 1) else 1
            d[i, j] = min(d[i - 1, j] + 1, d[i, j - 1] + 1, d[i - 1, j - 1] + cost)
    i, j, subs, dels, ins, pairs = n, m, 0, 0, 0, []
    while i or j:
        if i and j and d[i, j] == d[i - 1, j - 1] + (not same(i - 1, j - 1)):
            if same(i - 1, j - 1):
                pairs.append((i - 1, j - 1))
            else:
                subs += 1
            i, j = i - 1, j - 1
        elif i and d[i, j] == d[i - 1, j] + 1:
            dels, i = dels + 1, i - 1
        else:
            ins, j = ins + 1, j - 1
    return subs, dels, ins, pairs[::-1]


def score(truth: dict, heard: list[tuple[float, float, str]]) -> dict[str, float]:
    """Word error rate over the key's window and onset error in frames on matched words."""
    lo, hi, fps = truth["window"]["from"], truth["window"]["to"], truth["fps"]
    ref = [(max(lo, w["onset_s"]), norm(w["text"]), w["confidence"]) for w in truth["words"]]
    hyp = [(a, norm(w)) for a, _, w in heard if lo - 0.5 <= a <= hi + 0.5 and norm(w)]
    subs, dels, ins, pairs = edit_ops([(r[0], r[1]) for r in ref], hyp)
    ts, td, ti, _ = edit_ops([(r[0], r[1]) for r in ref], hyp, within_s=1e9)
    signed = [(hyp[j][0] - ref[i][0]) * fps for i, j in pairs]
    err = [abs(e) for e in signed]
    high = [abs(hyp[j][0] - ref[i][0]) * fps for i, j in pairs if ref[i][2] == "high"]

    def pct(xs: list[float], q: float) -> float:
        return round(float(np.percentile(xs, q)), 2) if xs else float("nan")

    return {
        "wer_text": round((ts + td + ti) / len(ref), 3),  # the words alone
        "wer": round((subs + dels + ins) / len(ref), 3),  # a word > 1 s off counts as wrong
        "matched": len(pairs),
        "of": len(ref),
        "median_f": pct(err, 50),
        "p90_f": pct(err, 90),
        "max_f": round(max(err), 1) if err else float("nan"),
        "within1_pct": round(100 * sum(e <= 1.0 for e in err) / len(err), 1) if err else 0.0,
        "bias_f": pct(signed, 50),  # signed median: < 0 = early
        "spread_f": round(pct(signed, 75) - pct(signed, 25), 2) if signed else float("nan"),
        "high_median_f": pct(high, 50),
        "high_n": len(high),
    }


def onset_peaks(voc16k: np.ndarray) -> np.ndarray:
    import librosa

    return librosa.onset.onset_detect(
        y=voc16k, sr=lyrics.SR_ASR, hop_length=160, units="time", backtrack=False
    )


def snap(
    words: list[tuple[float, float, str]], peaks: np.ndarray
) -> list[tuple[float, float, str]]:
    out = []
    for a, b, w in words:
        k = int(np.argmin(np.abs(peaks - a))) if len(peaks) else -1
        moved = float(peaks[k]) if k >= 0 and abs(peaks[k] - a) <= SNAP_S else a
        out.append((moved, max(b, moved), w))
    return out


def ask(model: str, audio: Path) -> tuple[list[tuple[float, float, str]], float, list[str]]:
    """One model's words with retries on 503 (honouring Retry-After <= 60 s); the reasons."""
    raw, events = audio.read_bytes(), []
    for _ in range(RETRIES):
        started = time.perf_counter()
        try:
            reply = gemini.call(model, gemini.request_body(model, raw, "audio/mp3"), gemini.key())
            return gemini.parse(model, reply), time.perf_counter() - started, events
        except gemini.GeminiError as err:
            events.append(f"{err.status} {err.reason}")
            wait = re.search(r"retry after (\d+)", err.reason)
            if err.status != 503 or not wait or int(wait.group(1)) > 60:
                break
            time.sleep(int(wait.group(1)))
    return [], float("nan"), events


def rescore(out: Path, truth: dict, song: Path) -> None:
    """Re-score every saved word list with the current scorer (no API, no GPU but onsets)."""
    vocals, _ = lyrics.separate(song)
    peaks = onset_peaks(lyrics._decode(vocals, lyrics.SR_ASR, 1)[0])
    old = {(r["model"], r["input"]): r for r in json.loads((out / "results.json").read_text())}
    rows = []
    for path in sorted((out / "heard").glob("*.json")):
        words = [(float(a), float(b), str(w)) for a, b, w in json.loads(path.read_text("utf-8"))]
        variant = path.name.endswith(".hybrid.json")  # model names hold dots: match the suffix
        name = path.name.removesuffix(".json").removesuffix(".hybrid")
        model, _, kind = (
            name.rpartition("_") if name != "local" else ("qwen3-asr (local)", "", "stem")
        )
        meta = old.get((model, kind), {})
        variants = (
            {"raw": words, "raw_snap": snap(words, peaks)}
            if not variant and name != "local"
            else {"hybrid": words, "snap": snap(words, peaks)}
        )
        for v, ws in variants.items():
            rows.append({"model": model, "input": kind, "variant": v,
                         "seconds": meta.get("seconds"), "events": meta.get("events", []),
                         **score(truth, ws)})  # fmt: skip
    (out / "rescored.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    keys = ["wer", "matched", "median_f", "p90_f", "max_f", "within1_pct", "bias_f", "spread_f"]
    print("| model | input | variant | s | " + " | ".join(keys) + " |")
    for r in rows:
        print(
            f"| {r['model']} | {r['input']} | {r['variant']} | {r['seconds']} | "
            + " | ".join(str(r[k]) for k in keys)
            + " |"
        )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--song", required=True)
    ap.add_argument("--truth", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--models", default=",".join(gemini.MODELS))
    ap.add_argument("--inputs", default="mix,stem")
    ap.add_argument("--no-local", action="store_true")
    ap.add_argument("--rescore", action="store_true", help="score saved words, call nothing")
    args = ap.parse_args()
    song, out = Path(args.song), Path(args.out)
    if args.rescore:
        rescore(out, json.loads(Path(args.truth).read_text(encoding="utf-8")), song)
        return
    (out / "heard").mkdir(parents=True, exist_ok=True)
    truth = json.loads(Path(args.truth).read_text(encoding="utf-8"))
    vocals, _ = lyrics.separate(song)
    voc = lyrics._decode(vocals, lyrics.SR_ASR, 1)[0]
    spans = lyrics.segments(voc)
    clips = [voc[int(a * lyrics.SR_ASR) : int(b * lyrics.SR_ASR)] for a, b in spans]
    peaks = onset_peaks(voc)
    ffmpeg = require("ffmpeg", fix="install ffmpeg")
    audio = {
        "mix": out / "mix16k.mp3",
        "stem": lyrics._gemini_audio(vocals, media.probe(song).sha256),
    }
    if not audio["mix"].is_file():
        run_bytes([ffmpeg, "-v", "error", "-i", str(song), "-ac", "1", "-ar", "16000",
                   "-b:a", "48k", "-y", str(audio["mix"])], timeout=120.0)  # fmt: skip
    results: list[dict] = []
    res_path = out / "results.json"
    if res_path.is_file():
        results = json.loads(res_path.read_text(encoding="utf-8"))

    def record(row: dict) -> None:
        results[:] = [r for r in results if (r["model"], r["input"], r["variant"])
                      != (row["model"], row["input"], row["variant"])] + [row]  # fmt: skip
        res_path.write_text(json.dumps(results, indent=1), encoding="utf-8")
        print(json.dumps(row), flush=True)

    if not args.no_local:
        started = time.perf_counter()
        texts = lyrics._asr(clips)
        asr_s = time.perf_counter() - started
        words = lyrics.align(clips, spans, texts)
        al_s = time.perf_counter() - asr_s - started
        (out / "heard" / "local.json").write_text(json.dumps(words), encoding="utf-8")
        record({"model": "qwen3-asr (local)", "input": "stem", "variant": "hybrid",
                "seconds": round(asr_s, 1), "align_s": round(al_s, 1), "events": [],
                **score(truth, words)})  # fmt: skip
        record({"model": "qwen3-asr (local)", "input": "stem", "variant": "snap",
                "seconds": round(asr_s, 1), "events": [],
                **score(truth, snap(words, peaks))})  # fmt: skip
    for model in args.models.split(","):
        for kind in args.inputs.split(","):
            heard, secs, events = ask(model, audio[kind])
            base = {"model": model, "input": kind, "seconds": round(secs, 1), "events": events}
            if not heard:
                record({**base, "variant": "raw", "wer": float("nan")})
                continue
            tag = f"{model}_{kind}"
            (out / "heard" / f"{tag}.json").write_text(json.dumps(heard), encoding="utf-8")
            record({**base, "variant": "raw", **score(truth, heard)})
            record({**base, "variant": "raw_snap", **score(truth, snap(heard, peaks))})
            started = time.perf_counter()
            words = lyrics.align(clips, spans, [(t, "") for t in lyrics.assign(heard, spans)])
            al = round(time.perf_counter() - started, 1)
            (out / "heard" / f"{tag}.hybrid.json").write_text(json.dumps(words), encoding="utf-8")
            record({**base, "variant": "hybrid", "align_s": al, **score(truth, words)})
            record({**base, "variant": "snap", **score(truth, snap(words, peaks))})
    print(
        "median of medians:",
        statistics.median(
            [r["median_f"] for r in results if r.get("median_f") == r.get("median_f")] or [0]
        ),
    )


if __name__ == "__main__":
    main()
