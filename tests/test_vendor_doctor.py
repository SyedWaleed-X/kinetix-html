"""Vendor manifest integrity, model fetch/verify, and doctor contract."""

import hashlib
import json
import re
from pathlib import Path

import pytest

from kinetix import doctor, paths, vendor
from kinetix.doctor import Check
from kinetix.proc import run
from kinetix.vendor import ModelSpec, RepoSpec


def test_manifest_pins_are_exact() -> None:
    manifest = vendor.load_manifest()
    assert {r.name for r in manifest.repos} == {"MatAnyone2", "sam2", "VideoDepthAnything"}
    for repo in manifest.repos:
        assert re.fullmatch(r"[0-9a-f]{40}", repo.sha), repo.name
        assert repo.url.startswith("https://github.com/")
    for model in manifest.models:
        assert re.fullmatch(r"[0-9a-f]{64}", model.sha256), model.name
        assert model.size > 0


def test_project_root_env_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(paths.ENV_HOME, str(tmp_path))
    monkeypatch.delenv(paths.ENV_VENDOR, raising=False)
    assert paths.project_root() == tmp_path.resolve()
    assert paths.vendor_dir() == tmp_path.resolve() / "vendor"
    monkeypatch.setenv(paths.ENV_VENDOR, str(tmp_path / "elsewhere"))
    assert paths.vendor_dir() == (tmp_path / "elsewhere").resolve(), "explicit override wins"


def _model(payload: bytes) -> ModelSpec:
    digest = hashlib.sha256(payload).hexdigest()
    return ModelSpec("tiny", "tiny.bin", "https://example.invalid/tiny.bin", digest, len(payload))


def test_fetch_model_links_verified_local_copy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(paths.ENV_MODELS, str(tmp_path / "models"))
    source = tmp_path / "existing"
    source.mkdir()
    (source / "tiny.bin").write_bytes(b"weights")
    model = _model(b"weights")
    assert "from" in vendor.fetch_model(model, source_dir=source, download=False)
    assert vendor.model_present(model)
    assert vendor.fetch_model(model, source_dir=None, download=False) == "already verified"


def test_fetch_model_rejects_wrong_hash(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(paths.ENV_MODELS, str(tmp_path / "models"))
    source = tmp_path / "existing"
    source.mkdir()
    (source / "tiny.bin").write_bytes(b"tampered")
    with pytest.raises(vendor.VendorError):
        vendor.fetch_model(_model(b"weights"), source_dir=source, download=False)
    assert not (tmp_path / "models" / "tiny.bin").exists()


def test_only_core_failures_fail_the_doctor() -> None:
    optional = [Check("roto", "torch", "off", "x"), Check("export", "chromium", "fail", "x")]
    assert doctor.exit_code(optional) == 0
    assert doctor.exit_code([*optional, Check("core", "ffmpeg", "fail", "x")]) == 1
    assert doctor.tier_status(optional) == {"roto": "off", "export": "fail"}


def test_quick_doctor_runs_and_serialises() -> None:
    checks = doctor.run_checks(quick=True)
    payload = json.loads(json.dumps(doctor.to_json(checks)))
    names = {c["name"] for c in payload["checks"]}
    assert {"python", "ffmpeg", "h264 encoder"} <= names
    assert all(c["fix"] for c in payload["checks"] if c["status"] == "fail"), (
        "every failure needs a fix"
    )


@pytest.mark.slow
def test_browser_probe_reports_secure_loopback_context() -> None:
    from kinetix.browser import probe_browser

    probe = probe_browser()
    if probe.report is None:
        pytest.skip(f"no launchable Chromium: {probe.errors}")
    assert probe.report.secure_context, "127.0.0.1 must be a secure context for WebCodecs"
    assert probe.report.cross_origin_isolated, "COOP/COEP headers must isolate the page"
    assert probe.report.webgl2


def test_pinned_web_libraries_are_exact() -> None:
    libs = {lib.name: lib for lib in vendor.load_manifest().libs}
    assert {"gsap", "three", "lottie", "anime"} <= set(libs)
    for lib in libs.values():
        assert re.fullmatch(r"[0-9a-f]{64}", lib.sha256), lib.name
        assert lib.url.startswith("https://") and lib.size > 0


def test_a_missing_library_global_names_the_line_that_loads_it() -> None:
    from kinetix.errors import page_start_error

    error = page_start_error("ReferenceError: gsap is not defined")
    assert '<script src="/lib/gsap.min.js"></script>' in error.fix
    assert "setup-vendor" in error.fix
    other = page_start_error("TypeError: x is undefined")
    assert other.fix == "fix the script error in edit.html"


def test_an_absent_extra_does_not_turn_its_tier_off() -> None:
    """`audio` read "off" with librosa and whisper installed, because no Gemini key was set."""
    have = Check("audio", "librosa", "ok", "installed")
    key = Check("audio", "gemini hearing", "off", "optional", extra=True)
    assert doctor.tier_status([have, key])["audio"] == "ok"
    assert doctor.tier_status([have, Check("audio", "whisper", "off", "")])["audio"] == "off"
    broken = Check("audio", "gemini hearing", "warn", "key not usable", extra=True)
    assert doctor.tier_status([have, broken])["audio"] == "warn"


def test_an_interrupted_clone_is_finished_by_the_next_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Stopped mid-download it failed for ever after: "remote origin already exists"."""
    upstream, home = tmp_path / "upstream", tmp_path / "vendor"
    upstream.mkdir()
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    run(["git", "init", "--quiet"], cwd=upstream)
    run(["git", *who, "commit", "--quiet", "--allow-empty", "-m", "one"], cwd=upstream)
    sha = run(["git", "rev-parse", "HEAD"], cwd=upstream).stdout.strip()
    repo = RepoSpec(name="lib", url=upstream.as_uri(), sha=sha, license="MIT", role="")
    monkeypatch.setenv(paths.ENV_VENDOR, str(home))
    (home / "lib").mkdir(parents=True)
    run(["git", "init", "--quiet"], cwd=home / "lib")  # where the interruption left it
    run(["git", "remote", "add", "origin", repo.url], cwd=home / "lib")
    assert vendor.sync_repo(repo) == "cloned"
    assert vendor.sync_repo(repo) == "already pinned"
