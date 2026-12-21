"""Sweeps on a sequence step and on a whole sequence; the vector preview (L3a-7).

Pytester subprocess runs write to the project data dir; runs are found by a unique ``--uut-serial``.
"""

from __future__ import annotations

import contextlib
import re
import textwrap
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from testerkit.analysis.steps_query import StepRow, StepsQuery
from testerkit.cli.root import main
from testerkit.execution.sequence import check_sequence
from testerkit.store import load_sequence
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import (
    DEFAULTS,
    run_sequence,
    write_project,
)

pytest_plugins = ["pytester"]

RAIL_TEST = textwrap.dedent(
    """
    def test_rail(context, verify, vin=5.0, load=0.0):
        context.observe("vin_seen", vin)
        verify("v_rail", 3.3)
        verify("v_aux", 1.5)
    """
)

VECTORS_TEST = textwrap.dedent(
    """
    def test_rail(context, verify, vectors):
        for v in vectors:
            context.observe("vin_seen", v["vin"])
            verify("v_rail", 3.3)
            verify("v_aux", 1.5)
    """
)

PLAIN_TEST = textwrap.dedent(
    """
    def test_rail(context, verify, vin=5.0):
        context.observe("vin_seen", vin)
        verify("v_rail", 3.3)
        verify("v_aux", 1.5)
    """
)


def _vectors(run_id: str) -> list[StepRow]:
    with StepsQuery() as sq:
        return sq.list_vectors_for_run(run_id)


def _ran(result: pytest.RunResult) -> list[str]:
    """The step ids of the PASSED lines, in the order they ran."""
    return re.findall(r"::(\S+) PASSED", "\n".join(result.outlines))


def test_layers_multiply_outer_to_inner_and_one_item_per_vector(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: [3, 5]
      - load: [1, 2]
""",
        test_src=RAIL_TEST,
    )
    result, run, _ = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=4)
    assert _ran(result) == [
        "rail[vin=3-load=1]",
        "rail[vin=3-load=2]",
        "rail[vin=5-load=1]",
        "rail[vin=5-load=2]",
    ]
    assert run.run_id is not None
    inputs = [(v.inputs["vin"], v.inputs["load"]) for v in _vectors(run.run_id)]
    assert inputs == [(3, 1), (3, 2), (5, 1), (5, 2)]


def test_keys_in_one_layer_step_together(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: [3, 5]
        load: [1, 2]
""",
        test_src=RAIL_TEST,
    )
    result, run, _ = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=2)
    assert run.run_id is not None
    inputs = [(v.inputs["vin"], v.inputs["load"]) for v in _vectors(run.run_id)]
    assert inputs == [(3, 1), (5, 2)]


def test_a_test_that_takes_vectors_walks_them_in_one_item(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: [3, 5, 7]
""",
        test_src=VECTORS_TEST,
    )
    result, run, _ = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=1)
    assert run.run_id is not None
    assert [v.inputs["vin"] for v in _vectors(run.run_id)] == [3, 5, 7]


def test_a_sweep_key_the_test_does_not_take_is_an_error(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - nope: [1, 2]
""",
        test_src=RAIL_TEST,
    )
    result = run_pytest(pytester, "--sequence", "buck")
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "has no argument `nope`" in out
    assert "take the `vectors` fixture" in out


SEQUENCE_LOOP = f"""
{DEFAULTS}
params: {{temp: 25}}
sweeps:
  - temp: [25, 85, 125]
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    params: {{vin: {{param: temp}}}}
  - name: rail_b
    test: tests/test_rail.py::test_rail
    params: {{vin: {{param: temp}}}}
"""


def test_a_sequence_sweep_runs_every_step_once_per_outer_value_in_order(
    pytester: pytest.Pytester,
) -> None:
    write_project(pytester, SEQUENCE_LOOP, test_src=PLAIN_TEST)
    result, run, _ = run_sequence(pytester, "--sequence", "buck", want=3)
    result.assert_outcomes(passed=6)
    assert _ran(result) == [
        "rail_a[temp=25]",
        "rail_b[temp=25]",
        "rail_a[temp=85]",
        "rail_b[temp=85]",
        "rail_a[temp=125]",
        "rail_b[temp=125]",
    ]
    assert run.run_id is not None
    # The preview of the same file matches the expansion: three passes of each step.
    path = pytester.path / "sequences" / "buck.yaml"
    assert check_sequence(load_sequence(path), path) == [
        "rail_a: temp(3) = [25, 85, 125]",
        "rail_a: 3 vectors = temp(3)",
        "rail_b: temp(3) = [25, 85, 125]",
        "rail_b: 3 vectors = temp(3)",
    ]
    vectors = _vectors(run.run_id)
    by_path = {}
    for v in vectors:
        by_path.setdefault(v.step_path, []).append(v)
    # One container pass per outer value; each pass's vector_outer_index is its position.
    assert sorted({v.vector_outer_index for v in vectors if v.vector_outer_index is not None}) == [
        0,
        1,
        2,
    ]
    # A step's path is its name, with or without the sequence's own loop (Y76).
    assert {v.step_path for v in vectors} <= {"buck", "rail_a", "rail_b"}
    # Loop values reach a step only through {param: temp}; they are recorded as inputs.
    assert [v.inputs["temp"] for v in by_path["rail_a"]] == [25, 85, 125]
    assert [v.inputs["vin"] for v in by_path["rail_b"]] == [25, 85, 125]


def test_a_name_in_params_and_sweeps_takes_the_loop_value(pytester: pytest.Pytester) -> None:
    """The sweep overrides the default (Y166): the loop value is in the step's inputs."""
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    params: {{vin: 5}}
    sweeps:
      - vin: [3, 7]
""",
        test_src=PLAIN_TEST,
    )
    result, run, _ = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=2)
    assert run.run_id is not None
    assert [v.inputs["vin"] for v in _vectors(run.run_id)] == [3, 7]


def test_a_sequence_sweep_key_must_be_a_declared_param(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
sweeps:
  - temp: [25, 85]
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
""",
        test_src=PLAIN_TEST,
    )
    result = run_pytest(pytester, "--sequence", "buck")
    assert result.ret != 0
    out = "\n".join(result.outlines + result.errlines)
    assert "`temp` is looped by the sequence but is not a declared param" in out
    assert "declare `temp` under the sequence's `params:`" in out


def test_a_failing_vector_is_not_masked_by_a_later_passing_one(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: [3, 5, 7]
""",
        test_src=textwrap.dedent(
            """
            def test_rail(context, verify, vin=5.0):
                verify("v_rail", 9.9 if vin == 3 else 3.3)
            """
        ),
    )
    result, run, _ = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=2, failed=1)
    assert run.outcome == "failed"


def test_a_failing_repeat_vector_fails_the_run_and_ids_are_unique(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rep
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: {{repeat: {{value: 5, count: 3}}}}
""",
        test_src=textwrap.dedent(
            """
            import pathlib

            def test_rail(context, verify, vin=5.0):
                seen = pathlib.Path("calls")
                first = not seen.exists()
                seen.write_text("x")
                verify("v_rail", 9.9 if first else 3.3)
            """
        ),
    )
    result, run, _ = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=2, failed=1)
    ids = re.findall(r"(sequences/buck\.yaml::\S+) (?:PASSED|FAILED)", "\n".join(result.outlines))
    assert len(ids) == 3
    assert len(set(ids)) == 3
    assert run.outcome == "failed"


def test_identical_loop_passes_stay_separate_iterations(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
params:
  temp: 25
sweeps:
  - temp: [25, 25]
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    params:
      vin: {{param: temp}}
""",
        test_src=textwrap.dedent(
            """
            import pathlib

            def test_rail(context, verify, vin=5.0):
                seen = pathlib.Path("calls")
                first = not seen.exists()
                seen.write_text("x")
                verify("v_rail", 9.9 if first else 3.3)
            """
        ),
    )
    result, run, _ = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=1, failed=1)
    assert run.outcome == "failed"
    assert run.run_id is not None
    vectors = _vectors(run.run_id)
    assert sorted(v.vector_outer_index for v in vectors if v.vector_outer_index is not None) == [
        0,
        1,
    ]


def test_retry_applies_per_pass(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    retry: {{max_retries: 1}}
    sweeps:
      - vin: [3, 5]
""",
        test_src=textwrap.dedent(
            """
            import pathlib

            def test_rail(context, verify, vin=5.0):
                mark = pathlib.Path(f"seen_{vin}")
                first = not mark.exists()
                mark.write_text("x")
                verify("v_rail", 9.9 if first else 3.3)
            """
        ),
    )
    result, run, _ = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=2)
    assert "2 passed, 2 rerun" in "\n".join(result.outlines)
    assert run.outcome == "passed"


def _validate(tmp_path: Path, sequence: str) -> Result:
    """Run ``testerkit validate`` on a sequence file written under *tmp_path*."""
    (tmp_path / "sequences").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_rail.py").write_text(
        "def test_rail(vin=5.0, load=0.0, temp=25, temperature=25.0):\n    pass\n"
    )
    path = tmp_path / "sequences" / "buck.yaml"
    path.write_text(sequence)
    with contextlib.chdir(tmp_path):
        return CliRunner().invoke(main, ["validate", "-t", "sequence", str(path)])


def test_the_preview_reads_layers_lengths_and_outer(tmp_path: Path) -> None:
    result = _validate(
        tmp_path,
        DEFAULTS
        + """
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: [3, 4, 5]
      - load: {linear: {start: 0, stop: 1, count: 2}}
  - name: idle
    test: tests/test_rail.py::test_rail
""",
    )
    assert result.exit_code == 0, result.output
    assert "rail: vin(3) = [3, 4, 5]" in result.output
    assert "rail: load(2) = {linear: {start: 0, stop: 1, count: 2}} = [0, 1]" in result.output
    assert "rail: 6 vectors = vin(3) × load(2)" in result.output
    assert "idle:" not in result.output


def test_the_preview_shows_expanded_values_shortened(tmp_path: Path) -> None:
    result = _validate(
        tmp_path,
        DEFAULTS
        + """
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: {linear: {start: 3.0, stop: 6.0, step: 0.1}}
""",
    )
    assert result.exit_code == 0, result.output
    line = next(ln for ln in result.output.splitlines() if "rail: vin(31)" in ln)
    assert "(31)" in line
    assert line.endswith("= [3.0, 3.1, 3.2, ..., 5.9, 6.0]")


def test_the_preview_shows_paired_names_in_parentheses(tmp_path: Path) -> None:
    result = _validate(
        tmp_path,
        DEFAULTS
        + """
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - temp: [-20, 25, 85]
      - vin: [3.0, 3.3, 5.0, 12.0]
        load: [0.1, 0.5, 1.0, 2.0]
""",
    )
    assert result.exit_code == 0, result.output
    assert "rail: temp(3) = [-20, 25, 85]" in result.output
    assert "rail: (vin, load)(4) = ([3.0, 3.3, 5.0, 12.0], [0.1, 0.5, 1.0, 2.0])" in result.output
    assert "rail: 12 vectors = temp(3) × (vin, load)(4)" in result.output


def test_the_preview_shows_a_param_reference_as_written_then_its_values(tmp_path: Path) -> None:
    """Y196: the definition as written ({param:} kept), then the resolved values."""
    result = _validate(
        tmp_path,
        """
params: {vins: [3, 4, 5]}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: {param: vins}
""",
    )
    assert result.exit_code == 0, result.output
    assert "rail: vin(3) = {param: 'vins'} = [3, 4, 5]" in result.output


def test_the_preview_puts_the_sequence_loop_outermost(tmp_path: Path) -> None:
    result = _validate(
        tmp_path,
        """
params: {temp: 25}
sweeps:
  - temp: [25, 85]
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    params: {vin: {param: temp}}
    sweeps:
      - load: [1, 2, 3]
""",
    )
    assert result.exit_code == 0, result.output
    assert "rail: temp(2) = [25, 85]" in result.output
    assert "rail: load(3) = [1, 2, 3]" in result.output
    assert "rail: 6 vectors = temp(2) × load(3)" in result.output


def test_validate_names_both_lengths_after_references_resolve(tmp_path: Path) -> None:
    result = _validate(
        tmp_path,
        """
params: {vins: [3, 4, 5]}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: {param: vins}
        load: [1, 2]
""",
    )
    assert result.exit_code == 1
    assert "vin has 3, load has 2" in result.output


def test_a_when_name_no_sweep_supplies_is_a_load_error(tmp_path: Path) -> None:
    result = _validate(
        tmp_path,
        """
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - load: [1, 2]
    limits:
      v_rail:
        unit: V
        bands:
          - {when: {vin: {low: 3, high: 5}}, low: 3.2, high: 3.4}
""",
    )
    assert result.exit_code == 1, result.output
    assert "`when:` name `vin` has no value source" in result.output


def test_a_planned_vector_in_a_band_gap_is_a_load_error(tmp_path: Path) -> None:
    result = _validate(
        tmp_path,
        """
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: [4, 9]
    limits:
      v_rail:
        unit: V
        bands:
          - {when: {vin: {low: 3, high: 5}}, low: 3.2, high: 3.4}
""",
    )
    assert result.exit_code == 1, result.output
    assert "no band of limit `v_rail` holds the planned vector vin=9" in result.output


def test_a_when_name_a_step_param_supplies_is_a_valid_source(tmp_path: Path) -> None:
    result = _validate(
        tmp_path,
        """
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    params: {temperature: 25}
    limits:
      v_rail:
        unit: V
        bands:
          - {when: {temperature: {low: 0, high: 50}}, low: 3.2, high: 3.4}
""",
    )
    assert result.exit_code == 0, result.output


def test_band_selection_reads_the_step_params(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        """
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    params: {temperature: 25}
    limits:
      v_rail:
        unit: V
        bands:
          - {when: {temperature: {low: 0, high: 50}}, low: 3.2, high: 3.4}
          - {when: {temperature: {low: 50.5, high: 100}}, low: 5.0, high: 6.0}
""",
        test_src=textwrap.dedent(
            """
            def test_rail(context, verify, temperature=0.0):
                verify("v_rail", 3.3)
            """
        ),
    )
    result, run, _ = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=1)
    assert run.outcome == "passed"
