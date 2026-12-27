"""Instrument catalog entry model.

Defines the schema for structured capability data for real instruments.
Catalog entries describe what a specific make/model of instrument can do,
independent of any particular project, driver, or station configuration.

3-tier architecture:
    catalog/keysight_34461a.yaml       <- Universal: "what can this MODEL do"
    instruments/dmm_bench_001.yaml     <- Unit-specific: serial, calibration, catalog_ref
    stations/bench_01.yaml             <- Project-local: role, driver, resource
"""

from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema

from testerkit.config_errors import ConfigError
from testerkit.models.capability import Attribute, ChannelTopology, InstrumentCapability
from testerkit.models.enums import canonical_instrument_type

__all__ = ["InstrumentDefinition"]


class InstrumentDefinition(BaseModel):
    """Structured capability data for a specific instrument make/model.

    This is the universal tier — it describes what an instrument MODEL can do,
    not what a specific unit is or where it lives.

    The optional ``driver`` field is a catalog-level default for the instrument
    driver class (e.g., ``"pymeasure.instruments.keithley.Keithley2400"``).
    Station config can override it; if absent there, the catalog value is used
    as a fallback by the instrument pool loader.

    Channels use structured ``ChannelTopology`` dicts describing physical
    terminals, connector types, and ground topology.

    Example YAML:
        id: keysight_34461a
        manufacturer: Keysight
        model: "34461A"
        name: "Keysight 34461A Digital Multimeter"
        type: dmm
        interfaces: [usb, lan, gpib]
        channels:
          "1":
            terminals: [hi, lo]
            connector: binding_post
            ground: shared
        capabilities:
          - function: dc_voltage
            direction: input
            signals:
              voltage:
                range: {low: 0.0001, high: 1000, unit: V}
                accuracy: {pct_reading: 0.0035, pct_range: 0.0006}
                resolution: {digits: 6.5}
    """

    model_config = {"extra": "forbid"}

    id: SkipJsonSchema[str] = Field(exclude=True)
    manufacturer: str = Field(description="Manufacturer of the instrument.")
    model: str = Field(
        description="Model of the instrument; the connected instrument must report this model."
    )
    name: str | None = Field(
        default=None, description="Name shown to people; left out, the manufacturer and the model."
    )
    description: str | None = Field(
        default=None, description="What the instrument is, as free text."
    )
    type: str = Field(
        description="Kind of instrument, such as `dmm` or `psu`; a kind of your own is allowed."
    )
    base: str | None = Field(
        default=None,
        description=(
            "Instrument definition that this one builds on: it takes over everything that "
            "this file doesn't change."
        ),
    )
    datasheet: str | None = Field(default=None, description="Path or web address of the datasheet.")
    revision: str | None = Field(
        default=None, description="Revision of the datasheet or hardware that this file describes."
    )
    driver: str | None = Field(
        default=None,
        description=(
            "Driver used for a role that names none, as a Python import path such as "
            "`drivers.my_dmm.MyDMM`."
        ),
    )
    interfaces: list[str] = Field(
        default_factory=list,
        description="Connections that the instrument has, such as `usb` or `lan`, as a note.",
    )
    form_factor: str | None = Field(
        default=None, description="Build of the instrument, such as `bench` or `pxi`, as a note."
    )
    channels: dict[str, ChannelTopology] = Field(
        default_factory=dict,
        description="Channels of the instrument, by the name that its driver uses.",
    )
    attributes: dict[str, Attribute] = Field(
        default_factory=dict,
        description=(
            "Fixed properties from the datasheet, such as a bandwidth, by name; nothing "
            "compares them."
        ),
    )
    capabilities: list[InstrumentCapability] = Field(
        default_factory=list,
        description=("What the instrument can measure or supply, to check whether it fits a part."),
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_scaffold(cls, data: Any) -> Any:
        if isinstance(data, dict) and "scaffold" in data:
            raise ConfigError(
                field="scaffold",
                problem="`scaffold` is no longer a key here",
                fix="delete it; add `datasheet:` when the definition was checked against one",
            )
        return data

    @field_validator("type")
    @classmethod
    def _canonical_type(cls, value: str) -> str:
        return canonical_instrument_type(value)

    @property
    def channel_names(self) -> list[str]:
        """Channel key names."""
        return list(self.channels.keys())
