"""Append files: Arrow IPC streams that grow one batch at a time.

A file is created exclusively by its one writer, takes batches while that writer runs,
and ends with the stream's end-of-stream marker (EOS) when the writer closes it. Readers
take the complete batches past a byte position they keep, so a batch half written is left
for the next read. Meant for channel files and a session's own event files (#356).

Limits:

* No dictionary columns. A dictionary travels in a message of its own, which a read from a
  byte position cannot apply: such a file gives its schema and no batches.
* No checksum. Four zero bytes where the next message would start are the end marker of
  older Arrow streams, so a tail a crash left filled with zeros reads as closed.
"""

from __future__ import annotations

import contextlib
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.ipc as ipc


def utc_today() -> str:
    """Today's UTC date folder name. An append file ends when this changes."""
    return datetime.now(UTC).date().isoformat()


class AppendWriter:
    """The one writer of an append file. :meth:`close` ends the stream and releases the file."""

    def __init__(self, sink: pa.NativeFile, schema: pa.Schema) -> None:
        self._sink = sink
        self._stream = ipc.new_stream(sink, schema)

    @property
    def closed(self) -> bool:
        return self._sink.closed

    def write_batch(self, batch: pa.RecordBatch) -> None:
        self._stream.write_batch(batch)

    def close(self) -> None:
        """Write the end marker and close the file; nothing when already closed."""
        if self._sink.closed:
            return
        try:
            self._stream.close()
        finally:
            # Closing the stream writer leaves the file open, which on Windows blocks a
            # rename or delete.
            self._sink.close()


def open_exclusive(path: Path, schema: pa.Schema) -> AppendWriter:
    """A new Arrow IPC stream at *path*; ``FileExistsError`` if the name is taken.

    A stream that cannot be started leaves no file, so the name stays free.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))
    sink: pa.NativeFile | None = None
    try:
        sink = pa.OSFile(str(path), "wb")
        return AppendWriter(sink, schema)
    except BaseException:
        if sink is not None:
            sink.close()
        # A reader that holds the file (Windows) stops the delete; the cause is still raised.
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
        raise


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

    Reading stops at a batch that is not all there, or that cannot be read as a batch,
    without moving past it; the batches before it are returned.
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
                    batch = ipc.read_record_batch(message, schema)
                except EOFError:
                    closed = source.tell() > position  # the EOS marker was consumed
                    break
                except (OSError, ValueError, KeyError, pa.ArrowException):
                    break
                batches.append(batch)
                position = source.tell()
                offsets.append(position)
    except (EOFError, OSError, ValueError, KeyError, pa.ArrowException):
        return None
    return AppendRead(schema, batches, offsets, position, closed)
