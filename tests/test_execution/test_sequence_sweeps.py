"""Sweeps on a sequence step and on a whole sequence; the vector preview (L3a-7).

Pytester subprocess runs write to the project data dir;
runs are found by a unique ``--uut-serial-number``.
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
    write_default_profile,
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


def test_a_value_entry_means_what_it_means_in_a_profile(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
params: {{load: 0.0}}
sweeps:
  - load: [{{value: 1.0, id: light}}, {{value: 2.0, marks: [skip]}}]
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: [{{value: 3, id: low}}, {{value: 5, marks: [skip]}}]
  - name: walk
    test: tests/test_rail.py::test_walk
    sweeps:
      - vin: [{{value: 7, id: high}}, {{value: 9, marks: [skip]}}]
""",
        test_src=RAIL_TEST + VECTORS_TEST.replace("test_rail", "test_walk"),
    )
    result, run, _ = run_sequence(pytester, "--sequence", "buck", "-rs", want=1)
    result.assert_outcomes(passed=2, skipped=4)
    assert _ran(result) == ["rail[light-low]", "walk[light]"]
    result.stdout.fnmatch_lines(["SKIPPED*unconditional skip*"])
    assert run.run_id is not None
    vectors = _vectors(run.run_id)
    at = {(v.step_name, v.outcome, v.inputs.get("load"), v.inputs.get("vin")) for v in vectors}
    assert {a for a in at if a[0] != "buck"} == {
        ("rail", "passed", 1.0, 3.0),
        ("rail", "skipped", 1.0, 5.0),
        ("rail", "skipped", 2.0, 3.0),
        ("rail", "skipped", 2.0, 5.0),
        ("walk", "passed", 1.0, 7.0),
        ("walk", "skipped", 1.0, 9.0),
    }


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
    assert "`load` has 2, `vin` has 3" in result.output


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


SWEPT = "{vin: {linear: {start: 0, stop: {param: top}, step: 1}}}"
CALLEE = (
    "params: {top: 1}\nsteps:\n  - name: a\n    test: tests/test_rail.py::test_rail\n"
    f"    sweeps:\n      - {SWEPT}\n"
)
EVEN = "      - vin: {linear: {start: 0, stop: {param: top}, step: 2}}\n"
CALLER = "steps:\n  - name: c\n    sequence: callee\n"
PASSES = {
    "looped param": (
        {"buck": CALLEE.replace("steps:", "sweeps:\n  - {top: [2, 4]}\nsteps:")},
        "a",
        "a: 8 vectors = 3 (top=2) + 5 (top=4)",
    ),
    "call param": (
        {"buck": CALLER + "    params: {top: 3}\n", "callee": CALLEE},
        "c/a",
        "c/a: 4 vectors = vin(4)",
    ),
    "nested call": (
        {
            "buck": "params: {n: 1}\nsweeps:\n  - n: [2, 4]\n"
            + CALLER.replace("callee", "middle")
            + "    params: {m: {param: n}}\n",
            "middle": "params: {m: 1}\n"
            + CALLER.replace("name: c", "name: d")
            + "    params: {top: {param: m}}\n",
            "callee": CALLEE,
        },
        "c/d/a",
        "c/d/a: 8 vectors = 3 (n=2) + 5 (n=4)",
    ),
    "swept call step": (
        {"buck": CALLER + "    sweeps:\n      - {top: [2, 4]}\n", "callee": CALLEE},
        "c/a",
        "c/a: 8 vectors = 3 (top=2) + 5 (top=4)",
    ),
    "paired sweep": (
        {
            "buck": "params: {top: 1, load: 0}\nsweeps:\n  - {top: [1, 2], load: [5, 6]}\n"
            f"steps:\n  - name: a\n    test: tests/test_rail.py::test_rail\n"
            f"    sweeps:\n      - {SWEPT}\n"
        },
        "a",
        "a: 5 vectors = 2 (top=1, load=5) + 3 (top=2, load=6)",
    ),
    "same count, other values": (
        {
            "buck": "params: {top: 1}\nsweeps:\n  - {top: [2, 4]}\nsteps:\n"
            "  - name: a\n    test: tests/test_rail.py::test_rail\n"
            "    sweeps:\n      - vin: [{param: top}]\n"
        },
        "a",
        "a: 2 vectors = 1 (top=2) + 1 (top=4)",
    ),
    "unrelated loop, more than six passes": (
        {
            "buck": "params: {top: 1, temp: 0}\nsweeps:\n  - temp: [1, 2]\n"
            "  - top: [1, 2, 3, 4, 5, 6, 7]\n"
            f"steps:\n  - name: a\n    test: tests/test_rail.py::test_rail\n"
            f"    sweeps:\n      - {SWEPT}\n"
        },
        "a",
        "a: 70 vectors = 4 (top=1) + 6 (top=2) + 8 (top=3) + 10 (top=4) + 12 (top=5)"
        " + 14 (top=6) + … (7 passes)",
    ),
}


def _write_sequences(pytester: pytest.Pytester, sequences: dict[str, str]) -> None:
    write_project(pytester, sequences["buck"], test_src=RAIL_TEST)
    for name, text in sequences.items():
        (pytester.path / "sequences" / f"{name}.yaml").write_text(text)


@pytest.mark.parametrize("case", PASSES)
def test_the_preview_counts_each_pass_as_the_run_does(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    sequences, step, total = PASSES[case]
    _write_sequences(pytester, sequences)
    monkeypatch.chdir(pytester.path)
    out = CliRunner().invoke(main, ["validate", "sequences/buck.yaml"]).output
    assert total in out, out
    counted = re.search(rf"  {step}: (\d+) vectors", out)
    assert counted is not None, out
    collected = run_pytest(pytester, "--collect-only", "-q", "--sequence", "buck")
    items = [
        line for line in collected.outlines if line.startswith(f"sequences/buck.yaml::{step}[")
    ]
    assert int(counted[1]) == len(items), collected.stdout.str()


def test_the_preview_shows_the_differing_level_for_each_pass(tmp_path: Path) -> None:
    result = _validate(
        tmp_path,
        "params: {top: 1}\nsweeps:\n  - {top: [2, 4]}\nsteps:\n  - name: rail\n"
        f"    test: tests/test_rail.py::test_rail\n    sweeps:\n      - {SWEPT}\n",
    )
    lines = [line.strip() for line in result.output.splitlines() if "rail:" in line]
    written = "{linear: {start: 0, stop: {param: 'top'}, step: 1}}"
    assert lines == [
        "rail: top(2) = [2, 4]",
        f"rail: vin(3) = {written} = [0, 1, 2] (top=2)",
        f"rail: vin(5) = {written} = [0, 1, 2, 3, 4] (top=4)",
        "rail: 8 vectors = 3 (top=2) + 5 (top=4)",
    ]


@pytest.mark.parametrize(
    "sequences",
    [
        {
            "buck": "params: {top: 4}\nsweeps:\n  - {top: [4, 3]}\nsteps:\n"
            f"  - name: a\n    test: tests/test_rail.py::test_rail\n    sweeps:\n{EVEN}"
        },
        {
            "buck": CALLER + "    sweeps:\n      - {top: [4, 3]}\n",
            "callee": CALLEE.replace("top: 1", "top: 4").replace("step: 1", "step: 2"),
        },
        {
            "buck": "params: {top: 4}\nsweeps:\n  - {top: [4, 3]}\nsteps:\n"
            f"  - name: a\n    prompt: {{message: Ready}}\n    sweeps:\n{EVEN}"
        },
    ],
    ids=["looped", "called", "prompt"],
)
def test_a_value_wrong_only_in_a_later_pass_fails_validate(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, sequences: dict[str, str]
) -> None:
    _write_sequences(pytester, sequences)
    monkeypatch.chdir(pytester.path)
    result = CliRunner().invoke(main, ["validate", "sequences/buck.yaml"])
    assert result.exit_code == 1, result.output
    assert "does not land on stop 3" in result.output
    collected = run_pytest(pytester, "--collect-only", "-q", "--sequence", "buck")
    assert collected.ret != 0


def test_a_param_with_no_default_that_a_loop_fills_is_valid(tmp_path: Path) -> None:
    result = _validate(
        tmp_path,
        "params: {top: null}\nsweeps:\n  - {top: [2, 4]}\nsteps:\n  - name: rail\n"
        f"    test: tests/test_rail.py::test_rail\n    sweeps:\n      - {SWEPT}\n",
    )
    assert result.exit_code == 0, result.output
    assert "rail: 8 vectors = 3 (top=2) + 5 (top=4)" in result.output


def test_a_steps_own_param_is_saved_in_place_of_the_sequences_sweep(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        """
params:
  temp: 25
sweeps:
  - {temp: [25, 85]}
setup:
  - name: before
    test: tests/test_rail.py::test_t
    params: {temp: 0}
steps:
  - name: during
    test: tests/test_rail.py::test_t
    params: {temp: {param: temp}}
""",
        test_src=textwrap.dedent(
            """
            def test_t(verify, temp):
                verify("t_seen", float(temp), limit={"low": -100, "high": 200, "unit": "degC"})
            """
        ),
    )
    result, run, _ = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=4)
    assert run.run_id
    shown = CliRunner().invoke(main, ["show", run.run_id]).output
    lines = re.findall(r"t_seen: (\S+) degC .* at temp=(\S+)", shown)
    assert sorted(lines) == sorted([("0", "0"), ("0", "0"), ("25", "25"), ("85", "85")])
    own = [v.inputs["temp"] for v in _vectors(run.run_id) if v.step_path == "before"]
    assert own == [0, 0]


def test_bands_are_checked_against_the_steps_own_param_not_the_sequences_sweep(
    tmp_path: Path,
) -> None:
    band = "{bands: [{when: {temp: 0}, low: 0, high: 1, unit: V}]}"
    path = tmp_path / "buck.yaml"
    path.write_text(
        f"""
params: {{temp: 25}}
sweeps:
  - {{temp: [25, 85]}}
setup:
  - name: before
    test: tests/test_rail.py::test_t
    params: {{temp: 0}}
    limits: {{v: {band}}}
  - name: ask
    prompt: {{message: "Read it", prompt_type: number, limit: {band}}}
    params: {{temp: 0}}
steps: []
"""
    )
    check_sequence(load_sequence(path), path)


@pytest.mark.parametrize("from_profile", [False, True])
def test_a_step_sweep_of_a_name_the_sequence_sweeps_is_saved(
    pytester: pytest.Pytester, from_profile: bool
) -> None:
    own = "    sweeps:\n      - {temp: [1, 2]}\n"
    write_project(
        pytester,
        "params:\n  temp: 25\nsweeps:\n  - {temp: [25, 85]}\nsteps:\n  - name: during\n"
        "    test: tests/test_rail.py::test_t\n" + ("" if from_profile else own),
        test_src="def test_t(verify, temp):\n    verify('t', float(temp), limit={'low': 0, "
        "'high': 100, 'unit': 'degC'})\n",
    )
    args = ["--sequence", "buck"]
    if from_profile:
        args = []
        write_default_profile(
            pytester, "sequence: buck\nsteps:\n  during:\n" + textwrap.indent(own, "  ")
        )
    result, run, _ = run_sequence(pytester, *args, want=1)
    result.assert_outcomes(passed=4)
    assert run.run_id
    # ``buck`` is the sequence's own record, with its two passes.
    saved = [v.inputs["temp"] for v in _vectors(run.run_id) if v.step_path != "buck"]
    assert sorted(saved) == [1, 1, 2, 2]
    shown = CliRunner().invoke(main, ["show", run.run_id]).output
    assert "not started" not in shown, shown
