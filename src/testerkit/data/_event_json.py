"""The one writer and the one reader of an event's JSON.

A field typed ``float`` holds NaN and infinity as the plain words (``"NaN"``), which its type
reads back. A field typed ``Any`` cannot tell a word from a text that says the same, so there
the number is wrapped, in MongoDB's extended JSON form: ``{"$numberDouble": "NaN"}``. A user's
own dict with that one key is written with one more ``$``, which the reader takes off.
"""

from __future__ import annotations

from functools import cache
from typing import Any, get_args

from pydantic import JsonValue

from testerkit.data._json_numbers import WORDS, loads_numbers, wrap_numbers
from testerkit.data.events import EventBase
from testerkit.data.old_names import upgrade_event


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


def write_event_json(event: EventBase) -> str:
    """The stored JSON of one event."""
    free, _ = _fields(type(event))
    wrapped = {name: wrap_numbers(getattr(event, name)) for name in free}
    return event.model_copy(update=wrapped).model_dump_json()


def read_event_json(text: str) -> dict[str, Any]:
    """The event dict of one stored JSON line, with every number as a number.

    Raises ``ValueError`` for a line that holds no event, whatever is wrong with it, so a
    reader can skip it and go on.
    """
    try:
        found = loads_numbers(text)
    except RecursionError:
        raise ValueError("event JSON is nested too deeply") from None
    if not isinstance(found, dict):
        raise ValueError("event JSON is not an object")
    data = upgrade_event(found)
    if ("NaN" in text or "Infinity" in text) and (
        cls := _classes().get(data.get("event_type", ""))
    ):
        for name in _fields(cls)[1]:
            if data.get(name) in WORDS:
                data[name] = float(data[name])
    return data
