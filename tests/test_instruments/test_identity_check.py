"""A role's declared identity is checked at connect and a mismatch stops the run (L5-3)."""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import cast
from uuid import uuid4

import pytest
from click.testing import CliRunner

from testerkit.cli import main
from testerkit.config_errors import ConfigError
from testerkit.data.event_log import EventLog
from testerkit.data.events import IdentityVerified
from testerkit.instruments.lifecycle import IdentityMismatch, IdentityUnanswered
from testerkit.instruments.loader import check_identical_models_are_pinned
from testerkit.instruments.pool import InstrumentPool
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.station import StationDefinition

_DEFINITION = "manufacturer: Acme\nmodel: M1\ntype: dmm\n"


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
    """A driver that reports its identity through typed attributes."""

    def __init__(
        self,
        manufacturer: str | None = "Other Maker",
        model: str | None = "M1",
        serial: str | None = "SN1",
    ) -> None:
        self.manufacturer = manufacturer
        self.model = model
        self.serial = serial
        self.disconnected = False

    def disconnect(self) -> None:
        self.disconnected = True


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "acme_m1.yaml").write_text(_DEFINITION)
    return tmp_path


def _connect(driver, *, definition: str | None = "acme_m1", pin=None, mocked=False, log=None):
    log = log if log is not None else _Log()
    pool = InstrumentPool(session_id=uuid4(), event_log=cast(EventLog, log), channel_store=None)
    record = InstrumentRecord(
        role="dmm",
        resource_name="GPIB::16::INSTR",
        definition=definition,
        serial_number=pin,
        mocked=mocked,
    )
    return pool, record, log


def _patched(monkeypatch, driver):
    monkeypatch.setattr("testerkit.instruments.pool.load_and_connect", lambda *a, **kw: driver)


def _identity_events(log) -> list[IdentityVerified]:
    return [e for e in log.events if isinstance(e, IdentityVerified)]


def test_matching_model_connects_and_records_one_event(project, monkeypatch):
    _patched(monkeypatch, _Driver(model="m1 "))
    pool, record, log = _connect(None)

    pool.connect("dmm", record)

    (event,) = _identity_events(log)
    assert event.matches is True
    assert event.expected == {"model": "M1"}
    assert event.actual["model"] == "m1 "


def test_manufacturer_is_recorded_never_compared(project, monkeypatch):
    _patched(monkeypatch, _Driver(manufacturer="Totally Different Inc"))
    pool, record, log = _connect(None)

    pool.connect("dmm", record)

    (event,) = _identity_events(log)
    assert event.matches is True
    assert event.actual["manufacturer"] == "Totally Different Inc"
    assert "manufacturer" not in event.expected


def test_wrong_model_stops_the_run_and_the_error_names_everything(project, monkeypatch):
    _patched(monkeypatch, _Driver(model="OTHER"))
    pool, record, log = _connect(None)

    with pytest.raises(IdentityMismatch) as err:
        pool.connect("dmm", record)

    text = str(err.value)
    assert "dmm" in text
    assert "'M1'" in text
    assert "'OTHER'" in text
    assert "GPIB::16::INSTR" in text
    assert "Fix:" in text
    (event,) = _identity_events(log)
    assert event.matches is False
    assert event.mismatches
    assert "dmm" not in pool.active


def test_mismatch_stops_in_every_phase(project, monkeypatch):
    monkeypatch.setenv("TESTERKIT_PHASE", "development")
    _patched(monkeypatch, _Driver(model="OTHER"))
    pool, record, _ = _connect(None)

    with pytest.raises(IdentityMismatch):
        pool.connect("dmm", record)


def test_serial_pin_is_compared(project, monkeypatch):
    _patched(monkeypatch, _Driver(serial="SN-OTHER"))
    pool, record, log = _connect(None, pin="SN-0042")

    with pytest.raises(IdentityMismatch) as err:
        pool.connect("dmm", record)

    assert "'SN-0042'" in str(err.value)
    assert "'SN-OTHER'" in str(err.value)


def test_serial_pin_that_matches_connects(project, monkeypatch):
    _patched(monkeypatch, _Driver(serial="SN-0042"))
    pool, record, log = _connect(None, pin="SN-0042")

    pool.connect("dmm", record)

    assert _identity_events(log)[0].expected == {"model": "M1", "serial": "SN-0042"}


def test_nothing_declared_is_recorded_unchecked_without_a_warning(project, monkeypatch):
    _patched(monkeypatch, _Driver(model="ANYTHING"))
    pool, record, log = _connect(None, definition=None)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        warnings.filterwarnings("ignore", message=".*no calibration record")  # not the point
        pool.connect("dmm", record)

    (event,) = _identity_events(log)
    assert event.expected == {}
    assert event.matches is True


def test_a_declared_identity_the_driver_cannot_report_warns_and_is_unchecked(project, monkeypatch):
    _patched(monkeypatch, object())
    pool, record, log = _connect(None)

    with pytest.warns(UserWarning, match="could not query instrument identity"):
        pool.connect("dmm", record)

    (event,) = _identity_events(log)
    assert event.expected == {}
    assert event.actual == {}
    assert "dmm" in pool.active


def test_a_mismatch_records_what_the_instrument_reported(project, monkeypatch):
    _patched(monkeypatch, _Driver(model="OTHER", serial="SNX"))
    pool, record, log = _connect(None)

    with pytest.raises(IdentityMismatch):
        pool.connect("dmm", record)

    (event,) = _identity_events(log)
    assert event.actual["model"] == "OTHER"
    assert event.actual["serial"] == "SNX"


def test_a_mismatch_disconnects_the_driver_and_leaves_it_out_of_the_pool(project, monkeypatch):
    driver = _Driver(model="OTHER")
    _patched(monkeypatch, driver)
    pool, record, _ = _connect(None)

    with pytest.raises(IdentityMismatch):
        pool.connect("dmm", record)

    assert driver.disconnected is True
    assert "dmm" not in pool.active


def test_mocked_roles_are_not_checked_and_record_nothing(project):
    pool, record, log = _connect(None, mocked=True)

    pool.connect("dmm", record)

    assert _identity_events(log) == []


def test_connecting_twice_records_one_event(project, monkeypatch):
    _patched(monkeypatch, _Driver())
    pool, record, log = _connect(None)

    pool.connect("dmm", record)
    pool.connect("dmm", record)

    assert len(_identity_events(log)) == 1


def _station(roles: dict) -> StationDefinition:
    return StationDefinition(id="bench", instruments=roles)


def test_two_roles_of_one_definition_with_no_pin_is_a_config_error(project):
    station = _station(
        {
            "dmm_a": {"definition": "acme_m1", "driver": "x.Y"},
            "dmm_b": {"definition": "acme_m1", "driver": "x.Y"},
        }
    )

    with pytest.raises(ConfigError) as err:
        check_identical_models_are_pinned(station, mock_all=False)

    assert "dmm_a" in str(err.value) and "dmm_b" in str(err.value)
    assert "resource_name" in str(err.value)


def test_two_definitions_of_one_model_unpinned_is_an_error(project):
    for name in ("dmm_a", "dmm_b"):
        (project / "instruments" / f"{name}.yaml").write_text(
            "manufacturer: Keysight\nmodel: 34461A\ntype: dmm\n"
        )
    station = _station(
        {
            "a": {"definition": "dmm_a", "driver": "x.Y"},
            "b": {"definition": "dmm_b", "driver": "x.Y"},
        }
    )

    with pytest.raises(ConfigError) as err:
        check_identical_models_are_pinned(station, mock_all=False)

    assert "'a'" in str(err.value) and "'b'" in str(err.value)
    assert "34461A" in str(err.value)


def test_a_resource_name_or_serial_pin_tells_two_roles_apart(project):
    station = _station(
        {
            "dmm_a": {"definition": "acme_m1", "resource_name": "GPIB::1::INSTR"},
            "dmm_b": {"definition": "acme_m1", "serial_number": "SN2"},
        }
    )

    check_identical_models_are_pinned(station, mock_all=False)


def test_mocked_roles_are_not_checked_for_duplicates():
    roles = {
        "dmm_a": {"definition": "acme_m1", "mock": True},
        "dmm_b": {"definition": "acme_m1", "mock": True},
    }
    check_identical_models_are_pinned(_station(roles), mock_all=False)

    real = {name: {"definition": "acme_m1", "driver": "x.Y"} for name in ("a", "b")}
    check_identical_models_are_pinned(_station(real), mock_all=True)


class _Idn:
    def __init__(self, reply: str, **attributes: str | None) -> None:
        self.reply = reply
        for name, value in attributes.items():
            setattr(self, name, value)

    def query(self, command: str) -> str:
        return self.reply


@pytest.mark.parametrize(
    "driver",
    [
        _Driver(manufacturer=None, model=None, serial=None),
        _Driver(manufacturer="", model="  ", serial=""),
        _Idn(""),
        _Idn(" , , "),
    ],
    ids=["none", "blank", "empty reply", "blank reply"],
)
def test_an_empty_identity_is_no_answer(project, monkeypatch, driver):
    _patched(monkeypatch, driver)
    _, record, log = _connect(None)
    strict = InstrumentPool(
        session_id=uuid4(),
        event_log=cast(EventLog, log),
        channel_store=None,
        require_identity_answer=True,
    )

    with pytest.raises(IdentityUnanswered, match="every identity field is empty"):
        strict.connect("dmm", record)

    pool, record, _ = _connect(None)
    with pytest.warns(UserWarning, match="every identity field is empty"):
        pool.connect("dmm", record)
    assert record.identity_source() == "none"


@pytest.mark.parametrize(
    "driver",
    [
        _Driver(manufacturer=None, serial="OTHER"),
        _Idn(",M1,OTHER", manufacturer=None, model=None, serial=None),
        _Idn("", serial="OTHER"),
    ],
    ids=["attributes", "reply", "attribute beside an empty reply"],
)
def test_a_reported_serial_is_compared_when_other_fields_are_missing(project, monkeypatch, driver):
    _patched(monkeypatch, driver)
    pool, record, _ = _connect(None, definition=None, pin="PIN-vm")

    with pytest.raises(IdentityMismatch, match="expected 'PIN-vm', found 'OTHER'"):
        pool.connect("dmm", record)


def test_a_serial_port_attribute_is_not_an_identity_field(project, monkeypatch):
    driver = type("Port", (), {"serial": object()})()
    _patched(monkeypatch, driver)
    pool, record, _ = _connect(None, definition=None)

    pool.connect("dmm", record)

    assert record.identity_reported is False


def test_station_check_reports_every_role_that_does_not_answer(project):
    (project / "silent_drivers.py").write_text(
        "class VisaIOError(Exception):\n    pass\n\n\n"
        "class Dead:\n    def __init__(self, resource_name=''):\n        pass\n\n"
        "    def query(self, command):\n        raise BrokenPipeError('broken pipe')\n\n\n"
        "class Timeout(Dead):\n    def query(self, command):\n"
        "        raise VisaIOError('VI_ERROR_TMO')\n\n\n"
        "class Good(Dead):\n    def query(self, command):\n        return 'Acme,M1,SN1,1'\n"
    )
    (project / "stations").mkdir()
    (project / "stations" / "bench.yaml").write_text(
        "instruments:\n"
        + "".join(
            f"  {name}:\n    type: dmm\n    driver: silent_drivers.{driver}\n"
            f"    resource_name: ADDR-{name}\n"
            for name, driver in (("dead", "Dead"), ("slow", "Timeout"), ("good", "Good"))
        )
    )

    result = CliRunner().invoke(main, ["station", "check", "bench"])

    assert result.exit_code == 1, result.output
    assert "dead: not reachable: dead: the instrument at 'ADDR-dead' did not" in result.output
    assert "slow: not reachable" in result.output and "VI_ERROR_TMO" in result.output
    assert "good: reachable; identity reported" in result.output


def test_a_role_built_on_a_copied_template_connects_to_any_model(project, monkeypatch):
    from testerkit.store import copy_instrument_template

    copy_instrument_template("generic_dmm", "bench_dmm", project_root=project)
    _patched(monkeypatch, _Driver(model="34461A"))
    pool, record, log = _connect(None, definition="bench_dmm")

    pool.connect("dmm", record)

    (event,) = _identity_events(log)
    assert event.matches is True
    assert event.expected == {}
    assert "dmm" in pool.active
