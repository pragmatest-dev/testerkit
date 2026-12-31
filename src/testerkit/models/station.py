"""Station configuration types.

Schema for ``stations/*.yaml``: a station definition, optionally building on another
one with ``base:``. Loaded through :mod:`testerkit.store`.
"""

from __future__ import annotations

from typing import Any, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema

from testerkit.config_errors import (
    ConfigError,
    ImpossibleValue,
    raise_all,
)
from testerkit.models.enums import canonical_instrument_type

_ROLE_KEY_REPLACEMENTS = {
    "resource": "resource_name",
    "catalog_ref": "definition",
    "channels": "fixture connection `instrument_channel`",
    "name": "the key is the name",
}
_STATION_KEY_REPLACEMENTS = {
    "station_type": "`base:` (the station definition this one builds on)",
    "supported_phases": "profile `stations:` / fixture `stations:`",
}


def _reject_keys(data: Any, replacements: dict[str, str]) -> None:
    if not isinstance(data, dict):
        return
    raise_all(
        [
            ConfigError(
                field=old,
                problem=f"`{old}` is no longer a key here",
                fix=f"use {new}" if old != "name" else new,
            )
            for old, new in replacements.items()
            if old in data
        ]
    )


class StationInstrumentConfig(BaseModel):
    """Single instrument entry in a station file."""

    model_config = {"extra": "forbid"}

    type: str | None = Field(
        default=None,
        description=(
            "Kind of instrument, such as `dmm`; left out, it is taken from the definition."
        ),
    )
    driver: str | None = Field(
        default=None,
        description=(
            "Driver of the instrument, as a Python import path such as "
            "`drivers.my_dmm.MyDMM`; left out, it is taken from the definition."
        ),
    )
    resource_name: str | None = Field(
        default=None, description="Address of the instrument, such as `TCPIP::192.168.1.10::INSTR`."
    )
    definition: str | None = Field(
        default=None,
        description=(
            "Instrument definition of the role: its file name in `instruments/` without "
            "`.yaml`; it gives the kind, the driver and the capabilities."
        ),
    )
    serial_number: str | None = Field(
        default=None,
        description=(
            "Serial number of the unit that must answer at the address; a run doesn't "
            "start when another unit answers."
        ),
    )
    mock: bool = Field(
        default=False,
        description=(
            "`true` uses a mock in place of this instrument, also when the run uses real hardware."
        ),
    )
    description: str | None = Field(
        default=None, description="What the instrument does on this station, as free text."
    )

    def is_mocked(self, mock_instruments: bool) -> bool:
        """Whether this role runs on a mock in a session with that ``mock_instruments``
        value. The one place where the role's ``mock:`` and the session's value meet."""
        return mock_instruments or self.mock

    mock_config: dict[str, Any] = Field(
        default_factory=dict,
        description="What the mock returns: the name of a driver method and its value.",
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_old_keys(cls, data: Any) -> Any:
        _reject_keys(data, _ROLE_KEY_REPLACEMENTS)
        return data

    @field_validator("type")
    @classmethod
    def _canonical_type(cls, value: str | None) -> str | None:
        return None if value is None else canonical_instrument_type(value)

    @model_validator(mode="after")
    def _spread_is_not_negative(self) -> Self:
        for method, answer in self.mock_config.items():
            if not (isinstance(answer, dict) and "nominal" in answer):
                continue
            sigma = answer.get("sigma")
            if isinstance(sigma, int | float) and sigma < 0:
                raise ImpossibleValue(
                    field=f"mock_config.{method}.sigma",
                    problem=(
                        f"`sigma: {sigma:g}` is below zero; the spread of a simulated reading "
                        "is 0 or more"
                    ),
                    fix=f"write `sigma: {-sigma:g}`, or remove it for the same answer every time",
                )
        return self

    @model_validator(mode="after")
    def type_or_definition_required(self) -> Self:
        """A role names its instrument class, directly or through its definition."""
        if self.type is None and self.definition is None:
            raise ValueError(
                "a role needs `type`, or a `definition` that gives one. "
                "Fix: add `type:` to the role, or name an existing instrument definition "
                "in `definition:`"
            )
        return self

    @model_validator(mode="after")
    def resource_required_for_real_hardware(self) -> Self:
        """Validate that something names the instrument when the role is not in mock mode."""
        if not self.mock and not (
            self.resource_name or self.driver or self.definition or self.serial_number
        ):
            raise ValueError(
                "Real-hardware instrument requires resource_name, driver, definition "
                "or serial_number. Set one of:\n"
                "  - resource_name: 'GPIB::1::INSTR' (PyVISA-discovered driver)\n"
                "  - driver:   'pymeasure.instruments.keithley.Keithley2400'\n"
                "  - definition: the instruments/ file that gives the driver\n"
                "  - mock:     true  (simulated instrument; resource/driver optional)"
            )
        return self


class StationDefinition(BaseModel):
    """Schema for stations/*.yaml files — all fields at root."""

    model_config = {"extra": "forbid"}

    id: SkipJsonSchema[str] = Field(exclude=True)
    name: str | None = Field(
        default=None, description="Name shown to people; left out, the file name."
    )
    base: str | None = Field(
        default=None,
        description=(
            "Station definition that this one builds on: it takes over the roles and "
            "values that this file doesn't change."
        ),
    )
    hostname: str | None = Field(
        default=None,
        description=(
            "Network name of the station's computer; a run on that computer picks this "
            "station when no option names another."
        ),
    )
    location: str | None = Field(default=None, description="Where the station is, as free text.")
    manufacturer: str | None = Field(
        default=None, description="Manufacturer of the station, saved with each run."
    )
    model: str | None = Field(
        default=None, description="Model of the station, saved with each run."
    )
    revision: str | None = Field(
        default=None, description="Revision of the station's design, as a note."
    )
    timezone: str | None = Field(
        default=None,
        description=(
            "Time zone of the station, such as `America/Los_Angeles`, for the local time "
            "of its runs; left out, the time zone of the computer."
        ),
    )
    description: str | None = Field(
        default=None, description="What the station is for, as free text."
    )
    instruments: dict[str, StationInstrumentConfig] = Field(
        default_factory=dict,
        description=(
            "Instruments of the station, by role: the name that tests use, such as `dmm`."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_old_keys(cls, data: Any) -> Any:
        _reject_keys(data, _STATION_KEY_REPLACEMENTS)
        return data

    @model_validator(mode="after")
    def _name_defaults_to_the_id(self) -> Self:
        if self.name is None:
            self.name = self.id
        return self

    @field_validator("timezone")
    @classmethod
    def _timezone_is_a_known_zone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
            raise ValueError(f"timezone {value!r} is not a known IANA zone name") from exc
        return value
