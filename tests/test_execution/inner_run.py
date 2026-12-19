"""Run a small test file in this process and read what TesterKit recorded for it.

No new process and no wait for a store: use it for what a run records, and keep
``runpytest_subprocess`` for what needs a process of its own.
"""

from __future__ import annotations

from typing import Any

import pytest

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


def run_inner(
    pytester: pytest.Pytester, source: str, *args: str
) -> tuple[pytest.RunResult, Recorded]:
    pytester.makeini(INI)
    pytester.makepyfile(test_inner=source)
    recorded = Recorded()
    result = pytester.runpytest_inprocess("-s", *args, plugins=[recorded])
    return result, recorded
