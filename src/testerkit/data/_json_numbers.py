"""``NaN`` and infinity in the JSON that TesterKit sends (Y243).

JSON has no number for them, and ``null`` means an empty reading, so they are sent as the
words ``"NaN"``, ``"Infinity"`` and ``"-Infinity"``. A model field that can carry a reading is
typed with :data:`Number` or marked with :data:`SPELLED`; anything else that becomes JSON goes
through :func:`spell_non_finite`. All of them change the JSON form only: in Python the value
stays a float.
"""

from __future__ import annotations

import math
from typing import Annotated, Any

from pydantic import PlainSerializer, WithJsonSchema

#: The words, each of which ``float()`` reads back.
WORDS = ("NaN", "Infinity", "-Infinity")


def word_for(value: float) -> str:
    """The word for a float that is not finite."""
    return "NaN" if math.isnan(value) else "Infinity" if value > 0 else "-Infinity"


def spell_non_finite(value: Any) -> Any:
    """``value`` with every NaN or infinite float in it, at any depth, replaced by its word."""
    if isinstance(value, float):
        return value if math.isfinite(value) else word_for(value)
    if isinstance(value, dict):
        return {k: spell_non_finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [spell_non_finite(v) for v in value]
    return value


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
