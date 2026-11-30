"""Fixtures reach a sequence step the way they reach a test in the same module under pytest."""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.test_sequence_run import run_sequence, write_project

pytest_plugins = ["pytester"]

SEQUENCE = """
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
"""


def test_a_fixture_defined_in_the_test_module_reaches_its_step(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        SEQUENCE,
        test_src=textwrap.dedent(
            """
            import pytest

            @pytest.fixture
            def rail_voltage():
                return 3.3

            def test_rail(context, verify, rail_voltage):
                verify("v_rail", rail_voltage)
            """
        ),
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=1)
    assert [r.outcome for r in rows] == ["passed"]


def test_a_fixture_in_conftest_beside_the_test_module_reaches_its_step(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        SEQUENCE,
        test_src=textwrap.dedent(
            """
            def test_rail(context, verify, rail_voltage):
                verify("v_rail", rail_voltage)
            """
        ),
    )
    (pytester.path / "tests" / "conftest.py").write_text(
        textwrap.dedent(
            """
            import pytest

            @pytest.fixture
            def rail_voltage():
                return 3.3
            """
        )
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=1)
    assert [r.outcome for r in rows] == ["passed"]


def test_k_matches_the_step_name_not_the_test_file_or_its_folder(
    pytester: pytest.Pytester,
) -> None:
    """The module and folder nodes add no ``-k`` names: narrowing reads as before."""
    write_project(pytester, SEQUENCE)
    result = pytester.runpytest_subprocess("--sequence", "buck", "-k", "tests or test_rail", "-rs")
    result.assert_outcomes(skipped=1)
    result.stdout.fnmatch_lines(["*not selected (narrowed by -k tests or test_rail)*"])


def test_module_scope_fixture_is_shared_by_steps_of_one_module(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        """
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - {name: first, test: "tests/test_rail.py::test_rail"}
  - {name: second, test: "tests/test_rail.py::test_rail"}
""",
        test_src=textwrap.dedent(
            """
            import itertools
            import pytest

            COUNTER = itertools.count()

            @pytest.fixture(scope="module")
            def once():
                return next(COUNTER)

            def test_rail(context, verify, once):
                verify("v_rail", 3.3 + once)
            """
        ),
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=2)


def test_module_level_pytestmark_applies_to_the_step(pytester: pytest.Pytester) -> None:
    """A module's ``pytestmark`` reaches its steps, so ``-m`` selects by it (as for a test)."""
    write_project(
        pytester,
        SEQUENCE,
        test_src=textwrap.dedent(
            """
            import pytest

            pytestmark = pytest.mark.slow

            def test_rail(context, verify):
                verify("v_rail", 3.3)
            """
        ),
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", "-m", "slow", want=1)
    result.assert_outcomes(passed=1)
    assert [r.outcome for r in rows] == ["passed"]
