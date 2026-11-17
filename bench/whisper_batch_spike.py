"""A6 spike: sequential vs batched faster-whisper on CUDA for long speech.

Run: `uv run python bench/whisper_batch_spike.py <short speech clip> [loops] [batch ...]`

The clip is looped `loops` times into one long track. Ground truth is the sequential
transcript of the clip itself: each word of a long transcript is scored against the
reference word nearest its start time modulo the clip length (aligning two long
transcripts of a looped clip pairs loop k with loop k+n and measures nonsense).
Reports wall time, words found, the share whose text matches the reference, and the
median / 95th-percentile start-time error of matching words in milliseconds.
"""

from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

import numpy as np

from kinetix import vendor
from kinetix.ears import WHISPER_RATE, decode_mono

Words = list[tuple[str, float]]


def words(segments) -> Words:  # noqa: ANN001
    return [
        (w.word.strip().lower().strip(".,!?"), w.start) for s in segments for w in s.words or []
    ]


def score(got: Words, ref: Words, period: float) -> str:
    times = np.array([t for _, t in ref])
    hits, errors = 0, []
    for text, start in got:
        phase = start % period
        k = int(np.argmin(np.abs(times - phase)))
        if ref[k][0] == text:
            hits += 1
            errors.append(abs(times[k] - phase) * 1000)
    errors.sort()
    p95 = errors[int(0.95 * (len(errors) - 1))] if errors else 0.0
    return (f"{len(got)} words, text {hits / max(len(got), 1):.3f}, start error median "
            f"{statistics.median(errors) if errors else 0:.0f} ms, p95 {p95:.0f} ms")  # fmt: skip


def main() -> None:
    clip = decode_mono(Path(sys.argv[1]), WHISPER_RATE)
    loops = int(sys.argv[2]) if len(sys.argv) > 2 else 50
    sizes = [int(x) for x in sys.argv[3:]] or [8, 16]
    if vendor.load_runtime("cuda12_cublas"):
        raise SystemExit("cuBLAS 12 missing: uv run kinetix models --download")
    from faster_whisper import BatchedInferencePipeline, WhisperModel

    period = len(clip) / WHISPER_RATE
    long = np.tile(clip, loops)
    model = WhisperModel("small", device="cuda", compute_type="float16")
    ref = words(model.transcribe(clip, word_timestamps=True, vad_filter=True)[0])
    print(f"reference: {len(ref)} words in {period:.2f} s; track {len(long) / WHISPER_RATE:.0f} s")
    t = time.perf_counter()
    got = words(model.transcribe(long, word_timestamps=True, vad_filter=True)[0])
    print(f"sequential: {time.perf_counter() - t:6.1f} s, {score(got, ref, period)}", flush=True)
    batched = BatchedInferencePipeline(model=model)
    for size in sizes:
        t = time.perf_counter()
        segments = batched.transcribe(long, word_timestamps=True, vad_filter=True, batch_size=size)[
            0
        ]
        got = words(segments)
        print(
            f"batch {size:>2}:   {time.perf_counter() - t:6.1f} s, {score(got, ref, period)}",
            flush=True,
        )


if __name__ == "__main__":
    main()
