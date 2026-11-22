#!/bin/sh
# Double-click (macOS) or run (Linux) to open Kinetix Studio Home in your browser.
cd "$(dirname "$0")" || exit 1
command -v uv >/dev/null 2>&1 || { echo "uv is not installed: https://docs.astral.sh/uv/getting-started/installation/"; exit 1; }
exec uv run kinetix studio "$@"
