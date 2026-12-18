"""The only place subprocesses are started: list-args only, output always captured.

`run` never raises on a non-zero exit (callers inspect the Result, e.g. encoder probes).
`run_bytes` and `stream_stdout` are for pipelines that must succeed, so they raise.
"""

from __future__ import annotations

import contextlib
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Generator, Iterable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from kinetix.errors import KinetixError

EXIT_NOT_FOUND = 127
EXIT_TIMEOUT = 124
_CAUSE_WORDS = ("failed", "error", "invalid", "not found", "no such")


@dataclass(frozen=True, slots=True)
class Result:
    code: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.code == 0

    @property
    def error_line(self) -> str:
        """The most useful single line of diagnostics.

        ffmpeg prints the cause first and generic fallout after it ("nothing was written"),
        so the first line that names a failure beats the last line of output.
        """
        lines = [ln.strip() for ln in (self.stderr or self.stdout).splitlines() if ln.strip()]
        if not lines:
            return f"exit code {self.code}"
        causes = (ln for ln in lines if any(word in ln.lower() for word in _CAUSE_WORDS))
        return next(causes, lines[-1])


def which(name: str) -> str | None:
    return shutil.which(name)


def require(name: str, *, fix: str) -> str:
    """Absolute path of a required binary, or a KinetixError carrying the install command."""
    binary = which(name)
    if not binary:
        raise KinetixError(f"{name} not found on PATH", fix=fix)
    return binary


def run(cmd: Sequence[str], *, timeout: float = 30.0, cwd: Path | None = None) -> Result:
    """Run ``cmd`` and report the outcome; a missing binary or timeout becomes a Result."""
    try:
        done = subprocess.run(
            list(cmd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=cwd,
            check=False,
        )
    except FileNotFoundError:
        return Result(EXIT_NOT_FOUND, "", f"executable not found: {cmd[0]}")
    except subprocess.TimeoutExpired:
        return Result(EXIT_TIMEOUT, "", f"timed out after {timeout:.0f}s: {cmd[0]}")
    return Result(done.returncode, done.stdout, done.stderr)


def _last_line(raw: bytes) -> str:
    lines = raw.decode("utf-8", errors="replace").strip().splitlines()
    return lines[-1] if lines else "no error output"


def run_bytes(cmd: Sequence[str], *, stdin: bytes | None = None, timeout: float = 600.0) -> bytes:
    """Run ``cmd`` (optionally feeding ``stdin``) and return raw stdout. Raises on failure."""
    try:
        done = subprocess.run(
            list(cmd), input=stdin, capture_output=True, timeout=timeout, check=False
        )
    except FileNotFoundError as exc:
        raise KinetixError(f"executable not found: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise KinetixError(f"{cmd[0]} timed out after {timeout:.0f}s") from exc
    if done.returncode != 0:
        raise KinetixError(f"{Path(cmd[0]).stem} failed: {_last_line(done.stderr)}")
    return done.stdout


@contextmanager
def stream_stdout(cmd: Sequence[str]) -> Generator[IO[bytes]]:
    """Yield a child's stdout for incremental reads (raw video frames).

    stderr goes to a temp file, not a pipe: ffmpeg can emit more diagnostics than a pipe
    buffer holds, and an unread stderr pipe would deadlock the child mid-stream.
    """
    with tempfile.TemporaryFile() as errlog:
        try:
            child = subprocess.Popen(list(cmd), stdout=subprocess.PIPE, stderr=errlog)
        except FileNotFoundError as exc:
            raise KinetixError(f"executable not found: {cmd[0]}") from exc
        if child.stdout is None:  # cannot happen with stdout=PIPE; narrows the type
            raise KinetixError(f"{cmd[0]}: no stdout pipe")
        try:
            yield child.stdout
        except BaseException:
            child.kill()  # the reader gave up; never leave a decoder running behind it
            child.wait()
            raise
        child.stdout.close()
        if child.wait() != 0:
            errlog.seek(0)
            raise KinetixError(f"{Path(cmd[0]).stem} failed: {_last_line(errlog.read())}")


def feed(cmd: Sequence[str], chunks: Iterable[bytes], *, timeout: float = 1800.0) -> Result:
    """Run ``cmd`` writing ``chunks`` to its stdin (e.g. video bytes into ffmpeg).

    Saves writing an intermediate file. stderr goes to a temp file for the same deadlock
    reason as stream_stdout; stdout is discarded (the output is a file named in cmd).
    """
    with tempfile.TemporaryFile() as errlog:
        try:
            child = subprocess.Popen(
                list(cmd), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errlog
            )
        except FileNotFoundError:
            return Result(EXIT_NOT_FOUND, "", f"executable not found: {cmd[0]}")
        if child.stdin is None:  # cannot happen with stdin=PIPE; narrows the type
            raise KinetixError(f"{cmd[0]}: no stdin pipe")
        # A child that exits early closes the pipe; that is not an error here because its
        # exit code and stderr, checked below, say what actually went wrong.
        try:
            with contextlib.suppress(BrokenPipeError), child.stdin:
                for chunk in chunks:
                    child.stdin.write(chunk)
        except BaseException:
            # The producer failed (a model error, Ctrl+C): the child would wait on its stdin
            # forever, an ffmpeg left running per failure (F-45). Stop it, then re-raise.
            child.kill()
            child.wait()
            raise
        try:
            code = child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
            return Result(EXIT_TIMEOUT, "", f"timed out after {timeout:.0f}s: {cmd[0]}")
        errlog.seek(0)
        return Result(code, "", errlog.read().decode("utf-8", errors="replace"))


def try_lock(handle: int) -> bool:
    """An OS lock on an open file: released by the OS when its process dies, however it dies."""
    try:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True
