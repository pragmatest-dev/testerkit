"""Not-started, skipped and unrun-sweep records are derived from the plan (L3c-3).

Pytester subprocess runs write to the project data dir; each run is found again by a unique
``--uut-serial-number`` and read back through ``RunsQuery`` / ``StepsQuery``.
"""

from __future__ import annotations

import textwrap
import time
import uuid

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepRow, StepsQuery
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import DEFAULTS, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    def test_ok(context, verify, vin=5.0):
        verify("v_rail", 3.3)

    def test_bad(context, verify):
        verify("v_rail", 9.9)
    """
)


def run_all(
    pytester: pytest.Pytester, *args: str, want: int
) -> tuple[pytest.RunResult, list[StepRow], list[StepRow]]:
    """Run, then read the step rows and the vector rows, not-started ones included."""
    serial = uuid.uuid4().hex
    result = run_pytest(pytester, *args, "-v", f"--uut-serial-number={serial}")
    deadline = time.monotonic() + 30.0
    rows: list[StepRow] = []
    while time.monotonic() < deadline:
        with RunsQuery() as rq:
            runs = rq.list_recent(limit=1, uut_serial_number=serial)
        if runs and runs[0].run_id:
            with StepsQuery() as sq:
                rows = sq.list_for_run(runs[0].run_id, include_incomplete=True)
                vectors = sq.list_vectors_for_run(runs[0].run_id, include_incomplete=True)
            if len(rows) >= want:
                return result, rows, vectors
        time.sleep(0.05)
    raise AssertionError(f"run for {serial} has {len(rows)} step rows, wanted {want}")


STOPPED = f"""
{DEFAULTS}
steps:
  - {{name: wiring, test: "tests/test_rail.py::test_bad", on_fail: stop}}
  - name: swept
    test: tests/test_rail.py::test_ok
    sweeps:
      - vin: [3, 4, 5]
"""


def test_a_stopped_run_records_unrun_points_as_vector_placeholders(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, STOPPED, test_src=TESTS)
    _, rows, vectors = run_all(pytester, "--sequence", "buck", want=2)
    by_name = {r.step_name: r for r in rows}
    swept = by_name["swept"]
    assert swept.outcome is None
    assert swept.message == "not started: run stopped after `wiring` failed (on_fail: stop)"
    # One step row, three vector placeholders under it carrying the sweep values.
    assert len([r for r in rows if r.step_name == "swept"]) == 1
    points = sorted(
        (v for v in vectors if v.step_name == "swept"), key=lambda v: v.vector_index or 0
    )
    assert [v.vector_index for v in points] == [0, 1, 2]
    assert [v.outcome for v in points] == [None, None, None]
    assert [v.message for v in points] == [swept.message] * 3
    assert [v.inputs["vin"] for v in points] == [3, 4, 5]


def test_a_partly_run_sweep_gets_placeholders_for_the_points_that_never_ran(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: swept
    test: tests/test_rail.py::test_flip
    sweeps:
      - vin: [3, 4, 5]
""",
        test_src=TESTS
        + textwrap.dedent(
            """
            def test_flip(context, verify, vin=5.0):
                verify("v_rail", 9.9 if vin == 4 else 3.3)
            """
        ),
    )
    # ``-x`` ends the session at the first failure, before the last point runs.
    _, _, vectors = run_all(pytester, "--sequence", "buck", "-x", want=1)
    by_index = {v.vector_index: v for v in vectors}
    assert by_index[0].outcome == "passed"
    assert by_index[1].outcome == "failed"
    assert by_index[2].outcome is None
    assert by_index[2].inputs["vin"] == 5
    assert (by_index[2].message or "").startswith("not started: ")


def test_a_narrowed_away_step_is_skipped_from_the_plan_without_running(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - {{name: rail_a, test: "tests/test_rail.py::test_ok"}}
  - {{name: rail_b, test: "tests/test_rail.py::test_ok"}}
""",
        test_src=TESTS,
    )
    result, rows, _ = run_all(pytester, "--sequence", "buck", "-k", "rail_a", want=2)
    # The narrowed-away step is deselected, not run through pytest.
    result.assert_outcomes(passed=1, deselected=1)
    by_name = {r.step_name: r for r in rows}
    assert by_name["rail_a"].outcome == "passed"
    assert by_name["rail_b"].outcome == "skipped"
    assert by_name["rail_b"].message == "not selected (narrowed by -k rail_a)"
    assert by_name["rail_b"].started_at is None


def test_an_unrun_call_gets_a_group_record_with_its_children(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - {{name: wiring, test: "tests/test_rail.py::test_bad", on_fail: stop}}
  - name: sub
    sequence: callee
""",
        test_src=TESTS,
    )
    (pytester.path / "sequences" / "callee.yaml").write_text(
        "steps:\n  - {name: leaf, test: 'tests/test_rail.py::test_ok'}\n"
    )
    _, rows, _ = run_all(pytester, "--sequence", "buck", want=3)
    by_path = {r.step_path: r for r in rows}
    group = by_path["sub"]
    assert group.step_type == "sequence"
    assert group.step_target == "callee"
    assert group.outcome is None
    assert group.message == "not started: run stopped after `wiring` failed (on_fail: stop)"
    assert by_path["sub/leaf"].outcome is None
    assert by_path["sub/leaf"].message == group.message


def test_a_swept_test_failing_a_bare_assert_fails_its_vectors(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: swept
    test: tests/test_rail.py::test_bare
    sweeps:
      - vin: [3, 4]
""",
        test_src=textwrap.dedent(
            """
            def test_bare(context, verify, vin=5.0):
                verify("v_rail", 3.3)
                assert vin != 4
            """
        ),
    )
    _, _, vectors = run_all(pytester, "--sequence", "buck", want=1)
    by_index = {v.vector_index: v for v in vectors}
    assert by_index[0].outcome == "passed"
    assert by_index[1].outcome == "failed"


def test_step_index_is_the_plan_position_for_every_row(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - {{name: rail_a, test: "tests/test_rail.py::test_ok"}}
  - {{name: rail_b, test: "tests/test_rail.py::test_ok"}}
  - {{name: rail_c, test: "tests/test_rail.py::test_ok"}}
""",
        test_src=TESTS,
    )
    _, rows, _ = run_all(pytester, "--sequence", "buck", "-k", "rail_b", want=3)
    # The executed step and the skipped ones each take their own position in the plan.
    assert {r.step_name: r.step_index for r in rows} == {"rail_a": 0, "rail_b": 1, "rail_c": 2}
    assert [r.step_name for r in rows] == ["rail_a", "rail_b", "rail_c"]


def test_step_index_is_unique_across_classes_and_module_functions(
    pytester: pytest.Pytester,
) -> None:
    pytester.makepyfile(
        test_mix="""
        def test_top(): ...

        class TestGroup:
            def test_inner_a(self): ...
            def test_inner_b(self): ...
        """
    )
    pytester.makeini("[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n")
    _, rows, _ = run_all(pytester, want=4)
    indexes = [r.step_index for r in rows]
    assert len(indexes) == len(set(indexes)), indexes
