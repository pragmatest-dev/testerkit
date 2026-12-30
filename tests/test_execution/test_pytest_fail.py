"""A test's own ``pytest.fail`` is a failed unit; TesterKit's own is errored."""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.test_sequence_on_fail import outcomes, run_all_steps
from tests.test_execution.test_sequence_run import DEFAULTS, run_sequence, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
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


@pytest.mark.parametrize("test", ["test_nothing_raised", "test_nothing_warned"])
def test_a_check_pytest_itself_fails_stays_errored(pytester: pytest.Pytester, test: str) -> None:
    _write(pytester, '{name: a, test: "tests/test_rail.py::test_ok"}')
    _, run, rows = run_sequence(pytester, f"tests/test_rail.py::{test}", want=1)
    assert outcomes(rows) == {test: "errored"}
    assert run.outcome == "errored"


def test_testerkits_own_fail_stays_errored_and_ends_the_sequence(
    pytester: pytest.Pytester,
) -> None:
    _write(pytester, '{name: a, test: "tests/test_rail.py::test_refused"}')
    _, run, rows = run_all_steps(pytester, "--sequence", "buck", want=2)
    assert outcomes(rows) == {"a": "errored", "after": None}
    assert (rows[0].message or "").startswith("Failed: ")
    assert run.outcome == "errored"
