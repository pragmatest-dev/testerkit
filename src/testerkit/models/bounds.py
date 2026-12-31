"""The comparator table and one-sided-bound check shared by limits and ranges."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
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


def window_ends(
    nominal: float, tolerance_pct: float | None, tolerance_abs: float | None
) -> tuple[float, float]:
    """The ends of `nominal` plus and minus a tolerance, worked out in decimals, so that
    3.3 ±0.05 ends at 3.35."""
    middle = Decimal(repr(float(nominal)))
    if tolerance_abs is not None:
        delta = Decimal(repr(float(tolerance_abs)))
    else:
        delta = abs(middle) * Decimal(repr(float(tolerance_pct or 0.0))) / 100
    return float(middle - delta), float(middle + delta)


# One-sided comparator -> (own bound, other bound, the codes that use the other bound).
_ONE_SIDED: dict[str, tuple[str, str, str]] = {
    "LT": ("high", "low", "GT/GE"),
    "LE": ("high", "low", "GT/GE"),
    "GT": ("low", "high", "LT/LE"),
    "GE": ("low", "high", "LT/LE"),
}


_PREFIXED_UNITS = frozenset({"V", "A", "W", "Hz", "ohm", "Ω", "F", "H", "s"})
_SI_PREFIXES = (
    (1e9, "G"),
    (1e6, "M"),
    (1e3, "k"),
    (1.0, ""),
    (1e-3, "m"),
    (1e-6, "µ"),
    (1e-9, "n"),
)

# The edge symbol of a one-sided comparator: (low edge, high edge), the unused side blank.
_ONE_SIDED_EDGES = {"LT": ("", "<"), "LE": ("", "≤"), "GT": ("<", ""), "GE": ("≤", "")}

# The two edge symbols of a two-sided comparator: (low edge, high edge).
_EDGES = {"GELE": ("≤", "≤"), "GELT": ("≤", "<"), "GTLE": ("<", "≤"), "GTLT": ("<", "<")}


def _num(value: float) -> str:
    return f"{value:g}"


def _scaled(value: float, unit: str) -> str:
    """*value* with an SI prefix on a base *unit* (``0.001, V`` -> ``1 mV``)."""
    if unit not in _PREFIXED_UNITS or value == 0:
        return f"{_num(value)} {unit}".strip()
    for scale, prefix in _SI_PREFIXES:
        if abs(value) >= scale:
            return f"{_num(value / scale)} {prefix}{unit}"
    return f"{_num(value)} {unit}"


def describe_quantity(value: float, unit: str) -> str:
    """One value with its unit (``0.025, V`` -> ``25 mV``)."""
    return _scaled(value, unit)


def describe_bound(
    low: float | None,
    high: float | None,
    comparator: str,
    unit: str,
    role: str,
    nominal: float | str | None = None,
    name: str = "x",
) -> str:
    """The words tool output uses for a bound, by its *role*.

    ``limit`` reads ``limit 3.2 ≤ x ≤ 3.45 V``, ``applies when`` reads
    ``applies when 50 ≤ frequency ≤ 60 Hz`` (*name* is the condition), and ``range`` reads
    ``range 1 mV to 750 V``. ``≤`` marks an inclusive edge and ``<`` an exclusive one.
    """
    if role == "range":
        if low is not None and high is not None:
            return f"range {_scaled(low, unit)} to {_scaled(high, unit)}"
        if high is not None:
            return f"range up to {_scaled(high, unit)}"
        if low is not None:
            return f"range from {_scaled(low, unit)}"
        return "range unbounded"
    if role not in ("limit", "applies when"):
        raise ValueError(f"unknown bound role {role!r}: use 'limit', 'applies when' or 'range'")
    suffix = f" {unit}" if unit else ""
    code = str(comparator)
    # One-sided codes name their own edge; the unused side is simply absent.
    edges = _EDGES.get(code)
    if edges is not None or code in _ONE_SIDED_EDGES:
        left, right = edges or _ONE_SIDED_EDGES[code]
        lower = f"{_num(low)} {left} " if low is not None else ""
        upper = f" {right} {_num(high)}" if high is not None else ""
        body = f"{lower}{name}{upper}"
    elif code == "EQ":
        body = f"{name} = {nominal}"
    elif code == "NE":
        body = f"{name} ≠ {nominal}"
    else:
        body = name
    return f"{role} {body}{suffix}"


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
