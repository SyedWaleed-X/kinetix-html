"""V11-14b: the content cache across processes, torn files and a budget (F-17, F-18)."""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from kinetix import cache, paths

HASHER = """
import sys
from pathlib import Path
from kinetix import cache, paths
for f in sorted(Path(sys.argv[1]).glob("*.bin")):
    cache.file_sha256(f)
"""


@pytest.mark.slow
def test_five_processes_hashing_at_once_keep_every_memo_entry(tmp_path: Path) -> None:
    """F-17: 5 processes x 40 files gave 8 PermissionErrors and kept 70 of 200 entries."""
    for n in range(5):
        folder = tmp_path / f"f{n}"
        folder.mkdir()
        for k in range(40):
            (folder / f"{k}.bin").write_bytes(f"{n}-{k}".encode())
    env = dict(os.environ)  # KINETIX_HOME: the suite's isolated cache
    runs = [subprocess.Popen([sys.executable, "-c", HASHER, str(tmp_path / f"f{n}")], env=env,
                             stderr=subprocess.PIPE) for n in range(5)]  # fmt: skip
    errors = [r.communicate(timeout=120)[1] for r in runs]
    assert all(r.returncode == 0 for r in runs), errors
    started = time.perf_counter()
    for f in tmp_path.rglob("*.bin"):
        assert cache.memo_of(f) == hashlib.sha256(f.read_bytes()).hexdigest(), f
    assert time.perf_counter() - started < 5


def test_a_torn_memo_entry_is_a_miss_not_an_error(tmp_path: Path) -> None:
    f = tmp_path / "a.bin"
    f.write_bytes(b"abc")
    truth = hashlib.sha256(b"abc").hexdigest()
    assert cache.file_sha256(f) == truth
    entry = cache.memo_entry(f)
    entry.write_bytes(b'{"a')  # a torn write, a foreign editor, a bad disk
    assert cache.memo_of(f) is None and cache.file_sha256(f) == truth
    assert cache.memo_of(f) == truth, "rewritten"


def test_prune_drops_the_least_used_and_never_the_current_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-18: no GC at all (22 GB here). Known answer: 10 x 1 MB segments aged 10..1 days, the
    two OLDEST named by the newest export memo; prune to 5 MB keeps those two, deletes the 5
    oldest others, keeps the 3 newest; a file written now is never pruned."""
    monkeypatch.setenv(paths.ENV_HOME, str(tmp_path))  # a cache of its own: prune is real
    root = paths.cache_dir() / "prune-test"
    seg = root / "segments"
    seg.mkdir(parents=True)
    day = 86400
    files = []
    for k in range(10):
        f = seg / f"s{k}.h264"
        f.write_bytes(b"x" * 2**20)
        os.utime(f, (time.time() - (10 - k) * day, time.time() - (10 - k) * day))
        files.append(f)
    memo = paths.cache_dir() / "exports" / "prune-test.json"
    memo.parent.mkdir(parents=True, exist_ok=True)
    memo.write_text(json.dumps({"out": ["X:/edit/out.mp4"], "segments": [str(files[0]),
                                str(files[1])]}), encoding="utf-8")  # fmt: skip
    older = paths.cache_dir() / "exports" / "prune-old.json"  # an older export of the same out
    older.write_text(json.dumps({"out": ["X:/edit/out.mp4"], "segments": [str(files[2])]}),
                     encoding="utf-8")  # fmt: skip
    os.utime(older, (time.time() - 20 * day, time.time() - 20 * day))
    fresh = seg / "fresh.h264"
    fresh.write_bytes(b"x" * 2**20)
    small = memo.stat().st_size + older.stat().st_size
    deleted, freed, _ = cache.prune(6 * 2**20 + small)
    alive = [f.exists() for f in files]
    assert alive == [True, True, False, False, False, False, False, True, True, True], alive
    assert fresh.exists() and deleted >= 5 and freed >= 5 * 2**20
    assert cache.parse_size("10GB") == 10 * 2**30 and cache.parse_size("500 mb") == 500 * 2**20
    with pytest.raises(Exception, match="not a size"):
        cache.parse_size("lots")


def test_pictures_survive_a_non_ascii_folder(tmp_path: Path) -> None:
    """F-36: a pin's look image was absent in `Łódź 日本` (cv2.imwrite cannot open the path
    on Windows, and says nothing). Known answer: the bytes go through and decode the same."""
    import cv2
    import numpy as np

    from kinetix import sheet

    folder = tmp_path / "Łódź 日本"
    folder.mkdir()
    picture = np.zeros((20, 30, 3), np.uint8)
    picture[:, :15] = (0, 0, 255)
    target = folder / "look.png"
    if sys.platform == "win32":
        assert not cv2.imwrite(str(target), picture), "the old way fails in silence here"
    sheet.write_image(target, picture)
    back = sheet.read_image(target)
    assert back is not None and np.array_equal(back, picture)


LISTENER = """
from kinetix import ears
librosa = ears._librosa()
import numpy as np
clicks = np.zeros(8 * ears.SAMPLE_RATE, np.float32); clicks[:: ears.SAMPLE_RATE // 2] = 1
print(len(ears._tracked(librosa, clicks)[3]))
"""


@pytest.mark.slow
@pytest.mark.skipif(importlib.util.find_spec("librosa") is None, reason="uv sync --extra audio")
def test_the_first_four_listeners_of_a_fresh_install_leave_it_working(tmp_path: Path) -> None:
    """Compiling at the same moment, they left numba files that crash Python ever after."""
    env = os.environ | {paths.ENV_HOME: str(tmp_path)}
    run = [sys.executable, "-c", LISTENER]
    first = [subprocess.Popen(run, env=env, stdout=subprocess.PIPE, text=True) for _ in range(4)]
    heard = [(p.communicate()[0].strip(), p.returncode) for p in first]
    later = subprocess.run(run, env=env, capture_output=True, text=True, check=False)
    assert heard == [("15", 0)] * 4  # a beat per click after the first
    assert (later.stdout.strip(), later.returncode) == ("15", 0)
