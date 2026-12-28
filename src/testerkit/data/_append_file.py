"""Append files: Arrow IPC streams that grow one batch at a time.

A file is created exclusively by its one writer, takes batches while that writer runs,
and ends with the stream's end-of-stream marker (EOS) when the writer closes it. Readers
take the complete batches past a byte position they keep, so a batch half written is left
for the next read. Meant for channel files and a session's own event files (#356).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.ipc as ipc


def utc_today() -> str:
    """Today's UTC date folder name. An append file ends when this changes."""
    return datetime.now(UTC).date().isoformat()


def open_exclusive(path: Path, schema: pa.Schema) -> ipc.RecordBatchStreamWriter:
    """A new Arrow IPC stream at *path*; ``FileExistsError`` if the name is taken."""
    path.parent.mkdir(parents=True, exist_ok=True)
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
    return ipc.new_stream(pa.OSFile(str(path), "wb"), schema)


@dataclass(frozen=True)
class AppendRead:
    """What one read of an append file found."""

    schema: pa.Schema
    batches: list[pa.RecordBatch]
    offsets: list[int]
    """The byte position after each batch."""
    offset: int
    """Where the next read starts."""
    closed: bool
    """The file ended with its EOS marker: nothing more will be written."""

    def table(self) -> pa.Table:
        return pa.Table.from_batches(self.batches, schema=self.schema)


def read_append(path: Path, offset: int = 0) -> AppendRead | None:
    """The complete batches of *path* past *offset*; ``None`` when the file has no complete
    schema yet (just created) or cannot be opened.

    Reading stops at a batch that is not all there, without moving past it.
    """
    try:
        with pa.OSFile(str(path), "rb") as source:
            schema = ipc.read_schema(ipc.read_message(source))
            if offset:
                source.seek(offset)
            position = source.tell()
            batches: list[pa.RecordBatch] = []
            offsets: list[int] = []
            closed = False
            while True:
                try:
                    message = ipc.read_message(source)
                except EOFError:
                    closed = source.tell() > position  # the EOS marker was consumed
                    break
                except (pa.ArrowInvalid, OSError):
                    break
                batches.append(ipc.read_record_batch(message, schema))
                position = source.tell()
                offsets.append(position)
    except (EOFError, pa.ArrowInvalid, OSError):
        return None
    return AppendRead(schema, batches, offsets, position, closed)
