"""``on_fail`` — ``continue`` (default) or ``stop``, at sequence or step level.

``stop`` acts after the step's retries are exhausted: the step finishes, its teardown runs,
and every step that has not started is skipped before any fixture (an autouse fixture in the
project's ``conftest.py`` logs to ``power.log``; a skipped step never appears there) and
still records a SKIPPED step row.
"""

from __future__ import annotations

import textwrap

import pytest

from testerkit.models.sequence import SequenceConfig
from tests.test_execution.test_sequence_run import DEFAULTS, run_sequence, write_project

pytest_plugins = ["pytester"]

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
    result, _, rows = run_sequence(pytester, "--sequence", "buck", "-rs", want=4)
    result.assert_outcomes(passed=1, failed=1, skipped=2)
    assert outcomes(rows) == {"a": "passed", "b": "failed", "c": "skipped", "d": "skipped"}
    # The failed step's teardown ran; the skipped steps ran no fixture at all.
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
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(failed=1, skipped=1)
    assert outcomes(rows) == {"a": "failed", "b": "skipped"}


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
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=3)
    result.assert_outcomes(failed=2, skipped=1)
    assert outcomes(rows) == {"a": "failed", "b": "failed", "c": "skipped"}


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
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=4)
    result.assert_outcomes(failed=1, skipped=1)
    assert "2 rerun" in "\n".join(result.outlines)
    assert [(r.step_name, r.outcome) for r in rows if r.step_name == "b"] == [("b", "skipped")]
    assert power_log(pytester).count("a") == 3
    assert "b" not in power_log(pytester)


def test_a_swept_step_finishes_all_its_vectors_before_stopping(pytester: pytest.Pytester) -> None:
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
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=1, failed=1, skipped=1)
    assert outcomes(rows) == {"a": "failed", "b": "skipped"}


def test_skipped_steps_are_rows_in_the_step_query(pytester: pytest.Pytester) -> None:
    write(
        pytester,
        """
  - {name: a, test: "tests/test_rail.py::test_bad", on_fail: stop}
  - {name: b, test: "tests/test_rail.py::test_ok"}
""",
    )
    _, run, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    assert [r.step_name for r in rows] == ["a", "b"]
    assert run.outcome == "failed"
    assert "b" not in power_log(pytester)
