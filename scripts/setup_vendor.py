"""One-command vendor reproduction: `uv run python scripts/setup_vendor.py`.

Thin alias for `uv run kinetix setup-vendor`; pins live in vendor.toml.
"""

from kinetix.cli import app

if __name__ == "__main__":
    app(["setup-vendor"])
