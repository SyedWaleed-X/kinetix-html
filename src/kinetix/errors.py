"""The one error type capabilities raise: a message for the human, a fix for the next step."""

from __future__ import annotations


class KinetixError(RuntimeError):
    """A capability could not do its job. ``fix`` is a command or instruction, never prose."""

    def __init__(self, message: str, *, fix: str = "") -> None:
        super().__init__(message)
        self.fix = fix
