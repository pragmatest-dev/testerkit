"""Names and units: the condition names and units config may use, with pure resolvers.

The shipped list lives in ``names_and_units.yaml`` next to this module; a project adds
to it under ``dimensions:`` / ``units:`` in ``testerkit.yaml``. Two shipped units convert
only when they share a quantity and differ by an SI prefix; nothing else converts.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from testerkit.config_errors import ConfigError, did_you_mean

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
                if not isinstance(synonym, Synonym):
                    raise ConfigError(
                        field=f"dimensions.{name}.synonyms",
                        problem=f"shipped synonym {synonym!r} has no `removed_after`",
                        fix="write it as `{name: ..., removed_after: <date>}`",
                    )
                if synonym.name in seen:
                    raise ConfigError(
                        field=f"dimensions.{name}.synonyms",
                        problem=(
                            f"synonym {synonym.name!r} is already used by {seen[synonym.name]!r}"
                        ),
                        fix="a synonym names one dimension; remove the duplicate",
                    )
                seen[synonym.name] = name
        return self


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
    raise ConfigError(
        problem=f"unknown unit {text!r}",
        fix=(
            f"did you mean {close!r}?"
            if close
            else "use a shipped unit, or add it under `units:` in testerkit.yaml"
        ),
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
