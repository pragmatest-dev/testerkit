"""Save each warning of TesterKit in a run as a ``warning.raised`` event (Y324).

``warnings.showwarning`` is called only for a warning that no filter removed, so what is saved
is what is shown. pytest's ``catch_warnings`` puts the original back for each of its phases:
:func:`capturing` is set up again inside each. A test's own ``pytest.warns`` puts its own in
place, and what it takes is not shown and not saved.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import queue
import threading
import warnings
from collections.abc import Generator, Iterator
from typing import Any, TextIO

import pytest

from testerkit.config_errors import is_testerkit_warning
from testerkit.data.events import WarningRaised
from testerkit.execution._state import get_current_step

logger = logging.getLogger(__name__)

# The texts a multi-site parent warned of, handed to each site to save in its run.
PARENT_WARNINGS_ENV = "_TESTERKIT_PARENT_WARNINGS"

_CLOSE_SECONDS = 10.0


class RunWarnings:
    """The warnings of one run: kept until it starts, then written as they come.

    The events are written by a thread of their own: a warning can be raised while the event
    log holds its lock, and writing from there would never return.
    """

    def __init__(self) -> None:
        self._queue: queue.SimpleQueue[tuple[str, str | None, int | None] | None] = (
            queue.SimpleQueue()
        )
        self._seen: set[tuple[str | None, int | None, str]] = set()
        self._lock = threading.Lock()
        self._writer: threading.Thread | None = None
        self._run_scope: Any = None
        self._closed = False
        # Every text in the order given, for the sites of a parent process.
        self.texts: list[str] = []
        self._uninstall: contextlib.AbstractContextManager[None] | None = None

    def note(self, text: str) -> None:
        """Keep *text* for the run, once per step. Never raises."""
        try:
            if self._closed or threading.current_thread() is self._writer:
                return
            step = get_current_step()
            path: str | None = None
            index: int | None = None
            if step is not None and self._run_scope is not None:
                path, index = step.step_path, self._run_scope.current_step_index
            with self._lock:
                if (path, index, text) in self._seen:
                    return
                self._seen.add((path, index, text))
                self.texts.append(text)
            self._queue.put((text, path, index))
        except Exception:  # noqa: BLE001 — saving a warning never stops the test
            logger.debug("A warning was not saved: %s", text, exc_info=True)

    def start(self, run_scope: Any) -> None:
        """The run has started: write what was kept, and each warning from now on."""
        if self._writer is not None or run_scope.event_log is None:
            return
        self._run_scope = run_scope
        self._writer = threading.Thread(
            target=self._write, args=(run_scope,), name="testerkit-warnings", daemon=True
        )
        self._writer.start()

    def _write(self, run_scope: Any) -> None:
        while (item := self._queue.get()) is not None:
            text, path, index = item
            try:
                run_scope.event_log.emit(
                    WarningRaised(
                        session_id=run_scope.session_id,
                        run_id=run_scope.test_run.id,
                        message=text,
                        step_path=path,
                        step_index=index,
                    )
                )
            except Exception:  # noqa: BLE001 — saving a warning never stops the test
                logger.debug("A warning was not saved: %s", text, exc_info=True)

    def close(self) -> None:
        """Write what is left, before the run ends. Later warnings are not part of it."""
        self._closed = True
        if self._writer is not None:
            self._queue.put(None)
            self._writer.join(_CLOSE_SECONDS)

    def install(self) -> None:
        """Capture from here to :meth:`uninstall`, for what runs outside pytest's phases."""
        self._uninstall = capturing(self)
        self._uninstall.__enter__()

    def uninstall(self) -> None:
        if self._uninstall is not None:
            self._uninstall.__exit__(None, None, None)
            self._uninstall = None


@contextlib.contextmanager
def capturing(run_warnings: RunWarnings) -> Iterator[None]:
    """Note each TesterKit warning that is shown inside the block."""
    previous = warnings.showwarning

    def show(
        message: Warning | str,
        category: type[Warning],
        filename: str,
        lineno: int,
        file: TextIO | None = None,
        line: str | None = None,
    ) -> None:
        if is_testerkit_warning(message):
            run_warnings.note(str(message))
        previous(message, category, filename, lineno, file, line)

    warnings.showwarning = show
    try:
        yield
    finally:
        if warnings.showwarning is show:
            warnings.showwarning = previous


class _Phases:
    """Sets the capture up inside each of pytest's phases."""

    def __init__(self, run_warnings: RunWarnings) -> None:
        self._run_warnings = run_warnings

    def _around(self) -> Generator[None, Any, Any]:
        with capturing(self._run_warnings):
            return (yield)

    @pytest.hookimpl(wrapper=True)
    def pytest_sessionstart(self) -> Generator[None, Any, Any]:
        return (yield from self._around())

    @pytest.hookimpl(wrapper=True)
    def pytest_collection(self) -> Generator[None, Any, Any]:
        return (yield from self._around())

    @pytest.hookimpl(wrapper=True)
    def pytest_runtestloop(self) -> Generator[None, Any, Any]:
        return (yield from self._around())

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_protocol(self) -> Generator[None, Any, Any]:
        return (yield from self._around())

    @pytest.hookimpl(wrapper=True)
    def pytest_sessionfinish(self) -> Generator[None, Any, Any]:
        return (yield from self._around())


RUN_WARNINGS_KEY: pytest.StashKey[RunWarnings] = pytest.StashKey()


def start_early(config: pytest.Config) -> None:
    """Capture while the conftest files are loaded."""
    run_warnings = config.stash[RUN_WARNINGS_KEY] = RunWarnings()
    run_warnings.install()


def set_up(config: pytest.Config) -> None:
    """Start to capture: called first in ``pytest_configure``."""
    run_warnings = config.stash.get(RUN_WARNINGS_KEY, None)
    if run_warnings is None:
        run_warnings = config.stash[RUN_WARNINGS_KEY] = RunWarnings()
    run_warnings.uninstall()
    for text in json.loads(os.environ.pop(PARENT_WARNINGS_ENV, "[]")):
        run_warnings.note(text)
    config.pluginmanager.register(_Phases(run_warnings), f"testerkit-warnings-{id(config)}")
    run_warnings.install()


def tear_down(config: pytest.Config) -> None:
    run_warnings = config.stash.get(RUN_WARNINGS_KEY, None)
    if run_warnings is not None:
        run_warnings.close()
        run_warnings.uninstall()


def run_warnings_of(config: pytest.Config) -> RunWarnings:
    return config.stash[RUN_WARNINGS_KEY]


def env_for_sites(config: pytest.Config) -> dict[str, str]:
    """What hands the parent's warnings so far to the site processes."""
    texts = run_warnings_of(config).texts
    return {PARENT_WARNINGS_ENV: json.dumps(texts)} if texts else {}
