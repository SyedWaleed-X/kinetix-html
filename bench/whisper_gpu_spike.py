"""A6 spike: faster-whisper on CUDA vs CPU, with CUDA 12 cuBLAS from models/cuda12.

Run: `uv run python bench/whisper_gpu_spike.py <audio or video> [model]`

ctranslate2 4.9 (Windows wheel) loads cublas64_12.dll and the cuDNN 9 sub-libraries by
name; it ships only cudnn64_9.dll. Here cuBLAS comes from the pinned NVIDIA wheel's DLLs
(models/cuda12) and cuDNN from torch's lib folder when torch is installed. Prints wall
time per device and whether both transcripts agree.
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
from importlib.util import find_spec
from pathlib import Path

from kinetix import paths


def main() -> None:
    src = Path(sys.argv[1])
    name = sys.argv[2] if len(sys.argv) > 2 else "small"
    folders = [paths.models_dir() / "cuda12"]
    torch_spec = find_spec("torch")
    if torch_spec and torch_spec.origin:
        folders.append(Path(torch_spec.origin).parent / "lib")
    for folder in folders:
        if folder.is_dir():
            os.add_dll_directory(str(folder))
            print("dll dir", folder, flush=True)
    # ctranslate2 LoadLibrary()s cuBLAS by bare name (the default search ignores
    # add_dll_directory): load it by full path first so the by-name load finds it.
    for dll in ("cublasLt64_12.dll", "cublas64_12.dll"):
        ctypes.WinDLL(str(paths.models_dir() / "cuda12" / dll))
    from faster_whisper import WhisperModel

    from kinetix.ears import WHISPER_RATE, decode_mono

    samples = decode_mono(src, WHISPER_RATE)
    texts = {}
    for device, kind in (("cuda", "float16"), ("cpu", "int8")):
        t = time.perf_counter()
        model = WhisperModel(name, device=device, compute_type=kind)
        loaded = time.perf_counter() - t
        t = time.perf_counter()
        segments, _ = model.transcribe(samples, word_timestamps=True, vad_filter=True)
        words = [w.word.strip() for s in segments for w in s.words or []]
        took = time.perf_counter() - t
        texts[device] = words
        audio_s = len(samples) / WHISPER_RATE
        print(f"{device}: load {loaded:.1f} s, transcribe {took:.2f} s "
              f"({audio_s / took:.0f}x realtime), {len(words)} words", flush=True)  # fmt: skip
        del model
    same = sum(a == b for a, b in zip(texts["cuda"], texts["cpu"], strict=False))
    print(f"words equal: {same}/{max(len(t) for t in texts.values())}", flush=True)


if __name__ == "__main__":
    main()
