"""A loop over a characteristic gives connections of its function, listed or not (Y404)."""

from __future__ import annotations

import textwrap
from uuid import uuid4

import pytest
from click.testing import CliRunner

from testerkit.cli import main
from tests.test_execution.inner_run import INI, run_pytest

pytest_plugins = ["pytester"]

_DRIVERS = """
class Meter:
    def __init__(self, resource_name=""):
        pass

    def read(self):
        return 3.3

    def disconnect(self):
        pass
"""

_PART = """
name: Board
characteristics:
  idle_current: {function: dc_current, direction: output, unit: mA, pin: TP_VIN,
                 bands: [{high: 10}]}
  vin: {function: dc_voltage, direction: output, unit: V, pin: TP_VIN, bands: [{nominal: 3.3}]}
pins:
  TP_VIN: {designator: "1", net: VIN}
"""

_VOLT = "{instrument_role: dmm, instrument_channel: '1', uut_pin: TP_VIN, function: dc_voltage}"
_AMP = "{instrument_role: dmm, instrument_channel: '2', uut_pin: TP_VIN, function: dc_current}"
_BARE = "{instrument_role: dmm, instrument_channel: '1', uut_pin: TP_VIN}"
_BOTH = f"connections:\n  vin_volt: {_VOLT}\n  vin_amp: {_AMP}\n"

_SAID = "vin_volt measures dc_voltage, idle_current is dc_current"


def _project(
    pytester: pytest.Pytester, test: str, fixture: str = _BOTH, sequence: str = ""
) -> None:
    pytester.makeini(INI)
    files = {
        "drivers.py": _DRIVERS,
        "testerkit.yaml": "name: demo\n",
        "parts/board.yaml": _PART,
        "fixtures/mx.yaml": fixture,
        "stations/bench.yaml": "instruments:\n"
        f"  dmm: {{type: dmm, driver: drivers.Meter, resource_name: FAKE::{uuid4().hex}}}\n",
        "test_vin.py": textwrap.dedent(test),
    }
    if sequence:
        files["sequences/vin.yaml"] = textwrap.dedent(sequence)
    for name, text in files.items():
        path = pytester.path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)


def _run(pytester: pytest.Pytester, *args: str) -> pytest.RunResult:
    return run_pytest(
        pytester,
        "--station-definition=bench",
        "--fixture-definition=mx",
        f"--uut-serial-number={uuid4().hex}",
        *args,
    )


def _listing(characteristics: str, connections: str, body: str) -> str:
    return f"""
from pathlib import Path

import pytest

from testerkit.execution._state import get_active_characteristic


def test_first():
    Path("ran").touch()


@pytest.mark.testerkit_characteristics({characteristics})
@pytest.mark.testerkit_connections([{connections}])
def test_loop(connections):
    {body}
"""


@pytest.mark.parametrize(
    "listed", ['"vin_volt"', '"vin_volt", "vin_amp"'], ids=["alone", "beside one that fits"]
)
def test_a_listed_connection_of_another_function_stops_the_run_before_step_one(
    pytester: pytest.Pytester, listed: str
) -> None:
    _project(pytester, _listing('"idle_current"', listed, "pass"))
    result = _run(pytester)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines([f"*{_SAID}*", "*leave `function` off*"])
    assert not (pytester.path / "ran").exists()


def test_without_a_function_the_connection_fits(pytester: pytest.Pytester) -> None:
    body = "assert [c.name for c in connections] == ['vin_volt']"
    _project(
        pytester,
        _listing('"idle_current"', '"vin_volt"', body),
        f"connections:\n  vin_volt: {_BARE}\n",
    )
    _run(pytester).assert_outcomes(passed=2)


def test_each_of_two_listed_connections_gets_its_own_characteristic(
    pytester: pytest.Pytester,
) -> None:
    body = """
    seen = [(c.name, get_active_characteristic()) for c in connections]
    assert seen == [("vin_volt", "vin"), ("vin_amp", "idle_current")]
    assert [c.name for c in connections.for_characteristic("idle_current")] == ["vin_amp"]
    assert [c.name for c in connections.for_characteristic("vin")] == ["vin_volt"]
    assert connections["vin_volt"].instrument.read() == 3.3
"""
    test = _listing('"idle_current", "vin"', '"vin_volt", "vin_amp"', body.strip())
    _project(pytester, test)
    _run(pytester).assert_outcomes(passed=2)


def test_for_characteristic_with_no_listed_connection_that_fits_says_both(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        """
        import pytest

        @pytest.mark.testerkit_connections(["vin_volt"])
        def test_loop(connections):
            for c in connections.for_characteristic("idle_current"):
                pass
        """,
    )
    result = _run(pytester)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines([f"*{_SAID}*"])


@pytest.mark.parametrize(
    ("listed", "passes"), [("vin_volt", False), ("vin_amp", True)], ids=["misfit", "fit"]
)
def test_validate_says_what_the_run_says(
    pytester: pytest.Pytester, listed: str, passes: bool
) -> None:
    _project(
        pytester,
        """
        def test_loop(connections):
            for c in connections:
                pass
        """,
        sequence=f"""
        steps:
          - name: loop
            test: test_vin.py::test_loop
            characteristics: [idle_current]
            connections: [{listed}]
        """,
    )
    checked = CliRunner().invoke(main, ["validate", str(pytester.path)])
    assert (checked.exit_code == 0) == passes, checked.output
    assert (_SAID in checked.output) != passes, checked.output
    result = _run(pytester, "--sequence=vin")
    assert (result.ret == 0) == passes, result.stdout.str() + result.stderr.str()
