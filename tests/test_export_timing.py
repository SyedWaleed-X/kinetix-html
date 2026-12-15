"""Export integrity (V11-00, ADR-098): every exported frame sits on its frame grid, and a file
that does not is refused with the frame named, in export, review and inspect_frames alike."""

import json
from fractions import Fraction
from pathlib import Path

import pytest

from conftest import in_page
from kinetix import api, cache, export, mp4, paths
from kinetix.proc import run, which
from test_edit import basic, make_edit

# Chrome 158's own export of KX-COLD-20 (local truth: ../kinetix-work, never committed). Its
# SPS has no VUI timing, so the old mux timed it at 0.834 s; it is 1,270 frames at 60 fps.
REPRO = (
    paths.project_root().parent
    / "kinetix-work/kx-cold-20/runs/2026-11-24/mux-bug/out_v2_engine.mp4"
)


def _ffmpeg() -> str:
    found = which("ffmpeg")
    assert found
    return found


def _raw_segments(folder: Path, fps: str, count: int, frames: int) -> list[str]:
    """``count`` independent Annex-B streams of ``frames`` frames each (IDR first), as the
    runtime uploads them."""
    folder.mkdir(parents=True, exist_ok=True)
    made = []
    for i in range(count):
        out = folder / f"s{i}.h264"
        cmd = [_ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s=160x90:r={fps}"]
        cmd += ["-frames:v", str(frames), "-c:v", "libx264", "-g", str(frames), "-bf", "0"]
        assert run([*cmd, "-f", "h264", str(out)], timeout=60.0).ok
        made.append(str(out))
    return made


def _splice(folder: Path, fps: tuple[int, int], segments: list[str], name: str) -> Path:
    out = folder / name
    info = {"fps": list(fps)}
    plan = {"info": info, "segments": segments, "audio": [], "full_range": False}
    export._splice(folder / "edit.html", plan, out)
    return out


@pytest.mark.parametrize(("fps", "rate"), [((30, 1), "30"), ((30000, 1001), "30000/1001")])
def test_the_mux_puts_every_frame_on_the_grid(
    tmp_path: Path, fps: tuple[int, int], rate: str
) -> None:
    segments = _raw_segments(tmp_path, rate, 3, 10)
    out = _splice(tmp_path, fps, segments, "out.mp4")
    grid = Fraction(*fps)
    timing = mp4.check_grid(out, 30, grid, fix="-")
    assert timing.total / timing.timescale == pytest.approx(float(30 / grid), abs=1e-6)
    assert timing.last * grid == pytest.approx(timing.timescale, abs=1), (
        "the last frame lasts one frame"
    )


def test_a_forced_bad_pts_is_refused_naming_the_frame(tmp_path: Path) -> None:
    segments = _raw_segments(tmp_path, "30", 2, 15)
    good = _splice(tmp_path, (30, 1), segments, "good.mp4")
    bad = tmp_path / "bad.mp4"
    # Frame 17 two milliseconds late: one wrong timestamp in an otherwise perfect file.
    late = "setts=ts=if(eq(N\\,17)\\,PTS+0.002/TB\\,PTS)"
    assert run(
        [_ffmpeg(), "-v", "error", "-y", "-i", str(good), "-c", "copy", "-bsf:v", late, str(bad)]
    ).ok
    with pytest.raises(mp4.BrokenTiming, match="frame 17 plays at") as caught:
        mp4.check_grid(bad, 30, Fraction(30), fix="-")
    assert caught.value.frame == 17
    with pytest.raises(mp4.BrokenTiming, match="has 30 frames, the edit declares 31"):
        mp4.check_grid(good, 31, Fraction(30), fix="-")


@pytest.mark.skipif(not REPRO.is_file(), reason="KX-COLD-20 repro is local truth (../kinetix-work)")
def test_the_chrome_158_repro_muxes_to_its_true_length(tmp_path: Path) -> None:
    stream = tmp_path / "stream.h264"
    cmd = [_ffmpeg(), "-v", "error", "-i", str(REPRO), "-map", "0:v", "-c:v", "copy"]
    assert run([*cmd, "-bsf:v", "h264_mp4toannexb", "-f", "h264", str(stream)], timeout=60.0).ok
    with pytest.raises(mp4.BrokenTiming):  # what the old mux wrote: refused
        mp4.check_grid(REPRO, 1270, Fraction(60), fix="-")
    out = _splice(tmp_path, (60, 1), [str(stream)], "fixed.mp4")
    timing = mp4.check_grid(out, 1270, Fraction(60), fix="-")
    assert 21.15 <= timing.total / timing.timescale <= 21.17


def _break(out: Path, frame: int) -> None:
    """Rewrite an export with one frame 5 ms late (stream copy: same pixels)."""
    moved = out.with_name("moved.mp4")
    late = f"setts=ts=if(eq(N\\,{frame})\\,PTS+0.005/TB\\,PTS)"
    cmd = [_ffmpeg(), "-v", "error", "-y", "-i", str(out), "-c", "copy", "-bsf:v", late]
    assert run([*cmd, str(moved)]).ok
    moved.replace(out)


@pytest.mark.slow
def test_exports_are_keyed_checked_and_rechecked(tmp_path: Path) -> None:
    edit = make_edit(tmp_path / "e", basic())
    first = api.export(str(edit), bitrate_mbps=2.0)
    assert first.browser.split()[0] in ("chrome", "msedge", "chromium") and "." in first.browser
    # The encoder's colour report is what tags the segments: without it they render again.
    reports = list((paths.cache_dir() / "encoders").glob("*.json"))
    assert reports and "fullRange" in json.loads(reports[0].read_text("utf-8"))
    for report in reports:
        report.unlink()
    page = edit / "edit.html"  # a comment: the browser opens, no draw command changes
    page.write_text(page.read_text("utf-8").replace("<script>", "<script>// v\n", 1), "utf-8")
    again = api.export(str(edit), bitrate_mbps=2.0)
    assert again.segments_rendered == again.segments

    out = Path(again.path)
    api.inspect_frames(str(out), "10,40")  # a good export passes
    _break(out, 40)
    with pytest.raises(mp4.BrokenTiming, match="frame 40"):
        api.inspect_frames(str(out), "10,40")
    # The next export sees a changed out.mp4 and splices it again: whole, and on the grid.
    healed = api.export(str(edit), bitrate_mbps=2.0)
    assert healed.segments_rendered == 0
    api.inspect_frames(healed.path, "10,40")


@pytest.mark.slow
def test_review_scores_a_mistimed_export_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    splice = export._splice

    def mistimed(edit: Path, plan: dict, out: Path) -> None:
        splice(edit, plan, out)
        _break(out, 12)

    monkeypatch.setattr(export, "_splice", mistimed)
    judged = api.review(str(make_edit(tmp_path / "r", basic())))
    assert judged.score == 0 and judged.counts.get("broken_timing") == 1
    found = next(f for f in judged.findings if f.rule == "broken_timing")
    assert "frame 12" in found.message and found.time_s == pytest.approx(12 / 30)


@pytest.mark.slow
def test_a_stalled_export_fails_naming_its_stage(tmp_path: Path) -> None:
    edit = make_edit(tmp_path / "s", basic())
    script = """async () => {
      VideoEncoder.prototype.flush = () => new Promise(() => {}); // a GPU that never answers
      const job = [{ start: 0, end: 30, name: 'segments/stall-test.h264' }];
      try { await window.__kinetix.exportSegments(job, { bitrate: 1e6, stallMs: 1500 }); }
      catch (error) { return String(error.message); }
      return 'finished';
    }"""
    message = in_page(edit, lambda page: page.evaluate(script))
    assert message.startswith("export stalled") and "flushing the encoder" in message, message


@pytest.mark.slow
def test_the_canary_exports_two_seconds_and_leaves_nothing(tmp_path: Path) -> None:
    before = set((paths.cache_dir() / "segments").glob("*.h264"))
    looks = set((paths.cache_dir() / "segment-looks").glob("*"))
    found = export.canary()
    assert (found.frames, found.seconds) == (export.CANARY_FRAMES, 2.0)
    assert found.browser.split()[0] in ("chrome", "msedge", "chromium")
    assert set((paths.cache_dir() / "segments").glob("*.h264")) == before
    assert set((paths.cache_dir() / "segment-looks").glob("*")) == looks
    assert cache.folder("segments").is_dir()


def test_the_default_bitrate_follows_size_and_rate() -> None:
    from kinetix import export

    assert export.auto_bitrate(1920, 1080, 60.0) == 24_883_200  # ~25 Mbps
    assert export.auto_bitrate(1920, 1080, 30.0) == 12_441_600
    assert export.auto_bitrate(1080, 1920, 60.0) == export.auto_bitrate(1920, 1080, 60.0)


@pytest.mark.slow
def test_a_page_that_will_not_load_is_a_kinetix_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kinetix import api, session
    from kinetix.errors import KinetixError

    (tmp_path / "edit.html").write_text(
        '<!doctype html><script src="/kinetix.js"></script>'
        "<script>while (true) {}</script>", encoding="utf-8")  # fmt: skip
    monkeypatch.setattr(session, "LOAD_MS", 1500)
    with session.ensured(), pytest.raises(KinetixError, match="did not load in 1 s"):
        api.render_frames(str(tmp_path), "0")
