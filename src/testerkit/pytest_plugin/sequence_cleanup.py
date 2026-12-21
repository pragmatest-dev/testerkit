"""What a sequence run says about its cleanup steps.

A cleanup step that errored or failed is named in the run's message and at the end of the
terminal output: whether cleanup worked is not what the run's outcome says, and a rig that
was not switched off needs a person to look at it.
"""

from __future__ import annotations

from typing import Any

import pytest

from testerkit.execution._state import get_current_run_scope
from testerkit.prompts import PromptCancelledError
from testerkit.pytest_plugin.sequence_levels import levels_of

#: The name the plugin is registered under.
CLEANUP_PLUGIN = "testerkit-sequence-cleanup"


def _in_cleanup(item: pytest.Item) -> bool:
    return any(level.section == "cleanup" for level in levels_of(item))


class SequenceCleanup:
    """Names the cleanup steps that broke."""

    def __init__(self) -> None:
        # Whether the run has a setup or cleanup step at all: nothing here acts otherwise.
        self.active = False
        # The cleanup steps that errored or failed, by path.
        self._broken: dict[str, str] = {}
        # The report just made, with the step and how its phase broke (None: it did not).
        self._made: tuple[pytest.TestReport, pytest.Item, str | None] | None = None

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self.active = any(
            level.section != "steps" for item in session.items for level in levels_of(item)
        )

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_makereport(self, item: pytest.Item, call: pytest.CallInfo[Any]) -> Any:
        report = yield
        if self.active:
            self._made = (report, item, self._how_it_broke(item, call))
        return report

    @staticmethod
    def _how_it_broke(item: pytest.Item, call: pytest.CallInfo[Any]) -> str | None:
        """``failed`` or ``errored`` for a cleanup step's phase that raised, ``None`` otherwise:
        a stop (at a prompt too) and a skip are not breakage."""
        if call.excinfo is None or not _in_cleanup(item):
            return None
        if issubclass(call.excinfo.type, pytest.skip.Exception | KeyboardInterrupt):
            return None
        if issubclass(call.excinfo.type, PromptCancelledError):
            return None
        is_check = call.when == "call" and issubclass(call.excinfo.type, AssertionError)
        return "failed" if is_check else "errored"

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        made, self._made = self._made, None
        if made is None or made[0] is not report or not report.failed or made[2] is None:
            return
        item, how = made[1], made[2]
        path = "/".join(level.name for level in levels_of(item))
        if self._broken.get(path) != "errored":
            self._broken[path] = how
        scope = get_current_run_scope()
        if scope is not None:
            scope.set_cleanup_note(
                "; ".join(f"cleanup step {name!r} {what}" for name, what in self._broken.items())
            )

    def pytest_terminal_summary(self, terminalreporter: Any) -> None:
        """Say plainly at the end of the run which cleanup steps broke."""
        if not self._broken:
            return
        terminalreporter.write_sep("=", "cleanup did not finish cleanly", red=True, bold=True)
        for name, what in self._broken.items():
            terminalreporter.write_line(f"cleanup step {name!r} {what}", red=True)
        terminalreporter.write_line(
            "The rig may not be in a safe state: check what these steps were to switch off.",
            red=True,
        )
