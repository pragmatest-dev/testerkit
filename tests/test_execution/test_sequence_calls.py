"""Sub-sequences (``sequence:`` steps) and ``{output: step}`` params.

A call step runs another sequence's steps inside a group row (``step_type = "sequence"``,
``step_target`` = the called sequence id); the called steps record as ``<call>/<step>``. Tier
order for a step of the callee: the callee's sequence default < the calling step < the step;
the caller's own sequence-level defaults do not flow in. ``{output: name}`` takes an earlier
prompt step's answer and implies ``requires:``.
"""

from __future__ import annotations

import textwrap
import time
import uuid

import pytest
from click.testing import CliRunner

from testerkit.analysis.runs_query import RunRow, RunsQuery
from testerkit.analysis.steps_query import StepRow, StepsQuery
from testerkit.cli.validate import validate
from tests.test_execution.test_sequence_run import DEFAULTS, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    def test_at_temp(context, verify, temp=25):
        verify("v_rail", 3.3)

    def test_ok(context, verify):
        verify("v_rail", 3.3)

    def test_bad(context, verify):
        verify("v_rail", 9.9)
    """
)

LIMIT = "limits:\n  v_rail: {low: 3.2, high: 3.4, unit: V}\n"

TEMP_POINTS = f"""
params: {{temp: 25}}
{LIMIT}
steps:
  - name: rail
    test: tests/test_rail.py::test_at_temp
    params: {{temp: {{param: temp}}}}
"""

BUCK = """
steps:
  - {name: lid, prompt: "Close the lid"}
  - name: chamber_actual
    prompt: {message: Chamber reading, prompt_type: number, unit: degC, limit: {low: 24, high: 26}}
    auto_answer: 25
  - name: rail
    test: tests/test_rail.py::test_at_temp
    params: {temp: {output: chamber_actual}}
    limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}
  - name: temp_points
    sequence: temp_points
    sweeps:
      - temp: [-10, 25, 70]
"""


def write(pytester: pytest.Pytester, buck: str, callee: str = TEMP_POINTS) -> None:
    write_project(pytester, buck, test_src=TESTS)
    (pytester.path / "sequences" / "temp_points.yaml").write_text(callee)


def run_all(
    pytester: pytest.Pytester, *args: str, want: int
) -> tuple[pytest.RunResult, RunRow, list[StepRow], list[StepRow]]:
    """Run, then read the step rows (not-started included) and the vector rows."""
    serial = uuid.uuid4().hex
    result = pytester.runpytest_subprocess(*args, "-v", f"--uut-serial={serial}")
    deadline = time.monotonic() + 30.0
    rows: list[StepRow] = []
    while time.monotonic() < deadline:
        with RunsQuery() as rq:
            runs = [r for r in rq.list_recent(limit=100) if r.uut_serial_number == serial]
        if runs and runs[0].run_id:
            with StepsQuery() as sq:
                rows = sq.list_for_run(runs[0].run_id, include_incomplete=True)
                vectors = sq.list_vectors_for_run(runs[0].run_id, include_incomplete=True)
            if len(rows) >= want:
                return result, runs[0], rows, vectors
        time.sleep(0.3)
    raise AssertionError(f"run for {serial} has {len(rows)} step rows, wanted {want}")


class TestTheCallRuns:
    def test_the_buck_and_temp_points_pair_runs_with_a_group_row(
        self, pytester: pytest.Pytester
    ) -> None:
        write(pytester, BUCK)
        result, run, rows, vectors = run_all(pytester, "--sequence", "buck", want=5)
        result.assert_outcomes(passed=6)
        by_path = {r.step_path: r for r in rows}
        assert set(by_path) == {
            "lid",
            "chamber_actual",
            "rail",
            "temp_points",
            "temp_points/rail",
        }
        # The called step has one row per value of the call's sweep (its outer vector).
        assert [r.step_path for r in rows].count("temp_points/rail") == 3
        group = by_path["temp_points"]
        assert (group.step_type, group.step_target) == ("sequence", "temp_points")
        assert group.outcome == "passed"
        inner = by_path["temp_points/rail"]
        assert (inner.step_name, inner.step_type) == ("rail", "test")
        assert inner.step_target == "tests/test_rail.py::test_at_temp"
        assert run.outcome == "passed"
        # Field by field as before/after 4.2: a prompt step's row, the call's group row, and
        # the inner steps, one per outer vector under the unique key
        # (step_path, step_retry, vector_outer_index).
        lid = by_path["lid"]
        assert (lid.step_name, lid.step_type, lid.step_target) == ("lid", "prompt", "Close the lid")
        assert (group.step_name, group.step_path) == ("temp_points", "temp_points")
        assert group.vector_outer_index is None
        inner_rows = [r for r in rows if r.step_path == "temp_points/rail"]
        assert sorted(r.vector_outer_index or 0 for r in inner_rows) == [0, 1, 2]
        assert len({(r.step_path, r.step_retry, r.vector_outer_index) for r in inner_rows}) == 3
        # One vector row of the group per value of the call's sweep, each recording the param.
        temps = [v.inputs.get("temp") for v in vectors if v.step_path == "temp_points"]
        assert temps == [-10, 25, 70]

    def test_output_hands_a_prompt_answer_to_a_test_step(self, pytester: pytest.Pytester) -> None:
        write(pytester, BUCK)
        _, _, _, vectors = run_all(pytester, "--sequence", "buck", want=5)
        top = [v for v in vectors if v.step_path == "rail"]
        assert [v.inputs.get("temp") for v in top] == [25.0]

    def test_the_call_sets_a_callee_param_by_its_params(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "steps:\n  - {name: temp_points, sequence: temp_points, params: {temp: 40}}\n",
        )
        _, _, _, vectors = run_all(pytester, "--sequence", "buck", want=2)
        inner = [v for v in vectors if v.step_path == "temp_points/rail"]
        assert [v.inputs.get("temp") for v in inner] == [40]


class TestTierOrder:
    def test_the_calling_step_beats_the_callees_default(self, pytester: pytest.Pytester) -> None:
        callee = (
            "params: {temp: 25}\nlimits:\n  v_rail: {low: 0, high: 1, unit: V}\n"
            "steps:\n  - {name: rail, test: tests/test_rail.py::test_ok}\n"
        )
        write(
            pytester,
            "steps:\n  - name: temp_points\n    sequence: temp_points\n"
            "    limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\n",
            callee,
        )
        result, _, _, _ = run_all(pytester, "--sequence", "buck", want=2)
        result.assert_outcomes(passed=1)

    def test_the_step_beats_the_calling_step(self, pytester: pytest.Pytester) -> None:
        callee = (
            "params: {temp: 25}\nsteps:\n"
            "  - name: rail\n    test: tests/test_rail.py::test_ok\n"
            "    limits: {v_rail: {low: 0, high: 1, unit: V}}\n"
        )
        write(
            pytester,
            "steps:\n  - name: temp_points\n    sequence: temp_points\n"
            "    limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\n",
            callee,
        )
        result, _, _, _ = run_all(pytester, "--sequence", "buck", want=2)
        result.assert_outcomes(failed=1)

    def test_the_callers_sequence_defaults_do_not_flow_into_the_callee(
        self, pytester: pytest.Pytester
    ) -> None:
        callee = "params: {temp: 25}\nsteps:\n  - {name: rail, test: tests/test_rail.py::test_ok}\n"
        write(
            pytester,
            f"{DEFAULTS}\nsteps:\n  - {{name: temp_points, sequence: temp_points}}\n",
            callee,
        )
        result, _, _, _ = run_all(pytester, "--sequence", "buck", want=2)
        # No limit reaches the callee's step, so its verify has nothing to judge against.
        result.assert_outcomes(failed=1)


class TestRequires:
    def test_a_group_can_be_required_whole(self, pytester: pytest.Pytester) -> None:
        callee = (
            "params: {temp: 25}\nlimits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\nsteps:\n"
            "  - {name: bad, test: tests/test_rail.py::test_bad}\n"
            "  - {name: fine, test: tests/test_rail.py::test_ok}\n"
        )
        write(
            pytester,
            "steps:\n  - {name: temp_points, sequence: temp_points}\n"
            "  - {name: after, test: tests/test_rail.py::test_ok, requires: [temp_points]}\n",
            callee,
        )
        result, _, _, _ = run_all(pytester, "--sequence", "buck", want=3)
        assert "after" in "\n".join(result.outlines)
        result.assert_outcomes(failed=1, passed=1, skipped=1)

    def test_a_steps_requires_never_reaches_into_a_group(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "steps:\n  - {name: temp_points, sequence: temp_points}\n"
            "  - {name: after, test: tests/test_rail.py::test_ok, requires: [rail]}\n",
        )
        result = pytester.runpytest_subprocess("--sequence", "buck")
        assert "requires 'rail', which is not a step" in "\n".join(
            [*result.stdout.lines, *result.stderr.lines]
        )


class TestLoadErrors:
    def _error(self, pytester: pytest.Pytester, *args: str) -> str:
        result = pytester.runpytest_subprocess(*args)
        return "\n".join([*result.stdout.lines, *result.stderr.lines])

    def test_a_sequence_that_calls_itself_names_the_chain(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "steps:\n  - {name: again, sequence: buck}\n",
        )
        assert "buck -> buck" in self._error(pytester, "--sequence", "buck")

    def test_a_cycle_through_others_names_the_chain(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "steps:\n  - {name: down, sequence: temp_points}\n",
            "params: {temp: 25}\nsteps:\n  - {name: back, sequence: buck}\n",
        )
        assert "buck -> temp_points -> buck" in self._error(pytester, "--sequence", "buck")

    def test_a_param_the_callee_does_not_declare_is_an_error(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            "steps:\n  - {name: temp_points, sequence: temp_points, params: {volts: 3}}\n",
        )
        message = self._error(pytester, "--sequence", "buck")
        assert "`volts`" in message and "use one of its params: temp" in message

    def test_a_sweep_key_the_callee_does_not_declare_is_an_error(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            "steps:\n  - name: temp_points\n    sequence: temp_points\n"
            "    sweeps:\n      - volts: [1, 2]\n",
        )
        assert "`volts`" in self._error(pytester, "--sequence", "buck")

    def test_an_unknown_sequence_is_an_error(self, pytester: pytest.Pytester) -> None:
        write(pytester, "steps:\n  - {name: nope, sequence: nowhere}\n")
        assert "calls sequence 'nowhere'" in self._error(pytester, "--sequence", "buck")

    def test_output_naming_a_step_that_is_not_a_prompt_is_an_error(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            "steps:\n  - {name: first, test: tests/test_rail.py::test_ok}\n"
            "  - name: second\n    test: tests/test_rail.py::test_at_temp\n"
            "    params: {temp: {output: first}}\n",
        )
        assert "not a prompt step" in self._error(pytester, "--sequence", "buck")

    def test_output_naming_a_prompt_with_its_own_sweeps_is_an_error(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            "steps:\n  - name: ask\n    prompt: {message: Read, prompt_type: number}\n"
            "    sweeps:\n      - vin: [1, 2]\n    auto_answer: 1\n"
            "  - name: second\n    test: tests/test_rail.py::test_at_temp\n"
            "    params: {temp: {output: ask}}\n",
        )
        assert "has its own `sweeps:`" in self._error(pytester, "--sequence", "buck")

    def test_output_implies_requires(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "steps:\n  - name: second\n    test: tests/test_rail.py::test_at_temp\n"
            "    params: {temp: {output: ask}}\n"
            "  - name: ask\n    prompt: {message: Read, prompt_type: number}\n    auto_answer: 1\n",
        )
        assert "comes later in the sequence" in self._error(pytester, "--sequence", "buck")


def test_validate_checks_a_call(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    write(pytester, BUCK)
    monkeypatch.chdir(pytester.path)
    ok = CliRunner().invoke(validate, ["sequences/buck.yaml"]).output
    assert "sequences/buck.yaml OK" in ok
    (pytester.path / "sequences" / "buck.yaml").write_text(
        "steps:\n  - {name: a, sequence: buck}\n"
    )
    bad = CliRunner().invoke(validate, ["sequences/buck.yaml"]).output
    assert "buck -> buck" in bad


STOPPING = (
    "params: {temp: 25}\n" + LIMIT + "steps:\n"
    "  - {name: a, test: tests/test_rail.py::test_bad, on_fail: stop}\n"
    "  - {name: b, test: tests/test_rail.py::test_ok}\n"
)


def outcomes(rows: list[StepRow]) -> dict[str, str | None]:
    return {str(r.step_path): r.outcome for r in rows}


class TestStopInsideACall:
    """``stop`` inside a call ends the run unless the calling step says ``on_fail: continue``."""

    def test_it_ends_the_run_by_default(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "steps:\n  - {name: temp_points, sequence: temp_points}\n"
            "  - {name: after, test: tests/test_rail.py::test_ok}\n"
            "limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\n",
            STOPPING,
        )
        result, run, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows) == {
            "temp_points": "failed",
            "temp_points/a": "failed",
            "temp_points/b": None,
            "after": None,
        }
        assert run.outcome == "failed"

    def test_continue_ends_only_the_call(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\n"
            "steps:\n  - {name: temp_points, sequence: temp_points, on_fail: continue}\n"
            "  - {name: after, test: tests/test_rail.py::test_ok}\n",
            STOPPING,
        )
        result, run, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows) == {
            "temp_points": "failed",
            "temp_points/a": "failed",
            "temp_points/b": None,
            "after": "passed",
        }
        result.assert_outcomes(passed=1, failed=1)

    def test_continue_ends_every_remaining_row_of_the_call(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\n"
            "steps:\n  - name: temp_points\n    sequence: temp_points\n    on_fail: continue\n"
            "    sweeps:\n      - temp: [1, 2]\n"
            "  - {name: after, test: tests/test_rail.py::test_ok}\n",
            STOPPING,
        )
        result, _, rows, _ = run_all(pytester, "--sequence", "buck", want=3)
        result.assert_outcomes(passed=1, failed=1)
        assert outcomes(rows)["after"] == "passed"
        # The second row of the call never started: its step is recorded not-started.
        assert [r.outcome for r in rows if r.step_path == "temp_points/a"] == ["failed", None]


FAILING = (
    "params: {temp: 25}\n" + LIMIT + "steps:\n"
    "  - {name: a, test: tests/test_rail.py::test_bad}\n"
    "  - {name: b, test: tests/test_rail.py::test_ok}\n"
)


class TestOnFailOfACall:
    """A calling step's ``on_fail``: ``propagate`` (the default), ``continue`` or ``stop``."""

    @staticmethod
    def _caller(on_fail: str | None, *, sweeps: bool = False) -> str:
        step = "  - name: temp_points\n    sequence: temp_points\n"
        if on_fail:
            step += f"    on_fail: {on_fail}\n"
        if sweeps:
            step += "    sweeps:\n      - temp: [1, 2]\n"
        return (
            "limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\nsteps:\n"
            + step
            + "  - {name: after, test: tests/test_rail.py::test_ok}\n"
        )

    def test_only_a_calling_step_takes_propagate(self) -> None:
        from testerkit.models.sequence import CallStep, PromptStep, SequenceStep

        assert CallStep.model_validate({"name": "c", "sequence": "x"}).on_fail is None
        assert (
            CallStep.model_validate({"name": "c", "sequence": "x", "on_fail": "propagate"}).on_fail
            == "propagate"
        )
        with pytest.raises(ValueError):
            SequenceStep.model_validate({"name": "s", "test": "t.py::t", "on_fail": "propagate"})
        with pytest.raises(ValueError):
            PromptStep.model_validate({"name": "p", "prompt": "ok", "on_fail": "propagate"})

    @pytest.mark.parametrize("on_fail", [None, "propagate"])
    def test_propagate_passes_a_stop_up_to_the_run(
        self, pytester: pytest.Pytester, on_fail: str | None
    ) -> None:
        write(pytester, self._caller(on_fail), STOPPING)
        _, run, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows)["after"] is None
        assert outcomes(rows)["temp_points/b"] is None
        assert run.outcome == "failed"

    def test_propagate_passes_a_stop_through_every_row_of_a_swept_call(
        self, pytester: pytest.Pytester
    ) -> None:
        write(pytester, self._caller("propagate", sweeps=True), STOPPING)
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=3)
        assert outcomes(rows)["after"] is None
        assert [r.outcome for r in rows if r.step_path == "temp_points/a"] == ["failed", None]

    def test_continue_contains_a_stop(self, pytester: pytest.Pytester) -> None:
        write(pytester, self._caller("continue"), STOPPING)
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows)["after"] == "passed"

    def test_continue_ends_a_swept_call_but_not_the_caller(self, pytester: pytest.Pytester) -> None:
        write(pytester, self._caller("continue", sweeps=True), STOPPING)
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=3)
        assert outcomes(rows)["after"] == "passed"
        assert [r.outcome for r in rows if r.step_path == "temp_points/a"] == ["failed", None]

    def test_stop_stops_the_run_when_any_step_of_the_call_fails(
        self, pytester: pytest.Pytester
    ) -> None:
        # Neither callee step says ``stop``; the calling step does.
        write(pytester, self._caller("stop"), FAILING)
        _, run, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows)["temp_points/b"] is None
        assert outcomes(rows)["after"] is None
        assert run.outcome == "failed"

    def test_stop_on_a_swept_call_stops_the_run(self, pytester: pytest.Pytester) -> None:
        write(pytester, self._caller("stop", sweeps=True), FAILING)
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=3)
        assert outcomes(rows)["after"] is None
        assert [r.outcome for r in rows if r.step_path == "temp_points/a"] == ["failed", None]


class TestNesting:
    def test_a_call_inside_a_sequence_that_loops(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "params: {vin: 5}\nsweeps:\n  - vin: [3, 5]\nsteps:\n"
            "  - name: temp_points\n    sequence: temp_points\n    params: {temp: {param: vin}}\n",
        )
        result, run, rows, vectors = run_all(pytester, "--sequence", "buck", want=3)
        result.assert_outcomes(passed=2)
        paths = [r.step_path for r in rows]
        assert paths.count("temp_points/rail") == 2
        assert paths.count("temp_points") == 2
        assert run.outcome == "passed"
        temps = [v.inputs.get("temp") for v in vectors if v.step_path == "temp_points/rail"]
        assert sorted(t for t in temps if t is not None) == [3, 5]

    def test_a_called_sequence_that_loops_its_own_sweeps(self, pytester: pytest.Pytester) -> None:
        callee = (
            "params: {temp: 25}\nsweeps:\n  - temp: [1, 2]\n" + LIMIT + "steps:\n"
            "  - name: rail\n    test: tests/test_rail.py::test_at_temp\n"
            "    params: {temp: {param: temp}}\n"
        )
        write(pytester, "steps:\n  - {name: temp_points, sequence: temp_points}\n", callee)
        result, run, rows, _ = run_all(pytester, "--sequence", "buck", want=2)
        result.assert_outcomes(passed=2)
        assert [r.step_path for r in rows].count("temp_points/rail") == 2
        assert run.outcome == "passed"

    def test_a_called_sequence_that_calls_another(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "steps:\n  - {name: outer, sequence: middle}\n",
            TEMP_POINTS,
        )
        (pytester.path / "sequences" / "middle.yaml").write_text(
            "steps:\n  - name: inner\n    sequence: temp_points\n    params: {temp: 7}\n"
        )
        result, run, rows, vectors = run_all(pytester, "--sequence", "buck", want=3)
        result.assert_outcomes(passed=1)
        by_path = {r.step_path: r for r in rows}
        assert set(by_path) == {"outer", "outer/inner", "outer/inner/rail"}
        assert (by_path["outer"].step_type, by_path["outer"].step_target) == ("sequence", "middle")
        assert (by_path["outer/inner"].step_type, by_path["outer/inner"].step_target) == (
            "sequence",
            "temp_points",
        )
        assert run.outcome == "passed"

    def test_a_requirement_can_name_a_call_inside_a_callee(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "steps:\n  - {name: outer, sequence: middle}\n",
            "params: {temp: 25}\nlimits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\nsteps:\n"
            "  - {name: bad, test: tests/test_rail.py::test_bad}\n",
        )
        (pytester.path / "sequences" / "middle.yaml").write_text(
            "steps:\n  - {name: inner, sequence: temp_points}\n"
            "  - {name: later, test: tests/test_rail.py::test_ok, requires: [inner]}\n"
        )
        result, _, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows)["outer/later"] == "skipped"


class TestCallingStepFields:
    def test_roles_connections_and_characteristics_apply_to_the_callees_steps(self) -> None:
        from testerkit.execution.sequence import effective_step
        from testerkit.models.sequence import SequenceConfig

        callee = SequenceConfig.model_validate(
            {"id": "c", "steps": [{"name": "rail", "test": "t.py::t"}]}
        )
        calling = {
            "roles": {"dmm": "dmm_b"},
            "connections": ["pin_a"],
            "characteristics": ["rail_3v3"],
        }
        effective = effective_step(callee, callee.steps[0], calling=calling)  # type: ignore[arg-type]
        assert effective.roles == {"dmm": "dmm_b"}
        assert effective.entry.connections == ["pin_a"]
        assert effective.entry.characteristics == ["rail_3v3"]
        # The step's own field beats the calling step's.
        callee = SequenceConfig.model_validate(
            {"id": "c", "steps": [{"name": "rail", "test": "t.py::t", "roles": {"dmm": "dmm"}}]}
        )
        assert effective_step(callee, callee.steps[0], calling=calling).roles == {"dmm": "dmm"}  # type: ignore[arg-type]

    def test_a_calls_roles_re_point_the_callees_steps(self, pytester: pytest.Pytester) -> None:
        from tests.test_execution.test_sequence_roles import CONFTEST, ROLE_TEST, STATION

        write_project(
            pytester,
            "steps:\n  - name: temp_points\n    sequence: temp_points\n    roles: {dmm: dmm_b}\n",
            test_src=ROLE_TEST,
        )
        (pytester.path / "sequences" / "temp_points.yaml").write_text(
            f"{DEFAULTS}\nsteps:\n  - name: rail\n    test: tests/test_rail.py::test_rail\n"
            "    params: {expected: dmm_b}\n"
        )
        (pytester.path / "stations").mkdir()
        (pytester.path / "stations" / "bench.yaml").write_text(STATION)
        pytester.makeconftest(CONFTEST)
        result = pytester.runpytest_subprocess(
            "--sequence", "buck", "--station=bench", "--mock-instruments"
        )
        result.assert_outcomes(passed=1)


class TestParamsAtTheirLevel:
    """Params are recorded at the level they are declared (L3c-5)."""

    @staticmethod
    def _run_row_io(rows: list[StepRow]) -> dict[str, dict[str, object]]:
        import pyarrow.parquet as pq

        from testerkit.data.backends._row_helpers import decode_io_structs

        (path,) = {r.file_path for r in rows}
        assert path is not None
        (run_row,) = [r for r in pq.read_table(path).to_pylist() if r["record_type"] == "run"]
        return {
            "inputs": decode_io_structs(run_row["inputs"]),
            "outputs": decode_io_structs(run_row["outputs"]),
        }

    def test_a_calls_params_are_inputs_on_its_group_row(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "steps:\n  - name: temp_points\n    sequence: temp_points\n    params: {temp: 70}\n",
        )
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=2)
        by_path = {r.step_path: r for r in rows}
        assert by_path["temp_points"].inputs == {"temp": 70}

    def test_the_run_row_holds_the_top_sequences_params(self, pytester: pytest.Pytester) -> None:
        write_project(
            pytester,
            f"""
{DEFAULTS}
params: {{vin: 5.0, mode: fast}}
steps:
  - name: rail
    test: tests/test_rail.py::test_ok
""",
            test_src=TESTS,
        )
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=1)
        assert self._run_row_io(rows)["inputs"] == {"vin": 5.0, "mode": "fast"}

    def test_a_param_the_sequence_loops_is_recorded_per_pass_not_on_the_run_row(
        self, pytester: pytest.Pytester
    ) -> None:
        write_project(
            pytester,
            f"""
{DEFAULTS}
params: {{vin: 5.0, mode: fast}}
sweeps:
  - vin: [3.3, 5.0]
steps:
  - name: rail
    test: tests/test_rail.py::test_ok
""",
            test_src=TESTS,
        )
        _, _, rows, vectors = run_all(pytester, "--sequence", "buck", want=2)
        assert self._run_row_io(rows)["inputs"] == {"mode": "fast"}
        assert sorted(v.inputs["vin"] for v in vectors if "vin" in v.inputs) == [3.3, 5.0]
