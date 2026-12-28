"""Asset record schemas.

Schema for ``assets/*.yaml``: one record per physical copy of an instrument, a
fixture or a station. The kind is the one key present, ``instrument:``, ``fixture:``
or ``station:``, and its value is the definition the copy is of. The file name is
free; the identity of an asset is its definition and serial number.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, Discriminator, Field, RootModel, Tag, model_validator
from pydantic.json_schema import SkipJsonSchema

from testerkit.config_errors import ConfigError, ImpossibleValue

AssetKind = Literal["instrument", "fixture", "station"]
ASSET_KINDS: tuple[AssetKind, ...] = ("instrument", "fixture", "station")

_OLD_FORMAT_KEYS = ("id", "info", "calibration", "catalog_ref", "resource", "driver", "protocol")

# Keys that are valid on some other kind or on a role / definition, and where they belong.
_COMMON_HOMES = {
    "resource_name": "the station role (or a fixture asset's own resource_name)",
    "driver": "the station role or the instrument definition",
    "protocol": "the instrument definition",
    "manufacturer": "the instrument definition",
    "model": "the instrument definition",
    "firmware": "the instrument definition",
    "info": "the instrument definition (the serial is `serial_number`)",
    "calibration": "flat `cal_due`, `cal_last`, `cal_certificate`, `cal_lab`",
    "catalog_ref": "`instrument:`",
    "options": "nothing: instrument options are not recorded",
}
_KIND_ONLY_HOMES = {
    "hostname": "a station asset",
    "instruments": "a station asset or a fixture asset",
    "uut_resource_name": "a fixture asset",
    "sites": "a fixture asset",
    "cal_due": "an instrument asset or a fixture asset",
    "cal_last": "an instrument asset or a fixture asset",
    "cal_certificate": "an instrument asset or a fixture asset",
    "cal_lab": "an instrument asset or a fixture asset",
}
_CAL_FIELDS = {"cal_due", "cal_last", "cal_certificate", "cal_lab"}


def asset_kind(data: Any) -> AssetKind:
    """The kind a raw asset mapping declares; none or several kind keys is a ``ConfigError``."""
    if not isinstance(data, dict):
        raise ConfigError(problem="an asset file must be a mapping", fix="start with `instrument:`")
    present: list[AssetKind] = [kind for kind in ASSET_KINDS if kind in data]
    if len(present) == 1:
        return present[0]
    if present:
        raise ConfigError(
            problem=f"an asset names one thing it is a copy of, but this file has {present}",
            fix="keep one of `instrument:`, `fixture:` or `station:`",
        )
    old = [key for key in _OLD_FORMAT_KEYS if key in data]
    if old:
        raise ConfigError(
            field=old[0],
            problem="this is the old asset format (one file per role)",
            fix=(
                "name what this is a copy of with `instrument:`, `fixture:` or `station:`; "
                "use `serial_number`, flat `cal_due` / `cal_last` / `cal_certificate` / "
                "`cal_lab`; resource_name and driver belong to the station role"
            ),
        )
    raise ConfigError(
        problem="an asset must name what it is a copy of",
        fix="add `instrument:`, `fixture:` or `station:` with a definition id",
    )


def _wrong_home(data: Any, kind: AssetKind, own_fields: set[str]) -> None:
    """Raise a ``ConfigError`` naming where a key belongs when it is not on this kind."""
    if not isinstance(data, dict):
        return
    for key in data:
        if key in own_fields:
            continue
        home = _COMMON_HOMES.get(key) or _KIND_ONLY_HOMES.get(key)
        if home:
            article = "an" if kind == "instrument" else "a"
            raise ConfigError(
                field=key,
                problem=f"`{key}` is not a field of {article} {kind} asset",
                fix=f"it belongs to {home}" if not home.startswith("`") else f"use {home}",
            )


def _check_serial(data: Any, where: str = "") -> None:
    """A serial is text; a YAML number would lose its leading zeros, so it must be quoted."""
    if isinstance(data, dict) and "serial_number" in data:
        serial = data["serial_number"]
        if not isinstance(serial, str):
            raise ConfigError(
                field=f"{where}serial_number",
                problem=f"`serial_number` must be text, but YAML read it as the number {serial!r}",
                # Not the number: ``0123`` is read as 83, and only the file says what was written.
                fix="quote it, with the serial exactly as you wrote it",
            )


def _check_calibration_dates(cal_last: date | None, cal_due: date | None) -> None:
    if cal_last is not None and cal_due is not None and cal_due < cal_last:
        raise ImpossibleValue(
            field="cal_due",
            problem=f"calibration is due on {cal_due}, before it was last done on {cal_last}",
            fix="write a `cal_due:` on or after `cal_last:`, or correct `cal_last:`",
        )


class AssetRole(BaseModel):
    """One role's per-copy facts in a station or fixture asset."""

    model_config = {"extra": "forbid"}

    resource_name: str | None = Field(
        default=None,
        description=(
            "Address of this role's instrument on this item, used in place of the one in "
            "the definition."
        ),
    )
    serial_number: str | None = Field(
        default=None,
        description=(
            "Serial number of the unit that this role must find on this item, used in "
            "place of the one in the definition."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _check(cls, data: Any) -> Any:
        _check_serial(data)
        if isinstance(data, dict):
            for key in ("driver", "definition", "type", "mock", "mock_config", "protocol"):
                if key in data:
                    raise ConfigError(
                        field=key,
                        problem=f"`{key}` cannot be changed by an asset",
                        fix="an asset overrides only `resource_name` and `serial_number`; "
                        f"`{key}` belongs to the role in the definition",
                    )
        return data


class _AssetBase(BaseModel):
    model_config = {"extra": "forbid"}

    # The file name stem; identity is the definition and the serial.
    id: SkipJsonSchema[str] = Field(exclude=True)
    serial_number: str = Field(
        description="Serial number on the item's label, as text; put a number in quotes."
    )
    location: str | None = Field(
        default=None, description="Where the item is, as free text such as a room or a shelf."
    )

    @model_validator(mode="before")
    @classmethod
    def _check_serial_text(cls, data: Any) -> Any:
        _check_serial(data)
        return data


class InstrumentAsset(_AssetBase):
    """A physical copy of an instrument: its serial and calibration."""

    instrument: str = Field(
        description=(
            "Instrument definition that this unit is a copy of: its file name in "
            "`instruments/` without `.yaml`."
        )
    )
    cal_due: date | None = Field(
        default=None, description="Date on which the calibration expires (`YYYY-MM-DD`)."
    )
    cal_last: date | None = Field(
        default=None, description="Date of the last calibration (`YYYY-MM-DD`)."
    )
    cal_certificate: str | None = Field(
        default=None, description="Number or name of the calibration certificate."
    )
    cal_lab: str | None = Field(default=None, description="Laboratory that did the calibration.")

    @model_validator(mode="after")
    def _due_after_last(self) -> Self:
        _check_calibration_dates(self.cal_last, self.cal_due)
        return self

    @model_validator(mode="before")
    @classmethod
    def _wrong_keys(cls, data: Any) -> Any:
        _wrong_home(
            data,
            "instrument",
            {"instrument", "id", "serial_number", "location"} | _CAL_FIELDS,
        )
        return data


class StationAsset(_AssetBase):
    """A physical copy of a station: its machine and its instruments' connection strings."""

    station: str = Field(
        description=(
            "Station definition that this station is a copy of: its file name in "
            "`stations/` without `.yaml`."
        )
    )
    hostname: str | None = Field(
        default=None,
        description=(
            "Network name of the station's computer; a run on that computer picks this "
            "station when no option names another."
        ),
    )
    instruments: dict[str, AssetRole] = Field(
        default_factory=dict,
        description=(
            "This station's own values, by role: the address, for every role that has one "
            "in the station definition, and the serial number of the instrument."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _wrong_keys(cls, data: Any) -> Any:
        _wrong_home(
            data,
            "station",
            {"station", "id", "serial_number", "location", "hostname", "instruments"},
        )
        return data


class FixtureAssetSite(BaseModel):
    """One site's per-copy facts in a fixture asset."""

    model_config = {"extra": "forbid"}

    uut_resource_name: str | None = Field(
        default=None,
        description=(
            "Address of the unit at this site on this copy, used in place of the one in "
            "the definition."
        ),
    )


class FixtureAsset(_AssetBase):
    """A physical copy of a fixture."""

    fixture: str = Field(
        description=(
            "Fixture definition that this fixture is a copy of: its file name in "
            "`fixtures/` without `.yaml`."
        )
    )
    uut_resource_name: str | None = Field(
        default=None,
        description=(
            "Address of the unit on this copy, used in place of the one in the definition."
        ),
    )
    sites: dict[str, FixtureAssetSite] = Field(
        default_factory=dict,
        description="Values that differ on this copy, by the name of the site.",
    )
    resource_name: str | None = Field(
        default=None, description="Address of this copy's controller, for a fixture with a driver."
    )
    instruments: dict[str, AssetRole] = Field(
        default_factory=dict,
        description=(
            "Values of the built-in instruments that differ on this copy, by role: the "
            "address or the serial number."
        ),
    )
    cal_due: date | None = Field(
        default=None, description="Date on which the calibration expires (`YYYY-MM-DD`)."
    )
    cal_last: date | None = Field(
        default=None, description="Date of the last calibration (`YYYY-MM-DD`)."
    )
    cal_certificate: str | None = Field(
        default=None, description="Number or name of the calibration certificate."
    )
    cal_lab: str | None = Field(default=None, description="Laboratory that did the calibration.")

    @model_validator(mode="after")
    def _due_after_last(self) -> Self:
        _check_calibration_dates(self.cal_last, self.cal_due)
        return self

    @model_validator(mode="before")
    @classmethod
    def _wrong_keys(cls, data: Any) -> Any:
        _wrong_home(
            data,
            "fixture",
            {
                "fixture",
                "id",
                "serial_number",
                "location",
                "uut_resource_name",
                "sites",
                "resource_name",
                "instruments",
            }
            | _CAL_FIELDS,
        )
        return data


Asset = InstrumentAsset | StationAsset | FixtureAsset


def _kind_of(value: Any) -> str:
    if isinstance(value, dict):
        return asset_kind(value)
    return {InstrumentAsset: "instrument", StationAsset: "station", FixtureAsset: "fixture"}[
        type(value)
    ]


class AssetFile(
    RootModel[
        Annotated[
            Annotated[InstrumentAsset, Tag("instrument")]
            | Annotated[FixtureAsset, Tag("fixture")]
            | Annotated[StationAsset, Tag("station")],
            Discriminator(_kind_of),
        ]
    ]
):
    """Schema for assets/*.yaml: the kind is the one of ``instrument:``, ``fixture:``,
    ``station:`` that is present."""


def asset_definition(asset: Asset) -> str:
    """The definition id the asset is a copy of."""
    if isinstance(asset, InstrumentAsset):
        return asset.instrument
    if isinstance(asset, StationAsset):
        return asset.station
    return asset.fixture


def kind_of_asset(asset: Asset) -> AssetKind:
    """The kind of a loaded asset."""
    return _kind_of(asset)  # type: ignore[return-value]
