"""Reading what was typed and what a file states, as every editor does. No UI code here."""

from __future__ import annotations

import re
from collections.abc import Collection
from typing import Any

UNITS = [
    *"V mV uV kV A mA uA ohm kohm Mohm W mW dBm Hz kHz MHz s ms us degC % F uF nF H".split(),
    *"%/V %/A %/degC ppm/degC".split(),
]
"""The units a unit dropdown offers; a file's other unit is kept and listed."""


_SHOWN = {"degC": "°C", "ohm": "Ω", "uA": "µA", "uV": "µV", "us": "µs", "kohm": "kΩ"}
_SHOWN |= {"Mohm": "MΩ", "uF": "µF", "%/degC": "%/°C", "ppm/degC": "ppm/°C"}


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


_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")
_CODE = re.compile(r"[+-]?0\d")  # ``007`` names something; it is not a quantity


def typed(text: str) -> Any:
    """The value a typed text stands for: a number, true or false, a ``[list]``, else text.
    A number with a leading zero is a code, so text. Quotes
    make it text. Several numbers with commas and no brackets are refused: they can
    mean a list or one number."""
    found = text.strip()
    if len(found) > 1 and found[0] == found[-1] and found[0] in "\"'":
        return found[1:-1]
    if found.startswith("["):
        if not found.endswith("]"):
            raise Refused(f"“{found}” has no closing ]. Write a list as [1, 2].")
        return [typed(item) for item in _items(found[1:-1])]
    if found.startswith("{"):
        raise Refused(f"“{found}” cannot be typed here. Put quotes around it to send it as text.")
    if found.lower() in ("true", "false"):
        return found.lower() == "true"
    if _NUMBER.fullmatch(found) and not _CODE.match(found):
        value = float(found)
        if value - value == 0:  # not too large for a number
            return int(found) if found.lstrip("+-").isdigit() else value
    parts = [part.strip() for part in found.split(",")]
    if len(parts) > 1 and all(_NUMBER.fullmatch(part) for part in parts):
        raise Refused(
            f"“{found}” is not one value. Write [{', '.join(parts)}] to send the whole list."
        )
    return found


def _items(text: str) -> list[str]:
    """The items of a list, split at the commas outside quotes and inner brackets."""
    items, start, depth, quote = [], 0, 0, ""
    for at, char in enumerate(text):
        if quote:
            quote = "" if char == quote else quote
        elif char in "\"'" and not text[start:at].strip():
            quote = char
        elif char in "[]":
            depth += 1 if char == "[" else -1
        elif char == "," and not depth:
            items.append(text[start:at])
            start = at + 1
    items.append(text[start:])
    return items if text.strip() else []


def as_typed(value: Any, taken: Collection[str] = ()) -> str:
    """A value as it can be typed again; text that would read as something else, or is one of
    ``taken``, is in quotes."""
    if isinstance(value, dict):
        inner = ", ".join(f"{key}: {as_typed(item)}" for key, item in value.items())
        return "{" + inner + "}"
    if isinstance(value, list):
        return "[" + ", ".join(as_typed(item, taken) for item in value) + "]"
    if value is None:
        return "null"
    if not isinstance(value, str):
        return plain(value)
    try:
        same = typed(value) == value and value != "" and not set(value) & set(",[]")
    except Refused:
        same = False
    if same and value not in taken:
        return value
    quote = "'" if '"' in value else '"'
    return f"{quote}{value}{quote}"


def typed_items(text: str) -> list[str]:
    """The items typed with commas, or pasted as a row or a column of a spreadsheet; empty
    ones are left out."""
    spread = text.replace("\r", "").replace("\n", ",").replace("\t", ",")
    return [item.strip() for item in _items(spread) if item.strip()]


def typed_words(text: str) -> list[str]:
    """The words of a comma separated text, quotes taken off; empty ones are left out."""
    found = []
    for item in _items(text):
        word = item.strip()
        if len(word) > 1 and word[0] == word[-1] and word[0] in "\"'":
            word = word[1:-1]
        if word:
            found.append(word)
    return found


def words_text(words: list[str]) -> str:
    """Words as they can be typed again, those that hold a comma or a quote in quotes."""
    said = []
    for word in words:
        if word == word.strip() and not set(word) & set(",[]\"'"):
            said.append(word)
        else:
            quote = "'" if '"' in word else '"'
            said.append(f"{quote}{word}{quote}")
    return ", ".join(said)


def fitted_name(text: str) -> str:
    """``text`` as a name a file and a test can use: letters, digits and ``_``, no digit first;
    empty when nothing of it is left."""
    name = re.sub(r"[^A-Za-z0-9_]+", "_", text.strip()).strip("_")
    return f"_{name}" if name[:1].isdigit() else name


def count_text(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def some(used: list[str]) -> str:
    """The first two of ``used`` in words, and how many more there are."""
    more = f" and {len(used) - 2} more" if len(used) > 2 else ""
    return " and ".join(used[:2]) + more
