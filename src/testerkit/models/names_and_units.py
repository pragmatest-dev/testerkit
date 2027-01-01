"""Units: the unit symbols config may use, with pure resolvers.

The shipped list lives in ``names_and_units.yaml`` next to this module; a project adds
units under ``units:`` in ``testerkit.yaml``. Two shipped units convert only when they
share a quantity and differ by an SI prefix; nothing else converts. A condition name
is free: the optional ``condition_names:`` map of ``testerkit.yaml`` lists the names a
project uses, only so a typo can be caught.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar, Token
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, Field, ValidationError, model_validator

from testerkit.config_errors import ConfigError, did_you_mean, raise_all, warn_of_file
from testerkit.models.config_problem import config_error_from_validation
from testerkit.utils import pending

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


class ConditionName(BaseModel):
    """A condition name a project declares, with an optional description."""

    model_config = {"extra": "forbid"}

    description: str | None = Field(
        default=None, description="What the condition is, as free text."
    )

    @model_validator(mode="before")
    @classmethod
    def _bare_name(cls, data: Any) -> Any:
        """A name written with no body (``load_current:``) has no description."""
        return {} if data is None else data


class Unit(BaseModel):
    """A unit symbol: its quantity, and whether SI prefixes apply."""

    model_config = {"extra": "forbid"}

    quantity: str = Field(
        description="What the unit measures: a quantity from the units list, such as `voltage`."
    )
    si_prefix: bool = Field(
        default=False,
        description="Only for TesterKit's own units: `true` is refused for a unit of yours.",
    )


class NamesAndUnits(BaseModel):
    """The shipped units, or the shipped units merged with a project's."""

    model_config = {"extra": "forbid"}

    quantities: list[str]
    typographic: dict[str, str]
    units: dict[str, Unit]

    @model_validator(mode="after")
    def _check(self) -> NamesAndUnits:
        for symbol, unit in self.units.items():
            if unit.quantity not in self.quantities:
                raise ConfigError(
                    field=f"units.{symbol}.quantity",
                    problem=f"unknown quantity {unit.quantity!r}",
                    fix=f"use one of: {', '.join(self.quantities)}",
                )
        return self


class _ProjectNames(BaseModel):
    """The two ``testerkit.yaml`` keys that name conditions and units."""

    condition_names: dict[str, ConditionName]
    units: dict[str, Unit]


class ResolvedUnit(BaseModel):
    """A unit symbol split into SI prefix and base unit."""

    model_config = {"frozen": True}

    symbol: str
    base: str
    exponent: int
    quantity: str


_cached: NamesAndUnits | None = None


def get_names_and_units() -> NamesAndUnits:
    """The shipped units, loaded once.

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


def check_units_meet(first: str | None, second: str | None, names: NamesAndUnits) -> None:
    """Two units that meet differ at most in their prefix (Y306); a side without a unit takes
    the other's.

    Raises:
        ConfigError: one does not convert to the other, or is unknown.
    """
    if first and second and first != second:
        convert(Decimal(0), first, second, names)


def converted(value: float, from_unit: str, to_unit: str, names: NamesAndUnits) -> float:
    """*value* in *from_unit* as a number in *to_unit*, converted exactly, in decimals."""
    return float(convert(Decimal(repr(float(value))), from_unit, to_unit, names))


def merge_names_and_units(
    shipped: NamesAndUnits,
    units: dict[str, Unit],
    *,
    file: Path | None = None,
) -> NamesAndUnits:
    """The shipped units plus a project's ``units:`` (Y99).

    A project unit that collides with a shipped one, that reads as a prefix on a shipped
    unit, or that has an unknown quantity or an SI prefix is a :class:`ConfigError`.
    """

    def error(field: str, problem: str, fix: str) -> ConfigError:
        return ConfigError(file=file, field=field, problem=problem, fix=fix)

    merged_units = dict(shipped.units)
    found: list[ConfigError] = []
    for symbol, unit in units.items():
        field = f"units.{symbol}"
        if symbol in shipped.units:
            found.append(
                error(field, f"{symbol!r} is already a shipped unit", "remove it from `units:`")
            )
            continue
        try:
            resolve_unit(symbol, shipped)
        except ConfigError:
            pass
        else:
            found.append(
                error(
                    field,
                    f"{symbol!r} reads as an SI prefix on a shipped unit",
                    "choose a symbol that is not prefix + shipped unit",
                )
            )
            continue
        if unit.quantity not in shipped.quantities:
            found.append(
                error(
                    f"{field}.quantity",
                    f"unknown quantity {unit.quantity!r}",
                    f"use one of: {', '.join(shipped.quantities)}",
                )
            )
            continue
        if unit.si_prefix:
            found.append(
                error(
                    f"{field}.si_prefix",
                    "a project unit takes no SI prefixes",
                    "remove `si_prefix:`",
                )
            )
            continue
        merged_units[symbol] = unit
    raise_all(found)

    return NamesAndUnits(
        quantities=shipped.quantities,
        typographic=shipped.typographic,
        units=merged_units,
    )


_project_names: dict[tuple[str, int, int], tuple[NamesAndUnits, dict[str, ConditionName]]] = {}

_project_root_var: ContextVar[Path | None] = ContextVar("_project_root_var", default=None)


def get_project_root() -> Path | None:
    """The project root set for this context (a loaded file's, or pytest's), if any."""
    return _project_root_var.get()


def set_project_root(root: Path | None) -> Token[Path | None]:
    """Make *root* the project whose ``condition_names:`` / ``units:`` apply.

    Returns the reset token.
    """
    return _project_root_var.set(root)


def reset_project_root(token: Token[Path | None]) -> None:
    """Undo a :func:`set_project_root`."""
    _project_root_var.reset(token)


def find_project_root(start: Path) -> Path | None:
    """The nearest folder at or above *start* that holds a ``testerkit.yaml`` which is not
    inside a kind folder."""
    from testerkit.store import is_misplaced_project_file  # store imports the models

    start = start.resolve()
    for folder in (start, *start.parents):
        path = folder / "testerkit.yaml"
        if pending.is_file(path) and not is_misplaced_project_file(path):
            return folder
    return None


# A run keeps its project folder here: in the environment, so its threads and the processes
# it starts read the same one.
PROJECT_FOLDER_ENV = "_TESTERKIT_PROJECT_FOLDER"


def project_folder() -> Path | None:
    """The one project folder: the run's, else the nearest at or above the current folder
    (:func:`find_project_root`); ``None`` when there is no ``testerkit.yaml``."""
    kept = os.environ.get(PROJECT_FOLDER_ENV)
    return Path(kept) if kept else find_project_root(Path.cwd())


@contextmanager
def project_root_for(path: Path) -> Iterator[None]:
    """Within the block, the project that holds *path* supplies the names and units.

    A file under no project leaves the current project unchanged.
    """
    root = find_project_root(path.parent)
    if root is None:
        yield
        return
    token = set_project_root(root)
    try:
        yield
    finally:
        reset_project_root(token)


_looked_up: ContextVar[tuple[NamesAndUnits, dict[str, ConditionName]] | None] = ContextVar(
    "_looked_up", default=None
)


@contextmanager
def names_looked_up_once() -> Iterator[None]:
    """Within the block, the project is looked for once and its names and units are kept."""
    token = _looked_up.set(_project_file())
    try:
        yield
    finally:
        _looked_up.reset(token)


def _project_file() -> tuple[NamesAndUnits, dict[str, ConditionName]]:
    """The shipped units merged with the current project's, and its declared names.

    The project is the one set for this context (:func:`set_project_root`), else
    :func:`project_folder`; the merge is cached until the file changes.
    ``store`` is imported inside the function because it imports the models.
    """
    from testerkit.store import read_yaml

    kept = _looked_up.get()
    if kept is not None:
        return kept
    shipped = get_names_and_units()
    root = get_project_root() or project_folder()
    if root is None:
        return shipped, {}
    path = root / "testerkit.yaml"
    # Unsaved text has no file time: nothing kept is served for it, and it is not kept.
    key = None
    if not pending.is_pending(path):
        try:
            stat = path.stat()
        except OSError:
            return shipped, {}
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        hit = _project_names.get(key)
        if hit is not None:
            return hit
    elif not pending.is_file(path):
        return shipped, {}
    data = read_yaml(path)
    try:
        project = _ProjectNames.model_validate(
            {
                "condition_names": data.get("condition_names") or {},
                "units": data.get("units") or {},
            }
        )
    except ValidationError as exc:
        raise config_error_from_validation(exc, path) from exc
    entry = (merge_names_and_units(shipped, project.units, file=path), project.condition_names)
    if key is not None:
        _project_names.clear()
        _project_names[key] = entry
    return entry


def project_names_and_units() -> NamesAndUnits:
    """The shipped units merged with the current project's ``testerkit.yaml`` ``units:``."""
    return _project_file()[0]


def project_condition_names() -> dict[str, ConditionName]:
    """The condition names the current project declares under ``condition_names:``."""
    return _project_file()[1]


def check_when_name(name: str) -> None:
    """Warn when *name* is close to, but is not, a name the project declares.

    A project that declares no names is never warned: condition names are free, matched
    exactly, and the list is opt-in.
    """
    if near := near_condition_name(name):
        warn_of_file(near[0])


def near_condition_name(name: str) -> tuple[str, str] | None:
    """What is said of *name*, and what to do, when it is close to a name the project declares."""
    declared = project_condition_names()
    if not declared or name in declared:
        return None
    close = did_you_mean(name, declared, cutoff=0.8)
    if close is None:
        return None
    return (
        f"`when:` name {name!r} is close to the project name {close!r}",
        f"if they are the same, write `{close}`",
    )


def check_when_keys(when: Mapping[str, Any]) -> None:
    """Run :func:`check_when_name` on every key of a ``when:`` mapping."""
    for key in when:
        check_when_name(key)


def _check_unit(value: str) -> str:
    """The standard symbol for a unit in config; an unknown unit is a :class:`ConfigError`."""
    if not value:
        return value
    return resolve_unit(value, project_names_and_units()).symbol


UnitSymbol = Annotated[str, AfterValidator(_check_unit)]
"""A unit field in config: checked against the shipped and project units, stored standard."""
