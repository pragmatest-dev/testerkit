"""A crash inside pytest saves the run as errored, never as passed (docs issue 52)."""

from __future__ import annotations

import uuid

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from tests.polling import wait_until
from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]


def test_a_broken_hook_partway_ends_the_run_errored(pytester: pytest.Pytester) -> None:
    pytester.makeini(
        "[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n"
        "asyncio_default_fixture_loop_scope = function\n"
    )
    pytester.makeconftest(
        """
        from pathlib import Path

        import pytest

        @pytest.fixture(scope="session")
        def rig():
            yield
            Path("torn_down.txt").write_text("yes")

        def pytest_runtest_logreport(report):
            if "test_b" in report.nodeid and report.when == "call":
                raise RuntimeError("boom in a hook")
        """
    )
    pytester.makepyfile(
        """
        def test_a(rig, verify):
            verify("v", 1.0, limit={"low": 0, "high": 2, "unit": "V"})

        def test_b(rig):
            pass

        def test_c(rig):
            pass
        """
    )
    serial = uuid.uuid4().hex
    run_pytest(pytester, f"--uut-serial={serial}", crashes=True)
    assert (pytester.path / "torn_down.txt").exists()

    def ended():
        with RunsQuery() as runs:
            found = runs.list_recent(limit=1, serial=serial)
        return found[0] if found and found[0].outcome else None

    run = wait_until(ended, timeout=30, what=f"the run of {serial}")
    assert run.outcome == "errored"
    assert run.message == "pytest crashed: RuntimeError: boom in a hook"
    with StepsQuery() as steps:
        outcomes = {
            s.step_name: s.outcome
            for s in steps.list_for_run(str(run.run_id), include_incomplete=True)
        }
    assert outcomes["test_c"] is None  # listed, never run
