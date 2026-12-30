"""A check the test wrote that does not hold is a failed unit, ``pytest.fail`` and a missing
expected error included (Y388, Y396); TesterKit's and pytest's complaints are errored."""

from __future__ import annotations

import textwrap
import warnings

import pytest

from testerkit.data.models import Outcome
from testerkit.execution.verify import exception_outcome
from tests.test_execution.test_sequence_on_fail import outcomes, run_all_steps
from tests.test_execution.test_sequence_run import DEFAULTS, run_sequence, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import unittest

    import pytest

    def test_ok():
        pass

    def test_damaged():
        pytest.fail("board is damaged")

    def test_hangs():
        from pytest_timeout import expire

        expire()

    def test_nothing_raised():
        with pytest.raises(ValueError):
            pass

    def test_nothing_warned():
        with pytest.warns(UserWarning):
            pass

    def test_bad_pattern():
        with pytest.raises(ValueError, match="("):
            raise ValueError("no")

    class TestProtection(unittest.TestCase):
        @unittest.expectedFailure
        def test_fixed(self):
            pass

    @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
    def test_vectors(vectors):
        for vector in vectors:
            if vector["vin"] == 2:
                pytest.fail("board is damaged")

    @pytest.mark.testerkit_prompts(p={"message": "m", "prompt_type": "choice", "choices": ["a"]})
    @pytest.mark.testerkit_auto_answers(p="not a choice")
    def test_refused(prompt):
        prompt("p")
    """
)


def _write(pytester: pytest.Pytester, first: str) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - {first}
  - {{name: after, test: "tests/test_rail.py::test_ok"}}
""",
        test_src=TESTS,
    )


@pytest.mark.parametrize("test", ["test_damaged", "test_vectors"])
def test_pytest_fail_in_a_plain_test_is_failed(pytester: pytest.Pytester, test: str) -> None:
    _write(pytester, '{name: a, test: "tests/test_rail.py::test_ok"}')
    _, run, rows = run_sequence(pytester, f"tests/test_rail.py::{test}", want=1)
    assert outcomes(rows) == {test: "failed"}
    assert run.outcome == "failed"


def test_a_sequence_goes_on_after_pytest_fail(pytester: pytest.Pytester) -> None:
    _write(pytester, '{name: a, test: "tests/test_rail.py::test_damaged"}')
    _, run, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    assert outcomes(rows) == {"a": "failed", "after": "done"}
    assert run.outcome == "failed"


def test_on_fail_stop_ends_the_sequence_at_pytest_fail(pytester: pytest.Pytester) -> None:
    _write(pytester, '{name: a, test: "tests/test_rail.py::test_damaged", on_fail: stop}')
    _, run, rows = run_all_steps(pytester, "--sequence", "buck", want=2)
    assert outcomes(rows) == {"a": "failed", "after": None}
    assert run.outcome == "failed"


def test_a_pytest_timeout_is_errored_retried_and_ends_the_sequence(
    pytester: pytest.Pytester,
) -> None:
    _write(
        pytester,
        '{name: a, test: "tests/test_rail.py::test_hangs", retry: {max_retries: 1, when: errored}}',
    )
    # What pytest-timeout does when the time is up, without the dependency.
    (pytester.path / "tests" / "pytest_timeout.py").write_text(
        "import pytest\n\ndef expire():\n    pytest.fail('Timeout >1.0s')\n"
    )
    result, run, rows = run_all_steps(pytester, "--sequence", "buck", want=3)
    assert [(r.step_name, r.outcome) for r in rows] == [
        ("a", "errored"),
        ("a", "errored"),
        ("after", None),
    ]
    assert run.outcome == "errored"


def _nothing_raised() -> None:
    with pytest.raises(ValueError):
        pass


def _nothing_raised_by_the_call() -> None:
    pytest.raises(ValueError, int, "1")


def _nothing_warned() -> None:
    with pytest.warns(UserWarning):
        pass


def _nothing_warned_by_the_call() -> None:
    pytest.warns(UserWarning, int, "1")


def _another_warning() -> None:
    # pytest passes the other warning on when the block ends.
    with pytest.warns(DeprecationWarning), pytest.warns(UserWarning):
        warnings.warn("old", DeprecationWarning, stacklevel=1)


def _no_deprecation() -> None:
    with pytest.deprecated_call():
        pass


def _no_group() -> None:
    with pytest.RaisesGroup(ValueError):
        pass


def _another_group() -> None:
    with pytest.RaisesGroup(ValueError):
        raise ExceptionGroup("supply", [TypeError("no")])


_GROUPS = pytest.mark.skipif(not hasattr(pytest, "RaisesGroup"), reason="pytest 8.4 and later")


@pytest.mark.parametrize(
    "check",
    [
        _nothing_raised,
        _nothing_raised_by_the_call,
        _nothing_warned,
        _nothing_warned_by_the_call,
        _another_warning,
        _no_deprecation,
        pytest.param(_no_group, marks=_GROUPS),
        pytest.param(_another_group, marks=_GROUPS),
    ],
)
def test_a_missing_expected_error_or_warning_is_failed(check) -> None:
    # Fails when a pytest release moves the code that reports these.
    with pytest.raises(BaseException) as ended:
        check()
    assert exception_outcome(ended.value) is Outcome.FAILED


def test_a_pattern_that_is_no_pattern_is_errored() -> None:
    with pytest.raises(BaseException) as ended:
        with pytest.raises(ValueError, match="("):
            raise ValueError("no")
    assert exception_outcome(ended.value) is Outcome.ERRORED


@pytest.mark.parametrize(
    ("test", "name", "outcome"),
    [
        ("test_nothing_raised", "test_nothing_raised", "failed"),
        ("test_nothing_warned", "test_nothing_warned", "failed"),
        ("TestProtection::test_fixed", "test_fixed", "failed"),
        ("test_bad_pattern", "test_bad_pattern", "errored"),
    ],
)
def test_the_run_saves_a_missing_expected_error_as_failed(
    pytester: pytest.Pytester, test: str, name: str, outcome: str
) -> None:
    _write(pytester, '{name: a, test: "tests/test_rail.py::test_ok"}')
    _, run, rows = run_sequence(pytester, f"tests/test_rail.py::{test}", want=1)
    assert outcomes(rows)[name] == outcome
    assert run.outcome == outcome


@pytest.mark.parametrize(("on_fail", "after"), [("continue", "done"), ("stop", None)])
def test_a_missing_refusal_follows_on_fail(
    pytester: pytest.Pytester, on_fail: str, after: str | None
) -> None:
    _write(
        pytester,
        f'{{name: a, test: "tests/test_rail.py::test_nothing_raised", on_fail: {on_fail}}}',
    )
    _, run, rows = run_all_steps(pytester, "--sequence", "buck", want=2)
    assert outcomes(rows) == {"a": "failed", "after": after}
    assert run.outcome == "failed"


def test_testerkits_own_fail_stays_errored_and_ends_the_sequence(
    pytester: pytest.Pytester,
) -> None:
    _write(pytester, '{name: a, test: "tests/test_rail.py::test_refused"}')
    _, run, rows = run_all_steps(pytester, "--sequence", "buck", want=2)
    assert outcomes(rows) == {"a": "errored", "after": None}
    assert (rows[0].message or "").startswith("Failed: ")
    assert run.outcome == "errored"
