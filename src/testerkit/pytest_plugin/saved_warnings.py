"""Save each warning of TesterKit in a run as a ``warning.raised`` event (Y324).

``warnings.showwarning`` is called only for a warning that no filter removed, so what is saved
is what is shown. pytest's ``catch_warnings`` puts the original back for each of its phases:
:func:`capturing` is set up again inside each. A test's own ``pytest.warns`` puts its own in
place, and what it takes is not shown and not saved.

A warning of a test item belongs to the item's step. A fixture's setup warns before that step
opens and its teardown after it has closed, so what is raised outside it is held until the item
is over, and is then given the step, or none when the item got no record.

The parent process of several sites has no run. What it warned of before the sites start is
handed to each site; what it warns of afterwards is saved in the session, without a run.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import queue
import sys
import threading
import warnings
from collections.abc import Generator, Iterator
from typing import Any, TextIO
from uuid import UUID

import pytest

from testerkit.config_errors import is_testerkit_warning
from testerkit.data.events import WarningRaised
from testerkit.execution._state import get_current_step

logger = logging.getLogger(__name__)

# The texts a multi-site parent warned of, handed to each site to save in its run.
PARENT_WARNINGS_ENV = "_TESTERKIT_PARENT_WARNINGS"

# Windows refuses a longer environment variable than 32,767 characters, and no site would start.
_PARENT_WARNINGS_CHARS = 30_000

_CLOSE_SECONDS = 10.0

# Where a warning belongs: the step's path and index, both ``None`` outside a step.
_Step = tuple[str | None, int | None]
_NO_STEP: _Step = (None, None)


def _warnings_log() -> object:
    """The list that records warnings here, where Python keeps one for each context.

    With ``-X context_aware_warnings`` (the default of free-threaded builds) ``pytest.warns``
    leaves ``warnings.showwarning`` in place and takes the warning behind it, so only the list
    tells whether a warning is shown. The list has no public name; without the flag this is
    ``None``, and ``showwarning`` itself is replaced by whoever takes warnings.
    """
    if not getattr(sys.flags, "context_aware_warnings", False):
        return None
    get_context = getattr(warnings, "_get_context", None)
    return None if get_context is None else get_context().log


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
        # The item being run: its step, and what was raised outside that step.
        self._in_item = False
        self._item_step: _Step | None = None
        self._held: list[str] = []
        self._uninstall: contextlib.AbstractContextManager[None] | None = None

    def note(self, text: str) -> None:
        """Keep *text* for the run, once per step. Never raises."""
        try:
            if self._closed or threading.current_thread() is self._writer:
                return
            step = get_current_step()
            path: str | None = None if step is None else step.step_path
            with self._lock:
                if self._in_item and not self._inside_item_step(path):
                    self._held.append(text)
                    return
            if path is None or self._run_scope is None:
                self._keep(text, _NO_STEP)
            else:
                self._keep(text, (path, self._run_scope.current_step_index))
        except Exception:  # noqa: BLE001 — saving a warning never stops the test
            logger.debug("A warning was not saved: %s", text, exc_info=True)

    def _inside_item_step(self, path: str | None) -> bool:
        own = self._item_step[0] if self._item_step else None
        return path is not None and own is not None and (path == own or path.startswith(f"{own}/"))

    def _keep(self, text: str, step: _Step) -> None:
        with self._lock:
            if (*step, text) in self._seen:
                return
            self._seen.add((*step, text))
            self.texts.append(text)
            self._queue.put((text, *step))

    def begin_item(self) -> None:
        self._in_item, self._item_step = True, None

    def item_step(self, path: str, index: int) -> None:
        """The item being run has its step record."""
        if self._in_item:
            self._item_step = (path, index)

    def end_item(self) -> None:
        """Give what was held the item's step."""
        with self._lock:
            held, self._held = self._held, []
            step = self._item_step or _NO_STEP
            self._in_item, self._item_step = False, None
        for text in held:
            self._keep(text, step)

    def start(self, run_scope: Any) -> None:
        """The run has started: write what was kept, and each warning from now on."""
        if self._writer is not None or run_scope.event_log is None:
            return
        self._run_scope = run_scope
        self._start_writer(run_scope.event_log, run_scope.session_id, run_scope.test_run.run_id)

    def hand_over(self, event_log: Any, session_id: UUID) -> list[str]:
        """The sites of this process are about to start: the texts for each of them to save in
        its run, as many as fit in one environment variable. The others, and each warning from
        now on, are saved in the session, without a run."""
        with self._lock:
            handed: list[str] = []
            left_over: list[str] = []
            for text in self.texts:
                fits = len(json.dumps([*handed, text])) <= _PARENT_WARNINGS_CHARS
                (handed if fits else left_over).append(text)
            while not self._queue.empty():
                self._queue.get()
            self._seen.clear()  # one that comes again is saved once in the session too
            self.texts = []
        for text in left_over:
            self._keep(text, _NO_STEP)
        if self._writer is None:
            self._start_writer(event_log, session_id, None)
        return handed

    def _start_writer(self, event_log: Any, session_id: UUID, run_id: UUID | None) -> None:
        self._writer = threading.Thread(
            target=self._write,
            args=(event_log, session_id, run_id),
            name="testerkit-warnings",
            daemon=True,
        )
        self._writer.start()

    def _write(self, event_log: Any, session_id: UUID, run_id: UUID | None) -> None:
        while (item := self._queue.get()) is not None:
            text, path, index = item
            try:
                event_log.emit(
                    WarningRaised(
                        session_id=session_id,
                        run_id=run_id,
                        message=text,
                        step_path=path,
                        step_index=index,
                    )
                )
            except Exception:  # noqa: BLE001 — saving a warning never stops the test
                logger.debug("A warning was not saved: %s", text, exc_info=True)

    def close(self) -> None:
        """Write what is left, before the run or the session ends. Later warnings are not
        saved."""
        self.end_item()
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
    log = _warnings_log()

    def show(
        message: Warning | str,
        category: type[Warning],
        filename: str,
        lineno: int,
        file: TextIO | None = None,
        line: str | None = None,
    ) -> None:
        if is_testerkit_warning(message) and _warnings_log() is log:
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
        self._run_warnings.begin_item()
        try:
            return (yield from self._around())
        finally:
            self._run_warnings.end_item()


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


def hand_to_sites(config: pytest.Config, event_log: Any, session_id: UUID) -> dict[str, str]:
    """What hands the parent's warnings so far to the site processes. From here on, the
    parent's warnings are saved in the session."""
    handed = run_warnings_of(config).hand_over(event_log, session_id)
    return {PARENT_WARNINGS_ENV: json.dumps(handed)} if handed else {}


def item_step(config: pytest.Config, path: str, index: int) -> None:
    """The item being run has its step record, at *path* and *index*."""
    run_warnings = config.stash.get(RUN_WARNINGS_KEY, None)
    if run_warnings is not None:
        run_warnings.item_step(path, index)
