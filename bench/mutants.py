# ruff: noqa: E501 (a mutant is one line of code next to its broken twin)
"""Mutation check (F-46): do the tests notice a broken formula, and for the right reason?

Run: `uv run python bench/mutants.py [name ...]` (~4 min for all). Each mutant is one line
changed in a COPY of src/ (the repo is never touched); the copy is first on PYTHONPATH. A mutant
is KILLED only when the named test fails on its own assertion (`why` matches the failure) AND
the control tests still pass: a mutant that breaks everything (a syntax error, a missing file, a
browser that will not start) proves nothing about the formula and is reported WRONG REASON.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = "kinetix/runtime/kinetix.js"
PIXELS = "tests/test_pixel_truth.py"
BROKEN = "tests/test_artefact.py"
IDENTITY = "tests/test_identity.py"
PURITY = "tests/test_purity.py"
PRINT = "tests/test_codeprint.py"
SWAP = f"{IDENTITY}::test_a_swapped_file_renders_exactly_the_segments_that_see_it"
MOVES = f"{IDENTITY}::test_a_layer_driven_from_outside_its_markup_moves"
STALE = "a stale picture was exported as new"
CONTROL = f"{PIXELS}::test_the_export_holds_the_picture_render_frames_shows"
DOOR = "tests/test_locked_door.py"
SERVE = "kinetix/serve.py"
COOKIE = "test_a_cookie_alone_never_writes_and_never_reads_from_another_port"
PATHS = "test_paths_outside_the_edit_are_refused_before_any_filesystem_call"


@dataclass(frozen=True, slots=True)
class Mutant:
    name: str
    old: str
    new: str
    test: str
    why: str = r"^E +(AssertionError|assert)"  # regex on the failing test's own error lines
    file: str = JS


MUTANTS = [
    # The six that survived nine render/audio test files on 2026-11-25.
    Mutant("screen is add", "screen: [gl.ONE, gl.ONE_MINUS_SRC_COLOR]", "screen: [gl.ONE, gl.ONE]",
           f"{PIXELS}::test_blend_modes[screen]", r"array\(\["),
    Mutant("multiply ignores alpha", "multiply: [gl.DST_COLOR, gl.ONE_MINUS_SRC_ALPHA]",
           "multiply: [gl.DST_COLOR, gl.ZERO]", f"{PIXELS}::test_blend_modes[multiply]",
           r"array\(\["),
    Mutant("opacity squared", "outColor = vec4(c.rgb * kxShade, c.a) * opacity; }`;",
           "outColor = vec4(c.rgb * kxShade, c.a) * opacity * opacity; }`;", f"{PIXELS}::test_opacity_is_linear"),
    Mutant("rotation sign", "r = (rotationDeg * Math.PI)", "r = -(rotationDeg * Math.PI)",
           f"{PIXELS}::test_rotation_is_clockwise_degrees"),
    Mutant("contain is cover", "fit === 'contain' ? Math.min(sx, sy)",
           "fit === 'contain' ? Math.max(sx, sy)", f"{PIXELS}::test_fit[contain]", r"array\(\["),
    Mutant("outCubic squared", "outCubic: (t) => 1 - (1 - t) ** 3",
           "outCubic: (t) => 1 - (1 - t) ** 2",
           f"{PIXELS}::test_easings_have_their_published_values", r"0\.578125",
           file="kinetix/runtime/ease.js"),  # the ease math moved there (V11-13)
    # The five that died then (the edge fade for a wrong reason).
    Mutant("video frame off by one", "const k = start + Math.floor((localFrame",
           "const k = start + 1 + Math.floor((localFrame",
           "tests/test_edit.py::test_video_layer_is_frame_exact_and_audio_is_muxed"),
    Mutant("texture pool evicts the newest", "(a.used <= b.used ? a : b)",
           "(a.used > b.used ? a : b)",
           f"{PIXELS}::test_an_echo_draws_four_different_frames_of_one_clip",
           "not a function of its frame"),
    Mutant("DOM layer never re-uploaded", "if (content !== r.uploaded && !stale",
           "if (r.uploaded === null && !stale",
           f"{PIXELS}::test_a_changed_dom_layer_is_uploaded_again", r"array\(\["),
    Mutant("shake jumps", "return (a + (b - a) * s) * amount;", "return a * amount;",
           "tests/test_toolkit.py", "shake must glide"),
    Mutant("no edge fade", 'trim += f",afade=t=in:d={EDGE_FADE_S}"', 'trim += ""',
           "tests/test_audio_mix.py::test_a_cut_into_a_waveform_is_faded_not_clicked",
           file="kinetix/export.py"),
    # V11-11's own formulas.
    Mutant("canvas upload straight",
           "uploading(r.texture, true);\n          gl.texImage2D(gl.TEXTURE_2D",
           "uploading(r.texture, false);\n          gl.texImage2D(gl.TEXTURE_2D",
           f"{PIXELS}::test_a_translucent_layer_draws_at_its_alpha[canvas2d]", r"array\(\["),
    Mutant("DOM upload straight", "uploading(r.texture, true);\n          if (r.naturalSize",
           "uploading(r.texture, false);\n          if (r.naturalSize",
           f"{PIXELS}::test_a_translucent_layer_draws_at_its_alpha[dom]", r"array\(\["),
    Mutant("lost GPU ignored", "      if (!gl.isContextLost()) return;", "      return;",
           f"{BROKEN}::test_a_lost_gpu_never_yields_a_file[warm]", r"DID NOT RAISE|Regex pattern"),
    Mutant("a blocked page is a stall", "if (late > 100) beat += late;", "",
           f"{BROKEN}::test_a_slow_compile_is_progress_not_a_stall", "export stalled"),
    Mutant("draws overlap", "done = lane.then(work)", "done = Promise.resolve().then(work)",
           f"{PIXELS}::test_a_preview_draw_never_overlaps_an_export"),
    Mutant("black is not looked for", "page = max(_brightest(drawn[f]) for f",
           "page = 0 * max(_brightest(drawn[f]) for f",
           f"{BROKEN}::test_review_of_black_video_is_zero", file="kinetix/artefact.py"),
    Mutant("the file is never compared", "watched = _coded_in_mp4(path) == made_of.coded",
           "watched = bool(made_of.coded)",
           f"{BROKEN}::test_review_of_black_video_is_zero", file="kinetix/artefact.py"),
    Mutant("asked-for black is a flaw", "dark.all() and not asked.all()", "dark.all()",
           f"{BROKEN}::test_a_wholly_black_declared_edit_passes", file="kinetix/artefact.py"),
    # V11-12: identity.
    Mutant("layer files not bound", "bound: list[object] = [[p, self._sha(p, server)] for p in sorted(seen)]",
           "bound: list[object] = []", SWAP, STALE, "kinetix/project.py"),
    Mutant("every segment sees every file", 'seen = {*segment["paths"], ', 'seen = {*self.files, *segment["paths"], ',
           SWAP, "only the segments that see", "kinetix/project.py"),
    Mutant("attributes not read", "for (const [, name, value] of markup.matchAll(ATTRIBUTE)) {",
           "for (const [, name, value] of ''.matchAll(ATTRIBUTE)) {", SWAP, STALE),
    Mutant("inline styles not read", "for (const path of cssUrls(same, document.baseURI)) paths.add(path);", "",
           SWAP, STALE),
    Mutant("rules not read", "for (const path of rule.urls) paths.add(path);", "", SWAP, STALE),
    Mutant("pseudo-elements see nothing", "el.querySelector(rule.selector) !== null;",
           "el.querySelector(rule.selector) === el;", f"{IDENTITY}::test_a_swapped_font_renders_the_segments_that_use_it[inside]",
           "exported as new"),
    Mutant("typefaces not read", "for (const face of families) for (const path of face.urls) paths.add(path);", "",
           f"{IDENTITY}::test_a_swapped_font_renders_the_segments_that_use_it[own]", "exported as new"),
    Mutant("keyed canvas ignores its code", 'return [*bound, self.code] if segment["code"] else bound', "return bound",
           f"{IDENTITY}::test_a_canvas_is_bound_to_the_code_that_draws_it[keyed]", "old code's picture",
           "kinetix/project.py"),
    Mutant("opaque canvas ignores the edit", 'if segment["all"]:', "if False:",
           f"{IDENTITY}::test_a_canvas_is_bound_to_the_code_that_draws_it[opaque]", "old code's picture",
           "kinetix/project.py"),
    Mutant("keyed canvas ignores textures", 'elif not _pinned(got.file):  # the typefaces', 'elif got.dest == "script":  # the typefaces',
           f"{IDENTITY}::test_a_keyed_canvas_is_bound_to_the_textures_its_code_loads", "old texture",
           "kinetix/project.py"),
    Mutant("comments are code", "        tokens = _tokens(text)\n", "        raise _Unsure\n",
           f"{IDENTITY}::test_a_canvas_is_bound_to_the_code_that_draws_it[keyed]", "a comment draws nothing",
           "kinetix/codeprint.py"),
    Mutant("a slash after } is always a divide", "if _RISKY.search(line):", "if False:",
           f"{PRINT}::test_comments_are_not_code_and_code_is_never_a_comment", file="kinetix/codeprint.py"),
    Mutant("change time ignored", "    return stat.st_size, stat.st_mtime_ns, _change_time(path)",
           "    return stat.st_size, stat.st_mtime_ns, 0",
           f"{PRINT}::test_a_file_state_notices_a_swap_that_keeps_size_and_time", file="kinetix/cache.py"),
    Mutant("ancestors ignored", "let above = css.key + attributes(root) + attributes(document.body)",
           "let above = css.key + attributes(root)", f"{MOVES}[body class]", r"\[\d+, \d+, \d+\]"),
    Mutant("new sheets ignored", "list.every((s, i) => s === sheets.list[i])) return sheets;", "true) return sheets;",
           f"{MOVES}[style text]", r"\[\d+, \d+, \d+\]"),
    Mutant("rule edits ignored", "  const restyled = (_, out) => {\n    cssom.version++;", "  const restyled = (_, out) => {",
           f"{MOVES}[adopted sheet]", r"\[\d+, \d+, \d+\]"),
    Mutant("rule style ignored", "() => { cssom.live = true; }", "() => {}", f"{MOVES}[rule style]", r"\[\d+, \d+, \d+\]"),
    Mutant("shadow roots ignored", "if (!holds(el, shadow.host)) continue;", "continue;",
           f"{MOVES}[shadow content]", r"\[\d+, \d+, \d+\]"),
    Mutant("scroll ignored", "for (const node of scrolled) if (holds(el, node))", "for (const node of []) if (holds(el, node))",
           f"{MOVES}[scroll]", r"\[\d+, \d+, \d+\]"),
    Mutant("siblings ignored", "if (css.siblings || css.has) {", "if (css.has) {", f"{MOVES}[sibling]", r"\[\d+, \d+, \d+\]"),
    Mutant("form values ignored", "${field.checked ? 1 : 0}", "", f"{IDENTITY}::test_a_typed_value_is_part_of_the_layer"),
    Mutant("ancestor animation ignored", "animationState([...root.getAnimations(),", "animationState([",
           f"{MOVES}[ancestor animation]", r"\[\d+, \d+, \d+\]"),
    Mutant("no forced repaint", "const nudges = !HTML_IN_CANVAS ? []", "const nudges = true ? []", f"{IDENTITY}::test_the_opacity_of_a_layers_own_root_is_drawn[style]",
           "black in the file|assert"),
    Mutant("stamped after the mux", "cache.write_json(done.memo, plan)",
           "cache.write_json(_memo(project.fingerprint(done.edit, exclude=done.out), 4_000_000), plan)",
           f"{IDENTITY}::test_a_patch_landing_during_the_mux_is_not_filed_as_rendered", r"\(0, \(51, 51, 51\)\)",
           "kinetix/export.py"),
    Mutant("variants keyed by values", "chosen, shot)", "chosen)", f"{IDENTITY}::test_variants_never_return_an_old_sheet",
           "the sheet must too", "kinetix/patching.py"),
    # V11-12: purity.
    Mutant("plain numbers not compared", "if (a[i] === b[i] && a[i + 1] === b[i + 1]) continue;", "if (a[i] === b[i]) continue;",
           f"{PURITY}::test_an_impure_scene_is_an_error_naming_it[saturated counter]", "DID NOT RAISE"),
    Mutant("pixels not compared", "if (samePicture(first.pixels, second.pixels)) return '';", "return '';",
           f"{PURITY}::test_an_impure_scene_is_an_error_naming_it[DOM counter]", "DID NOT RAISE"),
    Mutant("the plan not compared", "if (!guilty.length && plannedBare[f]) guilty", "if (false) guilty",
           f"{PURITY}::test_an_impure_scene_is_an_error_naming_it[first call]", "DID NOT RAISE"),
    Mutant("one level is a difference", "if ((odd(A, B, i) || odd(B, A, i)) && ++different > 16) return false;", "return false;",
           f"{PURITY}::test_the_same_type_a_pixel_over_is_the_same_picture", "Error"),
    Mutant("a program keeps its uniforms", "if (!uniforms || !(name in uniforms)) setUniform(entry, sh, name, null);", ";",
           f"{PURITY}::test_a_pure_edit_is_never_flagged[random and uniforms left out]", "not a function of its frame"),
    Mutant("the GSAP ticker stays awake", "gsap.ticker.sleep();\n    }\n    // rAF", "}\n    // rAF",
           f"{PURITY}::test_a_pure_edit_is_never_flagged[gsap made in a scene]", "taken for rAF"),
    Mutant("GSAP rewinds straight", "if (clock.ms < gsapMs) gsap.updateRoot(0);", "",
           f"{PURITY}::test_a_dirty_segment_shows_what_the_full_export_shows",
           "not a function of its frame|assert"),
    Mutant("probed in the run's own order", "[...probe.keys()].sort((a, b) => b - a)", "[...probe.keys()].sort((a, b) => a - b)",
           f"{PURITY}::test_an_impure_scene_is_an_error_naming_it[css transition]", "DID NOT RAISE"),
    Mutant("impure segments kept", "            _forget(watching, missing)\n        raise", "            pass\n        raise",
           f"{PURITY}::test_an_impure_scene_is_an_error_naming_it[counter]", "must not stay in the cache",
           "kinetix/export.py"),
    # V11-12: words, time, names.
    Mutant("unknown options pass", "if (!rule) throw new Error(`${call}: unknown", "if (!rule) continue; if (0) throw new Error(`${call}: unknown",
           f"{PURITY}::test_a_wrong_option_raises_and_names_itself", "drew it|DID NOT RAISE|Regex pattern"),
    Mutant("wrong types pass", "v !== null && !rule[0](v)) throw", "v !== null && !rule[0](v) && false) throw",
           f"{PURITY}::test_a_wrong_option_raises_and_names_itself", "drew it|DID NOT RAISE|Regex pattern"),
    Mutant("uniform sizes pass", "if (!fits || !list.every", "if (!list.every",
           f"{PURITY}::test_a_wrong_option_raises_and_names_itself", "drew it|DID NOT RAISE|Regex pattern"),
    Mutant("a comment declares uniforms", "const code = source.replace(", "const code = source; source.replace(",
           f"{PURITY}::test_a_comment_declares_no_uniform", "DID NOT RAISE"),
    Mutant("timers a frame late", "fireTimers((g * 1000) / rate);", "fireTimers(((g - 1) * 1000) / rate);",
           f"{PURITY}::test_a_timer_fires_on_its_frame[timeout]", "frame 15"),
    Mutant("Date is today", "args.length ? args : [today()]", "args",
           f"{PURITY}::test_dates_are_the_frame"),
    Mutant("names are URLs", "return self.url(quote(name))", "return self.url(name)",
           f"{PURITY}::test_a_name_is_not_a_url", "ERR|Error|edit.html", "kinetix/serve.py"),
    Mutant("mounts shadow the edit", "places.append((folder", "places.insert(0, (folder",
           f"{PURITY}::test_the_edits_own_lib_and_fonts_come_first", "own lib", "kinetix/serve.py"),
    # V11-13's door (ADR-111): token, Host, Origin, the closed connection, paths, the sink, bounds.
    Mutant("host not checked", 'if (self.headers.get("Host") or "").lower() not in app.hosts:',
           "if False:", f"{DOOR}::test_a_foreign_host_is_refused_even_with_the_token",
           "rebind.test", file=SERVE),
    Mutant("any token passes", "proved = hmac.compare_digest(explicit.encode(), app.token.encode())",
           "proved = bool(explicit)", f"{DOOR}::{COOKIE}", r"assert \[200\] == \[401\]", file=SERVE),
    Mutant("a cookie writes", "if not proved and (write or not held or sideways):",
           "if not proved and (not held or sideways):", f"{DOOR}::{COOKIE}",
           r"assert \(\[200\] == \[401\]", file=SERVE),
    Mutant("a cookie reads sideways", "if not proved and (write or not held or sideways):",
           "if not proved and (write or not held):", f"{DOOR}::{COOKIE}",
           r"assert \[200\] == \[401\]", file=SERVE),
    Mutant("no token at all", "        if not proved and (write or not held or sideways):\n",
           "        if False:\n", f"{DOOR}::test_every_route_of_every_server_refuses_without_the_token",
           "answered without a token", file=SERVE),
    Mutant("origin not checked", "if write and origin is not None and origin not in app.origins:",
           "if False:", f"{DOOR}::test_the_sink_takes_only_its_own_names_from_its_own_origin",
           r"\[204\] == \[403\]", file=SERVE),
    Mutant("early reply keeps the connection", "without Origin).\n            self.close_connection = True\n            self.send_header(\"Connection\", \"close\")",
           "without Origin).\n            pass",  # both: http.server closes on its own when it sends Connection: close
           f"{DOOR}::test_an_unread_body_never_becomes_the_next_request",
           r"2 == 1|unread body|smuggled request ran", file=SERVE),
    Mutant("UNC and streams pass as text", 'if not name or "\\\\" in name or ":" in name or',
           "if not name or", f"{DOOR}::{PATHS}", "touched the network path|served outside", file=SERVE),
    Mutant("dotfiles served", 'if not part or part.startswith(".") or _ALIAS.search(part):',
           "if not part or _ALIAS.search(part):", f"{DOOR}::{PATHS}", "kinetix/history", file=SERVE),
    Mutant("aliases served", 'if not part or part.startswith(".") or _ALIAS.search(part):',
           'if not part or part.startswith("."):', f"{DOOR}::{PATHS}", r"edit\.html", file=SERVE),
    Mutant("a link leads out", "return target if root in target.parents and target.is_file() else None",
           "return target if target.is_file() else None", f"{DOOR}::{PATHS}", "secret.txt", file=SERVE),
    Mutant("undeclared media outside", "elif _is_media(name) and _declares(edit, name):",
           "elif _is_media(name):", f"{DOOR}::{PATHS}", "song.mp3", file="kinetix/project.py"),
    Mutant("sink takes any name", "and _SINK_NAME.fullmatch(name)\n", "and bool(name)\n",
           f"{DOOR}::test_the_sink_takes_only_its_own_names_from_its_own_origin",
           r"\[204\] in", file=SERVE),
    Mutant("sink has no cap", "if length > MAX_SINK:", "if False:",
           f"{DOOR}::test_the_sink_takes_only_its_own_names_from_its_own_origin",
           r"\[\] == \[413\]", file=SERVE),
    Mutant("no thread cap", "if not self.slots.acquire(blocking=False):", "if False:",
           f"{DOOR}::test_half_open_sockets_cannot_hold_every_thread", "threads for 100", file=SERVE),
    Mutant("no socket timeout", "self.connection.settimeout(SOCKET_TIMEOUT_S)", "pass",
           f"{DOOR}::test_half_open_sockets_cannot_hold_every_thread", "never timed out",
           file=SERVE),
    Mutant("mcp token ignored", "if not hmac.compare_digest(given, want)", "if False",
           "tests/test_mcp.py::test_streamable_http_transport_serves_the_same_tools_behind_its_token",
           "assert 200 == 401|assert 202 == 401|assert 406 == 401|== 401", file="kinetix/mcp_server.py"),
    # V11-14 One writer (ADR-116).
    Mutant("no writer lock", "while not _try_lock(handle):", "while False:",
           "tests/test_one_writer.py::test_four_processes_patching_at_once_lose_nothing",
           r"^E +(AssertionError|assert)|PermissionError|KinetixError", file="kinetix/timeline.py"),
    Mutant("rebase never clashes", 'if clashes := _clashes(ops, later):\n                raise _conflict(f"built',
           'if clashes := []:\n                raise _conflict(f"built',
           "tests/test_one_writer.py::test_a_stale_base_rebases_unless_it_touches_what_changed",
           "DID NOT RAISE", file="kinetix/timeline.py"),
    Mutant("undo never moves the cursor", "            live[e.target] = False", "            live[e.target] = True",
           "tests/test_one_writer.py::test_undo_is_a_cursor_not_a_content_search",
           r"assert \[", file="kinetix/timeline.py"),
    Mutant("prune ignores the current export", "f.resolve() not in keep and ", "",
           "tests/test_cache.py::test_prune_drops_the_least_used_and_never_the_current_export",
           r"assert \[False", file="kinetix/cache.py"),
]  # fmt: skip


def pytest(src: Path, test: str) -> tuple[bool, str]:
    env = {**os.environ, "PYTHONPATH": str(src)}
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-x", test]
    done = subprocess.run(
        cmd, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=600, check=False,
    )  # fmt: skip
    return done.returncode == 0, done.stdout + done.stderr


def judge(mutant: Mutant, tmp: Path) -> str:
    src = tmp / re.sub(r"\W+", "-", mutant.name)
    shutil.copytree(ROOT / "src", src, ignore=shutil.ignore_patterns("__pycache__"))
    file = src / mutant.file
    text = file.read_bytes().decode().replace("\r\n", "\n")
    if text.count(mutant.old) != 1:
        return f"STALE        its line occurs {text.count(mutant.old)} times: update the mutant"
    file.write_bytes(text.replace(mutant.old, mutant.new).encode())
    # The copied edit must really be what runs.
    where = subprocess.run(
        [sys.executable, "-c", "import kinetix; print(kinetix.__file__)"],
        cwd=ROOT, env={**os.environ, "PYTHONPATH": str(src)}, capture_output=True, text=True,
        check=True,
    ).stdout  # fmt: skip
    if str(src) not in where:
        return f"NOT RUN      python imports {where.strip()}"
    passed, output = pytest(src, mutant.test)
    if passed:
        return "SURVIVED"
    crash = r"^E +(SyntaxError|ImportError|ModuleNotFound|NameError)|no tests ran|ERROR collecting"
    right = re.search(mutant.why, output, re.MULTILINE)
    if not right or re.search(crash, output, re.MULTILINE):
        errors = [line for line in output.splitlines() if line.startswith("E  ")][:2]
        return f"WRONG REASON {' / '.join(errors)[:160] or output[-160:]}"
    said = next(line[1:].strip() for line in output.splitlines() if line.startswith("E  "))
    control, output = pytest(src, CONTROL)
    if not control:
        return f"WRONG REASON the control test fails too: {output[-160:]}"
    return f"killed       {ascii(said)[1:90]}"


def main() -> None:
    chosen = [m for m in MUTANTS if not sys.argv[1:] or m.name in sys.argv[1:]]
    killed = 0
    for test in sorted({m.test for m in chosen} | {CONTROL}):
        passed, output = pytest(ROOT / "src", test)
        if not passed:
            raise SystemExit(f"baseline is red, nothing to learn: {test}\n{output[-800:]}")
    with tempfile.TemporaryDirectory(prefix="kinetix-mutants-", ignore_cleanup_errors=True) as tmp:
        for mutant in chosen:
            started = time.perf_counter()
            verdict = judge(mutant, Path(tmp))
            killed += verdict.startswith("killed")
            took = time.perf_counter() - started
            print(f"{mutant.name:32} {verdict}  ({took:.0f} s)", flush=True)
    print(f"{killed} of {len(chosen)} killed for the right reason")
    if killed < len(chosen):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
