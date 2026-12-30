"""What the upgrade of a 0.7 channel file renames, and the word it gives a type.

The files 0.7.4 saved for ``test_upgrade_from_074.py`` hold no record, no NumPy number and no
``scalar:any``, so these tables are built with the columns 0.7.4 writes for each.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pyarrow as pa
import pytest

from testerkit.data.old_names import upgrade_channel_record, upgrade_channel_table


def _segment(value_type: str, *values: tuple[str, pa.Array]) -> pa.Table:
    """One sample as 0.7 saved it: the value's columns between the time and TesterKit's own."""
    now = pa.array([datetime.now(UTC)], pa.timestamp("us", tz="UTC"))
    columns = [
        ("received_at", now),
        ("sampled_at", now),
        *values,
        ("source_method", pa.array(["measure_voltage"])),
        ("session_id", pa.array(["s"])),
        ("sample_offset", pa.array([0])),
    ]
    descriptor = json.dumps({"channel_id": "c", "value_type": value_type, "site": ""})
    return pa.Table.from_arrays(
        [array for _, array in columns],
        names=[name for name, _ in columns],
        metadata={"testerkit.channel_descriptor": descriptor, "schema_version": "0.2"},
    )


def _value_type(table: pa.Table) -> Any:
    return json.loads(table.schema.metadata[b"testerkit.channel_descriptor"])["value_type"]


@pytest.mark.parametrize(
    ("value", "word"),
    [
        (pa.array([datetime.now(UTC)]), "datetime"),
        (pa.array([1.5]), "float"),
        (pa.array(["a"]), "str"),
        (pa.array([{"a": 1}]), "dict"),
    ],
)
def test_scalar_any_is_the_type_of_the_column(value: pa.Array, word: str) -> None:
    upgraded = upgrade_channel_table(_segment("scalar:any", ("value", value)))

    assert _value_type(upgraded) == word


def test_scalar_any_without_a_column_is_not_called_a_list() -> None:
    assert upgrade_channel_record({"value_type": "scalar:any"})["value_type"] == "scalar:any"


@pytest.mark.parametrize(("value", "word"), [(2.5, "float"), (7, "int"), (True, "bool")])
def test_a_numpy_number_saved_as_struct_is_a_single_value(value: Any, word: str) -> None:
    table = _segment("struct", ("value", pa.array([value])), ("sample_interval", pa.array([0.0])))

    upgraded = upgrade_channel_table(table)

    assert _value_type(upgraded) == word
    assert "sample_interval_seconds" in upgraded.column_names


def test_a_records_fields_keep_their_names() -> None:
    table = _segment(
        "struct",
        ("site", pa.array(["1"])),
        ("sample_interval", pa.array([0.5])),
        ("value", pa.array([3.0])),
        ("source_method", pa.array(["mine"])),
    )

    upgraded = upgrade_channel_table(table)

    assert upgraded.column_names == [
        "received_at",
        "sampled_at",
        "site",
        "sample_interval",
        "value",
        "source_method",
        "driver_method",
        "session_id",
        "sample_offset",
    ]
    assert upgraded.column(2).to_pylist() == ["1"]
    assert upgraded.column(5).to_pylist() == ["mine"]
    assert upgraded.column(6).to_pylist() == ["measure_voltage"]
    assert _value_type(upgraded) == "dict"
    assert upgrade_channel_table(upgraded) is upgraded


def _forwarded(value: pa.Array, sample_interval: float | None) -> pa.Table:
    """A ``struct`` channel as 0.7.4's ``forward`` sends it: TesterKit's columns in its own
    order, and the fields of a record as one JSON text in ``value``."""
    now = pa.array([datetime.now(UTC)], pa.timestamp("us", tz="UTC"))
    descriptor = json.dumps({"channel_id": "c", "value_type": "struct", "site": ""})
    return pa.table(
        {
            "received_at": now,
            "sampled_at": now,
            "value": value,
            "source_method": pa.array(["observe"]),
            "session_id": pa.array(["s"]),
            "sample_interval": pa.array([sample_interval], pa.float64()),
            "sample_offset": pa.array([0]),
        },
        metadata={"testerkit.channel_descriptor": descriptor, "schema_version": "0.2"},
    )


def test_a_forwarded_record_stays_a_record() -> None:
    upgraded = upgrade_channel_table(_forwarded(pa.array(['{"a": 1.0, "b": "x"}']), None))

    assert _value_type(upgraded) == "dict"
    assert upgraded.column_names == [
        "received_at",
        "sampled_at",
        "value",
        "driver_method",
        "session_id",
        "sample_interval_seconds",
        "sample_offset",
    ]


def test_a_forwarded_numpy_text_is_a_single_value() -> None:
    upgraded = upgrade_channel_table(_forwarded(pa.array(["abc"]), 0.0))

    assert _value_type(upgraded) == "str"
    assert "sample_interval_seconds" in upgraded.column_names
