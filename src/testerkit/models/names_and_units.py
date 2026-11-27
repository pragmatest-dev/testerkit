"""Names and units: the condition names and units config may use, with pure resolvers.

The shipped list lives in ``names_and_units.yaml`` next to this module; a project adds
to it under ``dimensions:`` / ``units:`` in ``testerkit.yaml``. Two shipped units convert
only when they share a quantity and differ by an SI prefix; nothing else converts.
"""

from __future__ import annotations

import warnings
from datetime import date
from decimal import Decimal
from functools import cached_property
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, TypeAdapter, ValidationError, model_validator

from testerkit.config_errors import ConfigError, ConfigWarning, did_you_mean
from testerkit.models.config_problem import config_error_from_validation

# SI prefix symbol -> power of ten. A unit takes a prefix only when its ``si_prefix`` is true.
SI_PREFIX_EXPONENTS: dict[str, int] = {
    "p": -12,
    "n": -9,
    "u": -6,
    "m": -3,
    "k": 3,
    "M": 6,
    "G": 9,
    "T": 12,
}


class Synonym(BaseModel):
    """A shipped synonym for a dimension name, dropped after ``removed_after``."""

    model_config = {"extra": "forbid"}

    name: str
    removed_after: date


class Dimension(BaseModel):
    """A condition name: exactly one of ``unit`` (standard unit) or ``values`` (named settings)."""

    model_config = {"extra": "forbid"}

    unit: str | None = None
    values: list[str | float | bool] | None = None
    synonyms: list[str | Synonym] = Field(default_factory=list)

    @model_validator(mode="after")
    def _one_of_unit_or_values(self) -> Dimension:
        if (self.unit is None) == (self.values is None):
            raise ConfigError(
                problem="a dimension has exactly one of `unit:` or `values:`",
                fix="give a standard `unit:` for a quantity, or `values:` for named settings",
            )
        return self


class Unit(BaseModel):
    """A unit symbol: its quantity, and whether SI prefixes apply."""

    model_config = {"extra": "forbid"}

    quantity: str
    si_prefix: bool = False


class NamesAndUnits(BaseModel):
    """The shipped names and units."""

    model_config = {"extra": "forbid"}

    quantities: list[str]
    typographic: dict[str, str]
    units: dict[str, Unit]
    dimensions: dict[str, Dimension]

    @model_validator(mode="after")
    def _check(self) -> NamesAndUnits:
        for symbol, unit in self.units.items():
            if unit.quantity not in self.quantities:
                raise ConfigError(
                    field=f"units.{symbol}.quantity",
                    problem=f"unknown quantity {unit.quantity!r}",
                    fix=f"use one of: {', '.join(self.quantities)}",
                )
        for name, dimension in self.dimensions.items():
            if dimension.unit is not None and dimension.unit not in self.units:
                raise ConfigError(
                    field=f"dimensions.{name}.unit",
                    problem=f"unit {dimension.unit!r} is not in `units:`",
                    fix="name a unit that exists",
                )
        seen: dict[str, str] = {name: name for name in self.dimensions}
        for name, dimension in self.dimensions.items():
            for synonym in dimension.synonyms:
                label = synonym.name if isinstance(synonym, Synonym) else synonym
                if label in seen:
                    raise ConfigError(
                        field=f"dimensions.{name}.synonyms",
                        problem=f"synonym {label!r} is already used by {seen[label]!r}",
                        fix="a synonym names one dimension; remove the duplicate",
                    )
                seen[label] = name
        return self

    @cached_property
    def synonym_index(self) -> dict[str, str]:
        """Every synonym (either form) mapped to the dimension it stands for."""
        return {
            (synonym.name if isinstance(synonym, Synonym) else synonym): name
            for name, dimension in self.dimensions.items()
            for synonym in dimension.synonyms
        }


class ResolvedUnit(BaseModel):
    """A unit symbol split into SI prefix and base unit."""

    model_config = {"frozen": True}

    symbol: str
    base: str
    exponent: int
    quantity: str


_cached: NamesAndUnits | None = None


def get_names_and_units() -> NamesAndUnits:
    """The shipped names and units, loaded once.

    The import is inside the function because ``store`` imports the models.
    """
    global _cached
    if _cached is None:
        from testerkit.store import load_names_and_units

        _cached = load_names_and_units()
    return _cached


def resolve_unit(text: str, names: NamesAndUnits) -> ResolvedUnit:
    """Split *text* into prefix and base unit, accepting the closed typographic variants.

    Raises :class:`ConfigError` for a symbol that is neither a unit nor an SI prefix on
    a unit that takes one.
    """
    unit = names.units.get(text)
    if unit is not None:
        return ResolvedUnit(symbol=text, base=text, exponent=0, quantity=unit.quantity)
    variant = names.typographic.get(text)
    if variant is not None and variant in names.units:
        return ResolvedUnit(
            symbol=variant,
            base=variant,
            exponent=0,
            quantity=names.units[variant].quantity,
        )
    if len(text) >= 2:
        prefix = names.typographic.get(text[0], text[0])
        base = names.typographic.get(text[1:], text[1:])
        base_unit = names.units.get(base)
        if prefix in SI_PREFIX_EXPONENTS and base_unit is not None and base_unit.si_prefix:
            return ResolvedUnit(
                symbol=prefix + base,
                base=base,
                exponent=SI_PREFIX_EXPONENTS[prefix],
                quantity=base_unit.quantity,
            )
    close = did_you_mean(text, names.units)
    add = "add it under `units:` in testerkit.yaml"
    raise ConfigError(
        problem=f"unknown unit {text!r}",
        fix=f"did you mean {close!r}? Otherwise {add}" if close else add,
    )


def convert(value: Decimal, from_unit: str, to_unit: str, names: NamesAndUnits) -> Decimal:
    """*value* in *from_unit* expressed in *to_unit*.

    Units convert only when they have the same quantity and the same base unit, so only an
    SI prefix separates them (``mV`` to ``V`` is x10^-3). Anything else is a
    :class:`ConfigError`.
    """
    source = resolve_unit(from_unit, names)
    target = resolve_unit(to_unit, names)
    if source.quantity != target.quantity:
        raise ConfigError(
            problem=(
                f"cannot convert {from_unit!r} ({source.quantity}) to {to_unit!r} "
                f"({target.quantity})"
            ),
            fix="use units of one quantity",
        )
    if source.base != target.base:
        raise ConfigError(
            problem=f"{from_unit!r} does not convert to {to_unit!r}",
            fix=f"state the value in {to_unit!r}",
        )
    return value.scaleb(source.exponent - target.exponent)


def check_shipped_synonyms(names: NamesAndUnits) -> None:
    """Every synonym in the shipped file carries ``removed_after``."""
    for name, dimension in names.dimensions.items():
        for synonym in dimension.synonyms:
            if not isinstance(synonym, Synonym):
                raise ConfigError(
                    field=f"dimensions.{name}.synonyms",
                    problem=f"shipped synonym {synonym!r} has no `removed_after`",
                    fix="write it as `{name: ..., removed_after: <date>}`",
                )


def merge_names_and_units(
    shipped: NamesAndUnits,
    dimensions: dict[str, Dimension],
    units: dict[str, Unit],
    *,
    file: Path | None = None,
) -> NamesAndUnits:
    """The shipped names and units plus a project's ``dimensions:`` and ``units:`` (Y99).

    A project name, synonym or unit that collides with a shipped or earlier project one,
    a project unit that reads as a prefix on a shipped unit, and a dimension whose unit
    does not exist are each a :class:`ConfigError`.
    """

    def error(field: str, problem: str, fix: str) -> ConfigError:
        return ConfigError(file=file, field=field, problem=problem, fix=fix)

    merged_units = dict(shipped.units)
    for symbol, unit in units.items():
        field = f"units.{symbol}"
        if symbol in shipped.units:
            raise error(field, f"{symbol!r} is already a shipped unit", "remove it from `units:`")
        try:
            resolve_unit(symbol, shipped)
        except ConfigError:
            pass
        else:
            raise error(
                field,
                f"{symbol!r} reads as an SI prefix on a shipped unit",
                "choose a symbol that is not prefix + shipped unit",
            )
        if unit.quantity not in shipped.quantities:
            raise error(
                f"{field}.quantity",
                f"unknown quantity {unit.quantity!r}",
                f"use one of: {', '.join(shipped.quantities)}",
            )
        if unit.si_prefix:
            raise error(
                f"{field}.si_prefix", "a project unit takes no SI prefixes", "remove `si_prefix:`"
            )
        merged_units[symbol] = unit

    owners: dict[str, str] = {name: f"shipped name {name!r}" for name in shipped.dimensions}
    for synonym, name in shipped.synonym_index.items():
        owners[synonym] = f"shipped synonym of {name!r}"
    for name, dimension in dimensions.items():
        if name in owners:
            raise error(
                f"dimensions.{name}",
                f"{name!r} is already a {owners[name]}",
                "choose another name; a shipped name cannot be redefined",
            )
        owners[name] = f"project name {name!r}"
        if dimension.unit is not None and dimension.unit not in merged_units:
            close = did_you_mean(dimension.unit, merged_units)
            raise error(
                f"dimensions.{name}.unit",
                f"unit {dimension.unit!r} does not exist",
                f"did you mean {close!r}? Otherwise add it under `units:`"
                if close
                else "add it under `units:` in testerkit.yaml",
            )
        for synonym in dimension.synonyms:
            if isinstance(synonym, Synonym):
                raise error(
                    f"dimensions.{name}.synonyms",
                    "a project synonym is a plain name, with no `removed_after`",
                    "write the synonym as a string",
                )
    for name, dimension in dimensions.items():
        for synonym in dimension.synonyms:
            if isinstance(synonym, str):
                if synonym in owners:
                    raise error(
                        f"dimensions.{name}.synonyms",
                        f"synonym {synonym!r} is already a {owners[synonym]}",
                        "a synonym names one dimension; remove or rename it",
                    )
                owners[synonym] = f"project synonym of {name!r}"
    return NamesAndUnits(
        quantities=shipped.quantities,
        typographic=shipped.typographic,
        units=merged_units,
        dimensions={**shipped.dimensions, **dimensions},
    )


_project_names: dict[tuple[str, int, int], NamesAndUnits] = {}


def project_names_and_units() -> NamesAndUnits:
    """The shipped names and units merged with the current project's ``testerkit.yaml``.

    The project is the one in the working directory; the merge is cached until the file
    changes. ``store`` is imported inside the function because it imports the models.
    """
    from testerkit.store import read_yaml

    shipped = get_names_and_units()
    path = Path.cwd() / "testerkit.yaml"
    try:
        stat = path.stat()
    except OSError:
        return shipped
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    hit = _project_names.get(key)
    if hit is not None:
        return hit
    data = read_yaml(path)
    try:
        dimensions = TypeAdapter(dict[str, Dimension]).validate_python(data.get("dimensions") or {})
        units = TypeAdapter(dict[str, Unit]).validate_python(data.get("units") or {})
    except ValidationError as exc:
        raise config_error_from_validation(exc, path) from exc
    merged = merge_names_and_units(shipped, dimensions, units, file=path)
    _project_names.clear()
    _project_names[key] = merged
    return merged


def resolve_dimension(name: str, names: NamesAndUnits) -> str:
    """The standard name for a condition *name*: a synonym becomes its dimension."""
    if name in names.dimensions:
        return name
    return names.synonym_index.get(name, name)


def standard_when_name(name: str) -> str:
    """The standard name for a ``when:`` key, warning for a synonym or a near-miss.

    A synonym is replaced by its dimension's name (``ConfigWarning``). A name that is not
    known but is close to a shipped name warns and is kept. Any other name is kept.
    """
    names = project_names_and_units()
    standard = resolve_dimension(name, names)
    if standard != name:
        warnings.warn(
            f"`when:` name {name!r} is a synonym; use {standard!r}", ConfigWarning, stacklevel=2
        )
        return standard
    close = (
        None
        if name in names.dimensions
        else did_you_mean(name, get_names_and_units().dimensions, cutoff=0.8)
    )
    if close is not None:
        warnings.warn(
            f"`when:` name {name!r} is close to the shipped name {close!r}",
            ConfigWarning,
            stacklevel=2,
        )
    return name


def _check_unit(value: str) -> str:
    """The standard symbol for a unit in config; an unknown unit is a :class:`ConfigError`."""
    if not value:
        return value
    return resolve_unit(value, project_names_and_units()).symbol


UnitSymbol = Annotated[str, AfterValidator(_check_unit)]
"""A unit field in config: checked against the shipped and project units, stored standard."""
