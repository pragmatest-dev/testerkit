"""Instrument identity and calibration models.

These models capture instrument metadata for traceability:
- InstrumentInfo: Identity queried from device (*IDN? or protocol-specific)
- CalibrationInfo: Calibration status from configuration (not queryable)
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, TypeAdapter, field_validator


class ChannelKind(StrEnum):
    """Classification for instrument channels/attributes.

    Drives event emission in InstrumentProxy:
    - read: measurement/get → writes channel; emits ``ChannelStarted`` on
      first write per (channel, session); subsequent reads are silent on
      the event log (sample data lives in ChannelStore — Position 2)
    - set: set/write → emits ``InstrumentSet``
    - control: read-write property → read side as above; emits
      ``InstrumentSet`` on set
    - configure: setup/init → emits ``InstrumentConfigure``
    """

    read = "read"
    set = "set"
    control = "control"
    configure = "configure"


class InstrumentInfo(BaseModel):
    """Instrument identity queried from device.

    For VISA instruments, this is parsed from the *IDN? response.
    For other protocols, this is populated via protocol-specific APIs.

    All fields are optional because some instruments may not report
    all identity information.
    """

    model_config = {"extra": "forbid"}

    manufacturer: str | None = None
    model: str | None = None
    serial: str | None = None
    firmware: str | None = None

    @field_validator("model", "serial", "firmware", mode="before")
    @classmethod
    def _coerce_to_str(cls, v: Any) -> str | None:
        """Coerce numeric values to string (YAML loads 2400 as int)."""
        return str(v) if v is not None else None

    def __bool__(self) -> bool:
        """Return True if any identity field is populated."""
        return any([self.manufacturer, self.model, self.serial, self.firmware])

    def matches(self, expected: InstrumentInfo) -> tuple[bool, list[str]]:
        """Check if this info matches expected, returning mismatches.

        Only compares fields that are set in expected. This allows
        partial matching (e.g., only verify serial number).

        Returns:
            Tuple of (matches, list of mismatch descriptions)
        """
        mismatches = []
        if expected.manufacturer and self.manufacturer != expected.manufacturer:
            mismatches.append(
                f"manufacturer: expected {expected.manufacturer!r}, got {self.manufacturer!r}"
            )
        if expected.model and self.model != expected.model:
            mismatches.append(f"model: expected {expected.model!r}, got {self.model!r}")
        if expected.serial and self.serial != expected.serial:
            mismatches.append(f"serial: expected {expected.serial!r}, got {self.serial!r}")
        if expected.firmware and self.firmware != expected.firmware:
            mismatches.append(f"firmware: expected {expected.firmware!r}, got {self.firmware!r}")
        return len(mismatches) == 0, mismatches


class CalibrationInfo(BaseModel):
    """Calibration status from configuration.

    This information is NOT queryable from the device - it comes from
    the instrument configuration file and is tracked by the organization's
    calibration management system.
    """

    model_config = {"extra": "forbid"}

    due_date: date | None = None
    last_cal: date | None = None
    certificate: str | None = None
    lab: str | None = None

    def __bool__(self) -> bool:
        """Return True if any calibration field is populated."""
        return any([self.due_date, self.last_cal, self.certificate, self.lab])

    def is_expired(self) -> bool:
        """Check if calibration is expired."""
        if self.due_date is None:
            return False
        return self.due_date < datetime.now(UTC).date()

    def days_until_due(self, today: date | None = None) -> int | None:
        """Return days from ``today`` (UTC) until calibration is due, or None if no due date."""
        if self.due_date is None:
            return None
        return (self.due_date - (today or datetime.now(UTC).date())).days


# Where an identity or a calibration fact came from.
SourceWord = Literal["reported", "config", "none"]


class InstrumentRecord(BaseModel):
    """Complete instrument record combining identity and calibration.

    Used by the fixture/logger to track everything about an instrument
    in a test session.
    """

    model_config = {"extra": "forbid"}

    # Station role (e.g., "dmm", "psu")
    role: str

    # Connection resource (e.g., "GPIB::16::INSTR", "Dev1")
    resource_name: str

    # Protocol (e.g., "visa", "ni", "serial")
    protocol: str = "visa"

    # Identity from device query
    info: InstrumentInfo = Field(default_factory=InstrumentInfo)

    # Calibration from config
    calibration: CalibrationInfo = Field(default_factory=CalibrationInfo)

    # Driver class path (e.g., "pymeasure.instruments.keithley.Keithley2000")
    driver: str | None = None

    # Instrument definition id (e.g., "keysight_34461a") for capability lookup
    definition: str | None = None

    # The station role's ``serial_number`` pin: the unit the role must find at its resource
    serial_number: str | None = None

    # The model an active fixture's own driver must report (the fixture definition's
    # ``model``); a role with a definition takes its model from there instead.
    declared_model: str | None = None

    # A calibration due date the driver reported through its ``cal_due`` attribute. Kept apart
    # from ``calibration`` (the asset record) so a disagreement between the two can be seen.
    reported_cal_due: date | None = None

    # Whether the driver reported an identity at connect
    identity_reported: bool = False

    # Whether this instrument is running in mock mode
    mocked: bool = False

    def identity_source(self) -> SourceWord:
        """Where the identity came from: the driver, the role's serial pin, or nowhere."""
        if self.identity_reported and (self.info.serial or not self.serial_number):
            return "reported"
        return "config" if self.serial_number else "none"

    def recorded_serial(self) -> str | None:
        """The serial number a run records: the reported one, else the role's pin. A mock is not
        the pinned unit, so it records none."""
        return self.info.serial or (None if self.mocked else self.serial_number)

    def cal_source(self) -> SourceWord:
        """Where the calibration date came from: the driver, an asset record, or nowhere."""
        if self.reported_cal_due:
            return "reported"
        return "config" if self.calibration else "none"

    def cal_due_iso(self) -> str | None:
        """The calibration due date as recorded: the driver's when reported, else the asset's."""
        due = self.reported_cal_due or self.calibration.due_date
        return due.isoformat() if due else None


class ServedIdentity(BaseModel):
    """A served role's identity check, made once where it connects, handed to each site."""

    model_config = {"extra": "forbid"}

    expected: InstrumentInfo = Field(default_factory=InstrumentInfo)  # empty when nothing compared
    actual: InstrumentInfo = Field(default_factory=InstrumentInfo)
    reported: bool = False
    mismatches: list[str] = Field(default_factory=list)


SERVED_IDENTITIES = TypeAdapter(dict[str, ServedIdentity])
