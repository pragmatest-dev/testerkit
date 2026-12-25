"""Reading what was typed and what a file states, as every editor does. No UI code here."""

from __future__ import annotations

import re
from typing import Any

UNITS = "V mV uV kV A mA uA ohm kohm Mohm W mW dBm Hz kHz MHz s ms us degC % F uF nF H".split()
"""The units a unit dropdown offers; a file's other unit is kept and listed."""


_SHOWN = {"degC": "°C", "ohm": "Ω", "uA": "µA", "uV": "µV", "us": "µs", "kohm": "kΩ"}
_SHOWN |= {"Mohm": "MΩ", "uF": "µF"}


def unit_text(unit: Any) -> str:
    """A unit as it is read."""
    return _SHOWN.get(str(unit or ""), str(unit or ""))


class Refused(Exception):
    """An edit that was not made; the message says why."""


def as_map(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def plain(value: Any) -> str:
    """A value of a file as text, numbers with every digit they have."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value).removesuffix(".0")
    return str(value)


def number(text: str) -> float | None:
    """A typed number; empty is ``None``. A comma is refused: it can mean either of two numbers."""
    if not text.strip():
        return None
    if "," in text:
        raise Refused(
            f"“{text.strip()}” has a comma. Write a decimal point as a point, and a large "
            "number without a separator."
        )
    try:
        value = float(text.strip())
    except ValueError:
        value = float("nan")
    if value - value != 0:
        raise Refused(f"“{text}” is not a number.")
    return int(value) if re.fullmatch(r"\s*-?\d+\s*", text) else value


def count_text(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def some(used: list[str]) -> str:
    """The first two of ``used`` in words, and how many more there are."""
    more = f" and {len(used) - 2} more" if len(used) > 2 else ""
    return " and ".join(used[:2]) + more
