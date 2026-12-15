"""Lyrics (ADR-092): vocals separated, Qwen3-ASR, aligned; repairs checked against known answers."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from conftest import SPOKEN
from kinetix import api, lyrics, paths, words
from kinetix.errors import KinetixError
from kinetix.proc import run, which


def test_segments_follow_the_singing_and_never_pass_twelve_seconds() -> None:
    sr = lyrics.SR_ASR
    rng = np.random.default_rng(1)
    voice = np.zeros(sr * 40, np.float32)
    voice[2 * sr : 5 * sr] = rng.normal(0, 0.3, 3 * sr)  # sung 2-5 s
    voice[int(5.3 * sr) : 6 * sr] = rng.normal(0, 0.3, int(0.7 * sr))  # a 0.3 s breath: one phrase
    long = rng.normal(0, 0.3, 26 * sr) * (1 - 0.97 * (np.arange(26 * sr) % (4 * sr) < sr // 2))
    voice[12 * sr : 38 * sr] = long  # 26 s with a quiet half second every 4 s
    got = lyrics.segments(voice)
    assert abs(got[0][0] - 1.85) < 0.06 and abs(got[0][1] - 6.15) < 0.06, got[0]
    assert all(b - a <= lyrics.SEGMENT_MAX_S + 1e-9 for a, b in got), got
    assert got[1][0] < 12.6 and got[-1][1] > 37.9, "the long run (quiet 12.0-12.5 s) is covered"


def test_word_repairs() -> None:
    pinned = [(10.0, 12.6, "Before"), (12.6, 12.6, "we're"), (12.7, 13.0, "swept")]
    fixed = lyrics.tidy(pinned, first=True)
    assert fixed[0] == (11.8, 12.6, "Before"), "a first word pinned to the window start"
    assert fixed[1] == (12.6, 12.7, "we're"), "a zero-length word ends where the next begins"
    same = [(110.7, 110.7, w) for w in ["I'm", "a", "stranger", "in", "a", "strange", "land"]]
    assert lyrics.tidy(same, first=True) == [], "words all at one instant are made up"


def test_words_route_songs_to_the_lyrics_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    heard = lyrics.Heard([(1.0, 1.4, "burn")], "English", "v.wav", {})
    monkeypatch.setattr(lyrics, "transcribe", lambda _src: heard)
    assert words._heard(Path("song.mp3"), words.LYRICS) == [(1.0, 1.4, "burn")]
    with pytest.raises(KinetixError, match="no engine 'huge'"):
        words._heard(Path("song.mp3"), "huge")


@pytest.mark.slow
def test_a_voice_buried_in_a_bass_boosted_beat_comes_back_word_timed(
    talk: Path, tmp_path: Path
) -> None:
    """The suite's spoken line, 2 s into a loud kick + 808 + noise-hat beat, 6 dB under it."""
    if not lyrics.available() or not (paths.models_dir() / lyrics.CHECKPOINT).is_file():
        pytest.skip("needs the lyrics tier and its weights (uv sync --extra lyrics)")
    ffmpeg = which("ffmpeg")
    assert ffmpeg is not None
    beat = ("aevalsrc='0.9*sin(2*PI*55*t)*exp(-6*mod(t,0.5))+0.5*sin(2*PI*41*t)"
            "+0.25*(random(0)-0.5)*exp(-40*mod(t+0.25,0.5))':s=44100:d=9")  # fmt: skip
    song = tmp_path / "song.wav"
    graph = ("[0:a]volume=1.0[b];[1:a]adelay=2000|2000,volume=0.5[v];"
             "[b][v]amix=inputs=2:normalize=0,alimiter=limit=0.9")  # fmt: skip
    cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i", beat, "-i", str(talk), "-filter_complex",
           graph, "-ac", "2", "-ar", "44100", "-t", "9", "-y", str(song)]  # fmt: skip
    assert run(cmd, timeout=60.0).ok
    heard = lyrics.transcribe(song)
    said = " ".join(w for _, _, w in heard.words).lower()
    assert "cut it" in said and "faster" in said, (said, SPOKEN)
    assert 1.9 <= heard.words[0][0] <= 2.8, heard.words[:2]
    assert lyrics.transcribe(song).seconds == {"separate": 0.0, "transcribe": 0.0, "align": 0.0}
    # The agent's door: the same lyrics as caption phrases, timed in the song's frames.
    phrases = api.captions(str(song), song=True)
    assert phrases.phrase_count >= 1 and "lyrics of song.wav" in phrases.notes[0]


def test_confirmed_lyrics_are_placed_on_the_words_heard() -> None:
    from kinetix import lyrics as lyr

    heard = [(1.0, 1.3, "my"), (1.3, 1.8, "grandfather's"), (1.8, 2.2, "palace"),  # misheard
             (2.2, 2.5, "was"), (5.0, 5.3, "too"), (5.3, 5.8, "large")]  # fmt: skip
    confirmed = ["My", "grandfather's", "clock", "was", "too", "large", "for", "the", "shelf"]
    placed = lyr.place(confirmed, heard)
    assert [w for _, _, w in placed] == confirmed
    at = {w: t for t, _, w in placed}
    assert at["My"] == 1.0 and at["was"] == 2.2 and at["large"] == 5.3
    assert 1.3 < at["clock"] < 2.2  # between its anchors, never guessed from the misheard word
    assert at["shelf"] == 5.3  # after the last anchor: held
    with pytest.raises(KinetixError):
        lyr.place(["la", "la"], heard)


@pytest.mark.slow
@pytest.mark.skipif(
    importlib.util.find_spec("kokoro") is None or not lyrics.available(),
    reason="uv sync --extra voice --extra lyrics",
)
def test_confirmed_lyrics_are_aligned_on_the_stem_to_known_times(tmp_path: Path) -> None:
    from kinetix import api

    line = (
        "My grandfather's clock was too large for the shelf,\n"
        "so it stood ninety years on the floor."
    )
    norm = lambda t: t.strip(".,").lower()  # noqa: E731 (the aligner drops punctuation)
    spoken = api.voice(line, str(tmp_path / "vo.wav"), gap=0.6)
    truth = [w for p in json.loads(Path(spoken.captions).read_text()) for w in p["words"]]
    got = api.captions(spoken.path, out=str(tmp_path / "c.json"), song=True, lyrics=line)
    words = [w for p in json.loads(Path(got.path).read_text()) for w in p["words"]]
    assert [norm(w["text"]) for w in words] == [norm(w["text"]) for w in truth]  # all of it
    errors = sorted(abs(a["start_s"] - b["start_s"]) for a, b in zip(words, truth, strict=True))
    assert errors[len(errors) // 2] < 0.1, errors  # median start within 100 ms of synthesis


VOCAB = {c: i for i, c in enumerate(["<pad>", "|", "'", *"ABCDEFGHIJKLMNOPQRSTUVWXYZ"])}


def _spoken(script: str) -> np.ndarray:
    """Log probabilities of a song that says `script`, one symbol a frame ('.' = silence)."""
    logp = np.full((len(script), len(VOCAB)), np.log(0.001))
    for t, c in enumerate(script):
        logp[t, VOCAB["<pad>" if c == "." else c]] = np.log(0.97)
    return logp


def test_the_whole_lyric_lands_on_the_whole_song_past_what_it_does_not_say() -> None:
    #         0         1         2         3
    #         0123456789012345678901234567890123456
    script = "EDISON|RECORD....MY|CLOCK......TICK.."
    got = lyrics.ctc_align(_spoken(script), [["My", "clock"], ["tick!"]], VOCAB)
    assert got == [(17, 18), (20, 24), (31, 34)]  # the announcement and both silences skipped
    # a doubled letter needs its blank; a word with no letters is not guessed
    assert lyrics.ctc_align(_spoken("..AL.L.."), [["all", "90"]], VOCAB) == [(2, 5), None]
    # two Ls sung as one sound: CTC needs a break between them, so the second waits a frame
    assert lyrics.ctc_align(_spoken("..ALL|B.."), [["all", "b"]], VOCAB) == [(2, 5), (6, 6)]
    # singing that goes on after the lyric is not the lyric
    assert lyrics.ctc_align(_spoken("MY|CLOCK|SUNG|BY|ALL"), [["my", "clock"]], VOCAB) == [
        (0, 1), (3, 7)]  # fmt: skip
    # words run together
    assert lyrics.ctc_align(_spoken("..MYCLOCK.."), [["my", "clock"]], VOCAB) == [(2, 3), (4, 8)]
    # a song that starts on its first word
    assert lyrics.ctc_align(_spoken("GO|ON"), [["Go", "on"]], VOCAB) == [(0, 1), (3, 4)]
    assert lyrics._letters("d\u00e9j\u00e0") == "DEJA" and lyrics._letters("It\u2019s,") == "IT'S"
