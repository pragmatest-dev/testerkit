"""Append files: Arrow IPC streams that grow one batch at a time.

A file is created exclusively by its one writer, takes batches while that writer runs,
and ends with the stream's end-of-stream marker (EOS) when the writer closes it. Readers
take the complete batches past a byte position they keep, so a batch half written is left
for the next read. Channel files (#199) and a session's own event files (#356) are append
files. Their header holds the writing process, which says whether a file without its end
marker can still grow.

Limits:

* No dictionary columns. A dictionary travels in a message of its own, which a read from a
  byte position cannot apply: such a file gives its schema and no batches.
* No checksum. Four zero bytes where the next message would start are the end marker of
  older Arrow streams, so a tail a crash left filled with zeros reads as closed.
"""

from __future__ import annotations

import contextlib
import errno
import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import psutil
import pyarrow as pa
import pyarrow.ipc as ipc
from pydantic import AwareDatetime, BaseModel, StrictInt, field_serializer

from testerkit.data._daemon_lifecycle import _pid_alive

logger = logging.getLogger(__name__)

# The header entry of an append file that names the process writing it, as JSON. A file
# without it was written by 0.7 (an event file of 0.7 has the process id in its name).
PROCESS_KEY = b"testerkit.process"


class WritingProcess(BaseModel):
    """The value of the :data:`PROCESS_KEY` header entry."""

    pid: StrictInt
    started_at: AwareDatetime

    @field_serializer("started_at")
    def _utc_text(self, value: datetime) -> str:
        return value.astimezone(UTC).isoformat(timespec="microseconds")


def _process_header() -> dict[bytes, bytes]:
    """The header entry for a file this process creates."""
    started = datetime.fromtimestamp(psutil.Process().create_time(), UTC)
    process = WritingProcess(pid=os.getpid(), started_at=started)
    return {PROCESS_KEY: process.model_dump_json().encode()}


# Files whose process entry could not be read and was reported, so each is reported once.
_reported_processes: set[Path] = set()


def _header_process(schema: pa.Schema, path: Path) -> WritingProcess | None:
    """The writing process in the header of the append file ``path``; ``None`` for a file
    without the entry.

    Raises:
        ValueError: the entry is there and cannot be read; logged once for each file.
    """
    raw = (schema.metadata or {}).get(PROCESS_KEY)
    if raw is None:
        return None
    try:
        return WritingProcess.model_validate_json(raw)
    except ValueError as exc:
        if path not in _reported_processes:
            _reported_processes.add(path)
            logger.warning("Unreadable writing process in the header of %s: %s", path, exc)
        raise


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

    def abandon(self) -> None:
        """Release the file without its end marker: after a write that failed, which can
        have left a part of a batch that nothing may follow."""
        self._sink.close()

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
    cut: bool = False
    """The read stopped at its ``max_bytes`` with more batches to read."""

    def table(self) -> pa.Table:
        return pa.Table.from_batches(self.batches, schema=self.schema)


def _system_error(exc: BaseException) -> bool:
    """Whether the system could not read the file (permissions, disk, open files), which is
    not the same as a file that is not there or not complete. pyarrow's ``OSError`` for a
    cut-off body has no errno; the system's has one."""
    return isinstance(exc, OSError) and exc.errno not in (None, errno.ENOENT)


def read_append(path: Path, offset: int = 0, max_bytes: int | None = None) -> AppendRead | None:
    """The complete batches of *path* past *offset*; ``None`` when the file has no complete
    schema yet (just created) or is not there.

    Reading stops at a batch that is not all there, or that cannot be read as a batch,
    without moving past it; the batches before it are returned.

    With ``max_bytes``, a file that names its process is read no further than the batch that
    reaches that many bytes (``cut``), so that a long file need not be held at once. A file
    without the entry is read whole.

    Raises:
        OSError: the system cannot read the file.
    """
    try:
        with pa.OSFile(str(path), "rb") as source:
            schema = ipc.read_schema(ipc.read_message(source))
            if offset:
                source.seek(offset)
            position = start = source.tell()
            if PROCESS_KEY not in (schema.metadata or {}):
                max_bytes = None
            cut = False
            batches: list[pa.RecordBatch] = []
            offsets: list[int] = []
            closed = False
            while True:
                try:
                    message = ipc.read_message(source)
                    if max_bytes is not None and batches and position - start >= max_bytes:
                        cut = True
                        break
                    batch = ipc.read_record_batch(message, schema)
                    batch.validate(full=True)  # damage stops here, not at the reader's use
                except EOFError:
                    closed = source.tell() > position  # the EOS marker was consumed
                    break
                except (OSError, ValueError, KeyError, pa.ArrowException) as exc:
                    if _system_error(exc):
                        raise
                    break
                batches.append(batch)
                position = source.tell()
                offsets.append(position)
    except (EOFError, OSError, ValueError, KeyError, pa.ArrowException) as exc:
        if _system_error(exc):
            raise
        return None
    return AppendRead(schema, batches, offsets, position, closed, cut)


def _read_schema(path: Path) -> pa.Schema | None:
    """The header of *path* alone; ``None`` as for :func:`read_append`."""
    try:
        with pa.OSFile(str(path), "rb") as source:
            return ipc.read_schema(ipc.read_message(source))
    except (EOFError, OSError, ValueError, KeyError, pa.ArrowException) as exc:
        if _system_error(exc):
            raise
        return None


def header_says_may_be_written(path: Path, schema: pa.Schema | None = None) -> bool | None:
    """Whether the writer named in the header of *path* may still add to it, by the header
    alone: no batch is read, and the end marker is not looked at. ``None`` for a file
    without a readable header or without the process entry.

    Not when the writer has a later file. Otherwise while the process the header names is
    running and is not a later one given the same id. With a process entry that cannot be
    read, the file may be written: that costs another look, where the other answer could
    lose data.

    Raises:
        OSError: the system cannot read the file.
    """
    schema = schema if schema is not None else _read_schema(path)
    if schema is None:
        return None
    try:
        process = _header_process(schema, path)
    except ValueError:
        return not has_later_file(path)
    if process is None:
        return None
    return not has_later_file(path) and _may_be_writer(process.pid, path)


def append_finished(path: Path, found: AppendRead, over: bool) -> bool:
    """Whether nothing more will be written to the channel file *path*, of which *found* was
    read: it ended with its end marker, or its writer has a later file. That the writer's
    process looks gone is not enough: the test can be wrong (a clock set forward, a process
    on another computer or in a container), and what it wrote later would never be read.

    *over* is :func:`has_later_file` as it was **before** that read: asked afterwards, a
    writer that moved on in between would leave batches unread in a file taken as finished.
    A file without the process entry was written and closed at once (TesterKit 0.7), so it
    is finished when all of it was read.
    """
    if found.closed:
        return True
    if found.cut:
        return False
    if PROCESS_KEY in (found.schema.metadata or {}):
        return over
    return bool(found.batches) and read_to_its_end(path, found)


def read_to_its_end(path: Path, found: AppendRead) -> bool:
    """Whether *found* left nothing of *path* unread."""
    return found.closed or found.offset >= path.stat().st_size


def append_file_may_be_written(path: Path) -> bool:
    """Whether the writer of the append file *path* may still add to it: it did not end with
    its end marker, and its header says so (:func:`header_says_may_be_written`). A file the
    system cannot read may be written until its writer has a later one: it is looked at
    again. A file without the process entry gives ``False``.
    """
    try:
        if header_says_may_be_written(path) is not True:
            return False  # by the header alone: no batch of it is read
        found = read_append(path)
        return found is not None and not found.closed
    except OSError:
        return not has_later_file(path)


def _file_number(path: Path) -> tuple[str, int] | None:
    """The stem and number of a ``{stem}_{n}.arrow`` file; ``None`` for another name."""
    stem, _, number = path.stem.rpartition("_")
    return (stem, int(number)) if stem and number.isdigit() else None


def has_later_file(path: Path) -> bool:
    """Whether the writer of ``path``, a ``{stem}_{n}.arrow`` file, has started the next one,
    in this date folder or a later one."""
    if (named := _file_number(path)) is None:
        return False
    stem, number = named
    name = f"{stem}_{number + 1}.arrow"
    return any(
        (folder / name).exists()
        for folder in path.parent.parent.iterdir()
        if folder.name >= path.parent.name  # a writer never goes back to an earlier day
    )


def _may_be_writer(pid: int, path: Path) -> bool:
    """Whether the process ``pid`` is running and can be the one that wrote ``path``."""
    if not _pid_alive(pid):
        return False
    try:
        # A writer starts before it writes: a process younger than the file is another one.
        return psutil.Process(pid).create_time() <= path.stat().st_mtime
    except (psutil.Error, OSError):
        return True  # not known: take the process for the writer
