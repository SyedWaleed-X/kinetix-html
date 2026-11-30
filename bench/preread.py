"""Chars an editing agent reads before its first editing call (AGENTS.md "Bounded context").

    uv run python bench/preread.py            # the working tree
    uv run python bench/preread.py main       # any git ref

What WORKFLOW.md sends an editing agent to: AGENTS.md (via CLAUDE.md), HANDOFF.md,
WORKFLOW.md, the EDIT_PLAYBOOK Card (the file up to the rule after "## THE CARD") and SKILL.md
sections 2 and 3 (from "## 2. SDK" to "## 4. Craft toolkit"). Budget: 30K chars in all; HANDOFF
alone <= 4K, since every session rewrites it. tests/test_doc_budget.py holds both.
"""

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUDGET = 30_000
HANDOFF_BUDGET = 4_000


def preread(read: Callable[[str], str]) -> dict[str, int]:
    play = read("EDIT_PLAYBOOK.md")
    skill = read("SKILL.md")
    parts = {
        "AGENTS.md": read("AGENTS.md"),
        "HANDOFF.md": read("HANDOFF.md"),
        "WORKFLOW.md": read("WORKFLOW.md"),
        "PLAYBOOK card": play[: play.index("\n---", play.index("## THE CARD"))],
        "SKILL 2+3": skill[skill.index("## 2. SDK") : skill.index("## 4. Craft toolkit")],
    }
    return {name: len(text) for name, text in parts.items()}


def reader(ref: str | None) -> Callable[[str], str]:
    def from_tree(name: str) -> str:
        return (ROOT / name).read_bytes().decode("utf-8").replace("\r\n", "\n")

    def from_git(name: str) -> str:
        shown = subprocess.run(
            ["git", "show", f"{ref}:{name}"], cwd=ROOT, capture_output=True, check=True
        )
        return shown.stdout.decode("utf-8").replace("\r\n", "\n")

    return from_git if ref else from_tree


if __name__ == "__main__":
    sizes = preread(reader(sys.argv[1] if len(sys.argv) > 1 else None))
    for name, size in sizes.items():
        print(f"{name:14} {size:6}")
    total = sum(sizes.values())
    print(f"{'TOTAL':14} {total:6}  (budget {BUDGET}: {'ok' if total <= BUDGET else 'OVER'})")
