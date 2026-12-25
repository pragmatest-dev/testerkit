"""A ``when:`` name in a part's band needs a value source, like one in a limit's (Y22, Y34)."""

from __future__ import annotations

import textwrap
import uuid
from pathlib import Path

import pytest

from testerkit.cli.validate import validate_project
from tests.test_execution.test_sequence_on_fail import CONFTEST, outcomes, run_all_steps
from tests.test_execution.test_sequence_run import write_project

pytest_plugins = ["pytester"]

_TESTS = textwrap.dedent(
    """
    def test_high(context, verify, temperature=25):
        verify("rail", 3.6)
    """
)


def _part(name: str, hot_name: str) -> str:
    """A part whose narrow band is keyed by *hot_name*, over a wider fallback band."""
    return textwrap.dedent(
        f"""
        part_number: {name}
        pins:
          VOUT: {{designator: TP1}}
        characteristics:
          rail:
            function: dc_voltage
            direction: output
            unit: V
            pin: VOUT
            bands:
              - {{value: 3.3, accuracy: {{pct_reading: 20}}}}
              - {{when: {{{hot_name}: 85}}, value: 3.3, accuracy: {{pct_reading: 1}}}}
        """
    )


def _project(root: Path, **parts: str) -> None:
    """A sequence whose limit reads the part's ``rail``, and one part file per keyword."""
    (root / "tests").mkdir(exist_ok=True)
    (root / "tests" / "test_rail.py").write_text(_TESTS)
    (root / "sequences").mkdir(exist_ok=True)
    (root / "sequences" / "buck.yaml").write_text(
        "steps:\n  - name: hot\n    test: tests/test_rail.py::test_high\n"
        "    sweeps: [{temperature: [85]}]\n    limits: {v_out: {characteristic: rail}}\n"
    )
    (root / "parts").mkdir(exist_ok=True)
    for name, hot_name in parts.items():
        (root / "parts" / f"{name}.yaml").write_text(_part(name, hot_name))


def test_validate_finds_a_misspelled_condition_name_in_a_part(tmp_path: Path) -> None:
    _project(tmp_path, buck="temprature")
    report = validate_project(tmp_path)
    errors = "\n".join(error for result in report.files for error in result.errors)
    assert "`when:` name `temprature` of characteristic `rail` in part `buck`" in errors

    _project(tmp_path, buck="temperature")
    assert validate_project(tmp_path).failed == 0


def test_a_part_that_fits_is_not_refused_for_one_that_does_not(tmp_path: Path) -> None:
    """Which part a run is of is not in the files: with one that fits, the other is noted."""
    _project(tmp_path, buck="temperature", boost="load")
    report = validate_project(tmp_path)
    assert report.failed == 0
    notes = [line for result in report.files for line in result.previews]
    assert any(line.startswith("not judged:") and "`boost`" in line for line in notes)


def test_a_name_only_the_run_can_judge_errors_before_the_value_is_judged(
    pytester: pytest.Pytester,
) -> None:
    """The step states no limit: only the test's code names the characteristic. 3.6 V is
    inside the fallback band, so without the check it passed."""
    write_project(
        pytester,
        "steps:\n  - name: hot\n    test: tests/test_rail.py::test_high\n"
        "    sweeps: [{temperature: [85]}]\n",
        test_src=_TESTS,
    )
    (pytester.path / "conftest.py").write_text(CONFTEST)
    (pytester.path / "parts").mkdir()
    name = f"PN-{uuid.uuid4().hex[:8]}"
    (pytester.path / "parts" / "buck.yaml").write_text(_part(name, "temprature"))

    result, _, rows = run_all_steps(pytester, "--sequence", "buck", want=1)

    assert outcomes(rows) == {"hot": "errored"}
    result.stdout.fnmatch_lines(["*`temprature` of characteristic `rail`*no value source*"])
