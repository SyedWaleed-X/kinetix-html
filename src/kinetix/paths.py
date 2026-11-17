"""Project path resolution.

Nothing in the codebase hardcodes an OS path: every location derives from the project
root (found by walking up to ``vendor.toml``) or from an environment override.
"""

from __future__ import annotations

import functools
import os
from pathlib import Path

ENV_HOME = "KINETIX_HOME"
ENV_MODELS = "KINETIX_MODELS_DIR"
ENV_VENDOR = "KINETIX_VENDOR_DIR"
MANIFEST_NAME = "vendor.toml"


def project_root() -> Path:
    """Return the project root: $KINETIX_HOME, else nearest ancestor holding vendor.toml."""
    return _root(os.environ.get(ENV_HOME, ""), os.getcwd())  # noqa: PTH109 (a str key: cheap)


# Memoised on its inputs: resolve() and the walk up cost ~0.7 ms on Windows, and a review of
# a 5-minute edit builds ~900 cache paths (1.6 s). The env var and cwd stay live inputs.
@functools.lru_cache(maxsize=16)
def _root(override: str, where: str) -> Path:
    if override:
        return Path(override).expanduser().resolve()
    cwd = Path(where).resolve()
    for candidate in (cwd, *cwd.parents):
        if (candidate / MANIFEST_NAME).is_file():
            return candidate
    # Editable install layout: <root>/src/kinetix/paths.py
    return Path(__file__).resolve().parents[2]


def manifest_path() -> Path:
    return project_root() / MANIFEST_NAME


def vendor_dir() -> Path:
    override = os.environ.get(ENV_VENDOR)
    return Path(override).expanduser().resolve() if override else project_root() / "vendor"


def models_dir() -> Path:
    override = os.environ.get(ENV_MODELS)
    return Path(override).expanduser().resolve() if override else project_root() / "models"


def cache_dir() -> Path:
    """Root of the content-addressed asset cache (proxies, mattes, depth, analysis)."""
    return project_root() / ".kinetix-cache"
