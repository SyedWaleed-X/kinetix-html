"""Prepare a KX-COLD-20 run folder: footage copied and sha256-checked, an empty KINETIX_HOME.

    uv run python bench/cold_edit/prepare.py --root "<arsenal root>" [--out <run folder>]

The originals are only read (ADR-094). Writes env.sh for the agent and prints what to start next
(bench/cold_edit/README.md steps 2-4).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def env_script(run: Path) -> str:
    """The shell helpers the agent sources before every call (POSIX paths work in Git Bash)."""
    posix = run.as_posix()
    return "\n".join(
        [
            f'B="{posix}"',
            f'R="{REPO.as_posix()}"',
            f'export KINETIX_HOME="{posix}/home"',
            f'export KINETIX_MODELS_DIR="{(REPO / "models").as_posix()}"',
            f'export KINETIX_VENDOR_DIR="{(REPO / "vendor").as_posix()}"',
            'export KINETIX_MCP_URL="http://127.0.0.1:8766/mcp"',
            f'export KINETIX_MCP_LOG="{posix}/logs/mcp.jsonl"',
            'stage() { echo "$(date +%s.%N | cut -c1-14) $*" >> "$B/logs/stages.log"; }',
            'kx() { (cd "$R" && uv run python bench/mcp_call.py "$@"); }',
            "",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="what the local paths are under")
    names = REPO.parent / "kinetix-work" / "kx-cold-20" / "inputs.local.json"
    parser.add_argument("--names", type=Path, default=names, help="local names + paths by sha256")
    default_out = REPO.parent / "kinetix-work" / "kx-cold-20" / "runs" / date.today().isoformat()
    parser.add_argument("--out", type=Path, default=default_out, help="a new, empty run folder")
    args = parser.parse_args()
    run: Path = args.out.resolve()
    if run.exists() and any(run.iterdir()):
        raise SystemExit(f"{run} is not empty: pick a new --out")
    for sub in ("footage", "home", "edit", "logs"):
        (run / sub).mkdir(parents=True, exist_ok=True)
    # The repo pins sha256 + size; the names (the user's library) stay local, matched by sha256.
    local = {i["sha256"]: i for i in json.loads(args.names.read_text(encoding="utf-8"))}
    for pinned in json.loads((HERE / "inputs.json").read_text(encoding="utf-8")):
        if pinned["sha256"] not in local:
            raise SystemExit(
                f"{args.names} has no entry for {pinned['id']} ({pinned['sha256'][:12]})"
            )
        item = local[pinned["sha256"]]
        src: Path = args.root / item["under_root"]
        dst = run / "footage" / item["file"]
        shutil.copyfile(src, dst)
        if sha256(dst) != item["sha256"]:
            raise SystemExit(
                f"{src} does not match inputs.json (sha256): not the benchmark footage"
            )
    shutil.copyfile(REPO / "vendor.toml", run / "home" / "vendor.toml")
    (run / "env.sh").write_text(env_script(run), encoding="utf-8", newline="\n")
    print(f"run folder: {run}")
    print("next: telemetry, the server, then the agent (bench/cold_edit/README.md steps 2-4)")


if __name__ == "__main__":
    main()
