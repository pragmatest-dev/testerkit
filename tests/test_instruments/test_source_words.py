"""`identity_source` and `cal_source` say where each fact came from (L6-4).

identity_source: reported (the driver reported identity), config (no report; the role's
serial pin), none. cal_source: reported (driver `cal_due`), config (an asset record), none.
Eight of the nine pairs are reachable; (none, config) is not, because an asset is found by
serial and no report plus no pin leaves no serial.
"""

from __future__ import annotations

import warnings
from datetime import date
from pathlib import Path
from typing import cast
from uuid import uuid4

import pytest

from testerkit.data.backends._event_accumulator import fold_instrument_events
from testerkit.data.event_log import EventLog
from testerkit.data.events import InstrumentConnected
from testerkit.instruments.pool import InstrumentPool
from testerkit.models.instrument import InstrumentRecord

_ASSET = "instrument: acme_m1\nserial_number: SN-1\ncal_due: 2031-01-01\n"


class _Log:
    def __init__(self) -> None:
        self.events: list = []

    def emit(self, event) -> None:
        self.events.append(event)


def _driver(*, reports: bool, cal_due: date | None):
    class _D:
        pass

    d = _D()
    if reports:
        d.manufacturer = "Acme"  # type: ignore[attr-defined]
        d.model = "M1"  # type: ignore[attr-defined]
        d.serial = "SN-1"  # type: ignore[attr-defined]
    if cal_due is not None:
        d.cal_due = cal_due  # type: ignore[attr-defined]
    return d


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "acme_m1.yaml").write_text(
        "manufacturer: Acme\nmodel: M1\ntype: dmm\n"
    )
    return tmp_path


def _run(project, monkeypatch, *, reports, pin, cal_due, asset, mocked=False):
    if asset:
        (project / "assets").mkdir(exist_ok=True)
        (project / "assets" / "copy.yaml").write_text(_ASSET)
    driver = _driver(reports=reports, cal_due=cal_due)
    monkeypatch.setattr("testerkit.instruments.pool.load_and_connect", lambda *a, **kw: driver)
    log = _Log()
    pool = InstrumentPool(session_id=uuid4(), event_log=cast(EventLog, log), channel_store=None)
    record = InstrumentRecord(
        role="dmm",
        instrument_id="dmm",
        resource_name="GPIB::1::INSTR",
        definition="acme_m1",
        serial_number=pin,
        mocked=mocked,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # a silent driver with a pin warns: not verified
        pool.connect("dmm", record)
    events = [e for e in log.events if isinstance(e, InstrumentConnected)]
    (entry,) = fold_instrument_events(events)
    return entry


_COMBOS = [
    # (reports, pin, cal_due, asset, identity_source, cal_source)
    (True, None, date(2030, 1, 1), True, "reported", "reported"),
    (True, None, None, True, "reported", "config"),
    (True, None, None, False, "reported", "none"),
    (False, "SN-1", date(2030, 1, 1), False, "config", "reported"),
    (False, "SN-1", None, True, "config", "config"),
    (False, "SN-1", None, False, "config", "none"),
    (False, None, date(2030, 1, 1), False, "none", "reported"),
    (False, None, None, False, "none", "none"),
]


@pytest.mark.parametrize(("reports", "pin", "cal_due", "asset", "identity", "cal"), _COMBOS)
def test_every_reachable_pair_reads_back_through_instruments(
    project, monkeypatch, reports, pin, cal_due, asset, identity, cal
):
    entry = _run(project, monkeypatch, reports=reports, pin=pin, cal_due=cal_due, asset=asset)

    assert entry["identity_source"] == identity
    assert entry["cal_source"] == cal


def test_no_report_and_no_pin_finds_no_asset_even_when_one_exists(project, monkeypatch):
    entry = _run(project, monkeypatch, reports=False, pin=None, cal_due=None, asset=True)

    assert (entry["identity_source"], entry["cal_source"]) == ("none", "none")


def test_a_mocked_role_follows_the_same_rule_and_has_no_calibration(project, monkeypatch):
    pinned = _run(
        project, monkeypatch, reports=False, pin="SN-1", cal_due=None, asset=True, mocked=True
    )

    assert (pinned["identity_source"], pinned["cal_source"]) == ("config", "none")


def test_the_declared_event_carries_the_words(project):
    from types import SimpleNamespace

    from testerkit.execution.instrument_events import emit_instrument_events

    log = _Log()
    scope = SimpleNamespace(_session_id=uuid4(), test_run=SimpleNamespace(id=uuid4()))
    record = InstrumentRecord(
        role="dmm", instrument_id="dmm", resource_name="X", definition="acme_m1", serial_number="S"
    )

    emit_instrument_events(scope, log, {"dmm": record})  # type: ignore[arg-type]

    (declared,) = log.events
    assert (declared.identity_source, declared.cal_source) == ("config", "none")
