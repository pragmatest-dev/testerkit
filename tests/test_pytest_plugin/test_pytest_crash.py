"""A crash inside pytest saves the run as errored, never as passed (docs issue 52)."""

from __future__ import annotations

import subprocess
import sys
import uuid

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from tests.polling import wait_until
from tests.test_execution.inner_run import INI, run_pytest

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


def test_losing_the_output_pipe_ends_the_run_errored(pytester: pytest.Pytester) -> None:
    """What happens to a run whose launcher (``testerkit serve``) is killed: no reader is left."""
    pytester.makeini(INI)
    pytester.makepyfile(
        """
        import time
        from pathlib import Path

        def test_a():
            Path("running").write_text("yes")
            while not Path("reader_gone").exists():
                time.sleep(0.02)

        def test_b():
            assert False
        """
    )
    serial = uuid.uuid4().hex
    with subprocess.Popen(
        [sys.executable, "-m", "pytest", "-v", f"--uut-serial={serial}"],
        cwd=pytester.path,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    ) as proc:
        wait_until((pytester.path / "running").exists, timeout=60, what="test_a to start")
        assert proc.stdout is not None
        proc.stdout.close()
        (pytester.path / "reader_gone").write_text("yes")
        proc.wait(timeout=60)

    def ended():
        with RunsQuery() as runs:
            found = runs.list_recent(limit=1, serial=serial)
        return found[0] if found and found[0].outcome else None

    run = wait_until(ended, timeout=30, what=f"the run of {serial}")
    assert run.outcome == "errored"
    assert run.message is not None and "BrokenPipeError" in run.message
