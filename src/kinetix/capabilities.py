"""The capability registry: one list that both the CLI and the MCP server are built from.

Adding a capability = write a pure function in `kinetix.api` and append one line here.
Neither surface is ever edited by hand, so they cannot drift apart (ADR-014).
"""

from __future__ import annotations

import dataclasses
import inspect
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kinetix import api


@dataclass(frozen=True, slots=True)
class Capability:
    name: str  # snake_case: the MCP tool name; the CLI command is the kebab-case form
    func: Callable[..., Any]

    @property
    def cli_name(self) -> str:
        return self.name.replace("_", "-")

    @property
    def summary(self) -> str:
        return " ".join((self.func.__doc__ or "").split())


CAPABILITIES: tuple[Capability, ...] = (
    Capability("probe", api.probe),
    Capability("preview_proxy", api.preview_proxy),
    Capability("analyze", api.analyze),
    Capability("ingest", api.ingest),
    Capability("inspect_frame", api.inspect_frame),
    Capability("inspect_frames", api.inspect_frames),
    Capability("rotoscope", api.rotoscope),
    Capability("depth", api.depth_pass),
    Capability("flow", api.flow),
    Capability("draft", api.draft),
    Capability("match_cuts", api.match_cuts),
    Capability("new_edit", api.new_edit),
    Capability("render_frame", api.render_frame),
    Capability("render_frames", api.render_frames),
    Capability("export", api.export),
    Capability("lint_edit", api.lint_edit),
    Capability("review", api.review),
    Capability("patch", api.patch),
    Capability("undo", api.undo),
    Capability("variants", api.variants),
    Capability("captions", api.captions),
    Capability("faces", api.faces),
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


def call(capability: Capability, **arguments: object) -> dict[str, object]:
    """Run a capability and return its result as JSON data. Raises KinetixError on failure."""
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
