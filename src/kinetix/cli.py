"""`kinetix` command-line entry point."""

from __future__ import annotations

import contextlib
import inspect
import io
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from kinetix import __version__, doctor, vendor
from kinetix.capabilities import CAPABILITIES, Capability, call, mirror_signature
from kinetix.errors import EXPLAINED, KinetixError, explained

app = typer.Typer(
    help="KinetixHTML: single-HTML video editor + AI roto + GPU exporter.", no_args_is_help=True
)


def _safe_streams() -> None:
    """Text that does not fit the console's code page (an emoji in a clip name, a lyric)
    raised UnicodeEncodeError when the output was piped on Windows (cp1252), killing the
    command after its work was done (F-45). Piped output is UTF-8; a console replaces what
    it cannot show."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            piped = not stream.isatty()
            stream.reconfigure(encoding="utf-8" if piped else stream.encoding, errors="replace")


_safe_streams()
console = Console()

_STYLE: dict[doctor.Status, tuple[str, str]] = {
    "ok": ("OK", "green"),
    "warn": ("WARN", "yellow"),
    "fail": ("FAIL", "bold red"),
    "off": ("off", "dim"),
}
_TIER_NOTE: dict[doctor.Tier, str] = {
    "core": "editor + analyzer + ffmpeg (required)",
    "export": "headless Chromium WebGL2/WebCodecs render",
    "gpu": "NVIDIA acceleration (optional)",
    "roto": "AI matting / tracking / depth (optional: --extra roto)",
    "audio": "beats + transcription (optional: --extra audio)",
}


@app.command()
def version() -> None:
    """Print the KinetixHTML version."""
    console.print(__version__)


@app.command("doctor")
def doctor_cmd(
    as_json: Annotated[bool, typer.Option("--json", help="Machine-readable output.")] = False,
    quick: Annotated[bool, typer.Option("--quick", help="Skip browser launch + torch.")] = False,
) -> None:
    """Show what this machine supports and the exact 1-line fix for anything missing."""
    checks = doctor.run_checks(quick=quick)
    if as_json:
        typer.echo(json.dumps(doctor.to_json(checks), indent=2))
        raise typer.Exit(doctor.exit_code(checks))

    table = Table(title=f"kinetix doctor  (v{__version__})", title_justify="left", expand=False)
    for column in ("tier", "check", "status", "detail"):
        table.add_column(column, overflow="fold")
    for check in checks:
        text, style = _STYLE[check.status]
        table.add_row(check.tier, check.name, f"[{style}]{text}[/]", check.detail)
    console.print(table)

    console.print("[bold]Tiers[/]")
    for tier, status in doctor.tier_status(checks).items():
        text, style = _STYLE[status]
        console.print(f"  [{style}]{text:>4}[/]  {tier:<7} {_TIER_NOTE[tier]}")

    fixes = list(dict.fromkeys(c.fix for c in checks if c.fix and c.status != "ok"))
    if fixes:
        console.print("[bold]Fix / enable[/]")
        for fix in fixes:
            console.print(f"  $ {fix}", markup=False, highlight=False)
    raise typer.Exit(doctor.exit_code(checks))


@app.command("setup-vendor")
def setup_vendor(
    only: Annotated[str | None, typer.Option(help="Sync just this repo name.")] = None,
) -> None:
    """Clone every vendor/ repo at its exact pinned commit (idempotent)."""
    repos = [r for r in vendor.load_manifest().repos if only in (None, r.name)]
    if not repos:
        console.print(f"[red]no repo named {only!r} in vendor.toml[/]")
        raise typer.Exit(2)
    failed = False
    for repo in repos:
        try:
            outcome = vendor.sync_repo(repo)
        except vendor.VendorError as exc:
            failed = True
            console.print(f"[red]FAIL[/] {repo.name}: {exc}", highlight=False)
        else:
            console.print(
                f"[green]OK[/]   {repo.name} @ {repo.sha[:10]} ({outcome})", highlight=False
            )
    if only is None:
        for note in vendor.ensure_assets():
            failed = True
            console.print(f"[red]FAIL[/] {note}", highlight=False, markup=False)
        console.print(f"[green]OK[/]   web libraries + fonts in {vendor.libs_dir().parent}")
    raise typer.Exit(1 if failed else 0)


@app.command()
def models(
    source: Annotated[
        Path | None,
        typer.Option("--from", help="Folder that may already hold the weights (hard-linked)."),
    ] = None,
    download: Annotated[bool, typer.Option(help="Download anything not found locally.")] = False,
) -> None:
    """Place sha256-verified model weights (and native runtimes, e.g. CUDA 12 cuBLAS for GPU
    whisper on Windows) in models/ without re-downloading what you have."""
    failed = False
    for model in vendor.load_manifest().models:
        try:
            outcome = vendor.fetch_model(model, source_dir=source, download=download)
        except (vendor.VendorError, OSError) as exc:
            failed = True
            console.print(f"[red]FAIL[/] {model.file}: {exc}", highlight=False)
        else:
            console.print(f"[green]OK[/]   {model.file} ({outcome})", highlight=False)
    for runtime in vendor.load_manifest().runtimes:
        try:
            outcome = vendor.fetch_runtime(runtime, download=download)
        except (vendor.VendorError, OSError) as exc:
            failed = True
            console.print(f"[red]FAIL[/] {runtime.name}: {exc}", highlight=False)
        else:
            console.print(f"[green]OK[/]   {runtime.name} ({outcome})", highlight=False)
    raise typer.Exit(1 if failed else 0)


# --- capabilities: commands generated from the registry, never written by hand ----------


def _print_human(result: dict[str, object]) -> None:
    """Readable one-line-per-field view; long lists show their size and first few values."""
    for key, value in result.items():
        shown: object = value
        if isinstance(value, str) and "\n" in value:
            typer.echo(value)  # a document (`start`'s brief): as written, not wrapped or labelled
            continue
        if isinstance(value, list):
            scalars = all(not isinstance(item, dict | list) for item in value)
            head = ", ".join(str(item) for item in value[:8]) + (", ..." if len(value) > 8 else "")
            shown = f"{len(value)} [{head}]" if scalars else f"{len(value)} items"
        elif isinstance(value, dict):
            shown = json.dumps(value)
        console.print(f"{key}: {shown}", highlight=False, markup=False, soft_wrap=True)


def _capability_command(capability: Capability) -> Callable[..., None]:
    """Build a Typer command whose parameters mirror the capability function's signature."""

    def command(**arguments: object) -> None:
        as_json = bool(arguments.pop("as_json"))
        try:
            # --json: stdout carries ONE JSON document. Whatever a library prints while the
            # call runs goes to stderr ("xFormers not available" broke `depth --json` parsing).
            with contextlib.redirect_stdout(sys.stderr if as_json else sys.stdout):
                result = call(capability, **arguments)
        except (KinetixError, *EXPLAINED) as raised:
            exc = explained(raised, command=capability.cli_name)  # the MCP door's words too
            if as_json:
                typer.echo(json.dumps({"error": str(exc), "fix": exc.fix}))
            else:
                console.print(f"[red]error:[/] {escape(str(exc))}", highlight=False)
                if exc.fix:
                    console.print(f"  fix: {exc.fix}", highlight=False, markup=False)
            raise typer.Exit(1) from raised
        if as_json:
            typer.echo(json.dumps(result))
        else:
            _print_human(result)

    json_flag = inspect.Parameter(
        "as_json",
        inspect.Parameter.KEYWORD_ONLY,
        default=False,
        annotation=Annotated[bool, typer.Option("--json", help="Stable JSON on stdout.")],
    )
    mirror_signature(command, capability, extra=[json_flag])
    return command


for _capability in CAPABILITIES:
    # Docstrings hold JS like `[matte, f - start]`, which Rich would swallow as markup.
    _help = escape(_capability.summary)
    app.command(_capability.cli_name, help=_help)(_capability_command(_capability))


@app.command()
def mcp(
    http: Annotated[bool, typer.Option("--http", help="Serve Streamable HTTP, not stdio.")] = False,
    host: Annotated[str, typer.Option(help="Bind address for --http.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port for --http.")] = 8765,
) -> None:
    """Serve every capability as MCP tools so an AI agent can drive the editor."""
    from kinetix import mcp_server  # imported late: keeps `kinetix doctor` start-up instant

    mcp_server.serve(http=http, host=host, port=port)


@app.command()
def preview(
    edit: Annotated[Path, typer.Argument(help="Edit folder or edit.html.")],
) -> None:
    """Serve the live player for an edit on http://127.0.0.1 (Ctrl+C to stop)."""
    import time

    from kinetix import project

    try:
        source = project.locate(edit)
    except KinetixError as exc:
        console.print(f"[red]error:[/] {exc}", highlight=False)
        raise typer.Exit(1) from exc
    with project.hosted(source) as server:
        console.print(f"preview: {project.page_url(server, source)}", highlight=False)
        console.print("space = play/pause, arrows = step, Ctrl+C = stop", style="dim")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            console.print("stopped", style="dim")


@app.command()
def studio(
    edit: Annotated[
        Path | None,
        typer.Argument(help="Edit folder or edit.html. None: the Home (edits, new draft)."),
    ] = None,
    root: Annotated[
        Path, typer.Option(help="Home only: the folder whose edits are listed.")
    ] = Path(),
    browser: Annotated[bool, typer.Option(help="Open the page in your browser.")] = True,
) -> None:
    """Open the Studio: the edit's player over a timeline you edit with the keyboard; every
    change is a logged patch to timeline.json, shared with agents (Ctrl+C to stop). With no
    edit: the Home, which lists edits, drafts a clips folder, opens and exports (no terminal)."""
    import time
    import webbrowser

    from kinetix import api, home, project, session, timeline
    from kinetix import studio as studio_page

    if edit is None:
        with session.activated(), home.hosted(root) as server:
            url = server.url("/")
            console.print(f"Kinetix Studio Home: {url}", highlight=False)
            console.print("keep this window open while you edit; Ctrl+C stops", style="dim")
            if browser:
                webbrowser.open(url)
            try:
                while True:
                    time.sleep(3600)
            except KeyboardInterrupt:
                console.print("stopped", style="dim")
        return
    try:
        source = project.locate(edit)
        timeline.read(source.parent / api.DATA_FILE)  # no timeline.json: fail now, with a fix
    except (KinetixError, OSError) as exc:
        console.print(f"[red]error:[/] {exc}", highlight=False)
        raise typer.Exit(1) from exc
    # One warm browser for the reviews R runs (each would otherwise start Chrome cold).
    with session.activated(), studio_page.hosted(source) as server:
        console.print(f"studio: {server.url('__kinetix/studio')}", highlight=False)
        if browser:
            webbrowser.open(server.url("__kinetix/studio"))
        console.print(
            "space play, arrows step, J/K/L shuttle, S split, X delete, M marker, B snap, "
            "E curve + effects, R review, F next finding, Ctrl+Z/Ctrl+Y undo/redo, Ctrl+C stop",
            style="dim",
        )
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            console.print("stopped", style="dim")


@app.command()
def watch(
    edit: Annotated[Path, typer.Argument(help="Edit folder or edit.html.")],
    out: Annotated[
        Path | None, typer.Option(help="Output MP4 (default: out.mp4 in the edit).")
    ] = None,
    bitrate_mbps: Annotated[float, typer.Option(help="Video bitrate.")] = 12.0,
) -> None:
    """Re-export whenever a file of the edit changes, using one warm browser (Ctrl+C to stop)."""
    import time

    from kinetix import export as export_pass
    from kinetix import project, session

    try:
        source = project.locate(edit)
    except KinetixError as exc:
        console.print(f"[red]error:[/] {exc}", highlight=False)
        raise typer.Exit(1) from exc
    target = out or source.parent / "out.mp4"
    seen = ""
    console.print(f"watching {source.parent} -> {target}  (Ctrl+C to stop)", highlight=False)
    with session.activated():
        try:
            while True:
                stamp = project.fingerprint(source, exclude=target)
                if stamp != seen:
                    seen = stamp
                    try:
                        result = export_pass.export(
                            source, target, bitrate=round(bitrate_mbps * 1e6)
                        )
                    except KinetixError as exc:
                        console.print(f"[red]error:[/] {exc}", highlight=False, markup=False)
                    else:
                        console.print(
                            f"exported in {result.seconds:.2f}s "
                            f"({result.segments_rendered}/{result.segments} segments rendered)",
                            highlight=False,
                        )
                    # The export itself may touch files (e.g. out.mp4 outside the edit's
                    # folder is excluded, but editors write temp files): re-read the stamp.
                    seen = project.fingerprint(source, exclude=target)
                time.sleep(0.2)
        except KeyboardInterrupt:
            console.print("stopped", style="dim")


if __name__ == "__main__":
    app()
