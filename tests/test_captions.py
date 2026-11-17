"""Captions: phrases break where speech does, lines balance, and word times match the audio."""

import importlib.util
import json
import sys
from fractions import Fraction
from pathlib import Path
from shutil import which

import numpy as np
import pytest

from kinetix import api, captions, ears
from kinetix.proc import run

FPS = Fraction(25)


def words(*spec: tuple[str, int, int]) -> list[ears.Word]:
    return [ears.Word(start, end, text) for text, start, end in spec]


def texts(found: list[captions.Phrase]) -> list[str]:
    return [p.text for p in found]


def test_phrases_break_at_pauses_and_sentence_ends() -> None:
    spoken = words(
        ("Nobody", 0, 8), ("tells", 8, 16), ("you", 16, 20), ("this.", 20, 25),  # sentence
        ("You", 27, 31), ("cut", 31, 35), ("it,", 35, 38),  # 2-frame gap: same breath
        ("you", 50, 54), ("watch", 54, 60), ("it.", 60, 64),  # 12 frames = 0.48 s pause
    )  # fmt: skip
    found = captions.phrases(spoken, FPS)
    assert texts(found) == ["Nobody tells you this.", "You cut it,", "you watch it."]
    assert found[1].start_s == 27 / 25 and found[1].end_s == 38 / 25
    # Held for reading time, but never into the next phrase.
    assert found[0].until_s == 27 / 25 and found[1].until_s == 50 / 25
    assert found[2].until_s == round(64 / 25 + captions.HOLD_S, 3)


def test_long_runs_split_into_balanced_lines_not_orphans() -> None:
    line = "the first edit is never the edit you will ever ship to anyone"
    spoken = words(*((w, i * 6, i * 6 + 6) for i, w in enumerate(line.split())))
    found = captions.phrases(spoken, FPS, max_chars=32)
    lengths = [len(p.text) for p in found]
    assert " ".join(texts(found)) == line
    assert len(found) == 2 and max(lengths) <= 32 and abs(lengths[0] - lengths[1]) <= 8, found


def test_lines_break_at_punctuation_and_never_end_on_a_weak_word() -> None:
    # The real transcript line the first version split as "you watch it, and" | "you cut
    # it again." (balanced by length alone).
    line = "you watch it, and you cut it again."
    spoken = words(*((w, i * 6, i * 6 + 6) for i, w in enumerate(line.split())))
    found = texts(captions.phrases(spoken, FPS, max_chars=32))
    assert found == ["you watch it,", "and you cut it again."], found
    weak = [p for p in found if p.split()[-1].strip(",.") in captions.WEAK]
    assert not weak, found


SENTENCE = "Cut it. Then cut it again, faster."


@pytest.mark.slow
@pytest.mark.skipif(
    sys.platform != "win32" or importlib.util.find_spec("faster_whisper") is None,
    reason="real speech comes from Windows SAPI; needs the audio tier",
)
def test_word_times_line_up_with_the_audio(tmp_path: Path) -> None:
    # Regression: whisper was fed 22050 Hz samples as 16 kHz, so every word came 1.378x late.
    wav = tmp_path / "voice.wav"
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$s.SetOutputToWaveFile('{wav}'); $s.Speak('{SENTENCE}'); $s.Dispose()"
    )
    made = run(["powershell", "-NoProfile", "-Command", script], timeout=60.0)
    assert made.ok and wav.is_file(), made.stderr
    ffmpeg = which("ffmpeg")
    assert ffmpeg is not None
    clip = tmp_path / "talk.mp4"
    muxed = run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
         "color=c=gray:s=320x180:r=25", "-i", str(wav), "-shortest", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-y", str(clip)],
        timeout=60.0,
    )  # fmt: skip
    assert muxed.ok, muxed.stderr
    seen = api.analyze(str(clip), words=True)
    full = json.loads(Path(seen.path).read_text(encoding="utf-8"))
    spoken = [w["text"].strip(".,").lower() for w in full["words"]]
    assert spoken == [w.strip(".,").lower() for w in SENTENCE.split()], spoken
    energy = np.asarray(full["audio"]["energy"])
    loud = np.flatnonzero(energy > 0.05)
    # The last word ends where the sound does, the first starts where it starts (+-0.2 s).
    assert abs(full["words"][-1]["end_frame"] - loud[-1]) <= 5, (full["words"][-1], loud[-1])
    assert abs(full["words"][0]["start_frame"] - loud[0]) <= 5, (full["words"][0], loud[0])
    made = api.captions(str(clip), out=str(tmp_path / "edit" / "captions.json"))
    assert made.preview[0].text == "Cut it." and made.phrase_count >= 2
    saved = json.loads(Path(made.path).read_text(encoding="utf-8"))
    assert Path(made.path).parent.name == "edit" and saved[0]["words"][0]["text"] == "Cut"


PHRASES = [
    {"text": "Cut it.", "start_s": 1.0, "end_s": 1.6, "until_s": 2.2, "words": [
        {"text": "Cut", "start_s": 1.0, "end_s": 1.3},
        {"text": "it.", "start_s": 1.3, "end_s": 1.6}]},
    {"text": "Again <now>", "start_s": 3.0, "end_s": 3.5, "until_s": 4.1, "words": [
        {"text": "Again", "start_s": 3.0, "end_s": 3.3},
        {"text": "<now>", "start_s": 3.3, "end_s": 3.5}]},
]  # fmt: skip


@pytest.mark.slow
def test_caption_runtime_finds_the_phrase_and_word_and_writes_stable_markup(
    tmp_path: Path,
) -> None:
    from kinetix import export, project

    folder = tmp_path / "cap"
    folder.mkdir()
    page_html = (
        '<!doctype html><meta charset="utf-8"><div id="c" style="color: red"></div>'
        '<script src="/kinetix.js"></script><script>const k = Kinetix.edit({ size: [320, 180],'
        " fps: 30, frames: 30 }); k.scene('a', 0, 30, () => {});</script>"
    )
    (folder / "edit.html").write_text(page_html, encoding="utf-8")
    script = """(phrases) => {
      const K = Kinetix, el = document.getElementById('c');
      const at = (t) => K.caption(t, phrases);
      const mid = at(1.15);
      K.captionInto(el, mid);
      const markup = el.innerHTML, vars = el.style.getPropertyValue('--in');
      K.captionInto(el, at(1.15));
      const stable = el.innerHTML === markup;
      K.captionInto(el, at(2.5));
      return {
        before: at(0.5), gap: at(2.5), held: at(2.0) && at(2.0).index,
        states: mid.words.map((w) => w.state), p: mid.words[0].p, out: mid.out,
        second: at(3.4).words.map((w) => w.state), markup, vars, stable,
        cleared: el.innerHTML, style: el.getAttribute('style'),
      };
    }"""
    with export.opened(project.locate(folder)) as (page, _, _info):
        got = page.evaluate(script, PHRASES)
    assert got["before"] is None and got["gap"] is None, "nothing between phrases"
    assert got["held"] == 0, "a phrase stays up for reading time after its last word"
    assert got["states"] == ["active", "future"] and abs(got["p"] - 0.5) < 1e-6
    assert abs(got["out"] - 1.05) < 1e-6 and got["vars"] == "0.15"
    assert got["second"] == ["past", "active"]
    assert 'data-state="active" data-w="cut" style="--p:0.5">Cut</span>' in got["markup"]
    assert got["stable"], "the same moment writes the same markup (cached layer)"
    assert got["cleared"] == "" and "color: red" in got["style"], "author styles survive"


@pytest.mark.slow
def test_edit_data_files_load_before_frame_zero(tmp_path: Path) -> None:
    from kinetix import export, project
    from kinetix.errors import KinetixError

    page_html = (
        '<!doctype html><meta charset="utf-8"><script src="/kinetix.js"></script><script>'
        "const k = Kinetix.edit({ size: [320, 180], fps: 30, frames: 30 });"
        "window.lines = k.data('{src}'); k.scene('a', 0, 30, () => {});</script>"
    )
    folder = tmp_path / "ok"
    (folder / "data").mkdir(parents=True)
    (folder / "data" / "lines.json").write_text(json.dumps(PHRASES), encoding="utf-8")
    (folder / "edit.html").write_text(page_html.replace("{src}", "data/lines.json"), "utf-8")
    with export.opened(project.locate(folder)) as (page, _, _info):
        got = page.evaluate("() => Kinetix.caption(3.4, window.lines.value).text")
    assert got == "Again <now>"
    missing = tmp_path / "missing"
    missing.mkdir()
    (missing / "edit.html").write_text(page_html.replace("{src}", "nope.json"), "utf-8")
    with pytest.raises(KinetixError, match=r"k\.data\('nope\.json'\): 404"):
        api.render_frame(str(missing), 0)
