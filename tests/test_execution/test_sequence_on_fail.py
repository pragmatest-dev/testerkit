"""``on_fail`` — ``continue`` (default) or ``stop``, at sequence or step level.

``stop`` acts after the step's retries are exhausted: the step finishes, its teardown runs,
and every step that has not started is recorded not-started (no outcome), as an aborted run
records them. No fixture runs for them (an autouse fixture in the project's ``conftest.py``
logs to ``power.log``; an unstarted step never appears there).
"""

from __future__ import annotations

import textwrap
import time
import uuid

import pytest

from testerkit.analysis.runs_query import RunRow, RunsQuery
from testerkit.analysis.steps_query import StepRow, StepsQuery
from testerkit.models.sequence import SequenceConfig
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import DEFAULTS, run_sequence, write_project

pytest_plugins = ["pytester"]


def run_all_steps(
    pytester: pytest.Pytester, *args: str, want: int
) -> tuple[pytest.RunResult, RunRow, list[StepRow]]:
    """Run, then read every step row, including the not-started ones (no end time)."""
    serial = uuid.uuid4().hex
    result = run_pytest(pytester, *args, "-v", f"--uut-serial-number={serial}")
    return result, *read_rows(serial, want=want)


def read_rows(serial: str, *, want: int) -> tuple[RunRow, list[StepRow]]:
    """The run for *serial* and every step row of it, once it has *want* of them."""
    deadline = time.monotonic() + 30.0
    rows: list[StepRow] = []
    while time.monotonic() < deadline:
        with RunsQuery() as rq:
            runs = rq.list_recent(limit=1, uut_serial_number=serial)
        if runs and runs[0].run_id:
            with StepsQuery() as sq:
                rows = sq.list_for_run(runs[0].run_id, include_incomplete=True)
            if len(rows) >= want:
                return runs[0], rows
        time.sleep(0.05)
    raise AssertionError(f"run for {serial} has {len(rows)} step rows, wanted {want}")


CONFTEST = textwrap.dedent(
    """
    import pytest

    @pytest.fixture(autouse=True)
    def power_on(request):
        with open("power.log", "a") as log:
            log.write(request.node.name + "\\n")
        yield
        with open("power.log", "a") as log:
            log.write("off:" + request.node.name + "\\n")
    """
)

TESTS = textwrap.dedent(
    """
    import pathlib

    def test_ok(context, verify):
        verify("v_rail", 3.3)

    def test_bad(context, verify):
        verify("v_rail", 9.9)

    def test_flaky(context, verify):
        mark = pathlib.Path("seen_flaky")
        first = not mark.exists()
        mark.write_text("x")
        verify("v_rail", 9.9 if first else 3.3)

    def test_vec(context, verify, vin=5.0):
        verify("v_rail", 9.9 if vin == 3 else 3.3)
    """
)


def write(pytester: pytest.Pytester, steps: str, *, top: str = "") -> None:
    write_project(pytester, f"{DEFAULTS}{top}\nsteps:\n{steps}", test_src=TESTS)
    (pytester.path / "conftest.py").write_text(CONFTEST)


def power_log(pytester: pytest.Pytester) -> list[str]:
    log = pytester.path / "power.log"
    return log.read_text().split() if log.exists() else []


def outcomes(rows) -> dict[str, str | None]:
    return {r.step_name: r.outcome for r in rows}


def test_the_model_accepts_only_continue_or_stop() -> None:
    assert SequenceConfig.model_validate({"id": "s", "on_fail": "stop"}).on_fail == "stop"
    with pytest.raises(ValueError):
        SequenceConfig.model_validate({"id": "s", "on_fail": "halt"})


def test_continue_is_the_default(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_bad"}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=1, failed=1)
    assert outcomes(rows) == {"a": "failed", "b": "passed"}


def test_a_failed_step_with_stop_skips_the_steps_that_have_not_started(
    pytester: pytest.Pytester,
) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_ok"}
  - {name: b, test: "tests/test_rail.py::test_bad", on_fail: stop}
  - {name: c, test: "tests/test_rail.py::test_ok"}
  - {name: d, test: "tests/test_rail.py::test_ok"}
""",
    )
    result, _, rows = run_all_steps(pytester, "--sequence", "buck", want=4)
    result.assert_outcomes(passed=1, failed=1, skipped=2)
    # The steps after the stop are recorded not-started (no outcome), as an aborted run does.
    assert outcomes(rows) == {"a": "passed", "b": "failed", "c": None, "d": None}
    # The failed step's teardown ran; the unstarted steps ran no fixture at all.
    assert power_log(pytester) == ["a", "off:a", "b", "off:b"]
    result.stdout.fnmatch_lines(["*step 'b' failed and its `on_fail` is `stop`*"])


def test_stop_at_the_sequence_level_applies_to_every_step(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_bad"}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
        top="\non_fail: stop",
    )
    result, _, rows = run_all_steps(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(failed=1, skipped=1)
    assert outcomes(rows) == {"a": "failed", "b": None}


def test_a_step_can_override_the_sequence_stop_with_continue(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_bad", on_fail: continue}
  - {name: b, test: "tests/test_rail.py::test_bad"}
  - {name: c, test: "tests/test_rail.py::test_ok"}
""",
        top="\non_fail: stop",
    )
    result, _, rows = run_all_steps(pytester, "--sequence", "buck", want=3)
    result.assert_outcomes(failed=2, skipped=1)
    assert outcomes(rows) == {"a": "failed", "b": "failed", "c": None}


def test_a_passing_step_with_stop_does_not_stop(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_ok", on_fail: stop}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=2)
    assert outcomes(rows) == {"a": "passed", "b": "passed"}


def test_stop_waits_for_the_retries(pytester: pytest.Pytester) -> None:
    """A step that fails and then passes on its retry does not stop the sequence."""
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_flaky
    on_fail: stop
    retry: {max_retries: 1}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=2)
    assert "2 passed, 1 rerun" in "\n".join(result.outlines)
    assert outcomes(rows) == {"a": "passed", "b": "passed"}


def test_stop_acts_after_the_last_retry(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_bad
    on_fail: stop
    retry: {max_retries: 2}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    result, _, rows = run_all_steps(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(failed=1, skipped=1)
    assert "2 rerun" in "\n".join(result.outlines)
    assert [(r.step_name, r.outcome) for r in rows if r.step_name == "b"] == [("b", None)]
    assert power_log(pytester).count("a") == 3
    assert "b" not in power_log(pytester)


def test_a_swept_step_stops_at_its_first_failing_vector(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - name: a
    test: tests/test_rail.py::test_vec
    on_fail: stop
    sweeps:
      - vin: [3, 5]
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    result, run, rows = run_all_steps(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(failed=1, skipped=2)
    assert outcomes(rows) == {"a": "failed", "b": None}
    with StepsQuery() as sq:
        vectors = sq.list_vectors_for_run(str(run.run_id), include_incomplete=True)
    a_vectors = sorted(
        (v for v in vectors if v.step_name == "a"), key=lambda v: v.vector_index or 0
    )
    assert [v.outcome for v in a_vectors] == ["failed", None]
    assert a_vectors[1].message == "not started: run stopped after `a` failed (on_fail: stop)"


def test_not_started_steps_are_rows_in_the_step_query(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_bad", on_fail: stop}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, run, rows = run_all_steps(pytester, "--sequence", "buck", want=2)
    assert [r.step_name for r in rows] == ["a", "b"]
    assert run.outcome == "failed"
    assert "b" not in power_log(pytester)
