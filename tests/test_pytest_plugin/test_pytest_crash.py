"""A crash inside pytest saves the run as errored, never as passed (docs issue 52)."""

from __future__ import annotations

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
    run_pytest(pytester, f"--uut-serial-number={serial}", crashes=True)
    assert (pytester.path / "torn_down.txt").exists()

    def ended():
        with RunsQuery() as runs:
            found = runs.list_recent(limit=1, uut_serial_number=serial)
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


def test_a_crash_is_recorded_although_the_reporter_cannot_write_it(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(INI)
    pytester.makeconftest(
        """
        def pytest_sessionstart(session):
            global reporter
            reporter = session.config.pluginmanager.get_plugin("terminalreporter")

        def pytest_runtest_logfinish(nodeid):
            if nodeid.endswith("::test_a"):
                def write_line(*args, **markup):
                    raise BrokenPipeError(32, "Broken pipe")

                reporter.write_line = write_line
                raise RuntimeError("boom between tests")
        """
    )
    pytester.makepyfile(
        """
        def test_a():
            pass

        def test_b():
            pass
        """
    )
    serial = uuid.uuid4().hex
    run_pytest(pytester, f"--uut-serial-number={serial}", crashes=True)

    def ended():
        with RunsQuery() as runs:
            found = runs.list_recent(limit=1, uut_serial_number=serial)
        return found[0] if found and found[0].outcome else None

    run = wait_until(ended, timeout=30, what=f"the run of {serial}")
    assert run.outcome == "errored"
    assert run.message == "pytest crashed: RuntimeError: boom between tests"


def test_losing_the_output_pipe_lets_the_run_finish(pytester: pytest.Pytester) -> None:
    """Output that is gone (`| tee` ended, a closed terminal) is not a crash: the run goes on
    and ends with its own result."""
    pytester.makeini(INI)
    pytester.makeconftest(
        """
        import pytest

        gone = []

        def pytest_sessionstart(session):
            writer = session.config.get_terminal_writer()
            write = writer.write

            def broken(msg, **kwargs):
                if gone:
                    raise BrokenPipeError(32, "Broken pipe")
                write(msg, **kwargs)

            writer.write = broken

        @pytest.hookimpl(wrapper=True, tryfirst=True)
        def pytest_sessionfinish():
            gone.clear()  # so that the outer test gets a result back
            return (yield)
        """
    )
    pytester.makepyfile(
        """
        from conftest import gone

        def test_a():
            gone.append(True)

        def test_b():
            assert False
        """
    )
    serial = uuid.uuid4().hex
    run_pytest(pytester, "-v", f"--uut-serial-number={serial}")

    def ended():
        with RunsQuery() as runs:
            found = runs.list_recent(limit=1, uut_serial_number=serial)
        return found[0] if found and found[0].outcome else None

    run = wait_until(ended, timeout=30, what=f"the run of {serial}")
    assert run.outcome == "failed"  # test_b ran
    assert run.message is None


def test_a_crash_in_the_xdist_controller_errors_the_workers_runs(pytester: pytest.Pytester) -> None:
    """Under ``-n`` the closed pipe is the controller's: the workers, which hold the runs, are
    only told to stop, and the failing vector never ran."""
    pytester.makeini(INI)
    pytester.makeconftest(
        """
        def pytest_configure(config):
            global controller
            controller = not hasattr(config, "workerinput")

        def pytest_runtest_logreport(report):
            if controller and report.when == "call":
                raise BrokenPipeError(32, "Broken pipe")
        """
    )
    pytester.makepyfile(
        """
        import time

        import pytest

        @pytest.mark.parametrize("n", range(12))
        def test_n(n):
            time.sleep(0.1)
            assert n != 11
        """
    )
    serial = uuid.uuid4().hex
    run_pytest(pytester, "-n", "2", f"--uut-serial-number={serial}", crashes=True)

    def ended():
        with RunsQuery() as runs:
            found = runs.list_recent(limit=5, uut_serial_number=serial)
        return found if found and all(run.outcome for run in found) else None

    found = wait_until(ended, timeout=30, what=f"the runs of {serial}")
    assert {run.outcome for run in found} == {"errored"}
    assert all("BrokenPipeError" in (run.message or "") for run in found)
