"""What the upgrade of a 0.7 channel file renames, and the word it gives a type.

The files 0.7.4 saved for ``test_upgrade_from_074.py`` hold no record, no NumPy number and no
``scalar:any``, so these tables are built with the columns 0.7.4 writes for each.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit.cli.forward_cmd import _channel_wire_table
from testerkit.data.channels.index import ChannelIndex
from testerkit.data.old_names import upgrade_channel_record, upgrade_channel_table
from testerkit.replication import read_closed_channel_segments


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


def _record_segment(record: dict[str, Any]) -> pa.Table:
    """A record as 0.7.4 saves it: the fields, then TesterKit's own ``source_method``. A field
    called ``source_method`` also took the value of TesterKit's own."""
    now = pa.array([datetime.now(UTC)], pa.timestamp("us", tz="UTC"))
    columns = [("received_at", now), ("sampled_at", now)]
    columns += [(name, pa.array([value])) for name, value in record.items()]
    columns += [
        ("source_method", pa.array([record.get("source_method", "observe")])),
        ("session_id", pa.array(["0123456789abcdef"])),
        ("sample_offset", pa.array([0])),
    ]
    descriptor = json.dumps({"channel_id": "c", "value_type": "struct", "site": ""})
    return pa.Table.from_arrays(
        [array for _, array in columns],
        names=[name for name, _ in columns],
        metadata={"testerkit.channel_descriptor": descriptor, "schema_version": "0.2"},
    )


_RECORDS = {
    "driver_method": {"driver_method": "mine", "a": 1.0},
    "sample_interval_seconds": {"sample_interval_seconds": "mine", "a": 1.0},
    "all": {
        "driver_method": "mine",
        "sample_interval_seconds": 0.5,
        "source_method": "s",
        "sample_interval": 2.0,
    },
    "source_method_last": {"driver_method": "mine", "source_method": "s"},
}


def _saved(channels_dir: Path, record: dict[str, Any]) -> None:
    path = channels_dir / "2026-12-01" / "c_01234567.arrow"
    path.parent.mkdir(parents=True)
    table = _record_segment(record)
    with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)


@pytest.mark.parametrize("record", _RECORDS.values(), ids=_RECORDS)
def test_a_saved_record_is_read_with_every_field(tmp_path: Path, record: dict) -> None:
    _saved(tmp_path, record)
    index = ChannelIndex(tmp_path)
    index.open()
    try:
        table = index.query(
            "c", session_id=None, start=None, end=None, last_n=None, max_points=None
        )
    finally:
        index.close()

    (value,) = table.column("value").to_pylist()
    assert (json.loads(value) if isinstance(value, str) else value) == record


@pytest.mark.parametrize("record", _RECORDS.values(), ids=_RECORDS)
def test_a_saved_record_is_forwarded_with_every_field(tmp_path: Path, record: dict) -> None:
    _saved(tmp_path, record)

    (segment,) = read_closed_channel_segments(tmp_path, set())
    wire = _channel_wire_table(segment)

    assert [json.loads(v) for v in wire.column("value").to_pylist()] == [record]
    for table in (segment.table, wire, upgrade_channel_table(wire)):
        assert len(set(table.column_names)) == len(table.column_names)
    own = record.get("source_method", "")  # 0.7's default, "observe", is no driver method
    assert wire.column("driver_method").to_pylist() == [own]
