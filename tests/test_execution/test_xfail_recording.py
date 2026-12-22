"""``xfail`` is recorded as pytest records it: the step's verdict is pytest's.

Expected failure: PASSED "expected failure: <reason>". Strict pass: FAILED. Non-strict pass:
PASSED. ``run=False``: SKIPPED. ``raises=`` mismatch: FAILED. A measurement keeps its own row.
"""

from __future__ import annotations

import textwrap

import pytest

from testerkit.analysis.runs_query import RunRow
from testerkit.analysis.steps_query import StepRow
from testerkit.data.run_store import RunStore
from tests.test_execution.test_sequence_on_fail import outcomes, run_all_steps
from tests.test_execution.test_sequence_run import DEFAULTS, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import pytest

    LIMIT = {"low": 3.2, "high": 3.4}

    @pytest.mark.xfail(run=False, reason="would hang")
    def test_not_run_first():
        raise AssertionError("ran")

    @pytest.mark.xfail(reason="known")
    def test_mark():
        raise RuntimeError("known problem")

    @pytest.mark.xfail(raises=ValueError, reason="known type")
    def test_raises_match():
        raise ValueError("bad reading")

    def test_imperative():
        pytest.xfail("not on this rev")

    @pytest.fixture
    def broken_setup():
        raise RuntimeError("supply would not switch on")

    @pytest.mark.xfail(reason="no supply")
    def test_setup_breaks(broken_setup):
        pass

    @pytest.fixture
    def broken_teardown():
        yield
        raise RuntimeError("supply would not switch off")

    @pytest.mark.xfail(reason="no switch off")
    def test_teardown_breaks(broken_teardown):
        pass

    @pytest.mark.xfail(run=False, reason="would hang")
    def test_not_run():
        raise AssertionError("ran")

    @pytest.mark.xfail(reason="low rail")
    def test_missed_limit(verify):
        verify("v_rail", 9.9, limit=LIMIT)

    @pytest.mark.xfail(strict=True, reason="fixed now")
    def test_strict_passes(verify):
        verify("v_rail", 3.3, limit=LIMIT)

    @pytest.mark.xfail(reason="flaky")
    def test_passes():
        pass

    @pytest.mark.xfail(raises=ValueError, reason="wrong type")
    def test_raises_mismatch():
        raise RuntimeError("not the expected one")

    @pytest.mark.xfail("sys.maxsize < 0", raises=ValueError, reason="never in force")
    def test_mark_not_in_force():
        raise RuntimeError("an ordinary error")

    @pytest.mark.parametrize("rail", [3.3, 9.9])
    @pytest.mark.xfail(reason="one rail low")
    def test_swept(verify, rail):
        verify("v_rail", rail, limit=LIMIT)

    class TestRig:
        @pytest.mark.xfail(run=False, reason="no rig")
        def test_in_class(self):
            raise AssertionError("ran")
    """
)


def _record(pytester: pytest.Pytester, *args: str, want: int):
    result, run_row, rows = run_all_steps(pytester, *args, want=want)
    return result, run_row, {row.step_name: row for row in rows}


def _measured(run_row: RunRow) -> dict[str, list[str]]:
    assert run_row.run_id
    rows = RunStore().get_measurements(run_row.run_id)
    found: dict[str, list[str]] = {}
    for row in rows:
        found.setdefault(row["step_name"], []).append(row["measurement_outcome"])
    return found


def test_a_plain_run_records_what_pytest_reports(pytester: pytest.Pytester) -> None:
    write_project(pytester, f"{DEFAULTS}\nsteps:\n  - {{name: a, test: t}}\n", test_src=TESTS)
    result, run_row, rows = _record(pytester, "tests/test_rail.py", want=13)

    def said(name: str) -> tuple[str | None, str | None]:
        return rows[name].outcome, rows[name].message

    # xfailed, every spelling and phase
    assert said("test_mark") == ("passed", "expected failure: known")
    assert said("test_raises_match") == ("passed", "expected failure: known type")
    assert said("test_imperative") == ("passed", "expected failure: not on this rev")
    assert said("test_setup_breaks") == ("passed", "expected failure: no supply")
    assert rows["test_teardown_breaks"].outcome == "passed"
    # xfail(run=False), first in the run and later
    assert said("test_not_run_first") == ("skipped", "[NOTRUN] would hang")
    assert said("test_not_run") == ("skipped", "[NOTRUN] would hang")
    # a missed limit keeps its own row
    assert said("test_missed_limit") == ("passed", "expected failure: low rail")
    assert rows["test_swept"].outcome == "passed"
    measured = _measured(run_row)
    assert measured["test_missed_limit"] == ["failed"]
    assert sorted(measured["test_swept"]) == ["failed", "passed"]
    # strict and passed; non-strict and passed (nothing judged)
    assert said("test_strict_passes") == ("failed", "[XPASS(strict)] fixed now")
    assert rows["test_passes"].outcome == "passed"
    # raises= names another exception; a mark whose condition is false is no mark
    assert rows["test_raises_mismatch"].outcome == "failed"
    assert rows["test_mark_not_in_force"].outcome == "errored"
    result.assert_outcomes(failed=3, xfailed=10, xpassed=3)


def test_a_run_of_only_a_test_that_is_not_run_is_recorded_skipped(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, f"{DEFAULTS}\nsteps:\n  - {{name: a, test: t}}\n", test_src=TESTS)
    result, run_row, rows = _record(pytester, "tests/test_rail.py::TestRig", want=2)
    assert result.ret == 0
    assert outcomes(rows.values()) == {"TestRig": "skipped", "test_in_class": "skipped"}
    assert all(row.ended_at is not None for row in rows.values())
    assert run_row.outcome == "skipped"


def test_stops_requires_and_calls_follow_the_recorded_outcome(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""{DEFAULTS}
on_fail: stop
steps:
  - {{name: first, test: "tests/test_rail.py::test_not_run_first"}}
  - {{name: needs_first, test: "tests/test_rail.py::test_passes", requires: [first]}}
  - {{name: low, test: "tests/test_rail.py::test_missed_limit"}}
  - {{name: needs_low, test: "tests/test_rail.py::test_passes", requires: [low]}}
  - {{name: kid, sequence: child}}
  - {{name: fixed, test: "tests/test_rail.py::test_strict_passes"}}
  - {{name: never, test: "tests/test_rail.py::test_passes"}}
cleanup:
  - {{name: off_fixed, test: "tests/test_rail.py::test_strict_passes"}}
  - {{name: off_other, test: "tests/test_rail.py::test_raises_mismatch"}}
""",
        test_src=TESTS,
    )
    (pytester.path / "sequences" / "child.yaml").write_text(
        DEFAULTS + 'steps:\n  - {name: x, test: "tests/test_rail.py::test_missed_limit"}\n'
    )
    _, run_row, rows = run_all_steps(pytester, "--sequence", "buck", want=10)
    by_path: dict[str | None, StepRow] = {row.step_path: row for row in rows}
    assert {path: row.outcome for path, row in by_path.items()} == {
        "first": "skipped",
        "needs_first": "skipped",  # a skipped step did not pass
        "low": "passed",
        "needs_low": "passed",
        "kid": "passed",  # the call holds no failure, so its on_fail: stop has none either
        "kid/x": "passed",
        "fixed": "failed",
        "never": None,
        "off_fixed": "failed",
        "off_other": "failed",
    }
    assert run_row.outcome == "failed"
    # the cleanup note says what each step's record says
    assert run_row.message == (
        "run stopped after `fixed` failed (on_fail: stop); "
        "cleanup step 'off_fixed' failed; cleanup step 'off_other' failed"
    )
