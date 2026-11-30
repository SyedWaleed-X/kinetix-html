"""The one error type capabilities raise: a message for the human, a fix for the next step."""

from __future__ import annotations

from pathlib import Path


class KinetixError(RuntimeError):
    """A capability could not do its job. ``fix`` is a command or instruction, never prose."""

    def __init__(self, message: str, *, fix: str = "") -> None:
        super().__init__(message)
        self.fix = fix


# Globals of the pinned web libraries (vendor.toml [libs]) -> (file in /lib, how an edit
# loads it).
_LIBRARY_GLOBALS = {
    "gsap": ("gsap.min.js", '<script src="/lib/gsap.min.js"></script>'),
    "lottie": ("lottie.min.js", '<script src="/lib/lottie.min.js"></script>'),
    "bodymovin": ("lottie.min.js", '<script src="/lib/lottie.min.js"></script>'),
    "anime": ("anime.min.js", '<script src="/lib/anime.min.js"></script>'),
    "THREE": (
        "three.module.min.js",
        "import * as THREE from '/lib/three.module.min.js' (in a type=module script)",
    ),
}


def page_start_error(error: object) -> KinetixError:
    """The edit's page threw while loading. A missing library global gets the exact line
    that loads it: "gsap is not defined" is the usual cause, not a bug in the author's code."""
    from kinetix import vendor  # here, not at the top: vendor -> proc -> errors

    text = str(error)
    for name, (file, load) in _LIBRARY_GLOBALS.items():
        if f"{name} is not defined" in text:
            if not (vendor.libs_dir() / file).is_file():
                # The tag is usually there: the file was never fetched (offline at setup).
                message = f"edit.html failed to start: {text}: /lib/{file} is not on this machine"
                return KinetixError(message, fix=f"uv run kinetix setup-vendor (then {load})")
            fix = (
                f"load it after /kinetix.js: {load}; if /lib is empty: uv run kinetix setup-vendor"
            )
            return KinetixError(f"edit.html failed to start: {text}", fix=fix)
    return KinetixError(
        f"edit.html failed to start: {text}", fix="fix the script error in edit.html"
    )


# The families a capability can raise without meaning to: the OS (a locked, missing or
# unreadable file), bad data (torn JSON, a value out of range) and a lookup that missed.
# Anything else is a programming error and stays a crash (law 4: loud, not reworded).
EXPLAINED = (OSError, ValueError, LookupError, TypeError)


def explained(exc: BaseException, *, command: str) -> KinetixError:
    """Any failure of a capability as a `KinetixError`: a message and a fix line (V11-08b).

    Without this an agent saw "Error executing tool export" and nothing else for a locked
    out.mp4 (the SDK hides an unexpected exception's text), so it could not recover alone.
    ``command`` is the kebab-case CLI name, used in fixes that point at the arguments.
    """
    if isinstance(exc, KinetixError):
        return exc
    if isinstance(exc, OSError):
        name = exc.filename or exc.filename2 or ""
        if isinstance(exc, PermissionError):
            return KinetixError(
                f"{name or 'a file'} is locked or read-only ({exc.strerror or exc})",
                fix=f"close {name or 'the file'} in any program that has it open "
                "(a player, an editor), or write to a new path",
            )
        if isinstance(exc, FileNotFoundError):
            fix = f"check the path (relative paths start at {Path.cwd()})"
            return KinetixError(f"no such file: {name}", fix=fix)
        message = f"{exc.strerror or exc}: {name}".rstrip(": ")
        return KinetixError(message, fix="check the path and the disk")
    return KinetixError(
        f"{type(exc).__name__}: {exc}",
        fix=f"uv run kinetix {command} --help (check the arguments); if they are right, "
        "this is a kinetix bug: report the message",
    )
