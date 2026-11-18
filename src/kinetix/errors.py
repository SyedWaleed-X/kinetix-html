"""The one error type capabilities raise: a message for the human, a fix for the next step."""

from __future__ import annotations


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
