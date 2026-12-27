"""Fixtures reach a sequence step the way they reach a test in the same module under pytest."""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.inner_run import run_pytest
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
    # The test's own name is a ``-k`` name (#157); its file and folder are not.
    result = run_pytest(pytester, "--sequence", "buck", "-k", "tests or test_rail.py")
    result.assert_outcomes(deselected=1)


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


CHAIN_TEST = textwrap.dedent(
    """
    def test_a(context, verify, rail_voltage):
        verify("v_rail", rail_voltage)
    """
)
CONFTEST = textwrap.dedent(
    """
    import pytest

    @pytest.fixture
    def rail_voltage():
        return 3.3
    """
)


def test_a_conftest_in_any_folder_reaches_its_step(pytester: pytest.Pytester) -> None:
    """A folder not named ``test*`` and a nested one both load their ``conftest.py``."""
    write_project(
        pytester,
        """
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - {name: top, test: "checks/test_a.py::test_a"}
  - {name: nested, test: "tests/sub/test_b.py::test_a"}
""",
    )
    for folder, module in (("checks", "test_a"), ("tests/sub", "test_b")):
        (pytester.path / folder).mkdir(parents=True, exist_ok=True)
        (pytester.path / folder / "conftest.py").write_text(CONFTEST)
        (pytester.path / folder / f"{module}.py").write_text(CHAIN_TEST)
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=2)
    assert [r.outcome for r in rows] == ["passed", "passed"]


def test_a_dotted_reference_gets_its_conftest_and_module_fixtures(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        """
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - {name: dotted, test: "checks.test_a::test_a"}
""",
    )
    pytester.makeini(
        "[pytest]\nasyncio_default_fixture_loop_scope = function\n"
        "addopts = -p no:testerkit -p testerkit.pytest_plugin\npythonpath = .\n"
    )
    (pytester.path / "checks").mkdir()
    (pytester.path / "checks" / "__init__.py").write_text("")
    (pytester.path / "checks" / "conftest.py").write_text(CONFTEST)
    (pytester.path / "checks" / "test_a.py").write_text(CHAIN_TEST)
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=1)
    assert [r.outcome for r in rows] == ["passed"]


def test_an_argument_with_no_value_is_a_load_error_before_any_step_runs(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        """
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - {name: fine, test: "tests/test_rail.py::test_rail"}
  - {name: bad, test: "tests/test_rail.py::test_needs"}
""",
        test_src=textwrap.dedent(
            """
            def test_rail(context, verify):
                verify("v_rail", 3.3)

            def test_needs(context, verify, vin):
                verify("v_rail", 3.3)
            """
        ),
    )
    result = run_pytest(pytester, "--sequence", "buck")
    out = "\n".join(result.outlines + result.errlines)
    assert result.ret != 0
    assert "1 passed" not in out
    assert "sequences/buck.yaml" in out
    assert "step 'bad': argument `vin`" in out
    assert "is not a fixture and gets no value" in out


def test_a_class_method_is_a_step_with_the_class_fixtures_and_markers(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        """
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - {name: idle, test: "tests/test_rail.py::TestIdle::test_idle"}
""",
        test_src=textwrap.dedent(
            """
            import pytest

            @pytest.mark.slow
            class TestIdle:
                @pytest.fixture
                def level(self):
                    return 3.3

                def setup_method(self):
                    self.base = 3.0

                def test_idle(self, context, verify, level):
                    verify("v_rail", level + (self.base - 3.0))
            """
        ),
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", "-m", "slow", want=1)
    result.assert_outcomes(passed=1)
    assert [(r.step_name, r.step_path, r.outcome) for r in rows] == [("idle", "idle", "passed")]


def test_a_class_pytestmark_that_is_one_marker_is_read_like_pytest_does(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        """
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - {name: idle, test: "tests/test_rail.py::TestIdle::test_idle"}
""",
        test_src=textwrap.dedent(
            """
            import pytest

            class TestIdle:
                pytestmark = pytest.mark.slow

                def test_idle(self, context, verify):
                    verify("v_rail", 3.3)
            """
        ),
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", "-m", "slow", want=1)
    result.assert_outcomes(passed=1)
    assert [(r.step_name, r.outcome) for r in rows] == [("idle", "passed")]
