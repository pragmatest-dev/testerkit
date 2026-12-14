"""Choosing input sets by the input values a caller types (docs/48 2026-12-13, MCP measurement
surface, decision 3).

``where`` maps an input name to a value, or to a list of values (OR). Pure logic over the
input-sets catalog rows, so the local routes, the MCP tools and a cloud twin match the same way.

The rules: a number matches every recorded number equal to it (``5`` is ``5.0``, and the int
and the float sets stay separate sets, both chosen); there is no tolerance; ``NaN`` matches
``NaN``; a typed value is read as the recorded value's type (a string ``"5 V"`` is the number
5 with unit text ``V`` when the input is numeric); the unit text must equal the recorded unit
exactly, and when a value names no unit while several are recorded the request is refused,
listing the unit forms; an input set that lacks the input is not chosen.

A typed value is read as the recorded type: integers compare exactly (``2**53 + 1`` is not
``2**53``); ``true`` / ``false`` (any case) read as booleans, and as that text for a text
input; a datetime is parsed (an offset is honoured, none means UTC) and compared as an instant;
a list or dict input takes its value as JSON text and compares as canonical JSON (key order and
spacing do not matter).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from testerkit.data.read_models import InputSetsCatalogRow

WhereValue = bool | int | float | str

_NUMBER_WITH_UNIT = re.compile(
    r"^\s*([+-]?(?:nan|inf(?:inity)?|\d+\.?\d*(?:e[+-]?\d+)?|\.\d+(?:e[+-]?\d+)?))\s*(.*?)\s*$",
    re.IGNORECASE,
)
_NUMERIC_TYPES = ("scalar:int", "scalar:float")


class WhereRefused(ValueError):
    """A ``where`` that cannot be applied, with the reason and what to do about it."""


class _Entry:
    """One input entry of a recorded input set."""

    def __init__(self, raw: dict[str, Any]):
        self.name: str = str(raw.get("name"))
        self.pin: str | None = raw.get("uut_pin") or None
        self.value_type: str = raw.get("value_type") or ""
        self.unit: str | None = raw.get("unit") or None
        self.value = self._value(raw)

    @property
    def display(self) -> str:
        return f"{self.name} · {self.pin}" if self.pin else self.name

    def _value(self, raw: dict[str, Any]) -> Any:
        match self.value_type:
            case "scalar:int":
                return raw.get("value_int")
            case "scalar:float":
                return raw.get("value_double")
            case "scalar:bool":
                return raw.get("value_bool")
            case "scalar:datetime":
                return raw.get("value_timestamp")
            case "list" | "dict":
                return raw.get("value_json")
            case _:
                return raw.get("value_text")

    @property
    def is_numeric(self) -> bool:
        return self.value_type in _NUMERIC_TYPES

    @property
    def comparable(self) -> Any:
        """The recorded value in the form a typed ``where`` value is compared in."""
        match self.value_type:
            case "scalar:datetime":
                return _instant(self.value)
            case "list" | "dict":
                return _canonical_json(self.value)
            case _:
                return self.value


def input_entries(row: InputSetsCatalogRow) -> list[_Entry]:
    """The input entries of a catalog row's canonical set."""
    return [_Entry(raw) for raw in (json.loads(row.input_set) if row.input_set else [])]


def _show(value: Any, unit: str | None) -> str:
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, int | float):
        text = f"{value:g}"
    else:
        text = str(value)
    return f"{text} {unit}" if unit else text


def describe_input_set(row: InputSetsCatalogRow) -> str:
    """An input set as text: ``load=1 A, vin=5 V`` (``(no inputs)`` for an empty set)."""
    entries = sorted(input_entries(row), key=lambda e: e.display)
    return ", ".join(f"{e.display}={_show(e.value, e.unit)}" for e in entries) or "(no inputs)"


def _instant(raw: Any) -> datetime | None:
    """``raw`` text as an instant in UTC (no offset means UTC), or none if it is not a datetime."""
    if not isinstance(raw, str):
        return None
    try:
        parsed = datetime.fromisoformat(raw.strip())
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _canonical_json(raw: Any) -> str | None:
    """``raw`` JSON text as canonical JSON (sorted keys, no spaces), or none if it is not JSON."""
    if not isinstance(raw, str):
        return None
    try:
        return json.dumps(json.loads(raw), sort_keys=True, separators=(",", ":"))
    except ValueError:
        return None


def _same_number(a: Any, b: Any) -> bool:
    """Numbers equal as numbers: an int and a float compare exactly (never through a rounding
    float), and ``NaN`` equals ``NaN``."""
    if isinstance(a, bool) or isinstance(b, bool):
        return False
    try:
        x = a if isinstance(a, int | float) else float(a)
        y = b if isinstance(b, int | float) else float(b)
    except (TypeError, ValueError):
        return False
    return x == y or (
        isinstance(x, float) and isinstance(y, float) and math.isnan(x) and math.isnan(y)
    )


def _number(text: str) -> int | float:
    """``text`` as an int when it is a whole-number literal, else a float."""
    return int(text) if re.fullmatch(r"[+-]?\d+", text) else float(text)


def _typed(raw: WhereValue, entry: _Entry) -> tuple[Any, str | None] | None:
    """``raw`` read as the type ``entry`` records: its value and the unit text it names, or
    none when it cannot be that type."""
    if entry.is_numeric:
        if isinstance(raw, bool):
            return None
        if isinstance(raw, int | float):
            return raw, None
        found = _NUMBER_WITH_UNIT.match(raw)
        if found is None:
            return None
        return _number(found.group(1)), found.group(2) or None
    if entry.value_type == "scalar:bool":
        if isinstance(raw, bool):
            return raw, None
        lowered = str(raw).strip().casefold()
        return (lowered == "true", None) if lowered in ("true", "false") else None
    if entry.value_type == "scalar:datetime":
        instant = _instant(raw)
        return None if instant is None else (instant, None)
    if entry.value_type in ("list", "dict"):
        canonical = _canonical_json(raw)
        return None if canonical is None else (canonical, None)
    if isinstance(raw, bool):
        return ("true" if raw else "false"), None
    return str(raw), None


def _entry_matches(entry: _Entry, raw: WhereValue, unit_forms: set[str | None]) -> bool:
    typed = _typed(raw, entry)
    if typed is None:
        return False
    value, unit = typed
    if unit is None and len(unit_forms) > 1 and entry.is_numeric:
        raise WhereRefused(_unit_refusal(entry.name, unit_forms))
    if unit is not None and unit != entry.unit:
        return False
    if entry.is_numeric:
        return _same_number(value, entry.value)
    return value == entry.comparable


def _unit_refusal(name: str, unit_forms: set[str | None]) -> str:
    forms = ", ".join(sorted(f"'{u}'" if u else "(no unit)" for u in unit_forms))
    return (
        f"input {name!r} is recorded with several units ({forms}); give the unit with the "
        f'value, for example {name}="5 {next(u for u in sorted(u for u in unit_forms if u))}".'
        if any(unit_forms)
        else f"input {name!r} has several unit forms recorded."
    )


def _resolve_entries(rows: Sequence[list[_Entry]], key: str) -> list[_Entry]:
    """Every entry of input ``key`` across the sets (``vin`` or, when pinned, ``vin · P1``)."""
    exact = [e for entries in rows for e in entries if e.display == key]
    if exact:
        return exact
    bare = [e for entries in rows for e in entries if e.name == key]
    pins = sorted({e.display for e in bare})
    if len(pins) > 1:
        raise WhereRefused(
            f"input {key!r} is recorded on several pins; name the one you want, one of: "
            f"{', '.join(pins)}."
        )
    return bare


def _recorded(entries: Sequence[_Entry]) -> str:
    seen: dict[str, tuple[Any, str | None]] = {}
    for e in entries:
        seen.setdefault(_show(e.value, e.unit), (e.value, e.unit))
    return ", ".join(sorted(seen))


def match_input_sets(
    sets: Sequence[InputSetsCatalogRow], where: Mapping[str, WhereValue | Sequence[WhereValue]]
) -> list[str]:
    """The ``input_set_code`` of every set in ``sets`` that matches ``where`` (every input
    named matches one of its values). Raises :class:`WhereRefused` for an unknown input, an
    input on several pins, a value with no unit when several units are recorded, or a ``where``
    that matches no set (listing the recorded values)."""
    parsed = [(row, input_entries(row)) for row in sets]
    all_entries = [entries for _, entries in parsed]
    kept = list(parsed)
    for key, wanted in where.items():
        values = [wanted] if isinstance(wanted, str | int | float | bool) else list(wanted)
        if not values:
            raise WhereRefused(
                f"input {key!r} was given an empty list; give one value, or a list of values "
                "(any of them matches)."
            )
        entries = _resolve_entries(all_entries, key)
        if not entries:
            names = sorted({e.display for es in all_entries for e in es})
            raise WhereRefused(
                f"no input {key!r} is recorded on this measurement; recorded inputs: "
                f"{', '.join(names) or '(none)'}."
            )
        unit_forms = {e.unit for e in entries}
        follow = [
            (row, es)
            for row, es in kept
            if any(
                e.display == entries[0].display
                and any(_entry_matches(e, raw, unit_forms) for raw in values)
                for e in es
            )
        ]
        if not follow:
            shown = ", ".join(repr(v) for v in values)
            still = [e for _, es in kept for e in es if e.display == entries[0].display]
            earlier = (
                " among the input sets the earlier inputs kept" if len(kept) < len(parsed) else ""
            )
            raise WhereRefused(
                f"input {key!r} has no value {shown}{earlier}; recorded values: "
                f"{_recorded(still) or '(none)'}."
            )
        kept = follow
    return [row.input_set_code for row, _ in kept]
