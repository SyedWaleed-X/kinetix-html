"""V11-14 One writer: one locked, revisioned, authored log; undo is a cursor (ADR-106).

Known answers from the audit (PLAN.md F-10, F-11): 2 processes x 50 patches left 50 of 100;
0 -> 1 -> 2 -> 1 and six undos went 2, 1, 2, 1, 2, 1, never back to 0."""

import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import pytest

from kinetix import api, timeline
from kinetix.errors import KinetixError

WRITER = """
import json, sys
from kinetix import api
folder, name, count = sys.argv[1], sys.argv[2], int(sys.argv[3])
for n in range(count):
    api.patch(folder, json.dumps([{"op": "add", "path": "/items/-", "value": f"{name}-{n}"}]))
"""


def _folder(tmp_path: Path, doc: timeline.Json) -> Path:
    (tmp_path / "edit.html").write_text("<!doctype html>", encoding="utf-8")
    (tmp_path / "timeline.json").write_bytes(timeline.dumps(doc).encode())
    return tmp_path


def _doc(folder: Path) -> timeline.Json:
    return json.loads((folder / "timeline.json").read_bytes())


def _env() -> dict[str, str]:
    return {**os.environ, "PYTHONIOENCODING": "utf-8"}


@pytest.mark.slow
def test_four_processes_patching_at_once_lose_nothing(tmp_path: Path) -> None:
    folder = _folder(tmp_path, {"items": []})
    writers = [
        subprocess.Popen([sys.executable, "-c", WRITER, str(folder), f"p{i}", "100"], env=_env())
        for i in range(4)
    ]
    assert all(w.wait(timeout=240) == 0 for w in writers)
    items = _doc(folder)["items"]
    assert sorted(items) == sorted(f"p{i}-{n}" for i in range(4) for n in range(100))
    revs = [e.rev for e in timeline.log(folder)]
    assert revs == list(range(1, 401)), "one revision per patch, in order, none twice"


def test_undo_is_a_cursor_not_a_content_search(tmp_path: Path) -> None:
    folder = _folder(tmp_path, {"v": 0})
    for value in (1, 2, 1):
        api.patch(str(folder), json.dumps({"op": "replace", "path": "/v", "value": value}))
    seen = []
    for _ in range(6):
        done = api.undo(str(folder))
        seen.append(_doc(folder)["v"] if done.done else None)
    assert seen == [2, 1, 0, None, None, None]
    assert api.undo(str(folder), redo=True).done and _doc(folder)["v"] == 1
    assert api.undo(str(folder), redo=True).done and _doc(folder)["v"] == 2
    assert api.undo(str(folder), redo=True).done and _doc(folder)["v"] == 1
    assert not api.undo(str(folder), redo=True).done


def test_undo_is_per_author_and_names_a_conflict(tmp_path: Path) -> None:
    folder = _folder(tmp_path, {"a": 0, "b": 0, "c": 0})

    def put(path: str, value: int, author: str) -> None:
        ops = json.dumps({"op": "replace", "path": path, "value": value})
        api.patch(str(folder), ops, author=author)

    put("/a", 1, "agent")
    put("/b", 1, "you")
    assert api.undo(str(folder), author="agent").done
    assert _doc(folder) == {"a": 0, "b": 1, "c": 0}, "the agent's change only"
    put("/c", 1, "agent")
    put("/c", 2, "you")
    with pytest.raises(KinetixError, match=r"/c.*you"):
        api.undo(str(folder), author="agent")
    assert _doc(folder)["c"] == 2
    assert [e.author for e in timeline.log(folder)] == ["agent", "you", "agent", "agent", "you"]


def test_a_stale_base_rebases_unless_it_touches_what_changed(tmp_path: Path) -> None:
    folder = _folder(tmp_path, {"a": 0, "b": 0, "cuts": [{"at": 0}, {"at": 1}]})
    base = api.patch(str(folder), '{"op": "replace", "path": "/a", "value": 1}').rev
    api.patch(str(folder), '{"op": "replace", "path": "/a", "value": 2}')
    late = api.patch(str(folder), '{"op": "replace", "path": "/b", "value": 5}', base_rev=base)
    assert late.changed and _doc(folder)["b"] == 5 and late.rev == base + 2
    with pytest.raises(KinetixError, match=r"/a.*rev 2"):
        api.patch(str(folder), '{"op": "replace", "path": "/a", "value": 9}', base_rev=base)
    api.patch(str(folder), '{"op": "remove", "path": "/cuts/0"}')
    with pytest.raises(KinetixError, match="/cuts"):  # indices moved under it
        api.patch(str(folder), '{"op": "replace", "path": "/cuts/1/at", "value": 3}', base_rev=3)


def test_a_torn_log_line_is_cut_and_a_lagging_file_rolls_forward(tmp_path: Path) -> None:
    folder = _folder(tmp_path, {"v": 0})
    api.patch(str(folder), '{"op": "replace", "path": "/v", "value": 1}')
    log = timeline.history_dir(folder) / "log.jsonl"
    with log.open("ab") as out:
        out.write(b'{"rev": 2, "kind": "pat')  # killed mid-append
    assert api.undo(str(folder)).done and _doc(folder)["v"] == 0
    assert all(json.loads(line) for line in log.read_text(encoding="utf-8").splitlines())
    # Killed after the log line, before the file: the log is the truth.
    api.patch(str(folder), '{"op": "replace", "path": "/v", "value": 7}')
    (folder / "timeline.json").write_bytes(timeline.dumps({"v": 0}).encode())
    api.patch(str(folder), '{"op": "add", "path": "/w", "value": 1}')
    assert _doc(folder) == {"v": 7, "w": 1}


LOOP = """
import json, sys
from kinetix import api
folder, k = sys.argv[1], sys.argv[2]
n = 0
while True:
    api.patch(folder, json.dumps([{"op": "add", "path": "/items/-", "value": f"{k}-{n}"}]))
    n += 1
"""


def chaos(folder: Path, kills: int, seed: int = 7) -> None:
    """Kill a patching process at a random moment ``kills`` times. After each: the file is
    readable, and once the next writer recovers it holds exactly the log's patches, in
    order (the log is the truth; only the patch in flight can be lost). The test runs a
    few kills; bench/v11_14_chaos.py runs 200."""
    rng = random.Random(seed)  # noqa: S311 (timing jitter, not secrets)
    log = timeline.history_dir(folder) / "log.jsonl"
    for k in range(kills):
        before = len(timeline.log(folder))
        child = subprocess.Popen([sys.executable, "-c", LOOP, str(folder), str(k)], env=_env())
        deadline = time.monotonic() + 30
        while not log.is_file() or len(timeline.log(folder)) < before + 2:
            assert child.poll() is None and time.monotonic() < deadline
            time.sleep(0.005)
        time.sleep(rng.uniform(0, 0.03))
        child.kill()  # TerminateProcess / SIGKILL: no handler, no flush
        child.wait()
        timeline.read(folder / "timeline.json")  # valid JSON without any repair
        timeline.recover(folder / "timeline.json")
        logged = [e.ops[0]["value"] for e in timeline.log(folder) if e.kind == "patch"]
        assert _doc(folder)["items"] == logged


@pytest.mark.slow
def test_a_writer_killed_mid_patch_never_leaves_a_broken_file(tmp_path: Path) -> None:
    chaos(_folder(tmp_path, {"items": []}), 10)
