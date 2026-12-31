"""``params:``, ``{param: name}`` and the ``testerkit_params`` marker on sequence steps.

Pytester subprocess runs write to the project data dir;
runs are found by a unique ``--uut-serial-number``.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from testerkit.analysis.steps_query import StepsQuery
from testerkit.config_errors import ConfigError
from testerkit.execution.sequence import (
    check_declared_params,
    effective_step,
    resolve_step_params,
    unused_params,
)
from testerkit.models.sequence import SequenceConfig, TestStepConfig
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import (
    DEFAULTS,
    INI,
    run_sequence,
    write_project,
)

pytest_plugins = ["pytester"]

VIN_TEST = textwrap.dedent(
    """
    def test_rail(context, verify, vin=5.0):
        context.observe("vin_seen", vin)
        verify("v_rail", 3.3)
        verify("v_aux", 1.5)
    """
)

MARKED_TEST = textwrap.dedent(
    """
    import pytest

    @pytest.mark.testerkit_params(vin=3.3)
    def test_rail(context, verify, vin=5.0):
        context.observe("vin_seen", vin)
        verify("v_rail", 3.3)
        verify("v_aux", 1.5)
    """
)


def test_params_override_a_defaulted_argument_and_are_recorded_as_inputs(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
params: {{vin: 3.3}}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
  - name: rail_b
    test: tests/test_rail.py::test_rail
    params: {{vin: 4.0}}
  - name: rail_c
    test: tests/test_rail.py::test_rail
    params: {{vin: {{param: vin}}}}
""",
        test_src=VIN_TEST,
    )
    result, run, rows = run_sequence(pytester, "--sequence", "buck", want=3)
    result.assert_outcomes(passed=3)
    assert run.run_id is not None
    with StepsQuery() as sq:
        vectors = sq.list_vectors_for_run(run.run_id)
    recorded = {v.step_path: v.inputs for v in vectors}
    assert "rail_a" not in recorded or "vin" not in recorded["rail_a"]
    assert recorded["rail_b"]["vin"] == 4.0
    assert recorded["rail_c"]["vin"] == 3.3
    seen = {r.step_name: r.outputs.get("vin_seen") for r in rows}
    assert seen == {"rail_a": 5.0, "rail_b": 4.0, "rail_c": 3.3}


def test_a_step_may_reference_only_declared_params(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
params: {{vin: 3.3}}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    params: {{vin: {{param: vout}}}}
""",
        test_src=VIN_TEST,
    )
    result = run_pytest(pytester, "--sequence", "buck")
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "`{param: vout}` is not a declared param" in out
    assert "declared: vin" in out


def test_the_sequence_sweeps_may_reference_only_declared_params(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
params: {{vin: 3.3}}
sweeps:
  - vin: [{{param: nope}}]
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
""",
        test_src=VIN_TEST,
    )
    result = run_pytest(pytester, "--sequence", "buck")
    assert result.ret != 0
    assert "`{param: nope}` is not a declared param" in "\n".join(result.outlines + result.errlines)


def test_an_unknown_argument_lists_the_accepted_names(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    params: {{vinn: 3.3}}
""",
        test_src=VIN_TEST,
    )
    result = run_pytest(pytester, "--sequence", "buck")
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "has no argument `vinn`" in out
    assert "context, verify, vin" in out


def test_a_value_of_the_wrong_type_is_an_error(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
params: {{label: hello}}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    params: {{vin: {{param: label}}}}
""",
        test_src=VIN_TEST,
    )
    result = run_pytest(pytester, "--sequence", "buck")
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "is text, but the test's default for `vin`" in out


def test_an_argument_with_no_value_and_no_fixture_is_a_config_error(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
""",
        test_src=textwrap.dedent(
            """
            def test_rail(context, verify, vin):
                verify("v_rail", 3.3)
            """
        ),
    )
    result = run_pytest(pytester, "--sequence", "buck", "-rE")
    out = "\n".join(result.outlines + result.errlines)
    assert "step 'rail_a': argument `vin`" in out
    assert "is not a fixture and gets no value" in out
    assert "give it one under the step's `params:`" in out


def test_a_declared_param_no_step_uses_warns(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
params: {{vin: 3.3, spare: 1}}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    params: {{vin: {{param: vin}}}}
""",
        test_src=VIN_TEST,
    )
    result = run_pytest(pytester, "--sequence", "buck")
    out = "\n".join(result.outlines)
    assert "ConfigWarning" in out
    assert "param `spare` is declared but no step uses it" in out
    assert "`vin` is declared" not in out


def test_param_references_resolve_in_a_list_element_a_whole_list_and_a_generator() -> None:
    sequence = SequenceConfig.model_validate(
        {
            "id": "buck",
            "params": {"vin": 3.3, "temps": [25, 85], "top": 3},
            "steps": [
                {
                    "name": "rail_a",
                    "test": "tests/test_rail.py::test_rail",
                    "sweeps": [
                        {"vin": [{"param": "vin"}, 5.0]},
                        {"temp": {"param": "temps"}},
                        {"load": {"linear": {"start": 1, "stop": {"param": "top"}, "step": 1}}},
                    ],
                }
            ],
        }
    )
    step = sequence.main[0]
    assert isinstance(step, TestStepConfig)
    effective = effective_step(sequence, step)
    assert [s.root for s in effective.entry.sweeps] == [
        {"vin": [3.3, 5.0]},
        {"temp": [25, 85]},
        {"load": [1, 2, 3]},
    ]


def test_the_marker_gives_a_bare_test_its_argument_values(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(
        test_bare=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_params(vin=3.3)
            def test_rail(vin=5.0):
                assert vin == 3.3

            def test_plain(vin=5.0):
                assert vin == 5.0
            """
        )
    )
    run_pytest(pytester).assert_outcomes(passed=2)


def test_the_marker_on_a_sequence_test_sits_under_the_step_params(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
  - name: rail_b
    test: tests/test_rail.py::test_rail
    params: {{vin: 4.0}}
""",
        test_src=MARKED_TEST,
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=2)
    seen = {r.step_name: r.outputs["vin_seen"] for r in rows}
    assert seen == {"rail_a": 3.3, "rail_b": 4.0}


def test_a_marker_naming_an_unknown_argument_is_an_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(
        test_bare=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_params(vinn=3.3)
            def test_rail(vin=5.0):
                pass
            """
        )
    )
    result = run_pytest(pytester)
    assert result.ret != 0
    assert "has no argument `vinn`" in "\n".join(result.outlines + result.errlines)


def test_the_marker_gives_a_bare_test_an_argument_with_no_default(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(
        test_bare=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_params(gain=2)
            def test_rail(gain):
                assert gain == 2
            """
        )
    )
    run_pytest(pytester).assert_outcomes(passed=1)


def test_a_param_used_only_in_the_sequences_own_limits_is_not_unused() -> None:
    sequence = SequenceConfig.model_validate(
        {
            "id": "buck",
            "params": {"vmax": 3.4, "spare": 1},
            "limits": {"v_rail": {"low": 3.0, "high": {"param": "vmax"}}},
            "steps": [{"name": "rail_a", "test": "tests/test_rail.py::test_rail"}],
        }
    )
    assert unused_params(sequence) == ["spare"]


def test_a_param_used_only_in_the_sequences_own_auto_answers_is_neither_unused_nor_undeclared(
    tmp_path,
) -> None:
    sequence = SequenceConfig.model_validate(
        {
            "id": "buck",
            "params": {"operator": "ci", "spare": 1},
            "auto_answers": {"Who are you?": {"param": "operator"}},
            "steps": [{"name": "rail_a", "test": "tests/test_rail.py::test_rail"}],
        }
    )
    assert unused_params(sequence) == ["spare"]
    check_declared_params(sequence, tmp_path / "buck.yaml")  # raises if a ref were undeclared


def test_a_swept_value_of_the_wrong_type_stops_the_run(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    sweeps: [{{vin: [a, 2]}}]
""",
        test_src=VIN_TEST,
    )
    result = run_pytest(pytester, "--sequence", "buck")
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "'a' is text, but the test's default for `vin` (5.0) is a number" in out


def test_a_swept_value_is_checked_like_a_param(tmp_path: Path) -> None:
    def func(vin: float = 12.0, table: list[int] = [1]) -> None: ...  # noqa: B006

    step = TestStepConfig.model_validate(
        {"name": "rail", "test": "t.py::func", "sweeps": [{"vin": [1]}, {"table": [2]}]}
    )
    sequence = SequenceConfig.model_validate({"id": "seq", "steps": [step]})

    def check(row: dict[str, object]) -> None:
        resolve_step_params(step, sequence, func, {}, tmp_path / "seq.yaml", rows=[row])

    # a whole number for a decimal default, null, a list and a name the step does not sweep
    check({"vin": 2, "table": [1, 2], "other": "x"})
    check({"vin": None})
    with pytest.raises(ConfigError, match="'a' is text, but the test's default for `vin`") as found:
        check({"vin": "a"})
    assert found.value.field == "steps.rail.sweeps.vin"
    with pytest.raises(ConfigError, match="for `table`"):
        check({"table": 2})
