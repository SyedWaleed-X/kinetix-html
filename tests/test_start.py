"""`start`: the brief is the only thing an editing agent must read, so it has to be short, true and
different every time."""

from __future__ import annotations

import inspect
import random
import re
import shlex
from pathlib import Path

import pytest

from kinetix import api, score, sfx, start
from kinetix.capabilities import CAPABILITIES
from kinetix.errors import KinetixError

BRIEFS = sorted(start.BRIEF.glob("*.md"))
EVERYTHING = "\n".join(p.read_text(encoding="utf-8") for p in BRIEFS)
RUNTIME = Path(api.__file__).parent / "runtime"


@pytest.mark.parametrize(
    ("ask", "files", "route"),
    [
        ("make something cool", [], "nothing"),
        ("make an amv with these clips", ["a.mp4", "song.mp3"], "footage"),
        ("montage from my trip", ["a.JPG", "b.png"], "photos"),
        ("podcast clip, make it viral", ["a.mp4"], "talk"),
        ("cut this interview", ["a.wav"], "talk"),
        ("lyric video for this song", ["song.mp3"], "lyric"),
        ("a dentist who promises not to lecture you", [], "nothing"),  # no recording: just words
        ("a video about my singing teacher", [], "nothing"),  # "sing" inside a word is not lyrics
    ],
)
def test_the_route_follows_the_words_then_the_media(ask: str, files: list[str], route: str) -> None:
    assert start.route(ask, [Path(f) for f in files]) == route


def test_the_brief_is_complete_short_and_names_the_media(tmp_path: Path) -> None:
    media = tmp_path / "media"
    media.mkdir()
    (media / "one.jpg").write_bytes(b"x")
    (media / "notes.txt").write_text("no", encoding="utf-8")
    got = start.start("my  holiday", str(tmp_path / "new" / "edit"), str(media))
    assert Path(got.edit).is_dir()
    assert "one.jpg" in got.brief and "notes.txt" not in got.brief
    assert "This is PHOTOS" in got.brief and "FOOTAGE" not in got.brief
    sections = re.findall(r"^## (\d)", got.brief, re.M)
    assert sections == ["0", "1", "2", "3", "4", "5", "6"]


@pytest.mark.parametrize("route", ["footage", "photos", "talk", "lyric", "nothing"])
def test_every_brief_stays_under_its_budget(route: str) -> None:
    always = sum(len(start._part(p)) for p in ("mind", "sdk", "world", "sound", "loop"))
    hand = max(len(start.deal(random.Random(seed))) for seed in range(20))  # noqa: S311
    assert always + hand + len(start._part(f"route_{route}")) < 15_000


def test_two_agents_are_not_dealt_the_same_hand() -> None:
    hands = {start.deal(random.Random(seed)) for seed in range(50)}  # noqa: S311
    assert len(hands) == 50
    for hand in hands:
        assert hand.count("\n- Lens. ") == 4 and hand.count("\n- Form: ") == 3


def test_an_empty_ask_or_a_missing_folder_says_what_to_do(tmp_path: Path) -> None:
    with pytest.raises(KinetixError, match="empty"):
        start.start(" ", str(tmp_path))
    with pytest.raises(KinetixError, match="no folder"):
        start.start("x", str(tmp_path), str(tmp_path / "nope"))


def test_every_command_the_brief_shows_runs_as_written() -> None:
    """Right name, right number of positional arguments, real options: a stranger types it as is
    (one wrote `voice "..." --out x.wav`, as the brief said, and lost two turns)."""
    known = {c.cli_name: c for c in CAPABILITIES}
    shown = re.findall(r"`kinetix ([^`]+)`", EVERYTHING)
    assert len(shown) >= 8
    for command in shown:
        name, *rest = shlex.split(command.replace("\n", " "))
        assert name in known, command
        parameters = inspect.signature(known[name].func).parameters.values()
        required = [p.name for p in parameters if p.default is p.empty]
        flags = {p.name.replace("_", "-") for p in parameters if p.annotation in (bool, "bool")}
        optional = {p.name.replace("_", "-") for p in parameters if p.default is not p.empty}
        positional, words = 0, iter(rest)
        for word in words:
            if not word.startswith("--"):
                positional += 1
                continue
            assert word[2:] in optional, f"{command}: {word} is not an option"
            if word[2:] not in flags:
                next(words)
        assert positional == len(required), f"{command}: needs {required}"


def test_every_toolkit_function_the_brief_names_exists() -> None:
    glsl = "\n".join(p.read_text(encoding="utf-8") for p in (RUNTIME / "glsl").glob("*.glsl"))
    scripts = "\n".join(p.read_text(encoding="utf-8") for p in RUNTIME.glob("*.js"))
    for name in set(re.findall(r"\bkx_\w+", EVERYTHING)):
        assert re.search(rf"\b{name}\(", glsl), name
    for name in set(re.findall(r"\b[wk]\.([a-z]\w+)\(", EVERYTHING)):
        assert re.search(rf"\b{name}\b", scripts), name


@pytest.mark.slow
def test_the_brief_s_example_renders_as_written(tmp_path: Path) -> None:
    code = re.search(r"```html\n(.*?)```", start._part("sdk"), re.S)
    assert code
    (tmp_path / "edit.html").write_text(code.group(1), encoding="utf-8")
    assert Path(api.render_frames(str(tmp_path), "0,150,400").path).is_file()


def test_the_brief_s_score_plays_and_its_effects_exist() -> None:
    sound = start._part("sound")
    code = re.search(r"```json\n(.*?)```", sound, re.S)
    assert code
    piece = score.parse(code.group(1), "the brief")
    assert piece.seconds == pytest.approx(16 * 60 / 92)
    kinds = re.search(r"impact, sub, .*?powerdown", sound, re.S)
    assert kinds
    for kind in kinds[0].split(","):
        sfx.parse(f"sfx:{re.sub(r'[(].*', '', kind, flags=re.S).split()[0]}")
