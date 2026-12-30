"""``measurements_linked_to_spec``: with a part in use, every measurement names a
``characteristic`` or a ``uut_pin``, checked at the end of each step."""

from __future__ import annotations

import textwrap
import uuid

import pytest

from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI, read_back

pytest_plugins = ["pytester"]

_PART = textwrap.dedent(
    """
    name: Buck
    characteristics:
      v_rail:
        function: dc_voltage
        direction: output
        unit: V
        pin: TP_VOUT
        bands:
          - nominal: 3.3
    pins:
      TP_VOUT:
        designator: TP1
        net: VOUT_3V3
    """
)

_TEST = textwrap.dedent(
    """
    def test_rail(measure):
        measure("v_rail", 3.3)
        measure("scratch", 1.0)
    """
)


def _project(pytester: pytest.Pytester, *, required: bool, with_part: bool = True) -> None:
    pytester.makeini(INI)
    yaml = "name: demo\n"
    if required:
        yaml += "phases:\n  development:\n    measurements_linked_to_spec: true\n"
    (pytester.path / "testerkit.yaml").write_text(yaml)
    if with_part:
        (pytester.path / "parts").mkdir()
        (pytester.path / "parts" / "buck.yaml").write_text(_PART)
    (pytester.path / "test_rail.py").write_text(_TEST)


def _run(pytester: pytest.Pytester):
    serial = uuid.uuid4().hex
    result = run_pytest(pytester, "-v", f"--uut-serial-number={serial}", "--mock-instruments")
    return result, read_back(serial, want=1)


def test_required_fails_the_test_naming_measurement_requirement_and_line(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, required=True)
    result, (run, steps) = _run(pytester)
    result.assert_outcomes(failed=1)
    text = "\n".join(result.outlines)
    assert "requirement 'measurements_linked_to_spec' (testerkit.yaml:4)" in text
    assert "'scratch' name neither a characteristic nor a uut_pin" in text
    assert steps[0].outcome == "failed"
    assert "scratch" in (steps[0].message or "")


def test_required_passes_when_every_measurement_is_linked(pytester: pytest.Pytester) -> None:
    _project(pytester, required=True)
    (pytester.path / "test_rail.py").write_text(
        'def test_rail(measure):\n    measure("v_rail", 3.3)\n'
    )
    result, _ = _run(pytester)
    result.assert_outcomes(passed=1)


def test_not_required_is_not_checked(pytester: pytest.Pytester) -> None:
    _project(pytester, required=False)
    result, _ = _run(pytester)
    result.assert_outcomes(passed=1)


def test_no_part_in_use_does_not_start(pytester: pytest.Pytester) -> None:
    """A rule nobody could check is not met (phases design rule 5)."""
    _project(pytester, required=True, with_part=False)
    result = run_pytest(pytester)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "no part is selected, so it cannot be checked" in "\n".join(result.errlines)


def test_the_strict_traceability_flag_is_gone(pytester: pytest.Pytester) -> None:
    _project(pytester, required=False)
    result = run_pytest(pytester, "--strict-traceability")
    assert result.ret != 0
    assert "unrecognized arguments: --strict-traceability" in "\n".join(result.errlines)
