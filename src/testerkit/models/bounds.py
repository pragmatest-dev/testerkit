"""The comparator table and one-sided-bound check shared by limits and ranges."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from testerkit.config_errors import ConfigError

# Per-comparator membership check. ``low``/``high``/``nominal`` are read off
# the bound (a ``Limit`` or a ``RangeSpec``); the only thing that varies per
# comparator is which fields are required and which inequality applies.
COMPARATOR_CHECKS: dict[str, Callable[[Any, float], bool]] = {
    "EQ": lambda lim, v: lim.nominal is not None and v == lim.nominal,
    "NE": lambda lim, v: lim.nominal is not None and v != lim.nominal,
    "LT": lambda lim, v: lim.high is None or v < lim.high,
    "LE": lambda lim, v: lim.high is None or v <= lim.high,
    "GT": lambda lim, v: lim.low is None or v > lim.low,
    "GE": lambda lim, v: lim.low is None or v >= lim.low,
    "GELE": lambda lim, v: (
        (lim.low is None or v >= lim.low) and (lim.high is None or v <= lim.high)
    ),
    "GELT": lambda lim, v: (lim.low is None or v >= lim.low) and (lim.high is None or v < lim.high),
    "GTLE": lambda lim, v: (lim.low is None or v > lim.low) and (lim.high is None or v <= lim.high),
    "GTLT": lambda lim, v: (lim.low is None or v > lim.low) and (lim.high is None or v < lim.high),
}

# One-sided comparator -> (own bound, other bound, the codes that use the other bound).
_ONE_SIDED: dict[str, tuple[str, str, str]] = {
    "LT": ("high", "low", "GT/GE"),
    "LE": ("high", "low", "GT/GE"),
    "GT": ("low", "high", "LT/LE"),
    "GE": ("low", "high", "LT/LE"),
}


def check_bound_sides(
    low: float | None,
    high: float | None,
    comparator: str | None,
    *,
    own_required: bool = True,
) -> None:
    """Raise ``ConfigError`` when a one-sided comparator has the wrong bound.

    ``LT``/``LE`` take only ``high``; ``GT``/``GE`` take only ``low``. Two-sided
    codes, ``EQ`` and ``NE`` are not checked. ``own_required=False`` is for an
    entry whose bound comes from the part spec (a ``characteristic:`` or a
    ``tolerance_*``): the own bound may then be absent, the other still not allowed.
    """
    sides = _ONE_SIDED.get(str(comparator)) if comparator is not None else None
    if sides is None:
        return
    own, other, other_codes = sides
    bounds = {"low": low, "high": high}
    if bounds[other] is not None:
        raise ConfigError(
            problem=f"comparator {comparator} uses only '{own}'; '{other}' is not allowed.",
            fix=f"write {{{own}: 5, comparator: {comparator}}}, or use {other_codes} "
            f"for {'a lower' if other == 'low' else 'an upper'} bound.",
        )
    if own_required and bounds[own] is None:
        raise ConfigError(
            problem=f"comparator {comparator} uses only '{own}'; '{own}' is required.",
            fix=f"write {{{own}: 5, comparator: {comparator}}}.",
        )
