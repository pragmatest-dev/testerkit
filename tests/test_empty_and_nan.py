"""An empty reading is an error and ``NaN`` a failure (Y242); ``NaN`` and infinity are kept."""

from __future__ import annotations

import json
import math
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any, get_args
from uuid import uuid4

import duckdb
import pyarrow as pa
import pytest
from pydantic import BaseModel

from testerkit.analysis.history import RunHistory, _input_set_values
from testerkit.analysis.metrics import calculate_ppk
from testerkit.api import responses
from testerkit.api.app import _serialize_ref
from testerkit.api.schemas import MeasurementView, RunView
from testerkit.data._event_json import read_event_json, write_event_json
from testerkit.data._json_numbers import SPELLED, loads_numbers, plain_json, plain_json_sql
from testerkit.data._sql_helpers import io_map_select
from testerkit.data.backends._row_helpers import _io_entry
from testerkit.data.channels.models import (
    ChannelQueryResult,
    ChannelSample,
    batch_row_to_sample,
    sample_to_batch,
)
from testerkit.data.channels.window import decode_value_column
from testerkit.data.events import MeasurementRecorded
from testerkit.data.models import Waveform
from testerkit.data.read_models import (
    InputSetsCatalogRow,
    InputSetValuesRequest,
    input_set_text_expr,
)
from testerkit.mcp.server import _marked
from testerkit.models.enums import Comparator
from testerkit.models.test_config import Limit
from testerkit.ui.pages.channels.list import _sparkline_svg
from testerkit.ui.pages.explore_model import parse_input_set

_VALUES_REQUEST = {
    "step_path": "s",
    "measurement_name": "m",
    "since": "2026-01-01",
    "input_set_code": "0",
}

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


def test_json_that_is_written_is_strict_and_reads_back() -> None:
    """A list or dict in a run file: no bare NaN, numbers stay numbers."""
    value = [math.inf, "NaN", {"$numberDouble": "NaN"}]
    text = _io_entry("x", value)["value_json"]
    json.loads(text, parse_constant=pytest.fail)
    assert loads_numbers(text) == value
    assert math.isnan(loads_numbers("NaN"))  # as older files hold it

    entries = input_set_text_expr(
        "[{'name': 'x', 'uut_pin': NULL, 'value_type': 'float', "
        "'value_int': NULL, 'value_float': v, 'value_bool': NULL, 'value_str': NULL, "
        "'value_datetime': CAST(NULL AS TIMESTAMPTZ), 'value_json': NULL, 'unit': NULL}]"
    )
    rows = duckdb.execute(
        f"SELECT {entries} FROM (VALUES ('nan'::DOUBLE), ('-inf'::DOUBLE), (1.5)) t(v)"
    ).fetchall()
    read = [json.loads(text, parse_constant=pytest.fail)[0]["value_float"] for (text,) in rows]
    assert read == ["NaN", "-Infinity", 1.5]


def test_a_person_reads_a_stored_list_as_words_never_the_wrapping() -> None:
    value = [math.nan, -math.inf, 1.5, "NaN", {"$numberDouble": "NaN"}, {"a": math.inf}]
    stored = _io_entry("x", value)["value_json"]
    read = ["NaN", "-Infinity", 1.5, "NaN", {"$numberDouble": "NaN"}, {"a": "Infinity"}]
    assert json.loads(plain_json(stored), parse_constant=pytest.fail) == read
    # The same in SQL, which run, step and report rows read through.
    sql = f"SELECT {plain_json_sql('v')} FROM (VALUES (?)) t(v)"
    assert duckdb.execute(sql, [stored]).fetchall() == [(plain_json(stored),)]
    rows = io_map_select("t", "k", "m", "true")
    table = (
        "CREATE TABLE t AS SELECT 1 AS k, 'x' AS name, 0 AS ordinal, 'list' AS value_type, "
        "? AS value_json, NULL::BOOLEAN AS value_bool, NULL::BIGINT AS value_int, "
        "NULL::DOUBLE AS value_float, NULL::TIMESTAMP AS value_datetime, "
        "NULL::VARCHAR AS value_str"
    )
    with duckdb.connect() as db:
        db.execute(table, [stored])
        [(_, entries)] = db.execute(rows).fetchall()
        assert entries["x"]["value_json"] == stored
    catalog = json.dumps([{"name": "x", "value_type": "list", "value_json": stored}])
    row = InputSetsCatalogRow.model_construct(input_set_code="c", input_set=catalog)
    assert parse_input_set(row).values == {"x": plain_json(stored)}
    assert _input_set_values(catalog) == {"x": plain_json(stored)}


def test_a_channel_gives_back_nan_and_infinity_and_sends_words() -> None:
    value = [1.0, math.nan, math.inf, -math.inf]
    sample = ChannelSample(channel_id="c", value=value, received_at=datetime.now(UTC))
    batch = sample_to_batch(sample)
    for read in (
        batch_row_to_sample(batch, 0).value,
        decode_value_column(pa.Table.from_batches([batch])).column("value")[0].as_py(),
    ):
        assert math.isnan(read[1]) and read[2:] == [math.inf, -math.inf]
    words = [1.0, "NaN", "Infinity", "-Infinity"]
    result = ChannelQueryResult(channel_id="c", data=[{"value": value}])
    assert json.loads(result.model_dump_json())["data"] == [{"value": words}]
    ref = _serialize_ref(pa.table({"value": [value]}))
    assert isinstance(ref, dict) and ref["data"] == [{"value": words}]


def test_the_ref_route_and_the_values_request_take_nan_and_infinity() -> None:
    request = InputSetValuesRequest.model_validate(
        {**_VALUES_REQUEST, "limit_low": 0, "limit_high": "Infinity"}
    )
    assert request.limit_high == math.inf
    ref = _serialize_ref(Waveform(dt=1.0, Y=[1.0, math.nan, -math.inf]))
    assert isinstance(ref, dict) and ref["Y"] == [1.0, "NaN", "-Infinity"]


def test_the_channel_list_chart_leaves_nan_and_infinity_out() -> None:
    svg = _sparkline_svg([1.0, math.nan, 2.0, math.inf])
    assert "nan" not in svg and "inf" not in svg and "<polyline" in svg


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
    pending += [RunView, RunHistory]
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
            if name != "duration_seconds" and (float in found or Any in found):
                if SPELLED not in [*field.metadata, *(m for p in found for m in _metadata(p))]:
                    bare.append(f"{model.__name__}.{name}")
    assert not bare


def _metadata(annotation: object) -> tuple[object, ...]:
    return getattr(annotation, "__metadata__", ())
