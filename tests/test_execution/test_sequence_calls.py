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
