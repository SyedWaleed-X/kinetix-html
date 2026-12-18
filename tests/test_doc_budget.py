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


def test_what_an_editing_agent_reads_first_fits_the_budget() -> None:
    sizes = preread.preread()
    assert sum(sizes.values()) <= preread.BUDGET, sizes
    assert len((ROOT / "HANDOFF.md").read_text(encoding="utf-8")) <= preread.HANDOFF_BUDGET


def test_every_doc_and_skill_section_named_in_the_preread_resolves() -> None:
    # A rule moved behind a pointer is only reachable if the pointer lands.
    text = "".join(
        (ROOT / n).read_text(encoding="utf-8") for n in ("AGENTS.md", "WORKFLOW.md", "ENGINE.md")
    )
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    text += skill
    per_edit = {"EDIT_PLAN.md"}  # lives in each edit folder, not in the repo
    for doc in set(re.findall(r"`([A-Z_]+\.md)`", text)) - per_edit:
        assert (ROOT / doc).is_file(), doc
    for section in set(re.findall(r"§(6\.\d)", skill)):
        assert f"### {section} " in skill, section


def test_the_sdk_card_names_exactly_what_the_runtime_exports() -> None:
    """V11-08b item 14: SKILL §2 is the signature card an editing agent reads instead of the
    runtime. Every `k.*` / `K.*` the runtime hands out is on it, and nothing on it is made up,
    so a new SDK function cannot ship unannounced and a renamed one cannot linger."""
    runtime = (ROOT / "src" / "kinetix" / "runtime" / "kinetix.js").read_text(encoding="utf-8")
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    card = skill.split("## 2. ", 1)[1].split("\n## 3. ", 1)[0]
    returned = re.search(r"return \{ width: WIDTH, [^}]*\}", runtime)
    exported = re.search(r"window\.Kinetix = \{([^}]*)\}", runtime)
    assert returned and exported
    k_methods = {m.split(":")[0].strip() for m in returned.group(0)[9:-1].split(",")}
    k_methods -= {"width", "height", "fps", "frames"}
    # runtime/space.js (3D, ADR-119) and fx.js (moves, transitions, ADR-122) add to the same k.
    for extension in ("space.js", "fx.js"):
        source = (ROOT / "src" / "kinetix" / "runtime" / extension).read_text(encoding="utf-8")
        added = re.search(r"Object\.assign\(k, \{([^}]*)\}\)", source)
        assert added, extension
        k_methods |= {m.strip() for m in added.group(1).split(",") if m.strip()}
    big_k = {n.split(":")[0].strip() for n in exported.group(1).split(",") if n.strip()}
    big_k = {n.split("//")[0].strip() for n in big_k} - {"", "edit"}
    internal = {"strict", "hash", "mulberry", "fonts", "declareFonts", "time"}  # not for edit code
    assert {m for m in k_methods if f"k.{m}(" not in card} == set(), "k.* missing from §2"
    assert {n for n in big_k - internal if f"K.{n}" not in card} == set(), "K.* missing"
    named = set(re.findall(r"\bK\.([a-zA-Z]+)", card))
    named |= set(re.findall(r"\bk\.([a-zA-Z]+)\(", card))
    assert named <= k_methods | big_k | {"edit"}, named - k_methods - big_k
