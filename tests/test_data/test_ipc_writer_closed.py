"""A closed IPC writer keeps its file: it never opens it again for writing."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pytest

from testerkit.data._ipc_writer import BufferedIPCWriter, read_ipc_batches

_SCHEMA = pa.schema([("n", pa.int64())])


def _rows(path: Path) -> int:
    table = read_ipc_batches(path)
    return 0 if table is None else table.num_rows


def test_rows_after_close_do_not_empty_the_file(tmp_path: Path) -> None:
    writer = BufferedIPCWriter(tmp_path / "log.arrow", _SCHEMA)
    for n in range(5):
        writer.append({"n": n})
    writer.close()
    assert _rows(writer.path) == 5

    assert writer.append({"n": 99}) is None  # refused
    writer.append_batch(pa.record_batch({"n": [1, 2]}, schema=_SCHEMA))  # refused
    assert writer.flush() is None
    assert _rows(writer.path) == 5


def test_a_closed_writer_never_reopens_its_file(tmp_path: Path) -> None:
    writer = BufferedIPCWriter(tmp_path / "log.arrow", _SCHEMA)
    writer.append({"n": 1})
    writer.close()
    with pytest.raises(ValueError, match="closed"):
        writer._ensure_writer()
    assert _rows(writer.path) == 1
