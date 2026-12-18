"""`kinetix doctor`: what this machine supports, per install tier, with 1-line fixes.

Every check is a real probe (an actual encode, an actual browser launch, an actual CUDA
op), never a version-string guess. Only `core` failures make the command exit non-zero;
optional tiers that are simply not installed report `off` with the command to enable them.
"""

from __future__ import annotations

import importlib
import importlib.util
import platform
import sys
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from typing import Any, Literal

from kinetix import ears, gemini, hardware, vendor
from kinetix.browser import probe_browser
from kinetix.proc import run, which

Status = Literal["ok", "warn", "fail", "off"]
Tier = Literal["core", "export", "gpu", "roto", "audio"]
TIERS: tuple[Tier, ...] = ("core", "export", "gpu", "roto", "audio")
MIN_PYTHON = (3, 12)


@dataclass(frozen=True, slots=True)
class Check:
    tier: Tier
    name: str
    status: Status
    detail: str
    fix: str = ""
    extra: bool = False  # nice to have: its absence does not turn a tier off


def _os_fix(*, windows: str, macos: str, linux: str) -> str:
    return {"win32": windows, "darwin": macos}.get(sys.platform, linux)


FFMPEG_FIX = _os_fix(
    windows="winget install Gyan.FFmpeg",
    macos="brew install ffmpeg",
    linux="sudo apt install ffmpeg",
)


def _first_line(text: str) -> str:
    return text.strip().splitlines()[0] if text.strip() else ""


# --- core -----------------------------------------------------------------------------


def check_platform() -> Check:
    detail = f"{platform.system()} {platform.release()} ({platform.machine()})"
    return Check("core", "platform", "ok", detail)


def check_python() -> Check:
    version = platform.python_version()
    isolated = sys.prefix != sys.base_prefix
    if sys.version_info[:2] < MIN_PYTHON:
        return Check("core", "python", "fail", f"{version} is too old", "uv python install 3.12")
    if not isolated:
        return Check("core", "python", "warn", f"{version}, NOT in a venv", "uv sync")
    return Check("core", "python", "ok", f"{version} in isolated .venv")


def check_tool(name: str, version_args: list[str], fix: str, *, required: bool) -> Check:
    binary = which(name)
    if not binary:
        return Check("core", name, "fail" if required else "warn", "not found on PATH", fix)
    result = run([binary, *version_args], timeout=10.0)
    if not result.ok:
        return Check("core", name, "fail", result.error_line, fix)
    return Check("core", name, "ok", " ".join(_first_line(result.stdout).split()[:3]))


def check_encoder() -> list[Check]:
    ffmpeg = which("ffmpeg")
    if not ffmpeg:
        return [Check("core", "h264 encoder", "fail", "needs ffmpeg", FFMPEG_FIX)]
    probes = hardware.probe_encoders(ffmpeg)
    chosen = hardware.pick_encoder(probes)
    if chosen is None:
        reasons = "; ".join(f"{p.spec.name}: {p.reason}" for p in probes if p.listed)
        return [Check("core", "h264 encoder", "fail", reasons or "none available", FFMPEG_FIX)]
    others = [p.spec.name for p in probes if p.works and p.spec is not chosen]
    detail = f"{chosen.name} ({chosen.label}), real encode passed"
    if others:
        detail += f"; fallbacks: {', '.join(others)}"
    checks = [Check("core", "h264 encoder", "ok", detail)]
    # A listed-but-broken hardware encoder is worth surfacing: usually a driver problem.
    checks += [
        Check("gpu", p.spec.name, "warn", f"compiled in but failed: {p.reason}"[:90])
        for p in probes
        if p.listed and not p.works and p.spec.kind == "nvenc"
    ]
    return checks


# --- gpu ------------------------------------------------------------------------------


def check_gpu() -> list[Check]:
    gpus = hardware.nvidia_gpus()
    if not gpus:
        detail = "no NVIDIA GPU detected (fine: core + export tiers do not need one)"
        return [Check("gpu", "nvidia gpu", "off", detail)]
    checks = [
        Check("gpu", "nvidia gpu", "ok", f"{g.name}, {g.vram_mb} MiB VRAM, driver {g.driver}")
        for g in gpus
    ]
    ffmpeg = which("ffmpeg")
    if ffmpeg:
        has_cuvid = "h264_cuvid" in hardware.listed_decoders(ffmpeg)
        has_overlay = "overlay_cuda" in hardware.listed_filters(ffmpeg)
        status: Status = "ok" if has_cuvid and has_overlay else "warn"
        cuvid, overlay = ("yes" if flag else "no" for flag in (has_cuvid, has_overlay))
        detail = f"h264_cuvid={cuvid}, overlay_cuda={overlay}"
        checks.append(
            Check("gpu", "ffmpeg cuda path", status, detail, "" if status == "ok" else FFMPEG_FIX)
        )
    return checks


# --- export ---------------------------------------------------------------------------


def check_browser() -> Check:
    install = "uv run playwright install chromium"
    probe = probe_browser()
    report = probe.report
    if report is None:
        return Check("export", "chromium", "fail", "; ".join(probe.errors)[:160], install)
    encoder = "hardware" if report.h264_hardware else "software" if report.h264_software else "none"
    detail = (
        f"{report.channel} {report.version}: WebGL2={'yes' if report.webgl2 else 'no'} "
        f"[{report.renderer[:48]}], WebCodecs H.264={encoder}, "
        f"secure-context={'yes' if report.secure_context else 'no'}"
    )
    if not report.export_ready:
        fix = "install Google Chrome or Edge (bundled Chromium has no H.264 encoder)"
        return Check("export", "chromium", "fail", detail, fix)
    if not report.gpu_accelerated:
        return Check(
            "export", "chromium", "warn", detail + " (software GL: slow)", "update GPU driver"
        )
    return Check("export", "chromium", "ok", detail)


def check_export_canary() -> Check:
    """A real 2 s export (`export.canary`): frames and duration as the MP4 index says."""
    from kinetix import export
    from kinetix.errors import KinetixError

    try:
        found = export.canary()
    except KinetixError as exc:
        return Check("export", "export canary", "fail", str(exc)[:160], exc.fix or "")
    rng = "full" if found.full_range else "limited"
    detail = (
        f"{found.frames} frames, {found.seconds:.3f} s on {found.browser} "
        f"({found.encoder}, {rng} range) in {found.took:.1f} s"
    )
    return Check("export", "export canary", "ok", detail)


# --- roto / audio ---------------------------------------------------------------------


def _installed(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def check_torch() -> Check:
    fix = "uv sync --extra roto"
    if not _installed("torch"):
        return Check("roto", "torch", "off", "not installed (optional AI tier)", fix)
    try:
        torch: Any = importlib.import_module("torch")
    except (ImportError, OSError) as exc:
        return Check("roto", "torch", "fail", f"import failed: {exc}"[:120], fix)
    version = str(torch.__version__)
    if torch.cuda.is_available():
        value = float((torch.ones(8, device="cuda") * 2).sum().item())  # real CUDA op
        name = str(torch.cuda.get_device_name(0))
        status: Status = "ok" if value == 16.0 else "fail"
        return Check("roto", "torch", status, f"{version}, CUDA {torch.version.cuda} on {name}")
    needs = f"{version}: rotoscope, depth and lyrics need an NVIDIA GPU (voice and captions do not)"
    return Check("roto", "torch", "warn", needs, fix)


def check_vendor() -> list[Check]:
    try:
        manifest = vendor.load_manifest()
    except (OSError, vendor.VendorError, TypeError, ValueError) as exc:
        return [Check("roto", "vendor.toml", "fail", str(exc)[:120])]
    checks: list[Check] = []
    for repo in manifest.repos:
        head = vendor.repo_head(repo)
        name = f"vendor/{repo.name}"
        if head is None:
            checks.append(Check("roto", name, "off", "not cloned", "uv run kinetix setup-vendor"))
        elif head != repo.sha:
            drift = f"at {head[:10]}, pinned {repo.sha[:10]}"
            checks.append(Check("roto", name, "warn", drift, "uv run kinetix setup-vendor"))
        else:
            checks.append(Check("roto", name, "ok", f"pinned {repo.sha[:10]} | {repo.license}"))
    for model in manifest.models:
        name = f"models/{model.file}"
        if vendor.model_present(model):
            checks.append(Check("roto", name, "ok", f"{model.size / 1e6:.0f} MB"))
        else:
            checks.append(Check("roto", name, "off", "missing", "uv run kinetix models --download"))
    fonts = sum(vendor.present(font.asset, vendor.fonts_dir()) for font in manifest.fonts)
    font_state = ("ok", f"{fonts} files") if fonts == len(manifest.fonts) else ("warn", "missing")
    checks.append(Check("export", "fonts", *font_state, "uv run kinetix setup-vendor"))
    for lib in manifest.libs:
        present = (vendor.libs_dir() / lib.file).is_file()
        status, detail = ("ok", f"/lib/{lib.file}") if present else ("warn", "not fetched")
        checks.append(
            Check("export", f"lib {lib.name}", status, detail, "uv run kinetix setup-vendor")
        )
    return checks


def check_audio() -> list[Check]:
    fix = "uv sync --extra audio"
    checks: list[Check] = []
    for module, label in (("librosa", "librosa"), ("faster_whisper", "faster-whisper")):
        if _installed(module):
            checks.append(Check("audio", label, "ok", "installed"))
        else:
            checks.append(Check("audio", label, "off", "not installed (optional tier)", fix))
    if ears.beat_this_available():
        checks.append(Check("audio", "beat tracker", "ok", "Beat This!"))
    else:
        detail = "librosa only: beats less exact, no bar lines"
        checks.append(Check("audio", "beat tracker", "warn", detail, "uv sync --extra beats"))
    if _installed("ctranslate2"):
        checks.append(_whisper_device())
    return checks


def check_gemini(*, quick: bool) -> Check:
    """Song lyrics are heard by Gemini when a key is set (ADR-112), else locally. Full doctor
    asks the key's live model list (one GET, no quota) so a retired model shows up here."""
    api_key = gemini.key()
    if not api_key:
        return Check("audio", "gemini hearing", "off", "optional: local Qwen3-ASR hears songs",
                     gemini.KEY_FIX, extra=True)  # fmt: skip
    if quick:
        return Check("audio", "gemini hearing", "ok", "key set (not checked with --quick)")
    try:
        live = set(gemini.live_models(api_key))
    except gemini.GeminiError as err:
        return Check("audio", "gemini hearing", "warn", f"key not usable: {err}", gemini.KEY_FIX)
    gone = [m for m in gemini.MODELS if m not in live]
    if len(gone) == len(gemini.MODELS):
        why = f"none of {', '.join(gone)} listed: songs fall back to local hearing"
        return Check("audio", "gemini hearing", "warn", why, "update kinetix (gemini.MODELS)")
    detail = f"first: {next(m for m in gemini.MODELS if m in live)}"
    return Check("audio", "gemini hearing", "warn" if gone else "ok",
                 detail + (f"; not listed: {', '.join(gone)}" if gone else ""))  # fmt: skip


def _whisper_device() -> Check:
    """Where whisper will run: CUDA needs a device and (Windows) CUDA 12 cuBLAS (ADR-045)."""
    why = ears.whisper_off_gpu()
    if why == "no CUDA device seen":
        return Check("audio", "whisper device", "warn", "CPU (no CUDA device seen)")
    if why:
        detail = f"CPU, ~7x slower: {why.split(' (fix')[0]}"
        return Check("audio", "whisper device", "warn", detail, "uv run kinetix models --download")
    return Check("audio", "whisper device", "ok", "CUDA float16")


# --- runner ---------------------------------------------------------------------------


def _as_list(result: Check | list[Check]) -> list[Check]:
    return result if isinstance(result, list) else [result]


def run_checks(*, quick: bool = False) -> list[Check]:
    """Run every probe. ``quick`` skips the browser launch, the export canary and torch."""
    uv_fix = _os_fix(
        windows="winget install astral-sh.uv",
        macos="brew install uv",
        linux="curl -LsSf https://astral.sh/uv/install.sh | sh",
    )
    git_fix = _os_fix(
        windows="winget install Git.Git", macos="brew install git", linux="sudo apt install git"
    )
    probes: list[Callable[[], Check | list[Check]]] = [
        check_platform,
        check_python,
        lambda: check_tool("uv", ["--version"], uv_fix, required=False),
        lambda: check_tool("git", ["--version"], git_fix, required=False),
        lambda: check_tool("ffmpeg", ["-version"], FFMPEG_FIX, required=True),
        lambda: check_tool("ffprobe", ["-version"], FFMPEG_FIX, required=True),
        check_encoder,
        check_gpu,
        check_vendor,
        check_audio,
        lambda: check_gemini(quick=quick),
    ]
    if not quick:
        probes += [check_browser, check_export_canary, check_torch]
    checks = [check for probe in probes for check in _as_list(probe())]
    return sorted(checks, key=lambda c: TIERS.index(c.tier))  # stable: keeps order within a tier


def tier_status(checks: Iterable[Check]) -> dict[Tier, Status]:
    """Worst status per tier: fail > off > warn > ok. An extra that is off takes nothing away."""
    rank: dict[Status, int] = {"ok": 0, "warn": 1, "off": 2, "fail": 3}
    summary: dict[Tier, Status] = {}
    for check in checks:
        if check.extra and check.status == "off":
            continue
        current = summary.get(check.tier, "ok")
        summary[check.tier] = check.status if rank[check.status] > rank[current] else current
    return summary


def exit_code(checks: Iterable[Check]) -> int:
    return 1 if any(c.tier == "core" and c.status == "fail" for c in checks) else 0


def to_json(checks: list[Check]) -> dict[str, Any]:
    return {
        "ok": exit_code(checks) == 0,
        "tiers": tier_status(checks),
        "checks": [asdict(c) for c in checks],
    }
