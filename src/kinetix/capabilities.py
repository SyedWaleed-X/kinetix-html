"""The capability registry: one list that both the CLI and the MCP server are built from.

Adding a capability = write a pure function in `kinetix.api` and append one line here.
Neither surface is ever edited by hand, so they cannot drift apart (ADR-014).
"""

from __future__ import annotations

import dataclasses
import inspect
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kinetix import api, inventory


@dataclass(frozen=True, slots=True)
class Capability:
    name: str  # snake_case: the MCP tool name; the CLI command is the kebab-case form
    func: Callable[..., Any]
    # Result fields holding a PNG the agent is meant to look at: MCP returns them inline as
    # image content (V11-08b), saving the Read turn that followed every such call.
    images: tuple[str, ...] = ()

    @property
    def cli_name(self) -> str:
        return self.name.replace("_", "-")

    @property
    def summary(self) -> str:
        return " ".join((self.func.__doc__ or "").split())


CAPABILITIES: tuple[Capability, ...] = (
    Capability("probe", api.probe),
    Capability("analyze", api.analyze),
    Capability("ingest", inventory.ingest),
    Capability("inspect_frames", api.inspect_frames, images=("path",)),
    Capability("rotoscope", api.rotoscope),
    Capability("depth", api.depth_pass),
    Capability("flow", api.flow),
    Capability("draft", api.draft),
    Capability("match_cuts", api.match_cuts),
    Capability("new_edit", api.new_edit),
    Capability("render_frames", api.render_frames, images=("path",)),
    Capability("export", api.export),
    Capability("review", api.review, images=("sheet", "map")),
    Capability("patch", api.patch),
    Capability("undo", api.undo),
    Capability("variants", api.variants, images=("sheet",)),
    Capability("captions", api.captions),
    Capability("faces", api.faces),
    Capability("fetch", api.fetch),
)


def to_jsonable(value: object) -> object:
    """Dataclass results -> plain JSON data. The single serialiser for CLI and MCP output."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_jsonable(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, list | tuple):
        return [to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, Path):
        return str(value)
    return value


PATH_ARGUMENTS = frozenset({"src", "folder", "edit", "out", "style"})
_MSYS = re.compile(r"^/([A-Za-z])(/.*)?$")


def native_path(text: str) -> str:
    """A Git Bash / MSYS path ("/c/Work/clips") as the Windows path it names ("C:/Work/clips").

    Agents on Windows often run in Git Bash and pass `$PWD`-style paths over MCP, where no
    shell converts them; Python then reads "/c/Work" as "<current drive>:/c/Work" and the
    agent got "no such folder" for a folder that exists (A9). Converted only on Windows and
    only when the drive's path exists and the literal one does not.
    """
    found = _MSYS.match(text)
    if os.name != "nt" or not found or Path(text).exists():
        return text
    drive = f"{found.group(1).upper()}:"
    rest = found.group(2) or "/"
    first = rest.strip("/").split("/", 1)[0]
    return f"{drive}{rest}" if Path(f"{drive}/{first}").exists() else text


def call(capability: Capability, **arguments: object) -> dict[str, object]:
    """Run a capability and return its result as JSON data. Raises KinetixError on failure."""
    for name in PATH_ARGUMENTS & arguments.keys():
        if isinstance(value := arguments[name], str):
            arguments[name] = native_path(value)
    result = to_jsonable(capability.func(**arguments))
    if not isinstance(result, dict):
        raise TypeError(f"capability {capability.name} must return a dataclass")
    return result


def mirror_signature(
    wrapper: Callable[..., Any],
    capability: Capability,
    *,
    extra: Sequence[inspect.Parameter] = (),
    returns: object = None,
) -> None:
    """Make ``wrapper(**kwargs)`` present the capability's real parameters.

    Typer and the MCP SDK both derive their interface (options / JSON schema) by inspecting
    a function's signature. The generated wrappers take **kwargs, so without this they
    would expose no parameters at all. Annotations are resolved here because `kinetix.api`
    uses postponed annotations and the wrapper lives in a different module's namespace.
    """
    signature = inspect.signature(capability.func, eval_str=True)
    parameters = [*signature.parameters.values(), *extra]
    mirrored = signature.replace(parameters=parameters, return_annotation=returns)
    # setattr: these dunders exist on every function object but not on the Callable protocol.
    setattr(wrapper, "__signature__", mirrored)  # noqa: B010
    setattr(wrapper, "__name__", capability.name)  # noqa: B010
    wrapper.__annotations__ = {p.name: p.annotation for p in parameters} | {"return": returns}
    wrapper.__doc__ = capability.summary
