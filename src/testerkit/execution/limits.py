"""Limit derivation from part specifications.

This module provides functions to derive test limits from part
characteristics and spec bands, including guardband application, and
evaluates ``callable:`` limits.
"""

import importlib
import math
from collections.abc import Mapping
from typing import Any

from testerkit.config_errors import ConfigError
from testerkit.models.capability import (
    AccuracySpec,
    PartBand,
    describe_values,
    describe_when,
    unsupplied_when_name,
)
from testerkit.models.enums import Comparator
from testerkit.models.part import PartCharacteristic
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
    uncertainty = accuracy.total_uncertainty(value, value)
    return value - uncertainty, value + uncertainty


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
        A Limit object with derived low/high bounds and characteristic, or ``None`` when the
        band gives nothing to judge by (a ``typical``, or a ``nominal`` without an accuracy).

    Raises:
        ConfigError: If no SpecBand holds the given conditions.
    """
    params = conditions or {}

    # Find matching spec band
    band = char.get_spec_at(params)
    if band is None:
        raise band_gap_error(char, params, char_id=char_id, part_id=part_id)

    spec_low, spec_high = _calculate_bounds(
        band, comparator, limit_low, limit_high, char_id=char_id
    )
    if spec_low is None and spec_high is None:
        return None

    # Apply guardband (tighten limits)
    final_low, final_high = _apply_guardband(spec_low, spec_high, guardband_pct, guardband_abs)

    spec_ref = _build_spec_ref(char, params)

    nominal = float(band.nominal) if isinstance(band.nominal, (int, float)) else None

    return Limit(
        low=final_low,
        high=final_high,
        nominal=nominal,
        unit=char.unit or "",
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

    def off(of: float) -> float:
        return guardband_abs or abs(of) * (guardband_pct or 0.0) / 100.0

    if spec_low is not None and spec_high is not None:
        amount = off(spec_high - spec_low) if guardband_abs else off(spec_high - spec_low) / 2.0
        low, high = spec_low + amount, spec_high - amount
        if low > high:
            if not math.isclose(low, high):
                raise empty_guardband_error(spec_low, spec_high, guardband_pct, guardband_abs)
            high = low  # the ends meet; only float error put them past each other
        return low, high
    if spec_high is not None:
        return None, spec_high - off(spec_high)
    if spec_low is not None:
        return spec_low + off(spec_low), None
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


def evaluate_callable_limit(callable_str: str, context: Any) -> Limit:
    """Evaluate a ``callable:`` limit against the active harness context.

    ``callable_str`` is a dotted function path (``myproject.limits.vout``,
    called with the context) or inline Python (``Limit(high=ctx.get_param('vin')
    * 0.01, unit='V')``, evaluated with ``ctx`` and the context's params in scope).

    .. warning::
        Inline code runs through ``eval`` / ``exec``. Only use it with trusted
        config written by the test engineer.
    """
    is_inline = any(
        marker in callable_str
        for marker in ("\n", "Limit(", "return ", "if ", " = ", " + ", " - ", " * ", " / ")
    )
    if not is_inline and "." in callable_str:
        module_path, func_name = callable_str.rsplit(".", 1)
        return getattr(importlib.import_module(module_path), func_name)(context)

    namespace: dict[str, Any] = {"Limit": Limit, "ctx": context, **context.params}
    if "\n" in callable_str or callable_str.strip().startswith("if "):
        wrapped = "def __limit_fn__():\n"
        for line in callable_str.strip().split("\n"):
            wrapped += f"    {line}\n"
        wrapped += "__result__ = __limit_fn__()"
        exec(wrapped, namespace)
        return namespace["__result__"]
    return eval(callable_str, namespace)
