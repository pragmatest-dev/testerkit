"""The one writer and the one reader of an event's JSON.

A field typed ``float`` holds NaN and infinity as the plain words (``"NaN"``), which its type
reads back. A field typed ``Any`` cannot tell a word from a text that says the same, so there
the number is wrapped, in MongoDB's extended JSON form: ``{"$numberDouble": "NaN"}``. A user's
own dict with that one key is written with one more ``$``, which the reader takes off.
"""

from __future__ import annotations

import json
import math
import re
from functools import cache
from typing import Any, get_args

from pydantic import JsonValue

from testerkit.data._json_numbers import WORDS, word_for
from testerkit.data.events import EventBase

_KEY = "$numberDouble"
_ESCAPABLE = re.compile(r"\$+numberDouble")


def _holds(annotation: Any, *kinds: Any) -> bool:
    return annotation in kinds or any(_holds(a, *kinds) for a in get_args(annotation))


@cache
def _fields(cls: type[EventBase]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The names of the free-form fields and of the float fields of an event class."""
    free, numbers = [], []
    for name, field in cls.model_fields.items():
        if _holds(field.annotation, Any, JsonValue):
            free.append(name)
        elif _holds(field.annotation, float):
            numbers.append(name)
    return tuple(free), tuple(numbers)


@cache
def _classes() -> dict[str, type[EventBase]]:
    found: dict[str, type[EventBase]] = {}
    pending = [EventBase]
    while pending:
        cls = pending.pop()
        pending.extend(cls.__subclasses__())
        if (kind := cls.model_fields.get("event_type")) and isinstance(kind.default, str):
            found[kind.default] = cls
    return found


def _wrap(value: Any) -> Any:
    if isinstance(value, float):
        return value if math.isfinite(value) else {_KEY: word_for(value)}
    if isinstance(value, dict):
        if len(value) == 1:
            [(key, inner)] = value.items()
            if isinstance(key, str) and _ESCAPABLE.fullmatch(key):
                return {"$" + key: _wrap(inner)}
        return {k: _wrap(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_wrap(v) for v in value]
    return value


def _unwrap(found: dict[str, Any]) -> Any:
    if len(found) == 1:
        [(key, inner)] = found.items()
        if key == _KEY and inner in WORDS:
            return float(inner)
        if key.startswith("$$") and _ESCAPABLE.fullmatch(key):
            return {key[1:]: inner}
    return found


def write_event_json(event: EventBase) -> str:
    """The stored JSON of one event."""
    free, _ = _fields(type(event))
    wrapped = {name: _wrap(getattr(event, name)) for name in free}
    return event.model_copy(update=wrapped).model_dump_json()


def read_event_json(text: str) -> dict[str, Any]:
    """The event dict of one stored JSON line, with every number as a number."""
    data = json.loads(text, object_hook=_unwrap if "numberDouble" in text else None)
    if ("NaN" in text or "Infinity" in text) and (cls := _classes().get(data.get("event_type"))):
        for name in _fields(cls)[1]:
            if data.get(name) in WORDS:
                data[name] = float(data[name])
    return data
