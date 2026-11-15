"""TIMELINE v1: load, validate, and answer "what can change the pixels of frames a..b?".

The timeline is plain JSON so a human or an agent can write it directly. Validation is
strict (unknown keys are errors) because a silently ignored typo in an edit is a wrong
frame that nobody asked for.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from kinetix.errors import KinetixError

VERSION = 1
EASINGS = frozenset(
    {"linear", "inCubic", "outCubic", "inOutCubic", "inQuint", "outQuint", "outExpo", "outBack"}
)
TOP_KEYS = frozenset({"version", "fps", "size", "durationFrames", "background", "assets", "layers"})
ANIMATABLE = ("opacity", "position", "scale", "rotation")
COMMON_KEYS = frozenset({"id", "type", "in", "out", "size", *ANIMATABLE})
TYPE_KEYS: dict[str, frozenset[str]] = {
    "solid": frozenset({"color"}),
    "shader": frozenset({"shader", "params"}),
    "video": frozenset({"asset", "srcIn", "fit"}),
}
FITS = frozenset({"cover", "contain", "stretch"})
SHADER_DIR = Path(__file__).parent / "engine" / "shaders"

Json = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Layer:
    id: str
    type: str
    start: int  # first frame (inclusive)
    end: int  # last frame + 1
    raw: Json


@dataclass(frozen=True, slots=True)
class Timeline:
    fps: Fraction
    width: int
    height: int
    frames: int
    layers: tuple[Layer, ...]  # bottom -> top
    assets: dict[str, Path]  # asset id -> absolute source file
    raw: Json


def shader_uniforms() -> dict[str, tuple[str, ...]]:
    """Shader name -> uniform names, read from each shader file's `// uniforms:` header.

    The .glsl files are the single source of truth: the engine inlines them and the
    validator reads the same headers, so the two cannot disagree about what exists.
    """
    found: dict[str, tuple[str, ...]] = {}
    for file in sorted(SHADER_DIR.glob("*.glsl")):
        header = file.read_text(encoding="utf-8").splitlines()[0]
        if not header.startswith("// uniforms:"):
            raise KinetixError(f"{file.name}: first line must be `// uniforms: name ...`")
        found[file.stem] = tuple(header.removeprefix("// uniforms:").split())
    return found


def _fail(where: str, problem: str, fix: str = "") -> KinetixError:
    return KinetixError(f"timeline {where}: {problem}", fix=fix or "see ARCHITECTURE.md (TIMELINE)")


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_constant(value: object) -> bool:
    return _is_number(value) or (
        isinstance(value, list) and bool(value) and all(_is_number(item) for item in value)
    )


def _check_animatable(value: object, where: str) -> None:
    """A constant (number or number list) or keyframes [{f, v, ease?}] with ascending f."""
    if _is_constant(value):
        return
    if not isinstance(value, list) or not value or not all(isinstance(k, dict) for k in value):
        raise _fail(where, "must be a number, a number list, or a list of {f, v, ease?}")
    previous = -1
    for index, key in enumerate(value):
        if set(key) - {"f", "v", "ease"}:
            raise _fail(
                f"{where}[{index}]", f"unknown key(s) {sorted(set(key) - {'f', 'v', 'ease'})}"
            )
        frame = key.get("f")
        if not isinstance(frame, int) or isinstance(frame, bool) or frame <= previous:
            raise _fail(f"{where}[{index}]", "`f` must be an integer frame, strictly ascending")
        if not _is_constant(key.get("v")):
            raise _fail(f"{where}[{index}]", "`v` must be a number or a number list")
        if key.get("ease", "linear") not in EASINGS:
            raise _fail(
                f"{where}[{index}]", f"unknown ease {key['ease']!r}", f"use {sorted(EASINGS)}"
            )
        previous = frame


def _layer(
    raw: object,
    index: int,
    frames: int,
    shaders: dict[str, tuple[str, ...]],
    assets: set[str],
) -> Layer:
    where = f"layers[{index}]"
    if not isinstance(raw, dict):
        raise _fail(where, "must be an object")
    kind = raw.get("type")
    if kind not in TYPE_KEYS:
        raise _fail(where, f"unknown type {kind!r}", f"use one of {sorted(TYPE_KEYS)}")
    allowed = COMMON_KEYS | TYPE_KEYS[kind]
    if set(raw) - allowed:
        raise _fail(
            where, f"unknown key(s) {sorted(set(raw) - allowed)}", f"allowed: {sorted(allowed)}"
        )
    layer_id, start, end = raw.get("id"), raw.get("in"), raw.get("out")
    if not isinstance(layer_id, str) or not layer_id:
        raise _fail(where, "`id` must be a non-empty string")
    where = f"{where} ({layer_id})"
    if not (isinstance(start, int) and isinstance(end, int) and 0 <= start < end <= frames):
        raise _fail(where, f"need integers 0 <= in < out <= {frames}")
    for name in ANIMATABLE:
        if name in raw:
            _check_animatable(raw[name], f"{where}.{name}")
    if kind == "solid":
        if "color" not in raw:
            raise _fail(where, "solid layers need `color` [r, g, b, a] in 0..1")
        _check_animatable(raw["color"], f"{where}.color")
    if kind == "shader":
        name = raw.get("shader")
        if name not in shaders:
            raise _fail(where, f"unknown shader {name!r}", f"available: {sorted(shaders)}")
        params = raw.get("params", {})
        if not isinstance(params, dict) or set(params) - set(shaders[name]):
            raise _fail(where, f"`params` may only set {list(shaders[name])}")
        for param, value in params.items():
            _check_animatable(value, f"{where}.params.{param}")
    if kind == "video":
        asset = raw.get("asset")
        if asset not in assets:
            raise _fail(where, f"unknown asset {asset!r}", f"declared assets: {sorted(assets)}")
        src_in = raw.get("srcIn", 0)
        if not isinstance(src_in, int) or isinstance(src_in, bool) or src_in < 0:
            raise _fail(where, "`srcIn` must be a source frame index >= 0")
        fit = raw.get("fit", "cover")
        if fit not in FITS:
            raise _fail(where, f"unknown fit {fit!r}", f"use one of {sorted(FITS)}")
    return Layer(layer_id, kind, start, end, raw)


def _assets(raw: object, base: Path) -> dict[str, Path]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise _fail("assets", "must be an object: id -> {kind, src}")
    found: dict[str, Path] = {}
    for asset_id, spec in raw.items():
        where = f"assets.{asset_id}"
        if not isinstance(spec, dict) or set(spec) != {"kind", "src"} or spec["kind"] != "video":
            raise _fail(where, 'must be {"kind": "video", "src": "<path>"}')
        if not isinstance(spec["src"], str):
            raise _fail(where, "`src` must be a path string")
        # Relative paths are relative to the timeline file, so a project folder can move.
        found[str(asset_id)] = (base / spec["src"]).resolve()
    return found


def parse(raw: object, base: Path | None = None) -> Timeline:
    """Validate timeline JSON data. ``base`` resolves relative asset paths (default: cwd)."""
    if not isinstance(raw, dict):
        raise _fail("root", "must be a JSON object")
    if set(raw) - TOP_KEYS:
        raise _fail(
            "root", f"unknown key(s) {sorted(set(raw) - TOP_KEYS)}", f"allowed: {sorted(TOP_KEYS)}"
        )
    if raw.get("version") != VERSION:
        raise _fail("root", f"`version` must be {VERSION}")
    fps, size, frames = raw.get("fps"), raw.get("size"), raw.get("durationFrames")
    if not (
        isinstance(fps, list) and len(fps) == 2 and all(isinstance(n, int) and n > 0 for n in fps)
    ):
        raise _fail("fps", "must be [numerator, denominator], e.g. [60, 1] or [24000, 1001]")
    if not (
        isinstance(size, list)
        and len(size) == 2
        and all(isinstance(n, int) and n > 0 and n % 2 == 0 for n in size)
    ):
        raise _fail("size", "must be [width, height], both even (H.264 4:2:0)")
    if not isinstance(frames, int) or frames <= 0:
        raise _fail("durationFrames", "must be a positive integer")
    layers_raw = raw.get("layers")
    if not isinstance(layers_raw, list):
        raise _fail("layers", "must be a list (bottom layer first)")
    shaders = shader_uniforms()
    assets = _assets(raw.get("assets"), base or Path.cwd())
    layers = tuple(
        _layer(item, i, frames, shaders, set(assets)) for i, item in enumerate(layers_raw)
    )
    ids = [layer.id for layer in layers]
    if len(set(ids)) != len(ids):
        raise _fail("layers", "layer ids must be unique")
    return Timeline(Fraction(fps[0], fps[1]), size[0], size[1], frames, layers, assets, raw)


def load(path: Path) -> Timeline:
    if not path.is_file():
        raise KinetixError(f"no such timeline: {path}", fix="pass a path to a TIMELINE .json file")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise KinetixError(f"{path.name} is not valid JSON: {exc}") from exc
    return parse(raw, path.resolve().parent)


# --- dirty-segment support ---------------------------------------------------------------


def _bracketing(value: object, start: int, end: int) -> object:
    """Only the keyframes that can influence frames start..end-1.

    A frame between keyframes a and b depends on a and b alone. So the segment depends on
    the last keyframe at or before `start` through the first one at or after `end - 1`.
    Keyframes outside that window cannot change these pixels and are left out of the hash,
    which is what stops an edit at 0:50 from dirtying the segment at 0:02.
    """
    if _is_constant(value) or not isinstance(value, list):
        return value
    frames = [key["f"] for key in value]
    first = max((i for i, f in enumerate(frames) if f <= start), default=0)
    last = min((i for i, f in enumerate(frames) if f >= end - 1), default=len(frames) - 1)
    return value[first : last + 1]


def segment_state(timeline: Timeline, start: int, end: int, asset_keys: dict[str, str]) -> Json:
    """Everything that determines the pixels of frames start..end-1.

    ``asset_keys`` maps asset id -> content key of its proxy, so replacing footage dirties
    exactly the segments that show it.
    """
    layers: list[Json] = []
    for layer in timeline.layers:
        if layer.start >= end or layer.end <= start:
            continue
        state = {key: _bracketing(value, start, end) for key, value in layer.raw.items()}
        if "params" in layer.raw:
            state["params"] = {
                k: _bracketing(v, start, end) for k, v in layer.raw["params"].items()
            }
        if layer.type == "video":
            state["asset_key"] = asset_keys[layer.raw["asset"]]
        layers.append(state)
    globals_ = {key: timeline.raw.get(key) for key in ("fps", "size", "background")}
    return {"range": [start, end], "globals": globals_, "layers": layers}
