"""A run names its mock instruments: at its start, in ``testerkit show``, the report and the
run page (issue 110)."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner
from nicegui.testing.user_simulation import user_simulation

from testerkit.cli.root import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.measurement_text import mock_note, mock_roles
from testerkit.reports.core import generate_report, load_run_data
from tests.polling import wait_until
from tests.test_pytest_plugin.test_run_instruments import (
    _DMM,
    _PSU,
    _project,
    _role,
    _run,
    _run_id,
    _text,
)

pytest_plugins = ["pytester"]

_MAIN = Path(__file__).parents[1] / "test_ui" / "run_page_main.py"


def test_every_instrument_a_mock_is_named_once() -> None:
    records = [{"role": "dmm", "mocked": True}, {"role": "psu", "mocked": True}]
    mocks, named = mock_roles(records)
    assert mocks == ["dmm", "psu"]
    assert mock_note("dmm", named) == ""


async def test_one_mock_beside_a_real_instrument(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        [_role(_DMM) + "    mock: true\n", _role(_PSU)],
        """
        def test_rail(dmm, psu, pins, verify):
            verify("rail", 3.3, limit={"low": 3.2, "high": 3.4}, connection=pins["VOUT"])
            verify("rail_in", 5.0, limit={"low": 4.9, "high": 5.1}, connection=pins["VIN"])
        """,
        extra={
            "fixtures/board.yaml": "connections:\n"
            "  vout: {uut_pin: VOUT, instrument_role: dmm}\n"
            "  vin: {uut_pin: VIN, instrument_role: psu}\n"
        },
    )
    result, serial = _run(pytester, "--fixture-definition=board")
    result.assert_outcomes(passed=1)
    assert "mock instruments: dmm" in _text(result)
    run_id = str(_run_id(serial))
    data_dir = str(resolve_data_dir())
    # The instrument records are listed once the run is saved, a moment after it ends.
    wait_until(
        lambda: load_run_data(run_id, data_dir).instruments, timeout=30, what="the saved run"
    )

    shown = CliRunner().invoke(main, ["show", run_id])
    assert shown.exit_code == 0, shown.output
    assert "Mock instruments: dmm" in shown.output
    lines = {line.split(":")[0].strip(): line for line in shown.output.splitlines()}
    assert lines["rail"].endswith("(mock: dmm)")
    assert "mock" not in lines["rail_in"]

    report = generate_report(load_run_data(run_id, data_dir), pytester.path, fmt="html")
    html = Path(report).read_text()
    assert "<dt>Mock instruments</dt><dd>dmm</dd>" in html
    assert html.count("(mock: dmm)") == 1

    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/results/{run_id}")
        await user.should_see("Mock instruments", retries=50)
