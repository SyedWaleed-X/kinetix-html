"""A browser that outlives one command, for long-running processes (MCP server, `watch`).

Cold, every export pays ~1.3 s to start Chrome and open the edit, plus ~0.5 s of Python
start-up (profiled 2026-11-16, see HANDOFF). A session starts Chrome once and keeps one tab
per edit, which is re-navigated (not recreated) on each use, so a re-export pays for the
frames it renders and little else.

Playwright's sync API is bound to the thread that started it, while the MCP server may
call tools from any worker thread. So a session owns exactly one thread and every
browser-touching call is submitted to it through `run`.
"""

from __future__ import annotations

import functools
import threading
from collections.abc import Callable, Generator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar, cast

from kinetix import paths, project
from kinetix.browser import LOAD_MS, launched
from kinetix.errors import KinetixError, page_start_error

if TYPE_CHECKING:
    from playwright.sync_api import BrowserContext, Page, Playwright

    from kinetix.serve import LocalServer

_ensure_lock = threading.Lock()
_ensure_users = 0  # commands sharing the session `ensured` installed

T = TypeVar("T")

# Tabs kept open, least recently used closed first. Each holds a page and a loopback server:
# unbounded, a long MCP session (or the test suite, ~100 edits) grew one per edit forever.
MAX_TABS = 4

# The session long-running entry points install. Capability functions dispatch to it when
# present and otherwise fall back to a one-shot browser, so the same code serves both.
ACTIVE: Session | None = None


@dataclass
class _Tab:
    page: Page
    url: str
    stack: ExitStack  # owns the loopback server serving this edit
    server: LocalServer
    errors: list[object] = field(default_factory=list)


class Session:
    def __init__(self, *, ahead: bool = False) -> None:
        # ahead: work an agent will ask for next may start before it asks (`ahead_of_time`).
        # The MCP server's session only: a `watch` or a test asks for exactly what it needs.
        self.ahead = ahead
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="kinetix-browser")
        self._thread: int | None = None
        self._playwright: Playwright | None = None
        self._browser: BrowserContext | None = None
        self._running = ExitStack()  # owns the browser and its profile slot
        self._tabs: dict[Path, _Tab] = {}
        self.browser_name = ""

    def on_thread(self) -> bool:
        return threading.get_ident() == self._thread

    def run(self, fn: Callable[..., T], /, *args: Any, **kwargs: Any) -> T:  # noqa: ANN401
        """Call ``fn`` on the session's browser thread and return its result."""
        if self.on_thread():
            return fn(*args, **kwargs)
        return cast(T, self._worker.submit(self._enter, fn, args, kwargs).result())

    def ahead_of_time(self, fn: Callable[..., T], /, *args: Any) -> Future[T] | None:  # noqa: ANN401
        """Queue ``fn`` on the browser thread without waiting, if this session works ahead.
        The thread runs one job at a time, so a later `run` of the same work waits for this
        one and then finds its results cached; a failure here is the page's own error,
        which that later call reports."""
        if not self.ahead:
            return None
        return cast(Future[T], self._worker.submit(self._enter, fn, args, {}))

    def _enter(self, fn: Callable[..., T], args: tuple[Any, ...], kwargs: dict[str, Any]) -> T:
        self._thread = threading.get_ident()
        return fn(*args, **kwargs)

    def _ensure_browser(self) -> BrowserContext:
        running = self._browser.browser if self._browser is not None else None
        if self._browser is not None and running is not None and running.is_connected():
            return self._browser
        from playwright.sync_api import sync_playwright

        self.restart()  # tabs of a dead browser are dead too, and its profile slot is free again
        if self._playwright is None:
            self._playwright = sync_playwright().start()
        browser, self.browser_name = self._running.enter_context(launched(self._playwright))
        self._browser = browser
        return browser

    def restart(self) -> None:
        """Drop the browser and its tabs; the next use starts a fresh one. After a GPU reset a
        page may never get a working context again in the same browser."""
        for edit in list(self._tabs):
            self._drop(edit)
        self._browser = None
        running, self._running = self._running, ExitStack()
        running.close()

    def _tab(self, edit: Path) -> _Tab:
        tab = self._tabs.pop(edit, None)
        if tab is not None and not tab.page.is_closed():
            self._tabs[edit] = tab  # re-inserted: dict order is recency order
            return tab
        browser = self._ensure_browser()
        while len(self._tabs) >= MAX_TABS:
            self._drop(next(iter(self._tabs)))
        stack = ExitStack()
        server = stack.enter_context(project.hosted(edit, sink=paths.cache_dir()))
        # The viewport does not affect output (see export.opened).
        page = browser.new_page()
        page.set_viewport_size({"width": 1280, "height": 720})
        tab = _Tab(page, project.page_url(server, edit), stack, server)

        # A named function: Playwright cannot register a bare builtin like list.append.
        def record(error: object) -> None:
            tab.errors.append(error)

        page.on("pageerror", record)
        self._tabs[edit] = tab
        return tab

    @contextmanager
    def page(self, edit: Path) -> Generator[tuple[Page, LocalServer]]:
        """A freshly loaded tab showing ``edit``, and its server. Must be used on the session
        thread."""
        if not self.on_thread():
            raise RuntimeError("Session.page() must run on the session thread: use run()")
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeout

        tab = self._tab(edit)
        tab.errors.clear()
        tab.server.record.clear()
        try:
            # A full navigation, not a cached tab state: the edit's files may have changed
            # and a scene callback may have mutated the DOM during the previous use.
            tab.page.goto(tab.url, timeout=LOAD_MS)
        except PlaywrightTimeout as exc:
            self._drop(edit)
            raise KinetixError(
                f"the edit's page did not load in {LOAD_MS // 1000} s",
                fix="another render is holding the GPU, or a script in edit.html never ends: "
                "run again alone, then look for an endless loop",
            ) from exc
        except PlaywrightError:
            self._drop(edit)
            raise
        if tab.errors:
            raise page_start_error(tab.errors[0])
        yield tab.page, tab.server

    def recycle(self, edit: Path) -> None:
        """Close the edit's tab (and its server): the next use opens a fresh one. For a page
        that broke or hung: its requests may still be pending on the server's threads."""
        self._drop(edit)

    def _drop(self, edit: Path) -> None:
        tab = self._tabs.pop(edit, None)
        if tab is not None:
            if not tab.page.is_closed():
                tab.page.close()
            tab.stack.close()

    def close(self) -> None:
        def shutdown() -> None:
            self.restart()
            if self._playwright is not None:
                self._playwright.stop()

        self.run(shutdown)
        self._worker.shutdown(wait=True)


def on_browser[**P, R](fn: Callable[P, R]) -> Callable[P, R]:
    """Decorates work that opens a page: it runs on the active session's browser thread, or
    right here (in a one-shot browser) when there is none."""

    @functools.wraps(fn)
    def dispatched(*args: P.args, **kwargs: P.kwargs) -> R:
        return ACTIVE.run(fn, *args, **kwargs) if ACTIVE is not None else fn(*args, **kwargs)

    return dispatched


@contextmanager
def activated(*, ahead: bool = False) -> Generator[Session]:
    """Install a session as ACTIVE for the duration of a long-running command. Nested use
    (a test inside the suite's warm session) restores the outer one afterwards."""
    global ACTIVE
    outer, session = ACTIVE, Session(ahead=ahead)
    ACTIVE = session
    try:
        yield session
    finally:
        ACTIVE = outer
        session.close()


@contextmanager
def ensured() -> Generator[Session]:
    """The active session, or one for this command alone (a one-shot CLI export): its browser
    starts only when a page is opened, and then serves every step of the command (render, type
    samples, the artefact check's second look) instead of one Chrome each."""
    global ACTIVE, _ensure_users
    with _ensure_lock:
        # Ours if there is none, or if the one there is another thread's `ensured`.
        mine = ACTIVE is None or _ensure_users > 0
        active = ACTIVE = ACTIVE or Session()
        _ensure_users += mine
    try:
        yield active
    finally:
        if mine:
            with _ensure_lock:
                _ensure_users -= 1
                last = _ensure_users == 0
                if last:
                    ACTIVE = None
            if last:
                active.close()
