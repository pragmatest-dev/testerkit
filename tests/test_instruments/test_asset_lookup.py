"""At connect the asset is found by definition + serial; the role name plays no part (L6-2)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import cast
from uuid import uuid4

import pytest

from testerkit.data.event_log import EventLog
from testerkit.instruments.pool import InstrumentPool
from testerkit.models.instrument import InstrumentRecord
from testerkit.store import find_instrument_asset

_GENERIC = "manufacturer: Acme\nmodel: M1\ntype: dmm\n"
_VARIANT = "base: generic_dmm\nmanufacturer: Acme\nmodel: M1\ntype: dmm\n"
_ASSET = "instrument: generic_dmm\nserial_number: SN-7\ncal_due: 2031-01-01\ncal_lab: Lab A\n"


# These tests are not about calibration: a role with no record warns, which is not the point.
pytestmark = pytest.mark.filterwarnings(
    "ignore:.*(no calibration record|identity_source. none):testerkit.config_errors.ConfigWarning"
)


class _Log:
    def __init__(self) -> None:
        self.events: list = []

    def emit(self, event) -> None:
        self.events.append(event)


class _Driver:
    def __init__(self, serial: str | None = "SN-7") -> None:
        self.manufacturer = "Acme"
        self.model = "M1"
        self.serial = serial


class _SilentDriver:
    """Reports no identity at all."""


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    _write(tmp_path, "instruments/generic_dmm.yaml", _GENERIC)
    _write(tmp_path, "instruments/bench_dmm.yaml", _VARIANT)
    _write(tmp_path, "assets/any_file_name.yaml", _ASSET)
    return tmp_path


def _connect(monkeypatch, driver, *, role="dmm", definition="generic_dmm", pin=None, mocked=False):
    monkeypatch.setattr("testerkit.instruments.pool.load_and_connect", lambda *a, **kw: driver)
    pool = InstrumentPool(session_id=uuid4(), event_log=cast(EventLog, _Log()), channel_store=None)
    record = InstrumentRecord(
        role=role,
        instrument_id=role,
        resource_name="GPIB::1::INSTR",
        definition=definition,
        serial_number=pin,
        mocked=mocked,
    )
    pool.connect(role, record)
    return record


def test_an_asset_file_named_anything_is_found_by_serial(project, monkeypatch):
    record = _connect(monkeypatch, _Driver())

    assert record.calibration.due_date == date(2031, 1, 1)
    assert record.calibration.lab == "Lab A"


def test_renaming_the_role_does_not_change_the_asset(project, monkeypatch):
    first = _connect(monkeypatch, _Driver(), role="dmm")
    second = _connect(monkeypatch, _Driver(), role="multimeter")

    assert first.calibration == second.calibration
    assert first.calibration.due_date == date(2031, 1, 1)


def test_an_asset_of_a_definition_the_role_builds_on_is_found(project, monkeypatch):
    record = _connect(monkeypatch, _Driver(), definition="bench_dmm")

    assert record.calibration.due_date == date(2031, 1, 1)


def test_the_nearest_definition_wins(project):
    _write(
        project,
        "assets/variant_copy.yaml",
        "instrument: bench_dmm\nserial_number: SN-7\ncal_lab: Lab B\n",
    )

    found = find_instrument_asset("bench_dmm", "SN-7")

    assert found is not None and found.id == "variant_copy"


def test_no_asset_records_nothing(project, monkeypatch):
    record = _connect(monkeypatch, _Driver(serial="other"))

    assert not record.calibration


def test_a_pinned_serial_finds_the_asset_when_the_driver_reports_none(project, monkeypatch):
    with pytest.warns(UserWarning, match="could not query instrument identity"):
        record = _connect(monkeypatch, _SilentDriver(), pin="SN-7")

    assert record.calibration.lab == "Lab A"


def test_a_mocked_role_never_looks_up_an_asset(project, monkeypatch):
    record = _connect(monkeypatch, _Driver(), mocked=True, pin="SN-7")

    assert not record.calibration


def test_run_start_records_the_asset_of_a_pinned_role(project):
    from testerkit.instruments.loader import resolve_station_instruments
    from testerkit.models.station import StationDefinition

    station = StationDefinition.model_validate(
        {
            "id": "bench",
            "instruments": {
                "pinned": {"definition": "generic_dmm", "serial_number": "SN-7", "mock": False},
                "loose": {"definition": "generic_dmm", "resource_name": "GPIB::2::INSTR"},
                "mocked": {"definition": "generic_dmm", "serial_number": "SN-7", "mock": True},
            },
        }
    )

    records = resolve_station_instruments(station)

    assert records["pinned"].calibration.lab == "Lab A"
    assert not records["loose"].calibration
    assert not records["mocked"].calibration
