"""The MCP HTTP server's bearer token: made once per KINETIX_HOME, read by the server, by
`bench/mcp_call.py` and by Claude Code (`.mcp.json` runs `python -m kinetix.mcp_auth` as its
headersHelper and gets the header as JSON).

Stdlib + `kinetix.paths` only: Claude Code runs the helper on every connect, and importing
`mcp` alone costs ~1.0 s. Claude Code strips credential-looking variables (TOKEN, KEY, ...)
from the helper's environment, so the token lives in a file, never in an env var (ADR-111).
"""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

from kinetix import paths

TOKEN_FILE = "mcp-http.token"  # noqa: S105 (a file name)


def token_file() -> Path:
    """Owner-only where POSIX allows."""
    return paths.cache_dir() / TOKEN_FILE


def http_token() -> str:
    file = token_file()
    if not file.is_file():
        file.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass  # the server and a helper raced to make it: read the winner's token
        else:
            with os.fdopen(fd, "w", encoding="ascii") as out:
                out.write(secrets.token_hex(16))
    return file.read_text(encoding="ascii").strip()


def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {http_token()}"}


if __name__ == "__main__":
    print(json.dumps(headers()))
