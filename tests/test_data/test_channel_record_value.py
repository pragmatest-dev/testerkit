"""A record is saved whole in the ``value`` column of a channel file, so none of its fields can
take the place of one of TesterKit's own columns."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit.cli import forward_cmd
from testerkit.cli.forward_cmd import _channel_wire_table
from testerkit.data.channels.models import OWN_COLUMNS, ChannelSample
from testerkit.data.channels.store import ChannelStore
from testerkit.replication import read_closed_channel_segments

_OWN = [
    "received_at",
    "sampled_at",
    "driver_method",
    "session_id",
    "sample_offset",
    "sample_interval_seconds",
]

# A value of another type than TesterKit's column of that name.
_CLASHES: list[tuple[str, Any]] = [
    ("received_at", 7),
    ("sampled_at", "noon"),
    ("driver_method", "mine"),
    ("session_id", 5),
    ("sample_offset", 42),
    ("sample_interval_seconds", "fast"),
]


def test_the_list_of_our_columns() -> None:
    assert OWN_COLUMNS == set(_OWN)


def _files(data_dir: Path) -> list[Path]:
    return sorted((data_dir / "channels").glob("*/*.arrow"))


def _write(data_dir: Path, records: list[Any], many: bool) -> tuple[Any, pa.Table]:
    """Write *records*; what the writing process reads back, and the session it wrote as."""
    session = uuid4()
    store = ChannelStore(data_dir, session)
    if many:
        store.write_many("r", records)
    else:
        for record in records:
            store.write("r", record)
    direct = store.query("r")
    store.close()
    return session, direct


def _indexed(data_dir: Path) -> list[dict[str, Any]]:
    reader = ChannelStore(data_dir, uuid4(), index=True)
    reader.open()
    try:
        return reader.query("r").to_pylist()
    finally:
        reader.close()


def _forwarded(data_dir: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for segment in read_closed_channel_segments(data_dir / "channels", sent=set()):
        wire = _channel_wire_table(segment)
        assert wire.column_names == [
            "received_at",
            "sampled_at",
            "value",
            "driver_method",
            "session_id",
            "sample_interval_seconds",
            "sample_offset",
        ]
        assert wire.schema.field("value").type == pa.utf8()
        rows += wire.to_pylist()
    return rows


def _assert_ours(rows: list[dict[str, Any]], session: Any) -> None:
    assert [r["session_id"] for r in rows] == [str(session)] * len(rows)
    assert [r["sample_offset"] for r in rows] == list(range(len(rows)))
    assert [r["driver_method"] for r in rows] == [""] * len(rows)
    assert [r["sampled_at"] for r in rows] == [None] * len(rows)
    assert all((datetime.now(UTC) - r["received_at"]).total_seconds() < 120 for r in rows)


def _assert_everywhere(
    data_dir: Path,
    records: list[dict[str, Any]],
    many: bool,
    want: list[dict[str, Any]],
    sent: list[dict[str, Any]] | None = None,
) -> None:
    """*want*: the records as queried. *sent*: as ``forward`` sends them, each with the fields
    of its own file."""
    session, direct = _write(data_dir, records, many)

    direct_rows = direct.to_pylist()
    assert [r["value"] for r in direct_rows] == want
    _assert_ours(direct_rows, session)

    indexed = _indexed(data_dir)
    assert [r["value"] for r in indexed] == want
    _assert_ours(indexed, session)

    forwarded = _forwarded(data_dir)
    assert [json.loads(r["value"]) for r in forwarded] == (sent or want)
    _assert_ours(forwarded, session)


@pytest.mark.parametrize("many", [False, True], ids=["write", "write_many"])
@pytest.mark.parametrize(("name", "value"), _CLASHES, ids=[n for n, _ in _CLASHES])
def test_a_field_with_the_name_of_our_column(
    tmp_path: Path, name: str, value: Any, many: bool
) -> None:
    records = [{"volts": 1.0, name: value}, {"volts": 2.0, name: value}]

    _assert_everywhere(tmp_path, records, many, records)


@pytest.mark.parametrize("many", [False, True], ids=["write", "write_many"])
def test_all_our_names_in_one_record(tmp_path: Path, many: bool) -> None:
    records = [{name: value for name, value in _CLASHES}]

    _assert_everywhere(tmp_path, records, many, records)


@pytest.mark.parametrize("many", [False, True], ids=["write", "write_many"])
def test_a_record_that_looks_like_a_list_is_a_record(tmp_path: Path, many: bool) -> None:
    records = [{"value": [1.0, 2.0], "sample_interval_seconds": 0.5, "volts": 3.0}]

    _assert_everywhere(tmp_path, records, many, records)


@pytest.mark.parametrize("many", [False, True], ids=["write", "write_many"])
def test_a_field_named_value(tmp_path: Path, many: bool) -> None:
    records = [{"value": 3.0, "a": 1.0}]

    _assert_everywhere(tmp_path, records, many, records)


@pytest.mark.parametrize("many", [False, True], ids=["write", "write_many"])
def test_an_empty_record(tmp_path: Path, many: bool) -> None:
    records: list[dict[str, Any]] = [{}, {}]

    _assert_everywhere(tmp_path, records, many, records)


@pytest.mark.parametrize("many", [False, True], ids=["write", "write_many"])
def test_an_empty_record_before_one_with_fields(tmp_path: Path, many: bool) -> None:
    # one by one, each record is in a file of its own, without the fields of the other
    sent = None if many else [{}, {"a": 1.0}]

    _assert_everywhere(tmp_path, [{}, {"a": 1.0}], many, [{"a": None}, {"a": 1.0}], sent)


@pytest.mark.parametrize("many", [False, True], ids=["write", "write_many"])
def test_new_and_missing_fields(tmp_path: Path, many: bool) -> None:
    records = [{"a": 1.0}, {"a": 2.0, "session_id": "x"}, {"b": 4}]
    want = [
        {"a": 1.0, "session_id": None, "b": None},
        {"a": 2.0, "session_id": "x", "b": None},
        {"a": None, "session_id": None, "b": 4},
    ]

    sent = None if many else [{"a": 1.0}, {"a": 2.0, "session_id": "x"}, want[2]]

    _assert_everywhere(tmp_path, records, many, want, sent)


@pytest.mark.parametrize("many", [False, True], ids=["write", "write_many"])
def test_mixed_types_with_empty_values(tmp_path: Path, many: bool) -> None:
    records = [
        {"f": 1.5, "i": 2**62, "b": True, "s": "on", "l": [1, 2], "n": None, "late": None},
        {"f": None, "i": None, "b": None, "s": None, "l": None, "n": None, "late": 2.5},
    ]

    _assert_everywhere(tmp_path, records, many, records)


def test_the_file_holds_the_record_whole_with_its_types(tmp_path: Path) -> None:
    _write(tmp_path, [{"volts": 1.0, "count": 2, "session_id": "mine"}], many=False)

    (path,) = _files(tmp_path)
    schema = ipc.open_stream(path).read_all().schema

    assert schema.names == [
        "received_at",
        "sampled_at",
        "value",
        "driver_method",
        "session_id",
        "sample_offset",
    ]
    assert schema.field("value").type == pa.struct(
        [("volts", pa.float64()), ("count", pa.int64()), ("session_id", pa.utf8())]
    )


@pytest.mark.parametrize(
    ("value", "columns"),
    [
        (1.5, ["value"]),
        ([1.0, 2.0], ["value", "sample_interval_seconds"]),
    ],
    ids=["number", "list"],
)
def test_the_files_of_numbers_and_lists_are_as_before(
    tmp_path: Path, value: Any, columns: list[str]
) -> None:
    _write(tmp_path, [value], many=False)

    (path,) = _files(tmp_path)

    assert ipc.open_stream(path).read_all().schema.names == [
        "received_at",
        "sampled_at",
        *columns,
        "driver_method",
        "session_id",
        "sample_offset",
    ]


def test_live_readers_get_the_record_as_written(tmp_path: Path) -> None:
    record = {name: value for name, value in _CLASHES}
    store = ChannelStore(tmp_path, uuid4(), index=True)
    received: list[ChannelSample] = []
    store.on_channel("r", received.append)

    store.write("r", record)

    assert not _files(tmp_path)  # not saved yet: the answer is from the live rows
    assert [s.value for s in received] == [record]
    assert store.query("r").column("value").to_pylist() == [record]
    store.close()


def _old_segment(data_dir: Path, fields: dict[str, pa.Array]) -> None:
    """A record file as the builds before the struct saved it: a column for each field, between
    the times and TesterKit's other columns."""
    now = pa.array([datetime.now(UTC)], pa.timestamp("us", tz="UTC"))
    columns = {
        "received_at": now,
        "sampled_at": pa.array([None], pa.timestamp("us", tz="UTC")),
        **fields,
        "driver_method": pa.array([""]),
        "session_id": pa.array(["12345678-old"]),
        "sample_offset": pa.array([0]),
    }
    descriptor = json.dumps({"channel_id": "r", "value_type": "dict"})
    table = pa.table(
        columns,
        metadata={"testerkit.channel_descriptor": descriptor, "schema_version": "0.3"},
    )
    path = data_dir / "channels" / "2026-01-01" / "r_12345678.arrow"
    path.parent.mkdir(parents=True)
    with ipc.new_stream(path, table.schema) as writer:
        writer.write_table(table)


def test_a_file_with_a_column_for_each_field_is_still_read(tmp_path: Path) -> None:
    _old_segment(tmp_path, {"volts": pa.array([1.0]), "value": pa.array([2])})

    assert [r["value"] for r in _indexed(tmp_path)] == [{"volts": 1.0, "value": 2}]
    assert [r["value"] for r in _forwarded(tmp_path)] == ['{"volts": 1.0, "value": 2}']


def test_records_with_other_fields_are_forwarded_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ChannelStore(tmp_path, uuid4())
    store.write("r", {"a": 1.0})
    store.write("r", {"a": 2.0, "b": "x"})
    store.close()
    posted: list[pa.Table] = []

    def _post(url: str, token: str, channel_id: str, table: pa.Table, **_: Any) -> dict[str, Any]:
        posted.append(table)
        return {"segment_key": "k", "row_count": table.num_rows, "inserted": True}

    monkeypatch.setattr(forward_cmd, "_post_channel_segment", _post)
    forward_cmd._forward_channels_once(
        tmp_path / "channels",
        tmp_path / "cursor.json",
        "http://x",
        "tk",
        timeout=5.0,
        flush_all=True,
    )

    assert [t.column("value").to_pylist() for t in posted] == [
        ['{"a": 1.0}', '{"a": 2.0, "b": "x"}']
    ]


def test_a_record_after_numbers_is_refused(tmp_path: Path) -> None:
    store = ChannelStore(tmp_path, uuid4())
    store.write("r", 1.0)

    with pytest.raises(ValueError, match="type 'float' is fixed for this session"):
        store.write("r", {"a": 1.0})
    store.close()


def test_two_streams_with_fields_in_another_order_are_read_together(tmp_path: Path) -> None:
    store = ChannelStore(tmp_path, uuid4())
    store.write("r", {"a": 1.0, "b": 2.0})
    store.write("r", {"b": 3.0, "c": 4.0, "a": 5.0}, instrument_role="dmm")

    rows = store.query("r").column("value").to_pylist()
    store.close()

    assert rows == [{"a": 1.0, "b": 2.0, "c": None}, {"a": 5.0, "b": 3.0, "c": 4.0}]


@pytest.mark.parametrize("many", [False, True], ids=["write", "write_many"])
@pytest.mark.parametrize("number", [3.0, 3, True], ids=["float", "int", "bool"])
def test_a_zero_dimensional_array_is_a_number(tmp_path: Path, number: Any, many: bool) -> None:
    session, direct = _write(tmp_path, [np.array(number), np.array(number)], many)

    (path, *_) = _files(tmp_path)
    schema = ipc.open_stream(path).read_all().schema
    assert schema.field("value").type == pa.scalar(number).type
    direct_rows = direct.to_pylist()
    indexed = _indexed(tmp_path)
    for rows in (direct_rows, indexed):
        assert [(type(r["value"]), r["value"]) for r in rows] == [(type(number), number)] * 2
        _assert_ours(rows, session)
    forwarded = [
        row
        for segment in read_closed_channel_segments(tmp_path / "channels", sent=set())
        for row in _channel_wire_table(segment).to_pylist()
    ]
    assert [(type(r["value"]), r["value"]) for r in forwarded] == [(type(number), number)] * 2
    assert [json.dumps(r["value"]) for r in forwarded] == [json.dumps(number)] * 2
    assert [r["sample_interval_seconds"] for r in forwarded] == [None, None]
    _assert_ours(forwarded, session)


def test_a_channel_of_numbers_takes_a_zero_dimensional_array(tmp_path: Path) -> None:
    store = ChannelStore(tmp_path, uuid4())
    store.write("r", 1.0)
    store.write("r", np.array(3.0))
    store.write_many("r", [np.array(4.0), 5.0])

    assert store.query("r").column("value").to_pylist() == [1.0, 3.0, 4.0, 5.0]
    store.close()
