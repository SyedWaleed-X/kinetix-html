"""KX-COLD-20 run report: stage wall times, tool time, agent gaps, GPU/CPU use per stage.

    uv run python analyze.py <benchmark folder>

Reads logs/mcp.jsonl (bench/mcp_call.py rows), logs/stages.log ("<epoch> <stage> start|end"),
logs/gpu.csv (nvidia-smi -lms 500, noheader) and logs/cpu.csv (typeperf). Stdlib only.
"""

import csv
import itertools
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

CLIENT_OVERHEAD_S = 1.1  # measured: one bench/mcp_call.py process (import mcp ~1.0 s)


def load_calls(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def load_stages(path: Path, end_of_run: float) -> list[tuple[str, float, float]]:
    if not path.is_file():
        return []
    marks = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 3:
            marks.append((float(parts[0]), parts[1], parts[2]))
    spans, open_at = [], {}
    for t, name, what in sorted(marks):
        if what == "start":
            open_at[name] = t
        elif what == "end" and name in open_at:
            spans.append((name, open_at.pop(name), t))
    spans += [(name, t, end_of_run) for name, t in open_at.items()]  # never closed
    return sorted(spans, key=lambda s: s[1])


def num(text: str) -> float:
    text = text.strip().split()[0] if text.strip() else "0"
    try:
        return float(text)
    except ValueError:
        return 0.0


def load_gpu(path: Path) -> list[tuple[float, dict]]:
    rows = []
    if not path.is_file():
        return rows
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        cols = [c.strip() for c in line.split(",")]
        if len(cols) < 9:
            continue
        try:
            t = datetime.strptime(cols[0], "%Y/%m/%d %H:%M:%S.%f").timestamp()
        except ValueError:
            continue
        rows.append((t, {"gpu": num(cols[1]), "mem_bw": num(cols[2]), "enc": num(cols[3]),
                         "dec": num(cols[4]), "ofa": num(cols[5]), "vram": num(cols[6]),
                         "watts": num(cols[7])}))  # fmt: skip
    return rows


def load_cpu(path: Path) -> list[tuple[float, dict]]:
    rows = []
    if not path.is_file():
        return rows
    with path.open(encoding="utf-8", errors="replace") as f:
        for i, cols in enumerate(csv.reader(f)):
            if i == 0 or len(cols) < 4:
                continue
            try:
                t = datetime.strptime(cols[0], "%m/%d/%Y %H:%M:%S.%f").timestamp()
            except ValueError:
                continue
            rows.append((t, {"cpu": num(cols[1]), "ram_free_mb": num(cols[2]),
                             "disk": num(cols[3])}))  # fmt: skip
    return rows


def window(samples: list[tuple[float, dict]], a: float, b: float, key: str) -> list[float]:
    return [s[key] for t, s in samples if a <= t <= b]


def fmt_stats(values: list[float], unit: str = "") -> str:
    if not values:
        return "-"
    return f"{statistics.mean(values):.0f}{unit} avg / {max(values):.0f}{unit} max"


def main() -> None:
    bench = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    calls = sorted(load_calls(bench / "logs" / "mcp.jsonl"), key=lambda c: c["start"])
    # A run interrupted by a usage limit restarts its server and loggers: read every part.
    gpu = sorted(row for p in sorted((bench / "logs").glob("gpu*.csv")) for row in load_gpu(p))
    cpu = sorted(row for p in sorted((bench / "logs").glob("cpu*.csv")) for row in load_cpu(p))
    end = max([c["end"] for c in calls] + [0.0])
    stages = load_stages(bench / "logs" / "stages.log", end)
    outages = [(a, b) for name, a, b in stages if name == "outage"]
    outage = sum(b - a for a, b in outages)

    def minus_outage(a: float, b: float) -> float:
        return (b - a) - sum(max(0.0, min(b, ob) - max(a, oa)) for oa, ob in outages)

    stages = [s for s in stages if s[0] != "outage"]
    first = min([c["start"] for c in calls] + [s[1] for s in stages] + [end])
    last = max([end] + [s[2] for s in stages])

    print(f"# KX-COLD-20 report: {bench.name}\n")
    tool_s = sum(c["seconds"] for c in calls)
    gaps = [b["start"] - a["end"] for a, b in itertools.pairwise(calls)]
    gaps = [g for g in gaps if g < 600]  # the outage is not agent time
    wall = last - first - outage
    print(
        f"- Run wall (first mark -> last mark, minus {outage:.0f} s outage): {wall:.0f} s ({wall / 60:.1f} min)"
    )
    print(
        f"- MCP calls: {len(calls)}, tool time {tool_s:.0f} s, reply chars "
        f"{sum(c['chars'] for c in calls):,}, errors {sum(1 for c in calls if c['error'])}"
    )
    if gaps:
        print(
            f"- Gaps between calls (agent thinking + writing + client start): sum {sum(gaps):.0f} s, "
            f"median {statistics.median(gaps):.1f} s; client overhead ~{CLIENT_OVERHEAD_S * len(calls):.0f} s"
        )
    busy = [s["gpu"] for t, s in gpu if first <= t <= last]
    if busy:
        print(
            f"- GPU busy (util > 10 %) for {100 * sum(1 for u in busy if u > 10) / len(busy):.0f} % "
            f"of the run; VRAM peak {max(window(gpu, first, last, 'vram')):.0f} MiB"
        )
    cpus = window(cpu, first, last, "cpu")
    if cpus:
        print(
            f"- CPU {fmt_stats(cpus, ' %')}; free RAM min {min(window(cpu, first, last, 'ram_free_mb')):.0f} MB"
        )

    print(
        "\n## Per tool\n| tool | calls | total s | median s | max s | reply chars | errors |\n|---|---|---|---|---|---|---|"
    )
    by_tool = defaultdict(list)
    for c in calls:
        by_tool[c["tool"]].append(c)
    for name, rows in sorted(by_tool.items(), key=lambda kv: -sum(c["seconds"] for c in kv[1])):
        secs = [c["seconds"] for c in rows]
        print(
            f"| {name} | {len(rows)} | {sum(secs):.1f} | {statistics.median(secs):.2f} | {max(secs):.1f} | "
            f"{sum(c['chars'] for c in rows):,} | {sum(1 for c in rows if c['error'])} |"
        )

    print(
        "\n## Per stage\n| stage | wall s | tool s inside | GPU util | VRAM MiB | NVENC / NVDEC | CPU |\n|---|---|---|---|---|---|---|"
    )
    for name, a, b in stages:
        inside = sum(max(0.0, min(c["end"], b) - max(c["start"], a)) for c in calls)
        enc, dec = window(gpu, a, b, "enc"), window(gpu, a, b, "dec")
        encdec = f"{statistics.mean(enc):.0f} / {statistics.mean(dec):.0f} %" if enc else "-"
        print(
            f"| {name} | {minus_outage(a, b):.0f} | {inside:.0f} | {fmt_stats(window(gpu, a, b, 'gpu'), ' %')} | "
            f"{fmt_stats(window(gpu, a, b, 'vram'))} | {encdec} | {fmt_stats(window(cpu, a, b, 'cpu'), ' %')} |"
        )

    print("\n## Slowest calls\n| tool | s | chars | args |\n|---|---|---|---|")
    for c in sorted(calls, key=lambda c: -c["seconds"])[:8]:
        print(f"| {c['tool']} | {c['seconds']:.1f} | {c['chars']} | {json.dumps(c['args'])[:90]} |")
    errors = [c for c in calls if c["error"]]
    if errors:
        print(
            "\n## Errors\n"
            + "\n".join(f"- {c['tool']} {json.dumps(c['args'])[:120]}" for c in errors)
        )


if __name__ == "__main__":
    main()
