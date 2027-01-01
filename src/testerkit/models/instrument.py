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
    - configure: setup/init → emits ``InstrumentConfigured``
    """

    read = "read"
    set = "set"
    control = "control"
    configure = "configure"


class SearchProblem(BaseModel):
    """Why a discovery source could not search, or could not search everything."""

    searched: bool = Field(description="False when the source did not search at all.")
    message: str = Field(description="What is missing and the command that installs it.")


class InstrumentInfo(BaseModel):
    """Instrument identity queried from device.

    For VISA instruments, this is parsed from the *IDN? response.
    For other protocols, this is populated via protocol-specific APIs.

    All fields are optional because some instruments may not report
    all identity information.
    """

    model_config = {"extra": "forbid"}

    manufacturer: str | None = Field(
        default=None, description="Manufacturer that the instrument reported."
    )
    model: str | None = Field(default=None, description="Model that the instrument reported.")
    serial: str | None = Field(
        default=None, description="Serial number that the instrument reported."
    )
    firmware: str | None = Field(
        default=None, description="Firmware version that the instrument reported."
    )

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

    due: date | None = Field(default=None, description="Date on which the calibration expires.")
    last: date | None = Field(default=None, description="Date of the last calibration.")
    certificate: str | None = Field(
        default=None, description="Number or name of the calibration certificate."
    )
    lab: str | None = Field(default=None, description="Laboratory that did the calibration.")

    def __bool__(self) -> bool:
        """Return True if any calibration field is populated."""
        return any([self.due, self.last, self.certificate, self.lab])

    def is_expired(self) -> bool:
        """Check if calibration is expired."""
        if self.due is None:
            return False
        return self.due < datetime.now(UTC).date()

    def days_until_due(self, today: date | None = None) -> int | None:
        """Return days from ``today`` (UTC) until calibration is due, or None if no due date."""
        if self.due is None:
            return None
        return (self.due - (today or datetime.now(UTC).date())).days


# Where an identity or a calibration fact came from.
SourceWord = Literal["reported", "config", "none"]


class InstrumentRecord(BaseModel):
    """Complete instrument record combining identity and calibration.

    Used by the fixture/logger to track everything about an instrument
    in a test session.
    """

    model_config = {"extra": "forbid"}

    role: str = Field(description="Role of the instrument on the station, such as `dmm`.")

    resource_name: str = Field(description="Address of the instrument.")

    protocol: str = Field(
        default="visa", description="How the instrument is connected, such as `visa` or `serial`."
    )

    info: InstrumentInfo = Field(
        default_factory=InstrumentInfo, description="What the instrument reported about itself."
    )

    calibration: CalibrationInfo = Field(
        default_factory=CalibrationInfo, description="Calibration from the instrument's asset file."
    )

    driver: str | None = Field(default=None, description="Import path of the driver.")

    definition: str | None = Field(
        default=None,
        description="Instrument definition of the role: its file name without `.yaml`.",
    )

    # The station role's ``serial_number`` pin: the unit the role must find at its resource
    serial_number: str | None = Field(
        default=None, description="Serial number of the unit that must answer at the address."
    )

    declared_model: str | None = Field(
        default=None, description="Model that the driver of a fixture's controller must report."
    )

    # A calibration due date the driver reported through its ``cal_due`` attribute. Kept apart
    # from ``calibration`` (the asset record) so a disagreement between the two can be seen.
    reported_cal_due: date | None = Field(
        default=None,
        description="Date on which the calibration expires, as the driver reported it.",
    )

    identity_reported: bool = Field(
        default=False, description="True when the instrument reported who it is."
    )

    mocked: bool = Field(
        default=False, description="True when a mock was used in place of the instrument."
    )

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
        due = self.reported_cal_due or self.calibration.due
        return due.isoformat() if due else None


class ServedIdentity(BaseModel):
    """A served role's identity check, made once where it connects, handed to each site."""

    model_config = {"extra": "forbid"}

    expected: InstrumentInfo = Field(default_factory=InstrumentInfo)  # empty when nothing compared
    actual: InstrumentInfo = Field(default_factory=InstrumentInfo)
    reported: bool = False
    mismatches: list[str] = Field(default_factory=list)


SERVED_IDENTITIES = TypeAdapter(dict[str, ServedIdentity])
