"""Reproducible vendor/ repos and model weights, driven by the pinned vendor.toml manifest.

Repos are fetched shallow at an exact commit SHA. Weights are verified by sha256 and can
be hard-linked from an existing local folder (zero extra disk) instead of re-downloaded.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tomllib
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from kinetix import paths
from kinetix.proc import run, which

_SHA_LEN = 40
_HASH_CHUNK = 1 << 20


class VendorError(RuntimeError):
    """A vendor repo or model could not be brought to its pinned state."""


@dataclass(frozen=True, slots=True)
class RepoSpec:
    name: str
    url: str
    sha: str
    license: str
    role: str


@dataclass(frozen=True, slots=True)
class ModelSpec:
    name: str
    file: str
    url: str
    sha256: str
    size: int


@dataclass(frozen=True, slots=True)
class FontSpec:
    """A pinned typeface file and what the runtime needs to declare it."""

    asset: ModelSpec
    family: str
    style: str  # "normal" | "italic"
    weight: str  # CSS range, "100 900" for a variable weight axis
    stretch: str  # CSS range, "62% 125%" for a variable width axis
    role: str  # one line for agents choosing type ("" for an italic companion)


@dataclass(frozen=True, slots=True)
class RuntimeSpec:
    """Native libraries a dependency loads, taken from a pinned wheel: only ``files`` are
    kept (in load order), each checked against its own sha256; the wheel is deleted."""

    name: str
    url: str
    sha256: str  # of the wheel
    size: int
    folder: str  # under models/
    platform: str  # the sys.platform it applies to
    files: tuple[tuple[str, str], ...]  # (path inside the wheel, sha256 of that file)


@dataclass(frozen=True, slots=True)
class Manifest:
    repos: tuple[RepoSpec, ...]
    models: tuple[ModelSpec, ...]
    libs: tuple[ModelSpec, ...]  # web libraries served to edits at /lib/<file>
    fonts: tuple[FontSpec, ...]  # typefaces served at /fonts/<file>, declared by the runtime
    runtimes: tuple[RuntimeSpec, ...]  # native libraries from pinned wheels


def load_manifest(path: Path | None = None) -> Manifest:
    source = path or paths.manifest_path()
    with source.open("rb") as handle:
        data = tomllib.load(handle)
    repos = tuple(RepoSpec(name=name, **spec) for name, spec in data.get("repos", {}).items())
    models = tuple(ModelSpec(name=name, **spec) for name, spec in data.get("models", {}).items())
    libs = tuple(ModelSpec(name=name, **spec) for name, spec in data.get("libs", {}).items())
    fonts = tuple(_font(name, spec) for name, spec in data.get("fonts", {}).items())
    runtimes = tuple(_runtime(name, spec) for name, spec in data.get("runtimes", {}).items())
    for repo in repos:
        if len(repo.sha) != _SHA_LEN or not repo.url.startswith("https://"):
            raise VendorError(f"{repo.name}: needs an https url and a full 40-char commit sha")
    return Manifest(repos, models, libs, fonts, runtimes)


def _runtime(name: str, spec: dict[str, object]) -> RuntimeSpec:
    files = spec["files"]
    if not isinstance(files, list):
        raise VendorError(f"runtimes.{name}.files must be a list of [member, sha256]")
    return RuntimeSpec(
        name=name,
        url=str(spec["url"]),
        sha256=str(spec["sha256"]),
        size=int(str(spec["size"])),
        folder=str(spec["folder"]),
        platform=str(spec["platform"]),
        files=tuple((str(member), str(digest)) for member, digest in files),
    )


def _font(name: str, spec: dict[str, str | int]) -> FontSpec:
    asset = ModelSpec(
        name, str(spec["file"]), str(spec["url"]), str(spec["sha256"]), int(spec["size"])
    )
    return FontSpec(
        asset=asset,
        family=str(spec["family"]),
        style=str(spec["style"]),
        weight=str(spec["weight"]),
        stretch=str(spec["stretch"]),
        role=str(spec["role"]),
    )


# --- repos ----------------------------------------------------------------------------


def repo_head(repo: RepoSpec) -> str | None:
    """Checked-out commit of vendor/<name>, or None if it is not cloned."""
    target = paths.vendor_dir() / repo.name
    if not (target / ".git").exists():
        return None
    result = run(["git", "rev-parse", "HEAD"], cwd=target)
    return result.stdout.strip() if result.ok else None


def sync_repo(repo: RepoSpec) -> str:
    """Bring vendor/<name> to the pinned SHA. Returns 'already pinned' | 'updated' | 'cloned'."""
    if not which("git"):
        raise VendorError("git not found on PATH")
    head = repo_head(repo)
    if head == repo.sha:
        return "already pinned"
    target = paths.vendor_dir() / repo.name
    target.mkdir(parents=True, exist_ok=True)
    steps: list[list[str]] = []
    if head is None:
        steps += [["git", "init", "--quiet"], ["git", "remote", "add", "origin", repo.url]]
    steps += [
        ["git", "fetch", "--quiet", "--depth", "1", "origin", repo.sha],
        ["git", "-c", "advice.detachedHead=false", "checkout", "--quiet", "FETCH_HEAD"],
    ]
    for step in steps:
        result = run(step, cwd=target, timeout=900.0)
        if not result.ok:
            raise VendorError(f"{repo.name}: `{' '.join(step[:3])}` failed: {result.error_line}")
    if repo_head(repo) != repo.sha:
        raise VendorError(f"{repo.name}: checkout did not land on pinned sha {repo.sha[:12]}")
    return "cloned" if head is None else "updated"


# --- models ---------------------------------------------------------------------------


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def model_path(model: ModelSpec) -> Path:
    return paths.models_dir() / model.file


def libs_dir() -> Path:
    return paths.models_dir() / "libs"


def fonts_dir() -> Path:
    return paths.models_dir() / "fonts"


def present(spec: ModelSpec, folder: Path) -> bool:
    """Cheap check (size only); the sha256 is verified when the file is fetched."""
    target = folder / spec.file
    return target.is_file() and target.stat().st_size == spec.size


def present_fonts() -> list[FontSpec]:
    return [font for font in load_manifest().fonts if present(font.asset, fonts_dir())]


def ensure_assets(*, download: bool = True) -> list[str]:
    """Make every pinned web library and typeface available to edits (/lib, /fonts).
    Returns one note naming what could not be fetched (offline, say); [] = all present.
    One note, not one per file: offline, 23 notes made new_edit's reply 3.5K characters."""
    manifest = load_manifest()
    wanted = [(lib, libs_dir(), "lib") for lib in manifest.libs]
    wanted += [(font.asset, fonts_dir(), "fonts") for font in manifest.fonts]
    missing: list[str] = []
    reason = ""
    for spec, folder, mount in wanted:
        if present(spec, folder):
            continue
        try:
            fetch_file(spec, folder / spec.file, source_dir=None, download=download)
        except (VendorError, OSError) as exc:
            missing.append(f"/{mount}/{spec.file}")
            reason = reason or str(exc)[:120]
    if not missing:
        return []
    shown = ", ".join(missing[:5]) + (f" and {len(missing) - 5} more" if len(missing) > 5 else "")
    return [f"{len(missing)} pinned files unavailable ({reason}): {shown}; "
            "fix: uv run kinetix setup-vendor"]  # fmt: skip


def model_present(model: ModelSpec) -> bool:
    """Cheap presence check (size only); full sha256 is verified when the file is fetched."""
    target = model_path(model)
    return target.is_file() and target.stat().st_size == model.size


def _verified(path: Path, model: ModelSpec) -> bool:
    return path.is_file() and path.stat().st_size == model.size and sha256_of(path) == model.sha256


def _link_or_copy(source: Path, target: Path) -> str:
    try:
        os.link(source, target)
    except OSError:  # different volume or filesystem without hard links
        shutil.copy2(source, target)
        return "copied"
    return "hard-linked"


def _download(model: ModelSpec, target: Path) -> None:  # a model or a library
    partial = target.with_suffix(target.suffix + ".part")
    request = urllib.request.Request(model.url, headers={"User-Agent": "kinetix-html"})  # noqa: S310
    with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as out:  # noqa: S310
        shutil.copyfileobj(response, out, _HASH_CHUNK)
    if not _verified(partial, model):
        partial.unlink(missing_ok=True)
        raise VendorError(f"{model.file}: downloaded file failed sha256 verification")
    partial.replace(target)


def fetch_model(model: ModelSpec, *, source_dir: Path | None, download: bool) -> str:
    """Ensure models/<file> exists and matches its sha256. Returns how it was satisfied."""
    return fetch_file(model, model_path(model), source_dir=source_dir, download=download)


def fetch_file(model: ModelSpec, target: Path, *, source_dir: Path | None, download: bool) -> str:
    """Ensure ``target`` exists and matches the spec's sha256. Returns how."""
    if target.is_file():
        if _verified(target, model):
            return "already verified"
        raise VendorError(f"{model.file}: exists but fails sha256; delete it and re-run")
    target.parent.mkdir(parents=True, exist_ok=True)
    if source_dir is not None:
        candidate = source_dir / model.file
        if _verified(candidate, model):
            return f"{_link_or_copy(candidate, target)} from {source_dir}"
    if download:
        _download(model, target)
        return "downloaded"
    raise VendorError(f"{model.file}: not found locally; re-run with --download")


def runtime_files(spec: RuntimeSpec) -> list[Path]:
    folder = paths.models_dir() / spec.folder
    return [folder / Path(member).name for member, _ in spec.files]


def fetch_runtime(spec: RuntimeSpec, *, download: bool) -> str:
    """Ensure the spec's files are in models/<folder>, sha256-verified. Returns how."""
    if sys.platform != spec.platform:
        return f"not needed on {sys.platform}"
    targets = runtime_files(spec)
    wanted = dict(zip(targets, (digest for _, digest in spec.files), strict=True))
    if all(t.is_file() and sha256_of(t) == d for t, d in wanted.items()):
        return "already verified"
    if not download:
        raise VendorError("not found locally; re-run with --download")
    folder = targets[0].parent
    folder.mkdir(parents=True, exist_ok=True)
    wheel = ModelSpec(spec.name, f"{spec.name}.whl", spec.url, spec.sha256, spec.size)
    archive = folder / wheel.file
    _download(wheel, archive)  # sha256-verified, or deleted and raised
    try:
        with zipfile.ZipFile(archive) as bundle:
            for (member, digest), target in zip(spec.files, targets, strict=True):
                partial = target.with_suffix(target.suffix + ".part")
                with bundle.open(member) as source, partial.open("wb") as out:
                    shutil.copyfileobj(source, out, _HASH_CHUNK)
                if sha256_of(partial) != digest:
                    partial.unlink()
                    raise VendorError(f"{spec.name}: {member} failed sha256 verification")
                partial.replace(target)
    finally:
        archive.unlink(missing_ok=True)  # ~550 MB, of which two files were needed
    return "downloaded"


def load_runtime(name: str) -> str:
    """Load a runtime's libraries into this process by full path, so a dependency that
    loads them by bare name (ctranslate2 does, and the default DLL search ignores
    os.add_dll_directory) finds them. Returns "" when loaded or not needed on this
    platform, else why not, with the fix."""
    spec = next(r for r in load_manifest().runtimes if r.name == name)
    if sys.platform != spec.platform:
        return ""
    missing = [p.name for p in runtime_files(spec) if not p.is_file()]
    if missing:
        return f"{', '.join(missing)} not installed (fix: uv run kinetix models --download)"
    import ctypes

    for file in runtime_files(spec):
        ctypes.WinDLL(str(file))
    return ""


def require_tier(repos: tuple[str, ...], models: tuple[str, ...], fix: str) -> None:
    """Fail with ``fix`` unless torch, the pinned ``repos`` and verified ``models`` (file
    names) are present; then put the repos on sys.path for their module-level imports."""
    import importlib.util
    import sys

    from kinetix.errors import KinetixError

    if importlib.util.find_spec("torch") is None:
        raise KinetixError("the roto tier is not installed", fix=fix)
    manifest = load_manifest()
    for name in repos:
        repo = next(r for r in manifest.repos if r.name == name)
        if repo_head(repo) != repo.sha:
            raise KinetixError(f"vendor/{name} is missing or not at its pinned commit", fix=fix)
    for file in models:
        model = next(m for m in manifest.models if m.file == file)
        if not model_present(model):
            raise KinetixError(f"model {file} is missing", fix=fix)
    for name in repos:
        path = str(paths.vendor_dir() / name)
        if path not in sys.path:
            sys.path.insert(0, path)
