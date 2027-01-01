"""The numbers that JSON can't carry, in the JSON that TesterKit sends (Y243, Y342).

JSON has no number for ``NaN`` and infinity, and ``null`` means an empty reading, so they are
sent as the words ``"NaN"``, ``"Infinity"`` and ``"-Infinity"``. A whole number outside the signed
64-bit range is one that many readers of JSON refuse or round, so it is sent as text with its
digits. A model field that can carry a reading is typed with :data:`Number` or marked with
:data:`SPELLED`; anything else that becomes JSON goes through :func:`spell_non_finite`. All of
them change the JSON form only: in Python the value stays a number.

Text that TesterKit reads back itself keeps such a whole number as a number.
"""

from __future__ import annotations

import json
import math
import re
from typing import Annotated, Any

from pydantic import PlainSerializer, WithJsonSchema

#: The words, each of which ``float()`` reads back.
WORDS = ("NaN", "Infinity", "-Infinity")


def word_for(value: float) -> str:
    """The word for a float that is not finite."""
    return "NaN" if math.isnan(value) else "Infinity" if value > 0 else "-Infinity"


def fits_int64(value: int) -> bool:
    """Whether a whole number fits in a signed 64-bit integer."""
    return -(2**63) <= value < 2**63


def spell_floats(value: Any) -> Any:
    """``value`` with every NaN or infinite float in it, at any depth, replaced by its word, and
    whole numbers left as they are. For text that is read back or hashed."""
    if isinstance(value, float):
        return value if math.isfinite(value) else word_for(value)
    if isinstance(value, dict):
        return {k: spell_floats(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [spell_floats(v) for v in value]
    return value


def spell_non_finite(value: Any) -> Any:
    """:func:`spell_floats`, and every whole number outside 64 bits as its digits. The form
    of the JSON that is sent."""
    if isinstance(value, float):  # first: the readings are floats, and there are many
        return value if math.isfinite(value) else word_for(value)
    if isinstance(value, int):
        return value if fits_int64(value) else str(value)
    if isinstance(value, dict):
        return {k: spell_non_finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [spell_non_finite(v) for v in value]
    return value


# Where a word could not be told from a text that says the same, JSON that TesterKit reads back
# (events, a list or dict in a run file or a ``.json`` file) wraps the number instead, in MongoDB's
# extended form. A user's own dict with that one key gets one more ``$``, taken off on reading.
_KEY = "$numberDouble"
_ESCAPABLE = re.compile(r"\$+numberDouble")


def wrap_numbers(value: Any) -> Any:
    """``value`` ready to be written: NaN and infinity wrapped, at any depth."""
    if isinstance(value, float):
        return value if math.isfinite(value) else {_KEY: word_for(value)}
    if isinstance(value, dict):
        if len(value) == 1:
            [(key, inner)] = value.items()
            if isinstance(key, str) and _ESCAPABLE.fullmatch(key):
                return {"$" + key: wrap_numbers(inner)}
        return {spell_non_finite(k): wrap_numbers(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [wrap_numbers(v) for v in value]
    return value


def _unwrap(found: dict[str, Any]) -> Any:
    if len(found) == 1:
        [(key, inner)] = found.items()
        if key == _KEY and inner in WORDS:
            return float(inner)
        if key.startswith("$$") and _ESCAPABLE.fullmatch(key):
            return {key[1:]: inner}
    return found


def dumps_numbers(value: Any, **options: Any) -> str:
    """``json.dumps`` in strict JSON, for text that :func:`loads_numbers` reads back."""
    try:
        text = json.dumps(value, allow_nan=False, **options)
    except ValueError:  # a number that is not finite (or a cycle, which fails again below)
        pass
    else:
        if "numberDouble" not in text:
            return text
    return json.dumps(wrap_numbers(value), allow_nan=False, **options)


def loads_numbers(text: str) -> Any:
    """``json.loads`` with every wrapped number as a number. Bare ``NaN`` and ``Infinity``, which
    older files hold, are read too."""
    return json.loads(text, object_hook=_unwrap if "numberDouble" in text else None)


def plain_json(text: str) -> str:
    """Stored text of a list or dict as a person reads it: the words, with no wrapping."""
    if "numberDouble" not in text:
        return text
    return json.dumps(spell_floats(loads_numbers(text)), allow_nan=False)


def nested_text(value: list[Any] | dict[str, Any]) -> str:
    """A list or dict as a person reads it: the JSON it is saved as, with no wrapping."""
    return plain_json(dumps_numbers(value, default=str))


def plain_json_sql(column: str) -> str:
    """:func:`plain_json` in DuckDB SQL. A regex is safe here: inside a JSON string every
    quote is escaped, so these patterns match only the structure."""
    words = r"""'\{"\$numberDouble": "(NaN|-?Infinity)"\}', '"\1"', 'g'"""
    escaped = r"""'\{"\$(\$+numberDouble)": ', '{"\1": ', 'g'"""
    return f"regexp_replace(regexp_replace({column}, {words}), {escaped})"


#: Marks a free-form field: ``Annotated[dict[str, Any], SPELLED]``.
# A lambda, with no return type, keeps the field's own type in the API description.
SPELLED = PlainSerializer(lambda value: spell_non_finite(value), when_used="json")

#: A number that may have been measured as NaN or infinity.
Number = Annotated[
    float,
    SPELLED,
    WithJsonSchema(
        {"anyOf": [{"type": "number"}, {"type": "string", "enum": list(WORDS)}]},
        mode="serialization",
    ),
]
