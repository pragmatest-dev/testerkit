"""VS Code shows a test's final attempt, not its first (Y221).

VS Code's Python extension loads its own plugin into the pytest run and shows the first result
that plugin sees for each test, so a test that fails and then passes on a retry shows as an
error. Only one of its two reporting functions knows about a failure, and pytest calls it before
the retry plugin has decided whether to try again. While that plugin is loaded, a failure waits
here until the attempt is logged: as a rerun it is dropped, otherwise it goes out unchanged.

The extension offers no way to do this, so its two functions are replaced for the run. When
either one is not there, nothing is changed.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Generator
from typing import Any

import pytest

_EXTENSION_PLUGIN = "vscode_pytest"


class _FinalAttempts:
    """Holds what the extension would say of a failure until its attempt is logged."""

    def __init__(self) -> None:
        self._held: list[tuple[Callable[..., Any], tuple[Any, ...]]] = []
        self._logged: pytest.TestReport | None = None

    def holding(self, failed: Callable[..., Any]) -> Callable[..., Any]:
        """*failed* (the extension's ``pytest_exception_interact``), called once the attempt it
        is about turns out to be the last."""

        @functools.wraps(failed)
        def hold(*args: Any) -> None:
            if any(arg is self._logged for arg in args):
                failed(*args)  # pytest logs an attempt that cannot be retried before this call
            else:
                self._held.append((failed, args))

        return hold

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_logstart(self) -> None:
        # The retry plugin does not log every attempt it retries; what is left is from one.
        self._held.clear()

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        self._logged = report
        about = [held for held in self._held if any(arg is report for arg in held[1])]
        self._held = [held for held in self._held if held not in about]
        if report.outcome != "rerun":
            for failed, args in about:
                failed(*args)


def _without_reruns(status: Callable[..., Any]) -> Callable[..., Any]:
    """*status* (the extension's ``pytest_report_teststatus``), not told of a retried attempt."""

    @functools.wraps(status)
    def teststatus(report: pytest.TestReport, config: pytest.Config) -> Generator[None, Any, Any]:
        if report.outcome == "rerun":
            return (yield)
        return (yield from status(report, config))

    return teststatus


def report_final_attempts(config: pytest.Config) -> None:
    """Have VS Code's plugin, when it is loaded, report each test's final attempt."""
    extension = config.pluginmanager.get_plugin(_EXTENSION_PLUGIN)
    if extension is None or config.option.collectonly:
        return

    def implementation(hook: Any) -> Any:
        return next((i for i in hook.get_hookimpls() if i.plugin is extension), None)

    failed = implementation(config.hook.pytest_exception_interact)
    status = implementation(config.hook.pytest_report_teststatus)
    if failed is None or status is None or tuple(status.argnames) != ("report", "config"):
        return
    attempts = _FinalAttempts()
    failed.function = attempts.holding(failed.function)
    status.function = _without_reruns(status.function)
    config.pluginmanager.register(attempts, "testerkit-vscode-final-attempts")
