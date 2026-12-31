"""Shared buffered Arrow IPC writer.

Both EventLog and ChannelStore's _ChannelWriter use identical
append→threshold→flush→record_batch→clear logic. This module
extracts that pattern into a reusable base.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import pyarrow as pa
import pyarrow.ipc as ipc

from testerkit.config_errors import warn
from testerkit.data._append_file import AppendWriter
from testerkit.execution.step_timeout import held_step_timeout

logger = logging.getLogger(__name__)


class BufferedIPCWriter:
    """Buffers rows and flushes as multi-row Arrow batches to IPC files.

    Flushes when the buffer hits ``flush_threshold`` rows OR when
    ``flush_interval`` seconds have passed since the last append
    (whichever comes first). The time-based flush ensures interactive
    use cases (single instrument reads) don't wait for 50 events.

    Subclasses may override ``_on_flush()`` to add post-flush behavior
    (e.g. segment rotation, Flight push).
    """

    __slots__ = (
        "_buffer",
        "_dropped_warned",
        "_closed",
        "_flush_interval",
        "_flush_threshold",
        "_lock",
        "_path",
        "_row_count",
        "_schema",
        "_timer",
        "_writer",
    )

    def __init__(
        self,
        path: Path,
        schema: pa.Schema,
        flush_threshold: int = 50,
        flush_interval: float = 1.0,
    ) -> None:
        self._path = path
        self._schema = schema
        self._flush_threshold = flush_threshold
        self._flush_interval = flush_interval
        self._buffer: list[dict[str, object]] = []
        self._writer: ipc.RecordBatchStreamWriter | AppendWriter | None = None
        self._row_count: int = 0
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._closed = False
        self._dropped_warned = False

    @property
    def path(self) -> Path:
        return self._path

    @property
    def schema(self) -> pa.Schema:
        return self._schema

    @property
    def row_count(self) -> int:
        return self._row_count

    @property
    @held_step_timeout()
    def buffer(self) -> list[dict[str, object]]:
        """Thread-safe snapshot of the unflushed buffer."""
        with self._lock:
            return list(self._buffer)

    def _warn_dropped(self, rows: int) -> None:
        """Say once that rows written after the close were dropped (the file is complete)."""
        if not self._dropped_warned:
            self._dropped_warned = True
            logger.warning(
                "%s is closed: dropping %d row(s) written after the close", self.path, rows
            )

    def _ensure_writer(self) -> ipc.RecordBatchStreamWriter | AppendWriter:
        if self._closed:
            # Opening the file again with "wb" would empty everything written so far.
            raise ValueError(f"the writer for {self._path} is closed")
        if self._writer is None:
            p = self.path  # Use property — subclasses may override (e.g. segments)
            p.parent.mkdir(parents=True, exist_ok=True)
            sink = pa.OSFile(str(p), "wb")
            self._writer = ipc.new_stream(sink, self._schema)
        return self._writer

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _start_timer(self) -> None:
        self._cancel_timer()
        self._timer = threading.Timer(self._flush_interval, self._timer_flush)
        self._timer.daemon = True
        self._timer.start()

    def _timer_flush(self) -> None:
        """Called by the timer thread — flush under lock."""
        with self._lock:
            self._timer = None
            self._flush_unlocked()

    @held_step_timeout()
    def append(
        self, row: dict[str, object], *, release_file: bool = False
    ) -> pa.RecordBatch | None:
        """Buffer a row. Returns the flushed batch if threshold was hit.

        ``release_file`` writes the buffer and closes the file before returning.
        A closed writer takes nothing: its file is complete.
        """
        with self._lock:
            if self._closed:
                self._warn_dropped(1)
                return None
            self._buffer.append(row)
            if release_file:
                self._cancel_timer()
                batch = self._flush_unlocked()
                self._end_segment()
                return batch
            if len(self._buffer) >= self._flush_threshold:
                self._cancel_timer()
                return self._flush_unlocked()
            # Schedule a time-based flush if not already pending
            if self._timer is None:
                self._start_timer()
            return None

    @held_step_timeout()
    def flush(self) -> pa.RecordBatch | None:
        """Flush buffered rows to IPC file. Returns the batch, or None."""
        with self._lock:
            return self._flush_unlocked()

    def _flush_unlocked(self) -> pa.RecordBatch | None:
        """Flush without acquiring lock (caller must hold it)."""
        if not self._buffer:
            return None
        batch = pa.record_batch(
            {col: [r[col] for r in self._buffer] for col in self._schema.names},
            schema=self._schema,
        )
        writer = self._ensure_writer()
        writer.write_batch(batch)
        self._row_count += len(self._buffer)
        self._buffer.clear()
        self._on_flush(batch)
        return batch

    @held_step_timeout()
    def append_batch(self, batch: pa.RecordBatch) -> pa.RecordBatch:
        """Bulk path: write a pre-built multi-row batch directly to the stream.

        Drains any dict-buffered single rows first so ordering is preserved,
        then writes ``batch`` in one shot — the columnar fast path used by
        ``write_many`` (no per-row dict build). Fires ``_on_flush`` like a
        normal flush so segment rotation / push hooks still run.
        """
        with self._lock:
            if self._closed:
                self._warn_dropped(batch.num_rows)
                return batch
            self._cancel_timer()
            self._flush_unlocked()
            writer = self._ensure_writer()
            writer.write_batch(batch)
            self._row_count += batch.num_rows
            self._on_flush(batch)
            return batch

    def _end_segment(self) -> None:
        """Close the file so that a later write opens a new one (lock held)."""
        raise NotImplementedError("only a segmented writer releases its file")

    def _close_stream(self) -> bool:
        """Close the stream writer (lock held); whether one was open. A failed close still
        lets it go."""
        writer, self._writer = self._writer, None
        if writer is None:
            return False
        try:
            writer.close()
        except Exception as exc:  # noqa: BLE001 — cleanup: best-effort writer close
            warn(f"Failed to close IPC writer: {exc}", stacklevel=2)
        return True

    def _on_flush(self, batch: pa.RecordBatch) -> None:
        """Hook called after each flush. Override for post-flush behavior."""

    @held_step_timeout()
    def close(self) -> int:
        """Flush remaining buffer and close the stream writer."""
        with self._lock:
            self._cancel_timer()
            self._flush_unlocked()
            self._closed = True
            self._close_stream()
        return self._row_count


def read_ipc_salvaging(path: Path) -> tuple[pa.Table | None, bool]:
    """The rows of an Arrow IPC stream file that can be read, and whether that is all of it.

    For a caller that will later skip or delete the file, where :func:`read_ipc_batches`
    alone cannot say that something was left unread. A file that cannot be opened reads as
    no rows, not complete.
    """
    batches: list[pa.RecordBatch] = []
    try:
        if path.stat().st_size == 0:
            return None, True
        with pa.OSFile(str(path), "rb") as source:
            reader = ipc.open_stream(source)
            for batch in reader:
                batch.validate(full=True)
                batches.append(batch)
            # Damage can look like the end-of-stream marker: the reader then stops early.
            complete = source.tell() == source.size()
    except (OSError, ValueError, KeyError, pa.ArrowException):  # ArrowException: e.g. memory
        complete = False
    return (pa.Table.from_batches(batches) if batches else None), complete


def read_ipc_batches(path: Path) -> pa.Table | None:
    """Read all batches from an Arrow IPC stream. Returns None on error."""
    if not path.exists() or path.stat().st_size == 0:
        return None
    try:
        reader = ipc.open_stream(pa.OSFile(str(path), "rb"))
        batches = []
        while True:
            try:
                batch = reader.read_next_batch()
                batches.append(batch)
            except StopIteration:
                break
            # A body cut short raises OSError; one flipped bit can raise ArrowMemoryError.
            except (pa.ArrowException, OSError):
                break  # Truncated or damaged — return complete batches we got
        return pa.Table.from_batches(batches) if batches else None
    except (pa.ArrowException, OSError):
        return None
