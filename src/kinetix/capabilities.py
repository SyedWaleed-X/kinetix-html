"""The capability registry: one list that both the CLI and the MCP server are built from.

Adding a capability = write a pure function in `kinetix.api` and append one line here.
Neither surface is ever edited by hand, so they cannot drift apart (ADR-014).
"""

from __future__ import annotations

import dataclasses
import inspect
import json
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kinetix import api
from kinetix.start import start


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
    Capability("ingest", api.ingest),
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
    Capability("voice", api.voice),
    Capability("talk", api.talk),
    Capability("faces", api.faces),
    Capability("fetch", api.fetch),
    Capability("cache", api.cache_budget),
    Capability("start", start),
    Capability("gather", api.gather, images=("sheet",)),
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


PRIMITIVES = {"str": str, "int": int, "float": float, "bool": bool}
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
    would expose no parameters at all. `kinetix.api` postpones its annotations, so they are
    text: they name primitives, and anything else is a KeyError here.
    """

    def typed(parameter: inspect.Parameter) -> inspect.Parameter:
        kind = parameter.annotation
        return parameter.replace(annotation=PRIMITIVES[kind] if isinstance(kind, str) else kind)

    signature = inspect.signature(capability.func)
    parameters = [*map(typed, signature.parameters.values()), *extra]
    mirrored = signature.replace(parameters=parameters, return_annotation=returns)
    # setattr: these dunders exist on every function object but not on the Callable protocol.
    setattr(wrapper, "__signature__", mirrored)  # noqa: B010
    setattr(wrapper, "__name__", capability.name)  # noqa: B010
    wrapper.__annotations__ = {p.name: p.annotation for p in parameters} | {"return": returns}
    wrapper.__doc__ = capability.summary


BATCH_MAX = 12  # calls per batch: each reply is < 4K, so a full batch stays readable


@dataclass(frozen=True, slots=True)
class Done:
    tool: str
    ok: bool
    result: dict[str, object]  # the tool's reply, or {message, fix} when it failed


@dataclass(frozen=True, slots=True)
class Batch:
    done: list[Done]  # in call order; a failure does not stop the calls after it
    seconds: float


def batch(calls: str) -> Batch:
    """Several tool calls in ONE turn, run in order: calls = JSON list of [tool, {args}],
    e.g. [["patch", {"edit": "e", "ops": "[...]"}], ["review", {"edit": "e"}]]. Max 12.
    Each reply is what the tool alone returns (pictures: look at their paths, or call the
    tool alone to get them inline); a failed call is {message, fix} and the rest still run.
    When: steps that need no look in between (84 % of SHOWCASE45's turns held one call).
    """
    import time

    from kinetix.errors import EXPLAINED, KinetixError, explained

    started = time.perf_counter()
    fix = 'calls = [["probe", {"src": "a.mp4"}], ...] (a JSON list of [tool, {args}])'
    try:
        asked = json.loads(calls)
    except json.JSONDecodeError as exc:
        raise KinetixError(f"calls is not JSON: {exc}", fix=fix) from exc
    if not isinstance(asked, list) or not all(
        isinstance(c, list) and len(c) == 2 and isinstance(c[1], dict) for c in asked
    ):
        raise KinetixError("calls must be a list of [tool, {args}] pairs", fix=fix)
    if len(asked) > BATCH_MAX:
        raise KinetixError(f"{len(asked)} calls, max {BATCH_MAX}", fix="split the batch")
    by_name = {c.name: c for c in CAPABILITIES if c.name != "batch"}
    done: list[Done] = []
    for name, arguments in asked:
        capability = by_name.get(str(name))
        try:
            if capability is None:
                listed = ", ".join(by_name)
                raise KinetixError(f"no tool {name!r} in a batch", fix=f"one of: {listed}")
            done.append(Done(str(name), True, call(capability, **arguments)))
        except (KinetixError, *EXPLAINED) as exc:
            failed = explained(exc, command=capability.cli_name if capability else "batch")
            done.append(Done(str(name), False, {"message": str(failed), "fix": failed.fix}))
    return Batch(done, round(time.perf_counter() - started, 3))


# Last, and added here: it runs the tools above, so it is defined after them.
CAPABILITIES = (*CAPABILITIES, Capability("batch", batch))
