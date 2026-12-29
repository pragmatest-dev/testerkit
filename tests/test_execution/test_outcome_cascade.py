"""End-to-end tests pinning the step → run outcome cascade.

Pytest runs, in this process, against tiny synthetic test files.
Each test asserts on the resulting step rows so the assertion-pass hook
+ cascade chain is proven end-to-end:

* Passing rewritten asserts must register verdict intent so the step
  lands ``passed`` (not ``done``); the run rolls up the same way.
* Tests without asserts (and without limited measurements) must land
  ``done`` — *not* ``aborted``. The "aborted" close-fallback is only
  for runs that never see ``RunEnded`` (mid-flight kill); a clean
  exit must always cascade through the cleanup chain to a real
  outcome.

Both behaviors are easy to silently break by toggling the wrong
default or losing the ``enable_assertion_pass_hook`` ini setting.
This file is the load-bearing regression net for that.
"""

from __future__ import annotations

import textwrap
import time
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from tests.test_execution.inner_run import run_file, run_inner

pytest_plugins = ["pytester"]


def _write_test(path: Path, body: str) -> None:
    path.write_text(textwrap.dedent(body))


def _read_step_outcomes(
    session_id: str, *, timeout: float = 15.0
) -> list[tuple[str, str | None, str | None]]:
    """Return ``[(step_path, step.outcome, run_outcome), ...]`` for the session.

    Reads through the public Query API (``StepsQuery`` +
    ``RunsQuery``) — same path the operator UI uses. Polls until
    the daemon ingests the subprocess's parquet. Budget is generous
    (15s) because under full-suite load the canonical daemon may
    have queued other tests' notifications ahead of ours.
    """
    deadline = time.monotonic() + timeout
    runs_q = RunsQuery()
    steps_q = StepsQuery()
    try:
        while time.monotonic() < deadline:
            runs = runs_q.list_for_session(session_id, include_incomplete=True)
            # A run is listed as soon as it starts: wait for its end, which brings its outcome.
            if runs and all(run.outcome for run in runs):
                break
            time.sleep(0.2)
        else:
            return []

        out: list[tuple[str, str | None, str | None]] = []
        for run in runs:
            assert run.run_id is not None
            for step in steps_q.list_for_run(run.run_id, include_incomplete=True):
                if step.step_path:
                    out.append((step.step_path, step.outcome, run.outcome))
        out.sort()
        return out
    finally:
        runs_q.close()
        steps_q.close()


class TestOutcomeCascade:
    """Pin the step → run outcome cascade end-to-end."""

    def test_passing_asserts_land_as_passed(self, pytester: pytest.Pytester):
        """A test with passing rewritten asserts → step + run = passed."""
        session_id = str(uuid4())
        test_file = pytester.path / "test_with_asserts.py"
        _write_test(
            test_file,
            """\
            def test_one():
                assert 1 + 1 == 2

            def test_two():
                assert "abc".upper() == "ABC"
            """,
        )
        result = run_file(pytester, test_file, session_id=session_id)
        assert result.ret == 0, (
            f"pytest exit={result.ret}\n{result.stdout.str()}\n{result.stderr.str()}"
        )

        outcomes = _read_step_outcomes(session_id)
        assert outcomes == [
            ("test_one", "passed", "passed"),
            ("test_two", "passed", "passed"),
        ], outcomes

    def test_no_asserts_land_as_done(self, pytester: pytest.Pytester):
        """A test with no judgment intent → step + run = done.

        Critically NOT ``aborted`` — that fallback is reserved for
        runs that never saw ``RunEnded``. A clean-exit unjudged run
        is a real, recorded outcome.
        """
        session_id = str(uuid4())
        test_file = pytester.path / "test_no_asserts.py"
        _write_test(
            test_file,
            """\
            def test_no_judgment():
                x = 5
                _ = x + 1

            def test_also_no_judgment():
                pass
            """,
        )
        result = run_file(pytester, test_file, session_id=session_id)
        assert result.ret == 0, (
            f"pytest exit={result.ret}\n{result.stdout.str()}\n{result.stderr.str()}"
        )

        outcomes = _read_step_outcomes(session_id)
        assert outcomes == [
            ("test_also_no_judgment", "done", "done"),
            ("test_no_judgment", "done", "done"),
        ], outcomes

    def test_failing_assert_lands_as_failed(self, pytester: pytest.Pytester):
        """A test with a failing assert → step + run = failed."""
        session_id = str(uuid4())
        test_file = pytester.path / "test_fails.py"
        _write_test(
            test_file,
            """\
            def test_passes():
                assert 1 == 1

            def test_fails():
                assert 1 == 2
            """,
        )
        result = run_file(pytester, test_file, session_id=session_id)
        assert result.ret != 0, "expected pytest to fail"

        outcomes = _read_step_outcomes(session_id)
        # Run cascades to the worst outcome (failed) once any step fails.
        assert outcomes == [
            ("test_fails", "failed", "failed"),
            ("test_passes", "passed", "failed"),
        ], outcomes


def test_a_unittest_testcase_is_recorded_as_pytest_reports_it(pytester: pytest.Pytester) -> None:
    """A ``TestCase`` keeps its failure from the call; the step and the run still get it."""
    result, recorded = run_inner(
        pytester,
        textwrap.dedent(
            """
            import unittest

            class TestBoard(unittest.TestCase):
                def test_failed(self):
                    self.assertEqual(1, 2)

                def test_errored(self):
                    raise RuntimeError("supply did not answer")

                def test_skipped(self):
                    self.skipTest("no supply fitted")

                @unittest.expectedFailure
                def test_expected(self):
                    self.assertEqual(1, 2)

                def test_ok(self):
                    pass
            """
        ),
    )
    result.assert_outcomes(failed=2, skipped=1, passed=1, xfailed=1)
    steps = dict(recorded.steps)
    assert steps["test_failed"] == "failed"
    assert steps["test_errored"] == "errored"
    assert steps["test_skipped"] == "skipped"
    assert steps["test_expected"] == "passed"
    assert steps["test_ok"] == "done"
    assert recorded.run_outcome == "errored"
    messages = {step.name: step.message for step in recorded._run.steps}
    assert "1 != 2" in messages["test_failed"]
    assert "supply did not answer" in messages["test_errored"]
    assert messages["test_skipped"] == "no supply fitted"


def test_a_stop_at_a_prompt_inside_a_testcase_stops_the_run(pytester: pytest.Pytester) -> None:
    result, recorded = run_inner(
        pytester,
        textwrap.dedent(
            """
            import unittest

            from testerkit.prompts.core import PromptStoppedError

            class TestBoard(unittest.TestCase):
                def test_a_stopped(self):
                    raise PromptStoppedError("operator pressed Stop")

                def test_b_after(self):
                    pass
            """
        ),
    )
    result.stdout.fnmatch_lines(["*stopped at a prompt: operator pressed Stop*"])
    steps = dict(recorded.steps)
    assert steps["test_a_stopped"] == "terminated"
    assert steps.get("test_b_after") != "done", steps
    assert recorded.run_outcome == "terminated"
