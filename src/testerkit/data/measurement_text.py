"""How a measurement's numbers, limit and test conditions read in text.

Shared by ``testerkit show`` and the failure diagnosis, so both say the same thing.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

# How a measurement's limit reads, by comparator. Any other (or none) is an inclusive range.
_LIMIT_TEXT = {
    "EQ": "== {nominal}",
    "NE": "!= {nominal}",
    "LT": "< {high}",
    "LE": "<= {high}",
    "GT": "> {low}",
    "GE": ">= {low}",
    "GELT": ">= {low} and < {high}",
    "GTLE": "> {low} and <= {high}",
    "GTLT": "> {low} and < {high}",
}


def number_text(value: Any) -> str:
    """A reading or bound without floating-point tails (0.198, not 0.19799999999999998)."""
    if isinstance(value, float):
        return f"{value:.9g}"
    return "—" if value is None else str(value)


def values_text(values: dict[str, Any]) -> str:
    """Named values on one line: ``temp=24.5, firmware=1.4.2``."""
    return ", ".join(f"{name}={number_text(value)}" for name, value in values.items())


def bound_value(value: float | None) -> float | None:
    """A limit bound for an exported file: 3.4485, not 3.4484999999999997.

    15 significant digits is what a double holds, so no stated value is lost.
    """
    return None if value is None else float(f"{value:.15g}")


def limit_text(
    low: float | None = None,
    high: float | None = None,
    nominal: float | None = None,
    comparator: str | None = None,
) -> str:
    """The limit a measurement was judged against, or ``""`` when it had none."""
    comparator = comparator or ""
    if comparator in ("EQ", "NE"):
        if nominal is None:
            return ""
    elif low is None and high is None:
        return ""
    template = _LIMIT_TEXT.get(comparator)
    if template is None:
        template = "<= {high}" if low is None else ">= {low}" if high is None else "{low} to {high}"
    return template.format(
        low=number_text(low), high=number_text(high), nominal=number_text(nominal)
    )


def conditions_text(inputs: Mapping[str, Any]) -> str:
    """The input values a measurement was taken at (``load_current=0.15``); stored files and
    channel recordings are left out."""
    return ", ".join(
        f"{name}={number_text(value)}"
        for name, value in inputs.items()
        if not (isinstance(value, str) and "://" in value)
    )
