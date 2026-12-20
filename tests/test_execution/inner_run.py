"""Run a small test file in this process and read what TesterKit recorded for it.

No new process and no wait for a store: use it for what a run records, and keep
``runpytest_subprocess`` for what needs a process of its own.
"""

from __future__ import annotations

import os
import signal
import sys
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import Context
from pathlib import Path
from typing import Any

import pytest

from testerkit.data.event_store import EventStore
from testerkit.execution._state import get_current_run_scope

INI = """
[pytest]
addopts = -p no:testerkit -p testerkit.pytest_plugin
asyncio_default_fixture_loop_scope = function
enable_assertion_pass_hook = true
"""


class Recorded:
    """The inner run's record, read once the run has ended."""

    def __init__(self) -> None:
        self._run: Any = None

    def pytest_runtest_teardown(self) -> None:
        scope = get_current_run_scope()
        if scope is not None:
            self._run = scope.test_run

    @property
    def run_outcome(self) -> Any:
        return self._run.outcome

    @property
    def steps(self) -> list[tuple[str, Any]]:
        return [(step.name, step.outcome) for step in self._run.steps]

    @property
    def vectors(self) -> dict[str, list[Any]]:
        """The vectors' outcomes of each step that loops (the last attempt's)."""
        return {s.name: [v.outcome for v in s.vectors] for s in self._run.steps if s.vectors}


@contextmanager
def _alone() -> Iterator[None]:
    """Keep an inner run apart from the tests around it, as a process of its own would be.

    A test project may replace a TesterKit function (``git.is_git_clean = ...``) or set an
    environment variable; left in place, it would decide the result of a later test. Event
    listeners an earlier test left on a shared store stay out of the run.
    """
    listeners = [(store, store._subscriptions) for store in EventStore._shared.values()]
    for store, _ in listeners:
        with store._lock:
            store._subscriptions = []
    environ = dict(os.environ)
    sigterm = signal.getsignal(signal.SIGTERM)
    functions = [
        (module, name, value)
        for module_name, module in list(sys.modules.items())
        if module_name.partition(".")[0] == "testerkit"
        for name, value in list(vars(module).items())
        if callable(value)
    ]
    try:
        yield
    finally:
        for store, subscriptions in listeners:
            with store._lock:
                store._subscriptions = subscriptions
        for module, name, value in functions:
            if vars(module).get(name) is not value:
                setattr(module, name, value)
        signal.signal(signal.SIGTERM, sigterm)
        for name in os.environ.keys() - environ.keys():
            del os.environ[name]
        os.environ.update(environ)


def run_pytest(
    pytester: pytest.Pytester, *args: str, crashes: bool = False, **kwargs: Any
) -> pytest.RunResult:
    """Run pytest in this process, as close to a new process as a test can tell.

    The run starts with an empty context (no prompt handler, no run or profile of a test
    before it) and Python's own warning behavior, where this suite turns warnings into errors.
    What it changes is undone. A crash inside pytest fails the test here, so it cannot pass for
    a failure the test expects; a test about such a crash passes ``crashes=True``.
    """
    # The plugin is already imported here; a new process would not warn about that.
    quiet = "-Wignore:Module already imported:pytest.PytestAssertRewriteWarning"
    with _alone(), warnings.catch_warnings():
        warnings.resetwarnings()
        warnings.simplefilter("default")
        result = Context().run(pytester.runpytest_inprocess, quiet, *args, **kwargs)
    assert (result.ret == pytest.ExitCode.INTERNAL_ERROR) is crashes, result.stdout.str()
    return result


def run_file(pytester: pytest.Pytester, test_file: Path, *, session_id: str) -> pytest.RunResult:
    """Run *test_file*; *session_id* scopes the reads of what it recorded."""
    with pytest.MonkeyPatch.context() as env:
        env.setenv("_TESTERKIT_SESSION_ID", session_id)
        return run_pytest(pytester, str(test_file), "-v")


def run_inner(
    pytester: pytest.Pytester, source: str, *args: str
) -> tuple[pytest.RunResult, Recorded]:
    pytester.makeini(INI)
    pytester.makepyfile(test_inner=source)
    recorded = Recorded()
    result = run_pytest(pytester, "-s", *args, plugins=[recorded])
    return result, recorded
