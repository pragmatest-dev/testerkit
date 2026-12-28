"""Append files: exclusive creation, reading complete batches from a byte position, EOS."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit.data._append_file import open_exclusive, read_append, utc_today

_SCHEMA = pa.schema([("v", pa.int64())])


def _batch(value: int) -> pa.RecordBatch:
    return pa.record_batch({"v": [value]}, schema=_SCHEMA)


def _write(path: Path, *values: int, close: bool) -> ipc.RecordBatchStreamWriter:
    writer = open_exclusive(path, _SCHEMA)
    for value in values:
        writer.write_batch(_batch(value))
    if close:
        writer.close()
    return writer


def test_an_open_file_is_read_and_is_not_closed(tmp_path: Path) -> None:
    writer = _write(tmp_path / "a.arrow", 1, 2, close=False)
    found = read_append(tmp_path / "a.arrow")
    assert found is not None
    assert found.table().column("v").to_pylist() == [1, 2]
    assert found.offset == found.offsets[-1]
    assert not found.closed
    writer.close()


def test_a_file_with_the_end_marker_is_closed(tmp_path: Path) -> None:
    path = tmp_path / "a.arrow"
    _write(path, 1, 2, close=True)
    found = read_append(path)
    assert found is not None
    assert found.closed
    again = read_append(path, found.offset)
    assert again is not None
    assert again.batches == []
    assert again.closed


def test_a_read_resumes_from_a_byte_position(tmp_path: Path) -> None:
    path = tmp_path / "a.arrow"
    writer = _write(path, 1, 2, close=False)
    first = read_append(path)
    assert first is not None
    writer.write_batch(_batch(3))
    rest = read_append(path, first.offset)
    assert rest is not None
    assert rest.table().column("v").to_pylist() == [3]
    after_first_batch = read_append(path, first.offsets[0])
    assert after_first_batch is not None
    assert after_first_batch.table().column("v").to_pylist() == [2, 3]
    writer.close()


def test_a_torn_tail_stops_at_the_last_complete_batch(tmp_path: Path) -> None:
    path = tmp_path / "a.arrow"
    _write(path, 1, 2, close=True)
    data = path.read_bytes()
    whole = read_append(path)
    assert whole is not None
    first_end, second_end = whole.offsets
    # Cut at every length from the end of the first batch to just short of the end marker.
    for length in range(first_end, len(data)):
        path.write_bytes(data[:length])
        found = read_append(path)
        assert found is not None, length
        complete = 2 if length >= second_end else 1
        assert len(found.batches) == complete, length
        assert found.offset == whole.offsets[complete - 1], length
        assert not found.closed, length


def test_a_file_without_a_complete_schema_reads_as_none(tmp_path: Path) -> None:
    path = tmp_path / "a.arrow"
    path.touch()
    assert read_append(path) is None
    assert read_append(tmp_path / "missing.arrow") is None


def test_exclusive_create_refuses_a_taken_name(tmp_path: Path) -> None:
    path = tmp_path / "day" / "a.arrow"
    _write(path, 1, close=True)
    before = path.read_bytes()
    with pytest.raises(FileExistsError):
        open_exclusive(path, _SCHEMA)
    assert path.read_bytes() == before


def test_today_is_the_utc_date() -> None:
    before = datetime.now(UTC).date().isoformat()
    today = utc_today()
    assert today in (before, datetime.now(UTC).date().isoformat())
