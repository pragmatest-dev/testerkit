"""Example 06's asset record is found by a connect that is not a mock (L6-10, ruling 10)."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main
from testerkit.store import check_assets, list_assets

# These tests are not about calibration: a role with no record warns, which is not the point.
pytestmark = pytest.mark.filterwarnings(
    "ignore:.*(no calibration record|identity_source. none):testerkit.config_errors.ConfigWarning"
)

_EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "06-station-instruments"


class _Driver:
    """A fake driver that reports the identity the example's instruments declare."""

    def __init__(self, model: str, serial: str) -> None:
        self.manufacturer = "Generic"
        self.model = model
        self.serial = serial

    def disconnect(self) -> None:
        pass


@pytest.fixture
def example(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.chdir(_EXAMPLE)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    drivers = {
        "psu": _Driver("Bench PSU", "SIM-PSU-001"),
        "dmm": _Driver("Bench DMM", "SIM-DMM-001"),
    }
    monkeypatch.setattr(
        "testerkit.instruments.pool.load_and_connect", lambda record, **kwargs: drivers[record.role]
    )
    monkeypatch.setattr("testerkit.instruments.pool._resolve_driver_class", lambda *a: None)
    return _EXAMPLE


def test_the_example_asset_passes_the_cross_file_checks(example):
    check_assets(example)

    assets = list_assets(project_root=example)
    assert [(a.id, a.serial_number) for a in assets] == [("generic_psu_SIM-PSU-001", "SIM-PSU-001")]


def test_a_real_connect_finds_the_asset_by_definition_and_reported_serial(example):
    """The role's definition is bench_psu, which builds on generic_psu: the asset of the
    base is found by the serial the driver reports. Nothing here is mocked."""
    result = CliRunner().invoke(main, ["station", "check", "bench_01"])

    assert result.exit_code == 0, result.output
    assert "psu: reachable; identity reported; calibration config, due 2030-01-01" in result.output
    assert "dmm: reachable; identity reported; calibration none, no date" in result.output
