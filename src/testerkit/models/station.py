"""Station configuration types.

Schema for ``stations/*.yaml``: a station definition, optionally building on another
one with ``base:``. Loaded through :mod:`testerkit.store`.
"""

from __future__ import annotations

from typing import Any, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema

from testerkit.config_errors import ConfigError, ImpossibleValue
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
    for old, new in replacements.items():
        if old in data:
            raise ConfigError(
                field=old,
                problem=f"`{old}` is no longer a key here",
                fix=f"use {new}" if old != "name" else new,
            )


class StationInstrumentConfig(BaseModel):
    """Single instrument entry in a station file."""

    model_config = {"extra": "forbid"}

    # Advisory instrument class; left out, it is filled from the role's definition at load.
    type: str | None = None
    driver: str | None = None  # Optional: a real role may take it from its definition
    resource_name: str | None = None
    definition: str | None = None
    serial_number: str | None = None
    mock: bool = False
    description: str | None = None
    mock_config: dict[str, Any] = Field(default_factory=dict)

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
    # A readable label; defaults to the id (the file name).
    name: str | None = None
    # The station definition this one builds on (``base:``): its roles and plain values are
    # inherited, the variant adds, replaces or removes roles.
    base: str | None = None
    # Hostname of the bench machine running this station. When set,
    # the session-start resolver auto-matches against
    # ``socket.gethostname()`` so operators don't need to pass
    # ``--station=<id>`` on the matching machine.
    hostname: str | None = None
    location: str | None = None
    # The station as a product: recorded on every run as ``station_manufacturer`` and
    # ``station_model``; ``revision`` labels the design.
    manufacturer: str | None = None
    model: str | None = None
    revision: str | None = None
    # IANA zone name (e.g. "America/Los_Angeles") of the station's site. When set, new runs
    # take their local-time offset and zone name from it instead of from the machine's clock
    # settings (a container or CI machine on UTC). Affects runs started after the edit only.
    timezone: str | None = None
    description: str | None = None
    instruments: dict[str, StationInstrumentConfig] = Field(default_factory=dict)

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
