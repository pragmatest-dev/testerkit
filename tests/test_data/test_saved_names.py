"""Data in the layout of 0.7.x, read under the names of the next format."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pyarrow as pa
import pytest

from testerkit.data.old_names import (
    _rename_channel_event,
    _rename_event,
    _rename_event_table,
    upgrade_channel_record,
    upgrade_channel_table,
    upgrade_run_table,
)

WHEN = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
STAMP = pa.timestamp("us", tz="UTC")

OLD_IO = pa.list_(
    pa.struct(
        [
            ("name", pa.string()),
            ("value_type", pa.string()),
            ("value_int", pa.int64()),
            ("value_double", pa.float64()),
            ("value_bool", pa.bool_()),
            ("value_text", pa.string()),
            ("value_timestamp", STAMP),
            ("value_json", pa.string()),
            ("source_method", pa.string()),
        ]
    )
)
OLD_MEASUREMENTS = pa.list_(
    pa.struct([("name", pa.string()), ("value", pa.float64()), ("timestamp", STAMP)])
)


def _entry(value_type: str, source_method: str = "code", **value: Any) -> dict[str, Any]:
    return {"name": "x", "value_type": value_type, "source_method": source_method, **value}


def _run_table(entries: list[dict[str, Any]]) -> pa.Table:
    return pa.table(
        {
            "record_type": pa.array(["run", "vector"]),
            "inputs": pa.array([None, entries], OLD_IO),
            "outputs": pa.array([[], None], OLD_IO),
            "measurements": pa.array(
                [None, [{"name": "v", "value": 1.0, "timestamp": WHEN}]], OLD_MEASUREMENTS
            ),
        },
        metadata={"schema_version": "0.2"},
    )


def test_run_values_get_the_python_type_names():
    table = upgrade_run_table(
        _run_table(
            [
                _entry("scalar:float", value_double=1.5),
                _entry("scalar:int", value_text="18446744073709551615"),
                _entry("scalar:str", source_method="stand_in", value_text="a"),
                _entry("scalar:datetime", value_timestamp=WHEN),
                _entry("dict", value_json='{"a": 1}'),
                _entry("uri", value_text="file://a"),
            ]
        )
    )

    entries = table.column("inputs").to_pylist()[1]
    assert [e["value_type"] for e in entries] == ["float", "int", "str", "datetime", "dict", "uri"]
    assert entries[0]["value_float"] == 1.5
    assert entries[1]["value_str"] == "18446744073709551615"
    assert entries[2]["source_method"] == "auto_answer"
    assert entries[3]["value_datetime"] == WHEN
    assert not {"value_double", "value_text", "value_timestamp"} & set(entries[0])
    assert table.column("measurements").to_pylist()[1][0]["measured_at"] == WHEN
    assert table.column("inputs").to_pylist()[0] is None
    assert table.schema.metadata == {b"schema_version": b"0.2"}


@pytest.mark.parametrize(
    ("saved", "value_type"),
    [
        ("[1.0, 2.0]", "list[float]"),
        ('[1.0, {"$numberDouble": "NaN"}]', "list[float]"),
        ("[1, 2]", "list[int]"),
        ('["a"]', "list[str]"),
        ("[true]", "list[bool]"),
        ("[[1.0], [2.0, 3.0]]", "list[list[float]]"),
        ('[1, "a"]', "list"),
        ("[1, 2.0]", "list"),
        ("[]", "list"),
        ("[null, 1.0]", "list"),
        ('[{"a": 1}]', "list"),
        ("[[[1.0]]]", "list"),
    ],
)
def test_run_list_is_named_by_what_it_holds(saved: str, value_type: str):
    table = upgrade_run_table(_run_table([_entry("list", value_json=saved)]))

    assert table.column("inputs").to_pylist()[1][0]["value_type"] == value_type


def test_run_table_upgraded_twice_is_the_same_table():
    once = upgrade_run_table(_run_table([_entry("list", value_json='[1, "a"]')]))

    assert upgrade_run_table(once) is once


def test_run_table_without_these_columns_is_unchanged():
    table = pa.table({"record_type": ["run"]})

    assert upgrade_run_table(table) is table


@pytest.mark.parametrize(
    ("saved", "expected"),
    [
        (
            {"event_type": "site.completed", "error_message": "boom", "site_index": 1},
            {"event_type": "site.ended", "message": "boom", "site_index": 1},
        ),
        (
            {
                "event_type": "test.measurement",
                "measurement_timestamp": "2026-01-02T03:04:05Z",
                "step_retry": 2,
                "retry": 1,
            },
            {
                "event_type": "measurement.recorded",
                "measured_at": "2026-01-02T03:04:05Z",
                "step_retry": 2,
                "vector_retry": 1,
            },
        ),
        (
            {"event_type": "test.step_ended", "retry": 1},
            {"event_type": "step.ended", "step_retry": 1},
        ),
        (
            {"event_type": "test.vector_started", "step_retry": 1, "retry": 0},
            {"event_type": "vector.started", "step_retry": 1, "vector_retry": 0},
        ),
        (
            {"event_type": "route.opened", "connection_name": "vout"},
            {"event_type": "route.opened", "fixture_connection": "vout"},
        ),
        (
            {
                "event_type": "fixture.identity_verified",
                "expected": {"serial": "A"},
                "actual": {"serial": "B", "model": "M"},
            },
            {
                "event_type": "instrument.identity_verified",
                "expected": {"serial_number": "A"},
                "actual": {"serial_number": "B", "model": "M"},
            },
        ),
        (
            {"event_type": "instrument.reserved", "waited_ms": 1500.0},
            {"event_type": "instrument.reserved", "waited_seconds": 1.5},
        ),
        (
            {"event_type": "channel.started", "source_method": "observe", "site": "1"},
            {"event_type": "channel.started", "driver_method": None, "site_index": 1},
        ),
        (
            {"event_type": "channel.started", "source_method": "measure_current", "site": None},
            {
                "event_type": "channel.started",
                "driver_method": "measure_current",
                "site_index": None,
            },
        ),
        (
            {"event_type": "channel.ended", "site": "left"},
            {"event_type": "channel.ended", "site": "left"},
        ),
        (
            {"event_type": "fixture.instrument_connected", "role": "dmm"},
            {"event_type": "instrument.connected", "instrument_role": "dmm"},
        ),
        ({"event_type": "channel.checkpoint"}, {"event_type": "channel.checkpointed"}),
        ({"event_type": "file.checkpoint"}, {"event_type": "file.checkpointed"}),
        (
            {"event_type": "test.observation", "source_method": "operator"},
            {"event_type": "output.recorded", "source_method": "operator"},
        ),
        (
            {"event_type": "instrument.set", "attribute": "voltage"},
            {"event_type": "instrument.set", "attribute": "voltage"},
        ),
    ],
)
def test_event(saved: dict[str, Any], expected: dict[str, Any]):
    def rename(data: dict[str, Any]) -> dict[str, Any]:
        return _rename_channel_event(_rename_event(dict(data)))

    once = rename(saved)

    assert once == expected
    assert rename(once) == expected


def test_event_table_renames_the_column_and_the_json():
    payloads = [
        {"event_type": "test.step_started", "step_name": "a"},
        {"event_type": "run.started"},
    ]
    table = pa.table(
        {
            "event_type": [p["event_type"] for p in payloads],
            "json": [json.dumps(p) for p in payloads],
        },
        metadata={"schema_version": "0.3"},
    )

    once = _rename_event_table(table)

    assert once.column("event_type").to_pylist() == ["step.started", "run.started"]
    assert json.loads(once.column("json")[0].as_py())["event_type"] == "step.started"
    assert once.column("json")[1] == table.column("json")[1]
    assert once.schema.metadata == table.schema.metadata
    assert _rename_event_table(once) is once


def _channel_table(value_type: str, value: pa.Array, site: str = "", **columns: Any) -> pa.Table:
    descriptor = {
        "channel_id": "c",
        "value_type": value_type,
        "site": site,
        "first_seen": "2026-01-02T03:04:05Z",
    }
    return pa.table(
        {"value": value, "source_method": pa.array(["observe", "measure_current"]), **columns},
        metadata={
            b"testerkit.channel_descriptor": json.dumps(descriptor).encode(),
            b"schema_version": b"0.2",
        },
    )


def _descriptor(table: pa.Table) -> dict[str, Any]:
    return json.loads(table.schema.metadata[b"testerkit.channel_descriptor"])


def test_channel_array_file():
    table = _channel_table(
        "array:float",
        pa.array([[1.0], [2.0]]),
        site="0",
        sample_interval=pa.array([0.5, None]),
    )

    once = upgrade_channel_table(table)

    assert once.column_names == ["value", "driver_method", "sample_interval_seconds"]
    assert once.column("driver_method").to_pylist() == ["", "measure_current"]
    assert once.column("sample_interval_seconds").to_pylist() == [0.5, None]
    assert _descriptor(once) == {
        "channel_id": "c",
        "value_type": "list[float]",
        "first_seen_at": "2026-01-02T03:04:05Z",
        "site_index": 0,
    }
    assert once.schema.metadata[b"schema_version"] == b"0.2"
    assert upgrade_channel_table(once) is once


@pytest.mark.parametrize(
    ("old", "value", "new"),
    [
        ("scalar:int", pa.array([1, 2]), "int"),
        ("scalar:bool", pa.array([True, False]), "bool"),
        ("struct", pa.array(["a", "b"]), "dict"),
        ("array:any", pa.array([[[1.0]], [[2.0]]]), "list[list[float]]"),
        ("array:any", pa.array([["a"], ["b"]]), "list"),
    ],
)
def test_channel_value_type(old: str, value: pa.Array, new: str):
    assert _descriptor(upgrade_channel_table(_channel_table(old, value)))["value_type"] == new


def test_channel_site_name_is_kept():
    once = upgrade_channel_table(_channel_table("scalar:int", pa.array([1, 2]), site="left"))

    assert _descriptor(once)["site"] == "left"
    assert "site_index" not in _descriptor(once)
    assert upgrade_channel_table(once) is once


@pytest.mark.parametrize(
    ("sites", "column", "values"),
    [(["1", ""], "site_index", [1, None]), (["1", "left"], "site", ["1", "left"])],
)
def test_channel_live_batch_site(sites: list[str], column: str, values: list[Any]):
    once = upgrade_channel_table(pa.table({"channel_id": ["c", "c"], "site": sites}))

    assert once.column(column).to_pylist() == values


def test_channel_record_keeps_its_own_keys():
    table = pa.table({"sample_interval": [1.0]})

    assert upgrade_channel_table(table) is table


def test_channel_schema_alone():
    schema = _channel_table("scalar:float", pa.array([1.0, 2.0])).schema

    once = upgrade_channel_table(schema.empty_table())

    assert once.column_names == ["value", "driver_method"]
    assert _descriptor(once)["value_type"] == "float"


@pytest.mark.parametrize(
    ("saved", "expected"),
    [
        (
            {
                "channel_id": "c",
                "value_type": "array:float",
                "site": "1",
                "wiring": "0a1b2c3d",
                "unit": "V",
            },
            {
                "channel_id": "c",
                "value_type": "list[float]",
                "site_index": 1,
                "wiring": "0a1b2c3d",
                "unit": "V",
            },
        ),
        (
            {
                "site": "",
                "value": ["1", "2"],
                "source_method": ["stream", "measure_current"],
                "sample_interval": [None, 0.5],
            },
            {
                "site_index": None,
                "value": ["1", "2"],
                "driver_method": ["", "measure_current"],
                "sample_interval_seconds": [None, 0.5],
            },
        ),
        (
            {"value_type": "struct", "site": "left", "first_seen": "2026-01-02T03:04:05Z"},
            {"value_type": "dict", "site": "left", "first_seen_at": "2026-01-02T03:04:05Z"},
        ),
    ],
)
def test_channel_record(saved: dict[str, Any], expected: dict[str, Any]):
    once = upgrade_channel_record(dict(saved))

    assert once == expected
    assert upgrade_channel_record(dict(once)) == expected
