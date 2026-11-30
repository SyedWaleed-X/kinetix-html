"""The docs an editing agent reads before its first call stay under budget, and every pointer in
them resolves (AGENTS.md "Bounded context"; V11-08). Cost = context x turns: these chars are
paid on every turn of every edit, so a budget only a person remembers is soon over again."""

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("preread", ROOT / "bench" / "preread.py")
assert _spec and _spec.loader
preread = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(preread)


def test_preread_docs_fit_the_budget() -> None:
    sizes = preread.preread(preread.reader(None))
    assert sizes["HANDOFF.md"] <= preread.HANDOFF_BUDGET, sizes
    assert sum(sizes.values()) <= preread.BUDGET, sizes


def test_every_doc_and_skill_section_named_in_the_preread_resolves() -> None:
    # A rule moved behind a pointer is only reachable if the pointer lands.
    text = "".join((ROOT / n).read_text(encoding="utf-8") for n in ("AGENTS.md", "WORKFLOW.md"))
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    text += skill
    per_edit = {"EDIT_PLAN.md"}  # lives in each edit folder, not in the repo
    for doc in set(re.findall(r"`([A-Z_]+\.md)`", text)) - per_edit:
        assert (ROOT / doc).is_file(), doc
    for section in set(re.findall(r"§(6\.\d)", skill)):
        assert f"### {section} " in skill, section
