"""The run's plan: one entry per step, stored before its sweeps expand (L3c-2).

The plan event is bounded by the number of steps. A step's sweeps and the sweeps of the
groups it sits inside are stored as definitions; the planned passes (and, later, vectors)
are expanded from them when a record is built.
"""

from __future__ import annotations

import json
import textwrap
import time
import uuid
from typing import Any

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepRow, StepsQuery
from testerkit.data.events import StepsDiscovered
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import DEFAULTS, INI, write_project

pytest_plugins = ["pytester"]

SHOW_PLAN = textwrap.dedent(
    """
    import json

    from testerkit.execution._state import get_collected_items


    def pytest_collection_finish(session):
        plan = [item.model_dump(mode="json") for item in get_collected_items()]
        print("PLAN" + json.dumps(plan))
    """
)


def collect_plan(pytester: pytest.Pytester) -> list[dict[str, Any]]:
    """The plan a collection builds, one dict per entry."""
    (pytester.path / "conftest.py").write_text(SHOW_PLAN)
    result = run_pytest(pytester, "--collect-only", "-q", "-s", "--sequence", "buck")
    assert result.ret == 0, "\n".join(result.outlines)
    (line,) = [line for line in result.outlines if line.startswith("PLAN")]
    return json.loads(line.removeprefix("PLAN"))


def collect_plan_native(pytester: pytest.Pytester) -> list[dict[str, Any]]:
    (pytester.path / "conftest.py").write_text(SHOW_PLAN)
    result = run_pytest(pytester, "--collect-only", "-q", "-s")
    assert result.ret == 0, "\n".join(result.outlines)
    (line,) = [line for line in result.outlines if line.startswith("PLAN")]
    return json.loads(line.removeprefix("PLAN"))


def read_rows(serial: str, *, want: int) -> list[StepRow]:
    """Every step row of the run for *serial*, not-started ones included."""
    deadline = time.monotonic() + 30.0
    rows: list[StepRow] = []
    while time.monotonic() < deadline:
        with RunsQuery() as rq:
            runs = rq.list_recent(limit=1, uut_serial_number=serial)
        if runs and runs[0].run_id:
            with StepsQuery() as sq:
                rows = sq.list_for_run(runs[0].run_id, include_incomplete=True)
            if len(rows) >= want:
                return rows
        time.sleep(0.05)
    raise AssertionError(f"run for {serial} has {len(rows)} step rows, wanted {want}")


RAIL = textwrap.dedent(
    """
    def test_rail(context, verify, vin=5.0):
        verify("v_rail", 3.3)
    """
)

BAD = textwrap.dedent(
    """
    def test_rail(context, verify, vin=5.0):
        verify("v_rail", 9.9)

    def test_ok(context, verify, vin=5.0):
        verify("v_rail", 3.3)
    """
)


def test_a_thousand_point_sweep_is_one_plan_entry(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: {{linear: {{start: 0, stop: 999, step: 1}}}}
  - name: other
    test: tests/test_rail.py::test_rail
""",
        test_src=RAIL,
    )
    plan = collect_plan(pytester)
    assert [e["step_path"] for e in plan] == ["rail", "other"]
    rail, other = plan
    assert rail["vector_count_planned"] == 1000
    # The generator is kept as written, not expanded into 1000 values.
    assert rail["sweeps"] == [{"vin": {"linear": {"start": 0, "stop": 999, "step": 1}}}]
    assert other["vector_count_planned"] == 1
    assert other["sweeps"] == []
    # The entry is the step; it does not hold a vector.
    assert "vector_index" not in rail
    assert rail["step_type"] == "test"


def test_a_step_inside_a_thousand_pass_loop_is_one_plan_entry(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
params:
  vin: 5.0
sweeps:
  - vin: {{linear: {{start: 0, stop: 999, step: 1}}}}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    params: {{vin: {{param: vin}}}}
  - name: other
    test: tests/test_rail.py::test_rail
    params: {{vin: {{param: vin}}}}
""",
        test_src=RAIL,
    )
    plan = collect_plan(pytester)
    assert [e["step_path"] for e in plan] == ["rail", "other"]
    for entry in plan:
        assert entry["outer_sweeps"] == [{"vin": {"linear": {"start": 0, "stop": 999, "step": 1}}}]
        assert entry["vector_count_planned"] == 1
    assert len(json.dumps(plan)) < 2_000


def test_the_plan_event_holds_the_widened_items() -> None:
    items: list[dict[str, Any]] = [
        {
            "step_path": "rail",
            "step_type": "test",
            "sweeps": [{"vin": [3, 5]}, {"load": [1.5, 2.5]}],
            "outer_sweeps": [],
        }
    ]
    event = StepsDiscovered(session_id=uuid.uuid4(), run_id=uuid.uuid4(), items=items)
    assert StepsDiscovered.model_validate_json(event.model_dump_json()).items == items


def test_an_unrun_prompt_step_is_recorded_as_a_prompt(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: first
    test: tests/test_rail.py::test_rail
    on_fail: stop
  - name: ask
    prompt: Close the lid
  - name: last
    test: tests/test_rail.py::test_ok
""",
        test_src=BAD,
    )
    serial = uuid.uuid4().hex
    run_pytest(pytester, "--sequence", "buck", f"--uut-serial-number={serial}")
    rows = {r.step_name: r for r in read_rows(serial, want=3)}
    assert rows["ask"].outcome is None
    assert rows["ask"].step_type == "prompt"
    assert rows["last"].step_type == "test"


def test_each_planned_pass_of_an_unrun_step_has_its_own_row(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
params:
  vin: 5.0
sweeps:
  - vin: {{linear: {{start: 3, stop: 5, step: 1}}}}
steps:
  - name: first
    test: tests/test_rail.py::test_rail
    on_fail: stop
    params: {{vin: {{param: vin}}}}
  - name: last
    test: tests/test_rail.py::test_ok
    params: {{vin: {{param: vin}}}}
""",
        test_src=BAD,
    )
    serial = uuid.uuid4().hex
    run_pytest(pytester, "--sequence", "buck", f"--uut-serial-number={serial}")
    rows = [r for r in read_rows(serial, want=6) if r.step_type != "sequence"]
    passes = {(r.step_name, r.vector_outer_index) for r in rows if r.vector_index is None}
    assert passes == {
        ("first", 0),
        ("first", 1),
        ("first", 2),
        ("last", 0),
        ("last", 1),
        ("last", 2),
    }
    never = {(r.step_name, r.vector_outer_index) for r in rows if r.outcome is None}
    assert never == {("first", 1), ("first", 2), ("last", 0), ("last", 1), ("last", 2)}


def test_a_class_sweep_is_one_outer_definition_per_method(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    (pytester.path / "test_cls.py").write_text(
        textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_sweeps({"vin": [3, 4, 5]})
            class TestRail:
                def test_a(self, vin):
                    pass

                @pytest.mark.parametrize("load", [1, 2])
                def test_b(self, vin, load):
                    pass

            @pytest.mark.parametrize("n", [1, 2, 3, 4])
            def test_loose(n):
                pass
            """
        )
    )
    plan = {e["step_path"]: e for e in collect_plan_native(pytester)}
    assert set(plan) == {"TestRail/test_a", "TestRail/test_b", "test_loose"}
    assert plan["TestRail/test_a"]["outer_sweeps"] == [{"vin": [3, 4, 5]}]
    assert plan["TestRail/test_a"]["sweeps"] == []
    assert plan["TestRail/test_a"]["vector_count_planned"] == 1
    assert plan["TestRail/test_b"]["outer_sweeps"] == [{"vin": [3, 4, 5]}]
    assert plan["TestRail/test_b"]["sweeps"] == [{"load": [1, 2]}]
    assert plan["TestRail/test_b"]["vector_count_planned"] == 2
    assert plan["test_loose"]["outer_sweeps"] == []
    assert plan["test_loose"]["sweeps"] == [{"n": [1, 2, 3, 4]}]
    assert plan["test_loose"]["vector_count_planned"] == 4
    # One logical step has one target: the node id without its variant.
    assert plan["test_loose"]["step_target"] == "test_cls.py::test_loose"


def test_the_vectors_fixture_steps_sweeps_are_recorded(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    (pytester.path / "test_walk.py").write_text(
        textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_sweeps([{"vin": [3, 4]}, {"load": [1, 2, 3]}])
            def test_walk(vectors):
                for v in vectors:
                    pass
            """
        )
    )
    (entry,) = collect_plan_native(pytester)
    assert entry["sweeps"] == [{"vin": [3, 4]}, {"load": [1, 2, 3]}]
    assert entry["vector_count_planned"] == 6


PARAMS = textwrap.dedent(
    """
    import pytest


    @pytest.fixture(params=[5, 12, 5])
    def vin(request):
        return request.param


    @pytest.fixture(params=[99])
    def temp(request):
        return request.param


    @pytest.fixture(params=[object(), None, [1], {"a": 1}])
    def dut(request):
        return request.param


    @pytest.fixture(params=[1, True, 1, float("nan"), float("nan")])
    def mixed(request):
        return request.param


    @pytest.mark.testerkit_sweeps([{"temp": [25]}])
    class TestSwept:
        @pytest.mark.parametrize("vin", [3])
        def test_swept(self, temp, vin, dut):
            pass


    def test_values(vin, mixed):
        pass
    """
)


def test_the_plan_holds_each_simple_value_of_a_param_once(pytester: pytest.Pytester) -> None:
    """A swept name, around the step or its own, is no param, also when a fixture has it, and
    is in ``stdf_values`` only when a value of it doesn't count. A name with no value that
    counts stays, with an empty list."""
    pytester.makeini(INI)
    pytester.makepyfile(test_params=PARAMS)
    plan = {e["step_path"]: e["stdf_values"] for e in collect_plan_native(pytester)}
    assert plan["TestSwept/test_swept"] == {"dut": []}
    assert plan["test_values"]["vin"] == [5, 12]
    # One NaN, not two; this dump of the plan writes it as null.
    assert json.dumps(plan["test_values"]["mixed"]) == "[1, true, null]"
