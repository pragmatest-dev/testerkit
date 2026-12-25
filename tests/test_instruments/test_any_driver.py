"""Any library's driver can be wrapped: only a clear, different identity stops a run (Y257)."""

from __future__ import annotations

import warnings
from typing import Any
from unittest.mock import MagicMock

import pytest
from pyvisa.resources import MessageBasedResource

from testerkit.execution.identity import read_fixture_reported_serial
from testerkit.execution.run_scope import instrument_info_fields
from testerkit.instruments.base import Instrument
from testerkit.instruments.lifecycle import IdentityMismatch, check_identity, disconnect
from testerkit.instruments.visa import VisaInstrument
from testerkit.models.instrument import InstrumentInfo, InstrumentRecord


class VisaIOError(Exception):
    """Like pyvisa's: not an OSError or a RuntimeError."""


class Plain:
    pass


class NotScpi:
    def query(self, command: str) -> str:
        raise ValueError(f"unknown command {command!r}")


class VisaTimeout:
    def query(self, command: str) -> str:
        raise VisaIOError("VI_ERROR_TMO")


class ErrorText:
    def query(self, command: str) -> str:
        return '-113,"Undefined header"'


class Bytes:
    def query(self, command: str) -> bytes:
        return b"Acme,OTHER,SN9,1.0"


class Database:
    def query(self, table: str, where: str) -> list[str]:
        return []


class EmptyFields:
    manufacturer = model = serial = None


class ModelIsASetting:
    model = "fast"


class SerialIsAPort:
    manufacturer = "Acme"
    serial = "COM3"


class MethodsNotFields:
    def manufacturer(self) -> str:
        return "Acme"

    def model(self) -> str:
        return "OTHER"


class PropertyRaises:
    @property
    def manufacturer(self) -> str:
        raise VisaIOError("VI_ERROR_TMO")

    @property
    def cal_due(self) -> str:
        raise VisaIOError("VI_ERROR_TMO")


class QueryPropertyRaises:
    @property
    def query(self) -> str:
        raise VisaIOError("VI_ERROR_TMO")


class AnswersToAnyName:
    def __getattr__(self, name: str) -> str:
        raise KeyError(name)


class ErrorTextWithCommas:
    def query(self, command: str) -> str:
        return "ERROR, unknown command, try HELP"


class NeverFilledIn(Instrument):
    def connect(self) -> None: ...

    def disconnect(self) -> None: ...


class Answers:
    def __init__(self, reply: str) -> None:
        self.reply = reply

    def query(self, command: str) -> str:
        return self.reply


_DECLARED = InstrumentInfo(model="M1", serial="SN1")


def _record() -> InstrumentRecord:
    return InstrumentRecord(role="dmm", resource_name="R1", serial_number="SN1")


@pytest.mark.parametrize(
    "driver_class",
    [
        Plain,
        NotScpi,
        VisaTimeout,
        ErrorText,
        Bytes,
        Database,
        EmptyFields,
        ModelIsASetting,
        SerialIsAPort,
        MethodsNotFields,
        PropertyRaises,
        QueryPropertyRaises,
        AnswersToAnyName,
        ErrorTextWithCommas,
        NeverFilledIn,
    ],
)
def test_a_driver_that_reports_no_clear_identity_runs_on_the_file(
    driver_class: type[Any],
) -> None:
    record = _record()
    with pytest.warns(UserWarning, match="model / serial number was not verified"):
        compared = check_identity(driver_class(), "dmm", record, _DECLARED)

    assert compared == InstrumentInfo()
    assert record.identity_source() == "config"
    assert record.info.serial is None


def test_nothing_declared_and_nothing_reported_says_nothing() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        check_identity(
            NotScpi(), "dmm", InstrumentRecord(role="dmm", resource_name="R1"), InstrumentInfo()
        )


@pytest.mark.parametrize("reply", ["Acme,OTHER,SN1,1.0", "Acme,M1,SN9,1.0", "Acme,M1,SN9,"])
def test_a_clear_different_identity_stops(reply: str) -> None:
    with pytest.raises(IdentityMismatch):
        check_identity(Answers(reply), "dmm", _record(), _DECLARED)


class Attributes:
    def __init__(self, model: Any, serial: Any) -> None:
        self.manufacturer = "Acme"
        self.model = model
        self.serial = serial


@pytest.mark.parametrize(("model", "serial"), [("OTHER", "SN1"), ("M1", "SN9"), ("M1", 999)])
def test_a_clear_different_identity_in_the_attributes_stops(model: Any, serial: Any) -> None:
    with pytest.raises(IdentityMismatch):
        check_identity(Attributes(model, serial), "dmm", _record(), _DECLARED)


def test_a_model_and_serial_kept_as_numbers_are_read_as_text() -> None:
    record = InstrumentRecord(role="dmm", resource_name="R1", serial_number="123")
    declared = InstrumentInfo(model="2400", serial="123")

    assert check_identity(Attributes(2400, 123), "dmm", record, declared) == declared
    assert record.identity_source() == "reported"


def test_an_unclear_identity_can_confirm_but_not_contradict() -> None:
    record = _record()
    check_identity(Answers("Acme, Inc.,M1,SN1,1.0"), "dmm", record, InstrumentInfo(serial="M1"))
    assert record.info.serial == "M1"  # five fields: which is which is a guess, and it agreed

    with pytest.warns(UserWarning, match="model / serial number was not verified"):
        check_identity(Answers("Acme, Inc.,M1,SN1,1.0"), "dmm", _record(), _DECLARED)

    with pytest.warns(UserWarning, match="declared model was not verified"):
        check_identity(Attributes(None, "SN1"), "dmm", record, _DECLARED)
    assert record.identity_source() == "reported"


def test_the_run_records_the_serial_from_the_file_but_not_for_a_mock() -> None:
    record = _record()
    assert instrument_info_fields(record, connected=True)["serial_number"] == "SN1"
    assert instrument_info_fields(record, connected=False)["serial_number"] is None
    record.mocked = True
    assert instrument_info_fields(record, connected=True)["serial_number"] is None


def test_the_warning_names_an_unclear_different_answer() -> None:
    with pytest.warns(
        UserWarning, match=r"not verified \(it may have answered serial number 'SN9'"
    ):
        check_identity(Answers("Acme,M1,SN9"), "dmm", _record(), _DECLARED)


@pytest.mark.parametrize(
    ("driver", "serial"),
    [
        (Attributes("M1", "FX7"), "FX7"),
        (SerialIsAPort(), None),
        (Answers("Acme,M1,FX7,1.0"), "FX7"),
        (ErrorTextWithCommas(), None),
        (Plain(), None),
    ],
)
def test_a_fixture_serial_is_read_only_from_a_clear_identity(
    driver: Any, serial: str | None
) -> None:
    assert read_fixture_reported_serial(driver) == serial


@pytest.mark.parametrize(
    ("reply", "model"), [('-113,"Undefined header"', None), ("Acme,M1,0,1.0", "M1")]
)
def test_a_visa_driver_takes_only_a_standard_reply(
    monkeypatch: pytest.MonkeyPatch, reply: str, model: str | None
) -> None:
    resource = MagicMock(spec=MessageBasedResource)
    manager = MagicMock()
    manager.open_resource.return_value = resource
    resource.query.return_value = reply
    monkeypatch.setattr("testerkit.instruments.visa.pyvisa.ResourceManager", lambda: manager)
    driver = VisaInstrument("GPIB0::1::INSTR")
    driver.connect()

    assert (driver.model, driver.serial) == (model, None)
    with pytest.warns(UserWarning, match="serial number was not verified"):
        check_identity(driver, "dmm", _record(), _DECLARED)


@pytest.mark.parametrize("stop", [KeyboardInterrupt, SystemExit])
def test_a_stop_during_disconnect_still_gets_through(stop: type[BaseException]) -> None:
    class Stopped:
        def disconnect(self) -> None:
            raise stop

    with pytest.raises(stop):
        disconnect(Stopped(), "dmm")


@pytest.mark.parametrize("reply", ["Acme,M1,0,1.0", "Acme,M1,,1.0"])
def test_a_serial_the_instrument_does_not_have_is_unverified(reply: str) -> None:
    record = _record()
    with pytest.warns(UserWarning, match="declared serial number was not verified"):
        compared = check_identity(Answers(reply), "dmm", record, _DECLARED)

    assert compared == InstrumentInfo(model="M1")
    assert record.identity_source() == "config"


@pytest.mark.parametrize("action", ["always", "error"])
def test_a_failing_disconnect_never_raises(action: Any) -> None:
    class Stuck:
        def disconnect(self) -> None:
            raise VisaIOError("VI_ERROR_CONN_LOST")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter(action)
        disconnect(Stuck(), "dmm", "R1")

    if action == "always":
        assert "instrument 'dmm' at 'R1': VisaIOError" in str(caught[0].message)
