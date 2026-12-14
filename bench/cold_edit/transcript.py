"""Where a cold agent spent its run, from its Claude Code transcript (subagents/agent-*.jsonl).

    uv run python bench/cold_edit/transcript.py <agent.jsonl> [--json]

Reports turns (assistant messages), tool calls by kind, failed calls (an error result or a
non-zero exit), doc reads (which repo docs, how often), engine-source reads (a sign the docs
did not say it: every one is a doc gap), wall time per kind (tool_use -> its result) and the
slowest calls. Commands are classified by what they run: `kinetix <capability>`, the meter,
ffmpeg/ffprobe, a doc read, a source read, a file write, other.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

DOCS = re.compile(
    r"\b(AGENTS|WORKFLOW|EDIT_PLAYBOOK|SKILL|HANDOFF|ENGINE|ARCHITECTURE|README|resources|CLAUDE)\.md"
)
SOURCE = re.compile(r"src[/\\]kinetix[/\\][\w/\\]+\.(?:py|js|glsl|html)")
KINETIX = re.compile(r"\bkinetix(?:\.exe)?\s+([a-z][a-z-]+)")


def _when(stamp: str) -> float:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def kind_of(name: str, args: dict) -> str:
    """One label per tool call: what it was spent on."""
    text = " ".join(str(v) for v in args.values())  # raw paths: json.dumps doubles backslashes
    if name in ("Read", "Grep", "Glob"):
        if re.search(r"\.(png|jpe?g|webp)\b", text, re.I):
            return "look"  # a contact sheet, a frame, a watch sheet: judging pictures
        if SOURCE.search(text):
            return "read:source"
        return "read:doc" if DOCS.search(text) else "read:other"
    if name in ("Write", "Edit", "NotebookEdit"):
        return "write"
    if name != "Bash" and name != "PowerShell":
        return f"tool:{name}"
    command = str(args.get("command", ""))
    if m := KINETIX.search(command):
        return f"kinetix:{m.group(1)}"
    if "edit_meter" in command:
        return "meter"
    if re.search(r"\bff(mpeg|probe)\b", command):
        return "ffmpeg"
    if SOURCE.search(command):
        return "read:source"
    if DOCS.search(command) and re.search(
        r"\b(cat|sed|head|grep|less|type|Get-Content)\b", command
    ):
        return "read:doc"
    return "shell:other"


def failed(result: dict) -> bool:
    if result.get("is_error"):
        return True
    text = json.dumps(result.get("content", ""))
    return bool(re.search(r"Exit code [1-9]|Traceback \(most recent|KinetixError|error:", text))


def summarise(path: Path) -> dict:
    calls: dict[str, dict] = {}
    turns = 0
    first = last = None
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        stamp = row.get("timestamp")
        if stamp:
            t = _when(stamp)
            first = t if first is None else min(first, t)
            last = t if last is None else max(last, t)
        message = row.get("message") or {}
        content = message.get("content")
        if not isinstance(content, list):
            continue
        if message.get("role") == "assistant":
            turns += 1
            for block in content:
                if block.get("type") == "tool_use":
                    args = block.get("input") or {}
                    calls[block["id"]] = {
                        "kind": kind_of(block.get("name", ""), args),
                        "what": (
                            args.get("command")
                            or args.get("file_path")
                            or args.get("pattern")
                            or ""
                        )[:120],
                        "at": _when(stamp) if stamp else 0.0,
                    }
        else:
            for block in content:
                if block.get("type") == "tool_result" and block.get("tool_use_id") in calls:
                    call = calls[block["tool_use_id"]]
                    call["took"] = (_when(stamp) - call["at"]) if stamp and call["at"] else 0.0
                    call["failed"] = failed(block)
    by_kind: Counter[str] = Counter(c["kind"] for c in calls.values())
    seconds: defaultdict[str, float] = defaultdict(float)
    for c in calls.values():
        seconds[c["kind"]] += c.get("took", 0.0)
    docs = Counter(
        m.group(0)
        for c in calls.values()
        if c["kind"] == "read:doc"
        for m in [DOCS.search(c["what"])]
        if m
    )
    return {
        "wall_min": round(((last or 0) - (first or 0)) / 60, 1),
        "turns": turns,
        "tool_calls": len(calls),
        "failed": [f"{c['kind']}: {c['what'][:90]}" for c in calls.values() if c.get("failed")],
        "by_kind": dict(by_kind.most_common()),
        "tool_min_by_kind": {
            k: round(v / 60, 1) for k, v in sorted(seconds.items(), key=lambda kv: -kv[1])
        },
        "docs_read": dict(docs),
        "source_reads": [c["what"][:90] for c in calls.values() if c["kind"] == "read:source"],
        "slowest": [
            f"{round(c.get('took', 0))} s {c['kind']}: {c['what'][:70]}"
            for c in sorted(calls.values(), key=lambda c: -c.get("took", 0))[:6]
        ],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("transcript", nargs="+")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    for path in a.transcript:
        rep = summarise(Path(path))
        if a.json:
            print(json.dumps(rep))
            continue
        print(f"== {Path(path).name}")
        for k, v in rep.items():
            print(f"{k:18} {v}")


if __name__ == "__main__":
    main()
