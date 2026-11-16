"""Reproducible vendor/ repos and model weights, driven by the pinned vendor.toml manifest.

Repos are fetched shallow at an exact commit SHA. Weights are verified by sha256 and can
be hard-linked from an existing local folder (zero extra disk) instead of re-downloaded.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tomllib
import urllib.request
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
class Manifest:
    repos: tuple[RepoSpec, ...]
    models: tuple[ModelSpec, ...]
    libs: tuple[ModelSpec, ...]  # web libraries served to edits at /lib/<file>


def load_manifest(path: Path | None = None) -> Manifest:
    source = path or paths.manifest_path()
    with source.open("rb") as handle:
        data = tomllib.load(handle)
    repos = tuple(RepoSpec(name=name, **spec) for name, spec in data.get("repos", {}).items())
    models = tuple(ModelSpec(name=name, **spec) for name, spec in data.get("models", {}).items())
    libs = tuple(ModelSpec(name=name, **spec) for name, spec in data.get("libs", {}).items())
    for repo in repos:
        if len(repo.sha) != _SHA_LEN or not repo.url.startswith("https://"):
            raise VendorError(f"{repo.name}: needs an https url and a full 40-char commit sha")
    return Manifest(repos, models, libs)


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


def ensure_libs(*, download: bool = True) -> list[str]:
    """Make every pinned web library available under libs_dir(). Returns one note per
    library that could not be fetched (offline, say); an empty list means all present."""
    notes: list[str] = []
    for lib in load_manifest().libs:
        target = libs_dir() / lib.file
        if target.is_file() and target.stat().st_size == lib.size:
            continue
        try:
            fetch_file(lib, target, source_dir=None, download=download)
        except (VendorError, OSError) as exc:
            notes.append(f"/lib/{lib.file} unavailable ({exc}); fix: uv run kinetix setup-vendor")
    return notes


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
