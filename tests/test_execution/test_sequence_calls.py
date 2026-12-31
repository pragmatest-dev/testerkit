"""Sub-sequences (``sequence:`` steps) and ``{output: step}`` params.

A call step runs another sequence's steps inside a group row (``step_type = "sequence"``,
``step_target`` = the called sequence id); the called steps record as ``<call>/<step>``. A call
sets only what the callee declares (``params``, ``sweeps``, ``roles``); for a step of the callee
the order is the callee's sequence default < the step, and the caller's own sequence-level
defaults do not flow in. ``{output: name}`` takes an earlier prompt step's answer and implies
``requires:``.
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
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import DEFAULTS, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    def test_at_temp(context, verify, temp=25):
        verify("v_rail", 3.3)

    def test_at_temp_bad(context, verify, temp=25):
        verify("v_rail", 9.9)

    def test_boom(context):
        raise RuntimeError("boom")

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
            if len(rows) >= want and all(r.file_path for r in rows):
                return result, runs[0], rows, vectors
        time.sleep(0.05)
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
    def test_a_call_step_cannot_reach_into_the_callee(self, pytester: pytest.Pytester) -> None:
        write(
            pytester,
            "steps:\n  - name: temp_points\n    sequence: temp_points\n"
            "    limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\n",
            "params: {temp: 25}\nsteps:\n  - {name: rail, test: tests/test_rail.py::test_ok}\n",
        )
        result = run_pytest(pytester, "--sequence", "buck")
        assert result.ret != 0
        out = "\n".join(result.outlines + result.errlines)
        assert "a call step cannot set `limits:`" in out

    def test_the_callees_own_limits_judge_its_steps(self, pytester: pytest.Pytester) -> None:
        callee = (
            "params: {temp: 25}\nlimits:\n  v_rail: {low: 3.2, high: 3.4, unit: V}\n"
            "steps:\n  - {name: rail, test: tests/test_rail.py::test_ok}\n"
        )
        write(pytester, "steps:\n  - {name: temp_points, sequence: temp_points}\n", callee)
        result, _, _, _ = run_all(pytester, "--sequence", "buck", want=2)
        result.assert_outcomes(passed=1)

    def test_the_step_beats_the_callees_default(self, pytester: pytest.Pytester) -> None:
        callee = (
            "params: {temp: 25}\nlimits:\n  v_rail: {low: 3.2, high: 3.4, unit: V}\nsteps:\n"
            "  - name: rail\n    test: tests/test_rail.py::test_ok\n"
            "    limits: {v_rail: {low: 0, high: 1, unit: V}}\n"
        )
        write(pytester, "steps:\n  - {name: temp_points, sequence: temp_points}\n", callee)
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
        (pytester.path / "testerkit.yaml").write_text(
            "name: demo\nphases:\n  development:\n    require_limits: true\n"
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
        result = run_pytest(pytester, "--sequence", "buck")
        assert "requires 'rail', which is not a step" in "\n".join(
            [*result.stdout.lines, *result.stderr.lines]
        )


class TestLoadErrors:
    def _error(self, pytester: pytest.Pytester, *args: str) -> str:
        result = run_pytest(pytester, *args)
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
    assert "sequences/buck.yaml passed" in ok
    (pytester.path / "sequences" / "buck.yaml").write_text(
        "steps:\n  - {name: a, sequence: buck}\n"
    )
    bad = CliRunner().invoke(validate, ["sequences/buck.yaml"]).output
    assert "buck -> buck" in bad


def test_the_preview_chains_every_loop_level_down_into_a_call(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(
        pytester,
        "params: {vin: 5}\nsweeps:\n  - vin: [3, 5]\nsteps:\n"
        "  - name: temp_points\n    sequence: temp_points\n"
        "    params: {temp: {param: vin}}\n    sweeps:\n      - temp: [1, 2, 3]\n",
    )
    monkeypatch.chdir(pytester.path)
    out = CliRunner().invoke(validate, ["sequences/buck.yaml"]).output
    assert "temp_points/rail: 6 vectors = vin(2) × temp(3)" in out


def test_a_call_value_is_type_checked_against_the_interface_default(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(
        pytester,
        "steps:\n  - {name: temp_points, sequence: temp_points, params: {temp: hot}}\n",
        TEMP_POINTS,
    )
    monkeypatch.chdir(pytester.path)
    out = CliRunner().invoke(validate, ["sequences/buck.yaml"]).output
    assert ".yaml failed\n" in out
    assert "`temp`" in out
    assert "number" in out
    assert "text" in out


STOPPING = (
    "params: {temp: 25}\n" + LIMIT + "steps:\n"
    "  - {name: a, test: tests/test_rail.py::test_bad, on_fail: stop}\n"
    "  - {name: b, test: tests/test_rail.py::test_ok}\n"
)


def outcomes(rows: list[StepRow]) -> dict[str, str | None]:
    return {str(r.step_path): r.outcome for r in rows}


class TestStopInsideACall:
    """A ``stop`` inside a call ends the call; the call step's own ``on_fail`` (Y187) decides
    what the caller does with the failed call."""

    def test_it_ends_only_the_call_by_default(self, pytester: pytest.Pytester) -> None:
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
            "after": "passed",
        }
        assert run.outcome == "failed"

    def test_a_step_of_another_file_runs_after_the_ended_call(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            "limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\n"
            "steps:\n  - {name: temp_points, sequence: temp_points}\n"
            "  - {name: after, test: tests/test_other.py::test_ok}\n",
            STOPPING,
        )
        (pytester.path / "tests" / "test_other.py").write_text(TESTS)
        result, run, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert "not torn down properly" not in result.stdout.str()
        assert outcomes(rows)["after"] == "passed"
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
        result.assert_outcomes(passed=1, failed=1, skipped=1)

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
        result.assert_outcomes(passed=1, failed=1, skipped=3)
        assert outcomes(rows)["after"] == "passed"
        # The second row of the call never started: its step is recorded not-started.
        assert [r.outcome for r in rows if r.step_path == "temp_points/a"] == ["failed", None]

    def test_the_unrun_rows_of_an_ended_call_say_what_ended_it(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            "limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\n"
            "steps:\n  - name: temp_points\n    sequence: temp_points\n    on_fail: continue\n"
            "    sweeps:\n      - temp: [1, 2]\n"
            "  - {name: after, test: tests/test_rail.py::test_ok}\n",
            STOPPING,
        )
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=3)
        reason = "not started: call stopped after `temp_points/a` failed (on_fail: stop)"
        unrun = [r for r in rows if r.outcome is None]
        assert unrun
        assert {r.message for r in unrun} == {reason}


FAILING = (
    "params: {temp: 25}\n" + LIMIT + "steps:\n"
    "  - {name: a, test: tests/test_rail.py::test_bad}\n"
    "  - {name: b, test: tests/test_rail.py::test_ok}\n"
)


class TestOnFailOfACall:
    """A calling step's ``on_fail`` (``continue`` or ``stop``) acts on the call's result."""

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

    def test_propagate_is_a_load_error_naming_continue_and_stop(self) -> None:
        from testerkit.models.sequence import PromptStep, SequenceStepConfig, TestStepConfig

        assert SequenceStepConfig.model_validate({"name": "c", "sequence": "x"}).on_fail is None
        with pytest.raises(ValueError, match="continue.*stop"):
            SequenceStepConfig.model_validate(
                {"name": "c", "sequence": "x", "on_fail": "propagate"}
            )
        with pytest.raises(ValueError):
            TestStepConfig.model_validate({"name": "s", "test": "t.py::t", "on_fail": "propagate"})
        with pytest.raises(ValueError):
            PromptStep.model_validate({"name": "p", "prompt": "ok", "on_fail": "propagate"})

    def test_an_unset_call_contains_a_stop(self, pytester: pytest.Pytester) -> None:
        write(pytester, self._caller(None), STOPPING)
        _, run, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows)["after"] == "passed"
        assert outcomes(rows)["temp_points/b"] is None
        assert run.outcome == "failed"

    def test_the_caller_top_level_stop_does_not_reach_into_the_callee(
        self, pytester: pytest.Pytester
    ) -> None:
        # Callee steps say nothing and the call says nothing: ``b`` still runs. The caller's
        # ``stop`` default applies to the call step itself, so the failed call ends the run.
        write(pytester, "on_fail: stop\n" + self._caller(None), FAILING)
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows)["temp_points/b"] == "passed"
        assert outcomes(rows)["after"] is None

    def test_the_callee_default_stop_ends_the_callee_whatever_the_call_says(
        self, pytester: pytest.Pytester
    ) -> None:
        write(pytester, self._caller("continue"), "on_fail: stop\n" + FAILING)
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows)["temp_points/b"] is None
        assert outcomes(rows)["after"] == "passed"

    def test_a_stop_ends_the_callee_through_every_row_of_a_swept_call(
        self, pytester: pytest.Pytester
    ) -> None:
        write(pytester, self._caller(None, sweeps=True), STOPPING)
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=3)
        assert outcomes(rows)["after"] == "passed"
        assert [r.outcome for r in rows if r.step_path == "temp_points/a"] == ["failed", None]

    def test_a_stop_passes_up_level_by_level(self, pytester: pytest.Pytester) -> None:
        # The callee stops, its call says ``stop`` (ends ``middle``), whose call says ``stop``
        # (ends the run): propagation emerges level by level.
        write(
            pytester,
            "limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\nsteps:\n"
            "  - {name: outer, sequence: middle, on_fail: stop}\n"
            "  - {name: after, test: tests/test_rail.py::test_ok}\n",
            STOPPING,
        )
        (pytester.path / "sequences" / "middle.yaml").write_text(
            "steps:\n  - {name: inner, sequence: temp_points, on_fail: stop}\n"
            "  - {name: later, test: tests/test_rail.py::test_ok}\n"
        )
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=5)
        assert outcomes(rows)["outer/inner/b"] is None
        assert outcomes(rows)["outer/later"] is None
        assert outcomes(rows)["after"] is None

    def test_an_inner_call_that_continues_leaves_the_outer_callee_running(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            "limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}\nsteps:\n"
            "  - {name: outer, sequence: middle, on_fail: stop}\n"
            "  - {name: after, test: tests/test_rail.py::test_ok}\n",
            STOPPING,
        )
        (pytester.path / "sequences" / "middle.yaml").write_text(
            LIMIT + "steps:\n  - {name: inner, sequence: temp_points}\n"
            "  - {name: later, test: tests/test_rail.py::test_ok}\n"
        )
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=5)
        assert outcomes(rows)["outer/later"] == "passed"
        # ``outer`` failed (its inner call failed) and says ``stop``: the run ends.
        assert outcomes(rows)["after"] is None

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
        # Neither callee step says ``stop``, so the callee runs on (``b`` passes); the failed
        # call's own ``stop`` then ends the caller.
        write(pytester, self._caller("stop"), FAILING)
        _, run, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows)["temp_points/b"] == "passed"
        assert outcomes(rows)["after"] is None
        assert run.outcome == "failed"

    def test_a_call_that_errored_stops_the_run_naming_errored(
        self, pytester: pytest.Pytester
    ) -> None:
        callee = (
            "params: {temp: 25}\n" + LIMIT + "steps:\n"
            "  - {name: a, test: tests/test_rail.py::test_boom}\n"
        )
        write(pytester, self._caller("stop"), callee)
        _, run, rows, _ = run_all(pytester, "--sequence", "buck", want=3)
        assert run.message == "run stopped after `temp_points` errored (on_error: stop)"
        assert outcomes(rows)["after"] is None

    def test_a_call_that_failed_stops_the_run_naming_failed(
        self, pytester: pytest.Pytester
    ) -> None:
        write(pytester, self._caller("stop"), FAILING)
        _, run, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert run.message == "run stopped after `temp_points` failed (on_fail: stop)"
        assert outcomes(rows)["after"] is None

    def test_stop_on_a_swept_call_stops_the_run(self, pytester: pytest.Pytester) -> None:
        write(pytester, self._caller("stop", sweeps=True), FAILING)
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=3)
        assert outcomes(rows)["after"] is None
        # The first row of the swept call fails; the call says stop, so row 2 never starts (Y214).
        assert [r.outcome for r in rows if r.step_path == "temp_points/a"] == ["failed", None]
        # ``b`` runs in row 1: each level decides from its own steps (Y187).
        assert [r.outcome for r in rows if r.step_path == "temp_points/b"] == ["passed", None]


class TestStopOfASweptStepInACall:
    def test_a_stopping_step_inside_a_call_stops_at_its_first_failing_vector(
        self, pytester: pytest.Pytester
    ) -> None:
        callee = (
            "params: {temp: 25}\n" + LIMIT + "steps:\n"
            "  - name: a\n    test: tests/test_rail.py::test_at_temp_bad\n    on_fail: stop\n"
            "    sweeps:\n      - temp: [1, 2]\n"
            "  - {name: b, test: tests/test_rail.py::test_ok}\n"
        )
        write(pytester, TestOnFailOfACall._caller(None), callee)
        _, _, rows, vectors = run_all(pytester, "--sequence", "buck", want=4)
        a_vectors = sorted(
            (v for v in vectors if v.step_path == "temp_points/a"),
            key=lambda v: v.vector_index or 0,
        )
        assert [v.outcome for v in a_vectors] == ["failed", None]
        assert outcomes(rows)["temp_points/b"] is None
        assert outcomes(rows)["after"] == "passed"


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


class TestCallRoles:
    def test_roles_are_taken_through_the_calls_around_a_step(self) -> None:
        from testerkit.execution.sequence import translate_roles

        assert translate_roles({}, []) == {}
        assert translate_roles({}, [{"dmm": "dmm_b"}]) == {"dmm": "dmm_b"}
        # The step's own target is taken through the call too.
        assert translate_roles({"dmm": "meter"}, [{"meter": "dmm_b"}]) == {
            "dmm": "dmm_b",
            "meter": "dmm_b",
        }
        # A step that re-points a role the call maps keeps its own target.
        assert translate_roles({"dmm": "dmm_c"}, [{"dmm": "dmm_b"}]) == {"dmm": "dmm_c"}
        # Calls resolve outward: the innermost first.
        assert translate_roles({}, [{"dmm": "meter"}, {"meter": "dmm_b"}]) == {
            "dmm": "dmm_b",
            "meter": "dmm_b",
        }

    def test_the_effective_step_carries_the_translated_roles(self) -> None:
        from testerkit.execution.sequence import effective_step
        from testerkit.models.sequence import SequenceConfig

        callee = SequenceConfig.model_validate(
            {"id": "c", "steps": [{"name": "rail", "test": "t.py::t"}]}
        )
        step = callee.main[0]
        assert effective_step(callee, step, role_maps=[{"dmm": "dmm_b"}]).roles == {  # type: ignore[arg-type]
            "dmm": "dmm_b"
        }
        assert effective_step(callee, step).roles == {}  # type: ignore[arg-type]

    def test_a_declared_callee_role_is_mapped_to_a_caller_role(
        self, pytester: pytest.Pytester
    ) -> None:
        from tests.test_execution.test_sequence_roles import CONFTEST, ROLE_TEST, STATION

        write_project(
            pytester,
            "steps:\n  - name: temp_points\n    sequence: temp_points\n    roles: {meter: dmm_b}\n",
            test_src=ROLE_TEST,
        )
        (pytester.path / "sequences" / "temp_points.yaml").write_text(
            f"roles: [meter]\n{DEFAULTS}\nsteps:\n  - name: rail\n"
            "    test: tests/test_rail.py::test_rail\n    roles: {dmm: meter}\n"
            "    params: {expected: dmm_b}\n"
        )
        (pytester.path / "stations").mkdir()
        (pytester.path / "stations" / "bench.yaml").write_text(STATION)
        pytester.makeconftest(CONFTEST)
        result = run_pytest(
            pytester, "--sequence", "buck", "--station-definition=bench", "--mock-instruments"
        )
        result.assert_outcomes(passed=1)

    def test_a_call_cannot_map_a_role_the_callee_does_not_declare(
        self, pytester: pytest.Pytester
    ) -> None:
        write(
            pytester,
            "steps:\n  - name: temp_points\n    sequence: temp_points\n    roles: {nope: dmm}\n",
            "roles: [meter]\nparams: {temp: 25}\nsteps:\n"
            "  - {name: rail, test: tests/test_rail.py::test_ok}\n",
        )
        result = run_pytest(pytester, "--sequence", "buck")
        assert result.ret != 0
        out = "\n".join(result.outlines + result.errlines)
        assert "does not declare as a role" in out
        assert "meter" in out


class TestParamsInLimits:
    """``{param: name}`` in a limit's bounds and ``characteristic:`` (Y161)."""

    def test_a_callee_without_a_spec_takes_its_bounds_from_the_calls_params(
        self, pytester: pytest.Pytester
    ) -> None:
        callee = (
            "params: {vmin: 3.0, vmax: 3.4}\n"
            "limits:\n  v_rail: {low: {param: vmin}, high: {param: vmax}, unit: V}\n"
            "steps:\n  - {name: rail, test: tests/test_rail.py::test_ok}\n"
        )
        write(
            pytester,
            "steps:\n  - {name: lenient, sequence: temp_points}\n"
            "  - {name: strict, sequence: temp_points, params: {vmin: 3.4, vmax: 3.5}}\n",
            callee,
        )
        _, _, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows)["lenient/rail"] == "passed"
        assert outcomes(rows)["strict/rail"] == "failed"

    def test_a_param_that_is_not_a_number_is_a_load_error(self, pytester: pytest.Pytester) -> None:
        callee = (
            "params: {vmin: 3.0}\nlimits:\n  v_rail: {low: {param: vmin}, high: 3.4, unit: V}\n"
            "steps:\n  - {name: rail, test: tests/test_rail.py::test_ok}\n"
        )
        write(
            pytester,
            "steps:\n  - {name: sub, sequence: temp_points, params: {vmin: abc}}\n",
            callee,
        )
        result = run_pytest(pytester, "--sequence", "buck")
        assert result.ret != 0
        out = "\n".join(result.outlines + result.errlines)
        # Caught at load against the callee's interface default (3.0).
        assert "`vmin`" in out
        assert "number" in out

    def test_an_undeclared_param_in_a_limit_is_a_load_error(
        self, pytester: pytest.Pytester
    ) -> None:
        callee = (
            "params: {vmin: 3.0}\nlimits:\n  v_rail: {low: {param: nope}, high: 3.4, unit: V}\n"
            "steps:\n  - {name: rail, test: tests/test_rail.py::test_ok}\n"
        )
        write(pytester, "steps:\n  - {name: sub, sequence: temp_points}\n", callee)
        result = run_pytest(pytester, "--sequence", "buck")
        assert result.ret != 0
        assert "is not a declared param of this sequence" in "\n".join(
            result.outlines + result.errlines
        )

    def test_a_spec_band_keyed_on_the_calls_param_judges_the_callee(
        self, pytester: pytest.Pytester
    ) -> None:
        import textwrap as tw

        (pytester.path / "parts").mkdir()
        (pytester.path / "parts" / "mini.yaml").write_text(
            tw.dedent(
                """
                name: Mini
                characteristics:
                  rail_3v3:
                    function: dc_voltage
                    direction: output
                    unit: V
                    pin: TP_VOUT
                    bands:
                      - when: {temperature: {low: 0, high: 50}}
                        nominal: 3.3
                      - when: {temperature: {low: 51, high: 100}}
                        nominal: 5.0
                pins:
                  TP_VOUT:
                    designator: TP1
                """
            )
        )
        tests = (
            "def test_rail_at(verify, temperature=25):\n"
            "    verify('v_rail', 3.3 if temperature <= 50 else 5.0)\n"
        )
        callee = (
            "params: {temperature: 25, ch: rail_3v3}\n"
            "limits:\n  v_rail: {characteristic: {param: ch}, tolerance_pct: 2}\n"
            "steps:\n  - name: rail\n    test: tests/test_rail.py::test_rail_at\n"
            "    params: {temperature: {param: temperature}}\n"
        )
        write_project(
            pytester,
            "steps:\n  - {name: cold, sequence: temp_points}\n"
            "  - {name: hot, sequence: temp_points, params: {temperature: 85}}\n",
            test_src=tests,
        )
        (pytester.path / "sequences" / "temp_points.yaml").write_text(callee)
        result, _, rows, _ = run_all(pytester, "--sequence", "buck", want=4)
        assert outcomes(rows)["cold/rail"] == "passed", result.outlines
        assert outcomes(rows)["hot/rail"] == "passed", result.outlines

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
        result = run_pytest(
            pytester, "--sequence", "buck", "--station-definition=bench", "--mock-instruments"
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
