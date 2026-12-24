"""Any library's driver can be wrapped: only a clear, different identity stops a run (Y257)."""

from __future__ import annotations

import warnings
from typing import Any

import pytest

from testerkit.instruments.base import Instrument
from testerkit.instruments.lifecycle import IdentityMismatch, check_identity, disconnect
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


@pytest.mark.parametrize("reply", ["Acme,OTHER,SN1,1.0", "Acme,M1,SN9,1.0", "Acme,M1,SN9"])
def test_a_clear_different_identity_stops(reply: str) -> None:
    with pytest.raises(IdentityMismatch):
        check_identity(Answers(reply), "dmm", _record(), _DECLARED)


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
