"""Chars an editing agent reads before its first editing call (ENGINE.md "Bounded context").

    uv run python bench/preread.py

That is AGENTS.md (through CLAUDE.md) and `kinetix start`'s reply, nothing else: cost is context
times turns, so these chars are paid on every turn of every film. The old path was 29,877 chars
and sent agents on to ~60K more. tests/test_doc_budget.py holds the budget.
"""

from __future__ import annotations

import random
from pathlib import Path

from kinetix import start

ROOT = Path(__file__).resolve().parent.parent
BUDGET = 18_000
HANDOFF_BUDGET = 4_000
ROUTES = ("footage", "photos", "talk", "lyric", "nothing")


def preread() -> dict[str, int]:
    """Doc -> chars; the longest route stands for the brief."""
    docs = {n: len((ROOT / n).read_text(encoding="utf-8")) for n in ("AGENTS.md", "CLAUDE.md")}
    always = sum(len(start._part(p)) for p in ("mind", "sdk", "world", "sound", "loop"))
    hand = max(len(start.deal(random.Random(seed))) for seed in range(20))
    return docs | {
        "start": always
        + hand
        + len(start._library())
        + max(len(start._part(f"route_{r}")) for r in ROUTES)
    }


if __name__ == "__main__":
    sizes = preread()
    for name, size in sizes.items():
        print(f"{name:14} {size:6}")
    total = sum(sizes.values())
    print(f"{'TOTAL':14} {total:6}  (budget {BUDGET}: {'ok' if total <= BUDGET else 'OVER'})")
