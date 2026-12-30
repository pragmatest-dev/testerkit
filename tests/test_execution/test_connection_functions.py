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
  power: {function: dc_power, direction: output, unit: W, pin: TP_VIN, bands: [{high: 2}]}
pins:
  TP_VIN: {designator: "1", net: VIN}
"""

_CONNECTION = "{{instrument_role: dmm, instrument_channel: '{}', uut_pin: TP_VIN{}}}"
_VOLT = _CONNECTION.format(1, ", function: dc_voltage")
_AMP = _CONNECTION.format(2, ", function: dc_current")
_SOURCE = _CONNECTION.format(3, ", function: dc_power")
_BARE = _CONNECTION.format(1, "")
_METERS = f"connections:\n  vin_volt: {_VOLT}\n  vin_amp: {_AMP}\n"
_WITH_SUPPLY = _METERS + f"  vin_source: {_SOURCE.replace('dc_power', 'ac_voltage')}\n"

_SAID = "vin_volt measures dc_voltage, idle_current is dc_current"


def _project(
    pytester: pytest.Pytester, test: str, fixture: str = _METERS, sequence: str = ""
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
    test = f"""
        import pytest

        from testerkit.config_errors import ConfigError
        from testerkit.execution._state import get_active_characteristic

        @pytest.mark.testerkit_characteristics({characteristics})
        @pytest.mark.testerkit_connections([{connections}])
        def test_x(connections, verify):
        """
    return textwrap.dedent(test) + textwrap.indent(textwrap.dedent(body), "    ")


def test_a_listed_instrument_of_another_function_is_left_out_of_the_loop(
    pytester: pytest.Pytester,
) -> None:
    """A supply is listed to be switched on by name."""
    body = """
        assert connections["vin_source"].instrument.read() == 3.3
        assert [c.name for c in connections] == ["vin_amp"]
        assert len(connections) == 1 and connections[0].name == "vin_amp"
        assert list(connections.keys()) == ["vin_amp"]
        assert "vin_source" in connections
    """
    test = _listing('"idle_current"', '"vin_source", "vin_amp"', body)
    _project(pytester, test, _WITH_SUPPLY)
    _run(pytester).assert_outcomes(passed=1)


@pytest.mark.parametrize(("amps", "passes"), [(0.5, True), (1.0, False)], ids=["in", "over"])
def test_a_value_calculated_from_connections_taken_by_name_is_judged(
    pytester: pytest.Pytester, amps: float, passes: bool
) -> None:
    """No connection measures a power; the limit is the part's, 2 W at most."""
    body = f"""
        volts = connections["vin_volt"].instrument.read()
        assert connections["vin_amp"].instrument.read()
        verify("power", volts * {amps})
    """
    _project(pytester, _listing('"power"', '"vin_volt", "vin_amp"', body))
    result = _run(pytester)
    result.assert_outcomes(passed=int(passes), failed=int(not passes))
    if not passes:
        result.stdout.fnmatch_lines(["*power*3.3*"])


@pytest.mark.parametrize(
    "take",
    [
        "list(connections)",
        "len(connections)",
        "connections.keys()",
        "connections.values()",
        "bool(connections)",
        "connections.for_characteristic('idle_current')",
    ],
)
def test_a_loop_with_no_listed_connection_that_fits_says_both(
    pytester: pytest.Pytester, take: str
) -> None:
    body = f"""
        assert connections["vin_volt"].instrument.read() == 3.3
        with pytest.raises(ConfigError) as raised:
            {take}
        said = str(raised.value)
        assert "{_SAID}" in said
        assert "leave `function` off" in said and 'connections["vin_volt"]' in said
    """
    _project(pytester, _listing('"idle_current"', '"vin_volt"', body))
    _run(pytester).assert_outcomes(passed=1)


def test_without_a_function_the_connection_fits(pytester: pytest.Pytester) -> None:
    body = "assert [c.name for c in connections] == ['vin_volt']"
    _project(
        pytester,
        _listing('"idle_current"', '"vin_volt"', body),
        f"connections:\n  vin_volt: {_BARE}\n",
    )
    _run(pytester).assert_outcomes(passed=1)


def test_each_of_two_listed_connections_gets_its_own_characteristic(
    pytester: pytest.Pytester,
) -> None:
    body = """
        seen = [(c.name, get_active_characteristic()) for c in connections]
        assert seen == [("vin_volt", "vin"), ("vin_amp", "idle_current")]
        assert [c.name for c in connections.for_characteristic("idle_current")] == ["vin_amp"]
        assert [c.name for c in connections.for_characteristic("vin")] == ["vin_volt"]
    """
    _project(pytester, _listing('"idle_current", "vin"', '"vin_volt", "vin_amp"', body))
    _run(pytester).assert_outcomes(passed=1)


@pytest.mark.parametrize(
    ("listed", "warns"),
    [("vin_volt", True), ("vin_volt, vin_amp", False), ("vin_amp", False)],
    ids=["none fits", "one fits", "fits"],
)
def test_validate_warns_where_no_listed_connection_fits(
    pytester: pytest.Pytester, listed: str, warns: bool
) -> None:
    """A warning only: whether the test loops can't be read."""
    _project(
        pytester,
        """
        def test_x(connections):
            pass
        """,
        sequence=f"""
        steps:
          - name: x
            test: test_vin.py::test_x
            characteristics: [idle_current]
            connections: [{listed}]
        """,
    )
    checked = CliRunner().invoke(main, ["validate", str(pytester.path)])
    assert checked.exit_code == 0, checked.output
    assert (_SAID in checked.output) == warns, checked.output
    _run(pytester, "--sequence=vin").assert_outcomes(passed=1)
