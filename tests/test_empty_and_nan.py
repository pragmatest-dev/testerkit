"""An empty reading is an error and ``NaN`` a failure (Y242); ``NaN`` and infinity are kept."""

from __future__ import annotations

import json
import math
from collections.abc import Iterator
from typing import Any, get_args
from uuid import uuid4

import pytest
from pydantic import BaseModel

from testerkit.analysis.diagnosis import Diagnosis
from testerkit.analysis.metrics import calculate_ppk
from testerkit.api import responses
from testerkit.api.schemas import MeasurementView, RunView
from testerkit.data._event_json import read_event_json, write_event_json
from testerkit.data._json_numbers import SPELLED
from testerkit.data.events import MeasurementRecorded
from testerkit.mcp.server import _marked
from testerkit.models.enums import Comparator
from testerkit.models.test_config import Limit

_SIDES = {
    "EQ": {"nominal": 5},
    "NE": {"nominal": 5},
    "LT": {"high": 5},
    "LE": {"high": 5},
    "GT": {"low": 5},
    "GE": {"low": 5},
}


def test_nan_satisfies_no_limit_and_infinity_is_compared_as_a_number() -> None:
    for comparator in Comparator:
        sides = _SIDES.get(comparator, {"low": 1, "high": 9})
        limit = Limit.model_validate({"comparator": comparator, **sides})
        assert math.nan not in limit, comparator
    assert math.nan not in Limit(nominal=5)  # names no edge, so any number is inside
    assert math.inf in Limit(low=0, comparator=Comparator.GE)


def test_stored_event_json_keeps_numbers_as_numbers_and_text_as_text() -> None:
    given = {
        "number": math.nan,
        "low": [-math.inf],
        "text": "NaN",
        "own": {"$numberDouble": "NaN"},
        "escaped": {"$$numberDouble": math.inf},
    }
    event = MeasurementRecorded(
        session_id=uuid4(),
        step_name="s",
        step_index=0,
        measurement_name="m",
        value=math.nan,
        limit_high=math.inf,
        outputs=given,
    )
    stored = write_event_json(event)
    json.loads(stored, parse_constant=pytest.fail)  # refuses a bare NaN or Infinity token
    read = read_event_json(stored)
    assert math.isnan(read["value"]) and read["limit_high"] == math.inf
    outputs = read["outputs"]
    assert math.isnan(outputs.pop("number"))
    assert outputs == {k: v for k, v in given.items() if k != "number"}
    assert event.outputs == given  # the event itself is left as it was


def test_ppk_leaves_nan_and_infinity_out() -> None:
    result = calculate_ppk([1.0, math.nan, 2.0, math.inf, 3.0], 0.0, 10.0, min_samples=1)
    assert (result["n"], result["mean"]) == (3, 2.0)


def test_http_and_mcp_answers_say_nan_and_infinity_as_words() -> None:
    values = {"a": math.nan, "b": [math.inf, -math.inf], "c": None}
    words = {"a": "NaN", "b": ["Infinity", "-Infinity"], "c": None}
    row = MeasurementView(measurement_name="m", measurement_value=math.nan, outputs=values)
    for answer in (row.model_dump(mode="json"), json.loads(row.model_dump_json())):
        assert (answer["measurement_value"], answer["outputs"]) == ("NaN", words)
    assert math.isnan(row.model_dump()["measurement_value"])
    assert _marked(values) == words
    schema = MeasurementView.model_json_schema(mode="serialization")["properties"]
    assert schema["measurement_value"]["anyOf"][1]["enum"] == ["NaN", "Infinity", "-Infinity"]


def test_every_answer_field_that_can_hold_a_reading_spells_nan() -> None:
    """A new ``float`` or ``Any`` field in an HTTP answer needs ``Number`` or ``SPELLED``."""

    def parts(annotation: object) -> Iterator[object]:
        yield annotation
        for inner in get_args(annotation):
            yield from parts(inner)

    seen: set[type[BaseModel]] = set()
    pending = [m for m in vars(responses).values() if isinstance(m, type)]
    pending += [RunView, Diagnosis]
    bare: list[str] = []
    while pending:
        model = pending.pop()
        if not issubclass(model, BaseModel) or model in seen:
            continue
        # A definition from YAML is not a reading.
        sources = ("testerkit.models", "testerkit.prompts")
        if any(c.__module__.startswith(sources) for c in model.__mro__):
            continue
        if model is responses.YamlSchemaResponse:
            continue
        seen.add(model)
        for name, field in model.model_fields.items():
            found = list(parts(field.annotation))
            pending += [p for p in found if isinstance(p, type)]
            if name != "duration_s" and (float in found or Any in found):
                if SPELLED not in [*field.metadata, *(m for p in found for m in _metadata(p))]:
                    bare.append(f"{model.__name__}.{name}")
    assert not bare


def _metadata(annotation: object) -> tuple[object, ...]:
    return getattr(annotation, "__metadata__", ())
