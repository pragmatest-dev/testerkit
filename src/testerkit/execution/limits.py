"""Limit derivation from part specifications.

This module provides functions to derive test limits from part
characteristics and spec bands, including guardband application, and
evaluates ``callable:`` limits.
"""

import importlib
from collections.abc import Mapping
from typing import Any

from testerkit.config_errors import ConfigError
from testerkit.models.capability import (
    AccuracySpec,
    SpecBand,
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
) -> Limit:
    """Derive test limit from characteristic at given conditions.

    This function:
    1. Finds the SpecBand matching the given conditions
    2. Calculates bounds from value ± accuracy (or explicit limits)
    3. Applies guardband to tighten the limits
    4. Sets characteristic for structured traceability

    Args:
        char: The part characteristic containing spec values.
        conditions: Operating point parameters (e.g., {"temperature": 25}).
        guardband_pct: Percentage to tighten limits (0-100).
        comparator: How to compare measured value against limits.
        limit_low: Explicit low limit override.
        limit_high: Explicit high limit override.
        char_id: Optional characteristic ID for characteristic traceability.
        part_id: Optional part id (its file name), named in a band-gap error.

    Returns:
        A Limit object with derived low/high bounds and characteristic.

    Raises:
        ConfigError: If no SpecBand holds the given conditions.
    """
    params = conditions or {}

    # Find matching spec band
    band = char.get_spec_at(params)
    if band is None:
        raise band_gap_error(char, params, char_id=char_id, part_id=part_id)

    # Calculate spec bounds from SpecBand
    spec_low, spec_high = _calculate_bounds(band, comparator, limit_low, limit_high)

    # Apply guardband (tighten limits)
    final_low, final_high = _apply_guardband(spec_low, spec_high, guardband_pct, comparator.value)

    spec_ref = _build_spec_ref(char, params)

    nominal = float(band.value) if isinstance(band.value, (int, float)) else None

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
    band: SpecBand,
    comparator: Comparator,
    limit_low: float | None,
    limit_high: float | None,
) -> tuple[float | None, float | None]:
    """Calculate spec bounds from a SpecBand.

    Priority:
    1. Explicit limit_low/limit_high overrides
    2. SpecBand.value ± SpecBand.accuracy (via total_uncertainty)
    3. SpecBand.value alone (exact match)

    A single-sided comparator keeps its own edge of that window: the top edge for LE / LT,
    the bottom edge for GE / GT. A band with no accuracy has a window of one point, the value.
    """
    # Explicit limits take precedence
    if limit_low is not None or limit_high is not None:
        return limit_low, limit_high

    if band.value is None or not isinstance(band.value, (int, float)):
        return None, None

    low, high = tolerance_window(band.value, band.accuracy)

    if comparator in (Comparator.LE, Comparator.LT):
        return None, high
    if comparator in (Comparator.GE, Comparator.GT):
        return low, None
    return low, high


def _apply_guardband(
    spec_low: float | None,
    spec_high: float | None,
    guardband_pct: float,
    comparator: str,
) -> tuple[float | None, float | None]:
    """Apply guardband to tighten spec limits.

    Guardband reduces the acceptable range by moving limits inward.
    """
    if guardband_pct == 0.0:
        return spec_low, spec_high

    range_comparators = {"GELE", "GELT", "GTLE", "GTLT"}

    if comparator in range_comparators and spec_low is not None and spec_high is not None:
        range_size = spec_high - spec_low
        guardband_amount = range_size * guardband_pct / 100.0 / 2.0
        return spec_low + guardband_amount, spec_high - guardband_amount

    if comparator in {"LE", "LT"} and spec_high is not None:
        guardband_amount = abs(spec_high) * guardband_pct / 100.0
        return spec_low, spec_high - guardband_amount

    if comparator in {"GE", "GT"} and spec_low is not None:
        guardband_amount = abs(spec_low) * guardband_pct / 100.0
        return spec_low + guardband_amount, spec_high

    return spec_low, spec_high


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
