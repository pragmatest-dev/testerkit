"""A test path selects into calls: the call that holds a matching step runs, narrowed to it (Y160).

The call keeps its params and sweeps; the steps the path does not name are recorded not
selected, and what a selected step ``requires:`` (inside the call or on the call) runs too.
"""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.test_sequence_calls import outcomes, run_all
from tests.test_execution.test_sequence_run import write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    def test_ok(context, verify):
        verify("v_rail", 3.3)

    def test_at_temp(context, verify, temp=25):
        verify("v_rail", 3.3)
    """
)

OTHER = textwrap.dedent(
    """
    def test_other_ok(context, verify):
        verify("v_rail", 3.3)
    """
)

CALLEE = """
params: {temp: 25}
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - name: rail
    test: tests/test_rail.py::test_at_temp
    params: {temp: {param: temp}}
  - name: other
    test: tests/test_other.py::test_other_ok
  - name: later
    test: tests/test_other.py::test_other_ok
    requires: [rail]
"""


def _project(pytester: pytest.Pytester, call_requires: str = "") -> None:
    write_project(
        pytester,
        "steps:\n  - {name: top, test: tests/test_rail.py::test_ok}\n"
        f"  - {{name: sub, sequence: temp_points, params: {{temp: 40}}{call_requires}}}\n"
        "limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\n",
        test_src=TESTS,
    )
    (pytester.path / "sequences" / "temp_points.yaml").write_text(CALLEE)
    (pytester.path / "tests" / "test_other.py").write_text(OTHER)


def test_a_path_runs_the_call_narrowed_to_the_matching_step(pytester: pytest.Pytester) -> None:
    _project(pytester)
    result, _, rows, vectors = run_all(
        pytester, "--sequence", "buck", "tests/test_rail.py::test_at_temp", want=5
    )
    assert outcomes(rows) == {
        "top": "skipped",
        "sub": "passed",
        "sub/rail": "passed",
        "sub/other": "skipped",
        "sub/later": "skipped",
    }
    # The call's params reach the selected step.
    assert [v.inputs.get("temp") for v in vectors if v.step_path == "sub/rail"] == [40]
    result.assert_outcomes(passed=1, deselected=3)


def test_a_path_that_names_a_step_with_a_requirement_runs_the_requirement(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester)
    _, _, rows, _ = run_all(pytester, "--sequence", "buck", "tests/test_other.py", want=5)
    # `other` and `later` match; `later` requires `rail`, which runs too.
    assert outcomes(rows) == {
        "top": "skipped",
        "sub": "passed",
        "sub/rail": "passed",
        "sub/other": "passed",
        "sub/later": "passed",
    }


def test_a_path_into_a_call_runs_what_the_call_requires(pytester: pytest.Pytester) -> None:
    _project(pytester, ", requires: [top]")
    _, _, rows, _ = run_all(
        pytester, "--sequence", "buck", "tests/test_rail.py::test_at_temp", want=5
    )
    assert outcomes(rows)["top"] == "passed"
    assert outcomes(rows)["sub/rail"] == "passed"
    assert outcomes(rows)["sub/other"] == "skipped"


def test_a_path_matching_a_top_level_step_still_skips_the_call(pytester: pytest.Pytester) -> None:
    _project(pytester)
    _, _, rows, _ = run_all(pytester, "--sequence", "buck", "tests/test_rail.py::test_ok", want=5)
    assert outcomes(rows)["top"] == "passed"
    assert outcomes(rows)["sub/rail"] == "skipped"
