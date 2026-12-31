"""``require_band_coverage`` (Y206, Y207): a phase that requires it stops before step 1 on
a band gap and warns on a point the instrument's bands can't be checked at. In no built-in list."""

from __future__ import annotations

import uuid

import pytest

from testerkit.analysis.runs_query import RunsQuery
from tests.test_api.test_match_api import _BANDED_INSTRUMENT
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI

pytest_plugins = ["pytester"]

_GAP_PART = """\
name: Board
pins:
  VOUT: {designator: J1.1, net: VOUT_3V3}
characteristics:
  vout:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    signals:
      voltage: {value: 3.3, unit: V}
    conditions:
      frequency: {range: {low: 75, high: 75, unit: Hz}}
"""
_UNCHECKED_PART = _GAP_PART.replace("      frequency:", "      freq:")
_STATION = "instruments:\n  dmm:\n    definition: banded_dmm\n    mock: true\n"
_REQUIRED = "name: demo\nphases:\n  development:\n    require_band_coverage: true\n"

_GAP_TEXT = "dmm dc_voltage_input voltage: unspecified at voltage=3.3, frequency=75"
_UNCHECKED_TEXT = (
    "dmm dc_voltage_input voltage: can't check: the instrument's bands use `frequency`; "
    "the part gives `freq`, `voltage`"
)


def _project(pytester: pytest.Pytester, *, part: str, yaml: str) -> None:
    pytester.makeini(INI)
    (pytester.path / "testerkit.yaml").write_text(yaml)
    for folder, name, text in (
        ("parts", "board.yaml", part),
        ("instruments", "banded_dmm.yaml", _BANDED_INSTRUMENT),
        ("stations", "banded.yaml", _STATION),
    ):
        (pytester.path / folder).mkdir()
        (pytester.path / folder / name).write_text(text)
    (pytester.path / "test_x.py").write_text('def test_x(measure):\n    measure("v", 1.0)\n')


def _text(result: pytest.RunResult) -> str:
    return "\n".join(result.outlines + result.errlines)


def _runs_for(serial: str) -> list:
    with RunsQuery() as rq:
        return rq.list_recent(limit=1, uut_serial_number=serial)


def test_a_required_band_gap_stops_before_step_1_naming_the_requirement(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, part=_GAP_PART, yaml=_REQUIRED)
    serial = uuid.uuid4().hex
    result = run_pytest(pytester, "--station-definition=banded", f"--uut-serial-number={serial}")
    text = _text(result)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "policy 'require_band_coverage' (testerkit.yaml:" in text
    assert _GAP_TEXT in text
    assert _runs_for(serial) == []


def test_an_unchecked_point_warns_and_the_run_passes(pytester: pytest.Pytester) -> None:
    _project(pytester, part=_UNCHECKED_PART, yaml=_REQUIRED)
    serial = uuid.uuid4().hex
    result = run_pytest(
        pytester, "--station-definition=banded", f"--uut-serial-number={serial}", "-W", "default"
    )
    result.assert_outcomes(passed=1)
    assert _UNCHECKED_TEXT in _text(result)


def test_a_phase_that_does_not_require_it_neither_checks_nor_warns(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, part=_GAP_PART, yaml="name: demo\n")
    serial = uuid.uuid4().hex
    result = run_pytest(
        pytester, "--station-definition=banded", f"--uut-serial-number={serial}", "-W", "default"
    )
    result.assert_outcomes(passed=1)
    text = _text(result)
    assert "unspecified" not in text and "can't check" not in text


def test_collect_only_does_not_check(pytester: pytest.Pytester) -> None:
    _project(pytester, part=_GAP_PART, yaml=_REQUIRED)
    result = run_pytest(pytester, "--station-definition=banded", "--collect-only")
    assert result.ret == 0
