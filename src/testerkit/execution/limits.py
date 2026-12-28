"""Limit derivation from part specifications.

This module provides functions to derive test limits from part
characteristics and spec bands, including guardband application, and
evaluates ``callable:`` limits.
"""

import importlib
import math
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.models.capability import (
    AccuracySpec,
    PartBand,
    describe_values,
    describe_when,
    unsupplied_when_name,
)
from testerkit.models.enums import Comparator
from testerkit.models.names_and_units import converted, project_names_and_units, resolve_unit
from testerkit.models.part import PartCharacteristic, band_in_unit
from testerkit.models.test_config import Limit


def band_gap_error(
    char: PartCharacteristic,
    params: dict[str, Any],
    *,
    char_id: str | None,
    part_id: str | None,
) -> ConfigError:
    """The error for a characteristic none of whose bands holds ``params``."""
    where = f"characteristic {char_id!r}" if char_id else "the characteristic"
    if part_id:
        where += f" of part {part_id!r}"
    applies = ", ".join(describe_when(s.when) for s in char.bands) or "no bands"
    return ConfigError(
        field=f"characteristics.{char_id}.bands" if char_id else "bands",
        problem=(
            f"{where} has no spec band at {describe_values(params)}; "
            f"its bands apply when: {applies}"
        ),
        fix="add a band whose `when:` covers these values to the part, or make the "
        "test supply them as params",
    )


def unsupplied_name_error(
    name: str, *, field: str, of: str, params: Mapping[str, Any], fix: str
) -> ConfigError:
    """The error for a `when:` name that nothing in *params* supplies, so a misspelled one
    cannot leave a wider band to judge the value."""
    supplied = ", ".join(sorted(k for k in params if not k.startswith("_"))) or "none"
    return ConfigError(
        field=field,
        problem=(
            f"`when:` name `{name}` of {of} has no value source: no param, sweep or "
            f"parametrize of this test supplies it (supplied: {supplied})"
        ),
        fix=fix,
    )


def check_limit_can_judge(limit: Limit, what: str) -> None:
    """A limit written in code holds what its comparison needs (Y230).

    A limit in a file or a marker is checked when it loads.

    Raises:
        ConfigError: it does not.
    """
    if limit.comparator in (Comparator.EQ, Comparator.NE):
        for end in ("low", "high"):
            if getattr(limit, end) is not None:
                raise ConfigError(
                    problem=f"{what}: `{end}` has no effect with comparator "
                    f"{limit.comparator.value}, which compares with `nominal` only",
                    fix=f"remove `{end}`",
                )
        if isinstance(limit.nominal, float) and math.isnan(limit.nominal):
            raise ConfigError(
                problem=f"{what}: the `nominal` of comparator {limit.comparator.value} is NaN, "
                "which is no value to compare with",
                fix="give `nominal` a value",
            )
        if limit.nominal is not None:
            return
        raise ConfigError(
            problem=f"{what}: comparator {limit.comparator.value} needs a `nominal` to "
            "compare with",
            fix="add `nominal`",
        )
    if limit.low is not None or limit.high is not None:
        return
    if limit.nominal is not None:
        raise ConfigError(
            problem=f"{what} states only `nominal`, which does not say how to judge the value",
            fix="write `low` / `high`, or add `comparator: EQ` (or `NE`)",
        )
    raise ConfigError(
        problem=f"{what} has nothing to compare the value with",
        fix="write `low` / `high`, or a `nominal` with `comparator: EQ`; a "
        "`characteristic` alone takes its values from the part only in a sequence, a profile "
        "or a marker",
    )


def refused_by_model(exc: ValidationError, what: str) -> ConfigError:
    """What a limit model refused, as the ``ConfigError`` it says, naming `what`."""
    first = exc.errors()[0]
    cause = first.get("ctx", {}).get("error")
    if isinstance(cause, ConfigError):
        field, problem, fix = cause.field, cause.problem, cause.fix
    else:
        field, problem, fix = ".".join(map(str, first["loc"])) or None, first["msg"], None
    return ConfigError(field=field, problem=f"{what}: {problem}", fix=fix)


def part_unit(char: PartCharacteristic, band: PartBand | None) -> str | None:
    """The unit of the numbers that `band` of `char` gives: the characteristic's, else the
    band's own, else its accuracy's."""
    if char.unit:
        return char.unit
    if band is None:
        return None
    return band.unit or (band.accuracy.unit if band.accuracy else None)


def limit_in_unit(limit: Limit, unit: str | None) -> Limit:
    """*limit* as the limit of a reading in *unit*: converted when only the prefix differs
    (Y306). A side without a unit takes the other's.

    Raises:
        ConfigError: the two units do not convert, or one is unknown.
    """
    names = project_names_and_units()
    own = resolve_unit(limit.unit, names) if limit.unit else None
    if not unit:
        return limit
    reading = resolve_unit(unit, names)
    update: dict[str, Any] = {"unit": unit}
    if own is not None and own.symbol != reading.symbol:
        if (own.quantity, own.base) != (reading.quantity, reading.base):
            raise ConfigError(
                problem=f"the reading is in {unit} and its limit is in {limit.unit}, which "
                "does not convert to it",
                fix=f"state the limit in {unit}, or correct the unit that is wrong",
            )
        for field in ("low", "high", "nominal"):
            value = getattr(limit, field)
            if isinstance(value, (int, float)):
                update[field] = converted(value, limit.unit, unit, names)
    return limit.model_copy(update=update)


def check_condition_names(
    char: PartCharacteristic, params: Mapping[str, Any], *, char_id: str, part_id: str | None
) -> None:
    """Every `when:` name of the characteristic's bands is among *params*.

    Raises:
        ConfigError: one is not.
    """
    name = unsupplied_when_name(char.bands, params)
    if name is not None:
        raise unsupplied_name_error(
            name,
            field=f"characteristics.{char_id}.bands",
            of=f"characteristic `{char_id}` in part `{part_id}`",
            params=params,
            fix=f"give `{name}` as a param or sweep of the test, or correct the name in the part",
        )


def tolerance_window(value: float, accuracy: AccuracySpec | None) -> tuple[float, float]:
    """The lowest and highest value a band allows: `value` plus and minus its `accuracy`;
    without one, `value` alone."""
    if accuracy is None:
        return value, value
    # In decimals, so that 3.3 ±0.05 ends at 3.35; the range is the value itself.
    middle = Decimal(repr(float(value)))
    percent = sum(Decimal(repr(p)) for p in (accuracy.pct_reading, accuracy.pct_range) if p)
    delta = abs(middle) * percent / 100 + Decimal(repr(accuracy.absolute or 0.0))
    return float(middle - delta), float(middle + delta)


def derive_limit(
    char: PartCharacteristic,
    conditions: dict[str, Any] | None = None,
    guardband_pct: float = 0.0,
    comparator: Comparator = Comparator.GELE,
    limit_low: float | None = None,
    limit_high: float | None = None,
    char_id: str | None = None,
    part_id: str | None = None,
    guardband_abs: float = 0.0,
) -> Limit | None:
    """Derive test limit from characteristic at given conditions.

    This function:
    1. Finds the SpecBand matching the given conditions
    2. Takes the band's ``low`` / ``high``, or ``nominal`` ± ``accuracy`` (or explicit limits)
    3. Applies guardband to tighten the limits
    4. Sets characteristic for structured traceability

    Args:
        char: The part characteristic containing spec values.
        conditions: Operating point parameters (e.g., {"temperature": 25}).
        guardband_pct: Percentage to tighten limits (0-100).
        guardband_abs: Amount to tighten each end by, in the characteristic's unit;
            not together with ``guardband_pct``.
        comparator: How to compare measured value against limits.
        limit_low: Explicit low limit override.
        limit_high: Explicit high limit override.
        char_id: Optional characteristic ID for characteristic traceability.
        part_id: Optional part id (its file name), named in a band-gap error.

    Returns:
        A Limit object with derived low/high bounds (none for ``EQ`` and ``NE``) and
        characteristic, or ``None`` when the band gives nothing to judge by (a ``typical``, or a
        ``nominal`` without an accuracy).

    Raises:
        ConfigError: If no SpecBand holds the given conditions.
    """
    params = conditions or {}

    # Find matching spec band
    band = char.get_spec_at(params)
    if band is None:
        raise band_gap_error(char, params, char_id=char_id, part_id=part_id)

    compared = comparator in (Comparator.EQ, Comparator.NE)
    if compared and not isinstance(band.nominal, (int, float)):
        named = f"characteristic {char_id!r}" if char_id else "the characteristic"
        raise ConfigError(
            problem=f"comparator {comparator.value} reads `nominal`, which the band of "
            f"{named} does not state",
            fix="give the band a `nominal:`, or use another comparator",
        )
    unit = part_unit(char, band)
    band = band_in_unit(band, char.unit)

    spec_low, spec_high = _calculate_bounds(
        band, comparator, limit_low, limit_high, char_id=char_id
    )
    if compared:
        spec_low = spec_high = None  # compared with `nominal` only
    elif spec_low is None and spec_high is None:
        return None

    # Apply guardband (tighten limits)
    final_low, final_high = _apply_guardband(spec_low, spec_high, guardband_pct, guardband_abs)

    spec_ref = _build_spec_ref(char, params)

    nominal = float(band.nominal) if isinstance(band.nominal, (int, float)) else None

    return Limit(
        low=final_low,
        high=final_high,
        nominal=nominal,
        unit=unit or "",
        comparator=comparator,
        characteristic=char_id,
        spec_ref=spec_ref,
    )


def _calculate_bounds(
    band: PartBand,
    comparator: Comparator,
    limit_low: float | None,
    limit_high: float | None,
    *,
    char_id: str | None = None,
) -> tuple[float | None, float | None]:
    """Calculate spec bounds from a PartBand.

    Priority:
    1. Explicit limit_low/limit_high overrides
    2. PartBand.low / PartBand.high
    3. PartBand.nominal ± PartBand.accuracy (via total_uncertainty)

    A single-sided comparator keeps its own edge: the top edge for LE / LT, the bottom edge
    for GE / GT. ``typical``, and a ``nominal`` without an accuracy, give no bounds (Y291);
    LE / LT / GE / GT / EQ / NE on such a ``nominal`` is an error (Y230).

    Raises:
        ConfigError: the comparator has nothing to read in the band.
    """
    # Explicit limits take precedence
    if limit_low is not None or limit_high is not None:
        return limit_low, limit_high

    named = f"characteristic {char_id!r}" if char_id else "the characteristic"
    if band.low is not None or band.high is not None:
        low, high = band.low, band.high
        own = None
    elif band.accuracy is not None and isinstance(band.nominal, (int, float)):
        low, high = tolerance_window(band.nominal, band.accuracy)
        own = None
    else:
        # every comparator but the two-ended ones
        needs_one = (
            Comparator.LE,
            Comparator.LT,
            Comparator.GE,
            Comparator.GT,
            Comparator.EQ,
            Comparator.NE,
        )
        if comparator in needs_one and band.nominal is not None:
            raise ConfigError(
                problem=f"comparator {comparator.value} has nothing to judge by: the band of "
                f"{named} states only `nominal`",
                fix="write a maximum or minimum as `high` or `low`; else give the limit a "
                "tolerance, or the band an `accuracy`",
            )
        return None, None

    if comparator in (Comparator.LE, Comparator.LT):
        low, own = None, "high"
    elif comparator in (Comparator.GE, Comparator.GT):
        high, own = None, "low"
    if own is not None and low is None and high is None:
        raise ConfigError(
            problem=f"comparator {comparator.value} reads `{own}`, which the band of "
            f"{named} does not state",
            fix=f"give the band a `{own}:`, or use another comparator",
        )
    return low, high


def _apply_guardband(
    spec_low: float | None,
    spec_high: float | None,
    guardband_pct: float | None = None,
    guardband_abs: float | None = None,
) -> tuple[float | None, float | None]:
    """Move the ends of a limit inward by its margin (Y290).

    An amount comes off each end whole. A percentage is, with two ends, of the distance
    between them, half off each; with one end, of that end's value without its sign.

    Raises:
        ConfigError: both margins are given, or the margin leaves nothing between two ends.
    """
    if guardband_pct and guardband_abs:
        raise both_guardbands_error()
    if not guardband_pct and not guardband_abs:
        return spec_low, spec_high

    # In decimals, as the window of a tolerance is, so that 3.3 less 0.1 is 3.2.
    def exact(value: float) -> Decimal:
        return Decimal(repr(float(value)))

    def off(of: Decimal) -> Decimal:
        if guardband_abs:
            return exact(guardband_abs)
        return abs(of) * exact(guardband_pct or 0.0) / 100

    if spec_low is not None and spec_high is not None:
        bottom, top = exact(spec_low), exact(spec_high)
        amount = off(top - bottom) if guardband_abs else off(top - bottom) / 2
        low, high = float(bottom + amount), float(top - amount)
        if low > high:
            if not math.isclose(low, high):
                raise empty_guardband_error(spec_low, spec_high, guardband_pct, guardband_abs)
            high = low  # the ends meet; only rounding put them past each other
        return low, high
    if spec_high is not None:
        return None, float(exact(spec_high) - off(exact(spec_high)))
    if spec_low is not None:
        return float(exact(spec_low) + off(exact(spec_low))), None
    return None, None


def both_guardbands_error() -> ConfigError:
    """A limit with both kinds of margin, as a load and a run say it."""
    return ConfigError(
        field="guardband_abs",
        problem="`guardband_pct` and `guardband_abs` are both set; only one can apply",
        fix="keep one of them",
    )


def empty_guardband_error(
    low: float, high: float, guardband_pct: float | None, guardband_abs: float | None
) -> ConfigError:
    """A margin so large that the low end of the limit passes its high end."""
    field = "guardband_abs" if guardband_abs else "guardband_pct"
    size = guardband_abs or guardband_pct
    return ConfigError(
        field=field,
        problem=f"`{field}` is {size}; it leaves nothing between {low:g} and {high:g}",
        fix="use a smaller margin",
    )


def _build_spec_ref(char: PartCharacteristic, conditions: dict[str, Any]) -> str:
    """Build a spec reference string for traceability."""
    base_ref = char.datasheet_ref or "spec"
    if conditions:
        cond_str = ", ".join(f"{k}={v}" for k, v in sorted(conditions.items()))
        return f"{base_ref} @ {cond_str}"
    return base_ref


def callable_path(callable_str: str) -> tuple[str, str] | None:
    """The module and function of a ``callable:`` that names one; ``None`` for inline Python."""
    is_inline = any(
        marker in callable_str
        for marker in ("\n", "Limit(", "return ", "if ", " = ", " + ", " - ", " * ", " / ")
    )
    if is_inline or "." not in callable_str:
        return None
    module_path, func_name = callable_str.rsplit(".", 1)
    return module_path, func_name


def missing_function_error(callable_str: str, field: str | None = None) -> ConfigError:
    """A ``callable:`` whose module has no such function, as a run and ``validate`` say it."""
    module_path, _, func_name = callable_str.rpartition(".")
    return ConfigError(
        field=field,
        problem=f"limit callable {callable_str!r}: module {module_path!r} has no "
        f"function {func_name!r}",
        fix="write the name of a function in that module under `callable:`",
    )


def evaluate_callable_limit(callable_str: str, context: Any) -> Limit:
    """Evaluate a ``callable:`` limit against the active harness context.

    ``callable_str`` is a dotted function path (``myproject.limits.vout``,
    called with the context) or inline Python (``Limit(high=ctx.get_param('vin')
    * 0.01, unit='V')``, evaluated with ``ctx`` and the context's params in scope).

    .. warning::
        Inline code runs through ``eval`` / ``exec``. Only use it with trusted
        config written by the test engineer.
    """
    path = callable_path(callable_str)
    if path is not None:
        module_path, func_name = path
        function = getattr(importlib.import_module(module_path), func_name, None)
        if function is None:
            raise missing_function_error(callable_str)
        return function(context)

    namespace: dict[str, Any] = {"Limit": Limit, "ctx": context, **context.params}
    if "\n" in callable_str or callable_str.strip().startswith("if "):
        wrapped = "def __limit_fn__():\n"
        for line in callable_str.strip().split("\n"):
            wrapped += f"    {line}\n"
        wrapped += "__result__ = __limit_fn__()"
        exec(wrapped, namespace)
        return namespace["__result__"]
    return eval(callable_str, namespace)
