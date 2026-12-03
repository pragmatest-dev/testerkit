"""A driver that reports `cal_due` has it read at connect; otherwise nothing is read (L6-3)."""

from __future__ import annotations

from datetime import date, datetime
from typing import cast
from uuid import uuid4

import pytest

from testerkit.config_errors import ConfigWarning
from testerkit.data.event_log import EventLog
from testerkit.data.events import InstrumentConnected
from testerkit.instruments.pool import InstrumentPool
from testerkit.models.instrument import CalibrationInfo, InstrumentRecord

# A reported date alone is not a record, so these roles also warn about the missing record.
pytestmark = pytest.mark.filterwarnings(
    "ignore:.*(no calibration record|identity_source. none):testerkit.config_errors.ConfigWarning"
)


class _Log:
    def __init__(self) -> None:
        self.events: list = []

    def emit(self, event) -> None:
        self.events.append(event)


class _Driver:
    manufacturer = "Acme"
    model = "M1"
    serial = "S1"

    def __init__(self, cal_due=None, has_attr=True) -> None:
        self.queried: list[str] = []
        if has_attr:
            self.cal_due = cal_due

    def query(self, text: str) -> str:  # pragma: no cover - must never be called for cal_due
        self.queried.append(text)
        return ""


class _RaisingDriver(_Driver):
    @property
    def cal_due(self):
        raise TimeoutError("instrument did not answer")


def _connect(monkeypatch, driver, calibration=None, mocked=False):
    monkeypatch.setattr("testerkit.instruments.pool.load_and_connect", lambda *a, **kw: driver)
    log = _Log()
    pool = InstrumentPool(session_id=uuid4(), event_log=cast(EventLog, log), channel_store=None)
    record = InstrumentRecord(
        role="dmm",
        instrument_id="dmm",
        resource_name="GPIB::1::INSTR",
        calibration=calibration or CalibrationInfo(),
        mocked=mocked,
    )
    pool.connect("dmm", record)
    connected = [e for e in log.events if isinstance(e, InstrumentConnected)]
    return record, connected[-1]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (date(2030, 5, 1), date(2030, 5, 1)),
        (datetime(2030, 5, 1, 12, 0), date(2030, 5, 1)),
        ("2030-05-01", date(2030, 5, 1)),
    ],
)
def test_a_reported_cal_due_is_read(monkeypatch, value, expected):
    record, event = _connect(monkeypatch, _Driver(cal_due=value))

    assert record.reported_cal_due == expected
    assert event.cal_due == expected.isoformat()


def test_the_reported_date_does_not_overwrite_the_asset_date(monkeypatch):
    asset = CalibrationInfo(due_date=date(2031, 1, 1))

    with pytest.warns(ConfigWarning, match="conflicts with the record"):
        record, event = _connect(monkeypatch, _Driver(cal_due=date(2030, 5, 1)), calibration=asset)

    assert record.calibration.due_date == date(2031, 1, 1)
    assert record.reported_cal_due == date(2030, 5, 1)
    assert event.cal_due == "2030-05-01"


def test_no_attribute_reads_nothing_and_queries_nothing(monkeypatch):
    driver = _Driver(has_attr=False)

    record, event = _connect(monkeypatch, driver)

    assert record.reported_cal_due is None
    assert event.cal_due is None
    assert driver.queried == []


def test_a_value_that_is_not_a_date_is_ignored(monkeypatch):
    record, _ = _connect(monkeypatch, _Driver(cal_due="soon"))

    assert record.reported_cal_due is None


def test_an_attribute_that_raises_is_treated_as_absent(monkeypatch):
    record, _ = _connect(monkeypatch, _RaisingDriver(has_attr=False))

    assert record.reported_cal_due is None
