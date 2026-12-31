"""Reading an input set (the conditions of a vector) and naming it, as the Measurements page
and the Ppk rows write it."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from testerkit.data._json_numbers import nested_text, plain_json
from testerkit.data.backends._row_helpers import int_value, is_json_kind
from testerkit.data.read_models import InputSetsCatalogRow

NO_VALUE = "(none)"


@dataclass(frozen=True)
class InputSetInfo:
    """One input set: its code and its inputs by name (a pinned input is ``name · pin``)."""

    code: str
    values: dict[str, Any]
    units: dict[str, str | None]


def _entry_value(entry: dict[str, Any]) -> Any:
    """The value of one input entry, picked by its ``value_type`` the way the projection does."""
    vtype = entry.get("value_type") or ""
    if is_json_kind(vtype):
        text = entry.get("value_json")
        return None if text is None else plain_json(text)
    if vtype == "bool":
        return entry.get("value_bool")
    if vtype == "int":
        return int_value(entry.get("value_int"), entry.get("value_str"))
    if vtype == "float":
        value = entry.get("value_float")
        return None if value is None else float(value)  # NaN and infinity are words here
    if vtype == "datetime":
        return entry.get("value_datetime")
    return entry.get("value_str")


def parse_input_set(row: InputSetsCatalogRow) -> InputSetInfo:
    """Read a catalog row's canonical set (a JSON list of input entries)."""
    entries = json.loads(row.input_set) if row.input_set else []
    values: dict[str, Any] = {}
    units: dict[str, str | None] = {}
    for entry in entries:
        name = str(entry.get("name"))
        if entry.get("uut_pin"):
            name = f"{name} · {entry['uut_pin']}"
        values[name] = _entry_value(entry)
        units[name] = entry.get("unit")
    return InputSetInfo(code=row.input_set_code, values=values, units=units)


def format_value(value: Any, unit: str | None = None, *, exact: bool = False) -> str:
    """An input value as text: numbers in short form (``exact``: every digit), then the unit."""
    if value is None:
        return NO_VALUE
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, int) and abs(value) > 2**53:
        text = str(value)  # in full: the short form would make two of them read the same
    elif isinstance(value, int | float):
        text = repr(value) if exact else f"{value:g}"
    elif isinstance(value, list | dict):
        text = nested_text(value)
    else:
        text = str(value)
    return f"{text} {unit}" if unit else text


def set_label(info: InputSetInfo, only: Iterable[str] | None = None, *, exact: bool = False) -> str:
    """``vin=5 V, load=1 A`` for the inputs named in ``only`` (all of them by default)."""
    names = [n for n in sorted(info.values) if only is None or n in set(only)]
    parts = (f"{n}={format_value(info.values[n], info.units.get(n), exact=exact)}" for n in names)
    return ", ".join(parts) or "(no inputs)"
