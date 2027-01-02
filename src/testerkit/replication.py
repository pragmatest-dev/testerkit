"""Store-and-forward replication surface.

The public half of TesterKit's bench → central-server replication: read a bench's
durable event WAL past a cursor, and ingest those events into another data dir's
event store exactly-once. A forwarder is a thin loop over these two verbs.

Two verbs:

* :func:`read_segments` — read complete event batches from a data dir's WAL
  segments past a per-writer cursor. The one sanctioned direct reader of the raw
  Arrow IPC files (everything else reads through the daemon index + Query API).
* :func:`ingest_replicated` — ingest replicated events into a receiving data dir:
  mark them replicated (so the receiver never leaves them out as late),
  do_put them into the receiver's events
  daemon (returning the per-batch :class:`BatchDisposition`), and dual-write them
  to the receiver's WAL for rebuild-durability. A caller advances its cursor on
  ``inserted`` + ``deduped`` only, never on ``rejected_ids``.

Identity is preserved end to end: ``id`` (the dedup key), ``occurred_at`` (source
time), ``writer_key`` and ``event_offset`` are carried verbatim. ``received_at`` and
``event_number`` are re-stamped by the receiving daemon — both are per-daemon-local
by definition, so re-stamping them is correct, not lossy.

Two additional READ-ONLY verbs support forwarding channel segments and file blobs
to a *different* kind of receiver — a central server's object-storage ingest
(``testerkit_server.object_ingest.ingest_channel_segment`` /
``ingest_file_blob``), not another local data dir. There is no local
``ingest_channel_*`` / ``ingest_file_*`` counterpart here because the receiving
side already lives server-side; this module only reads the bench's own stores:

* :func:`read_closed_channel_segments` — the sanctioned direct reader of
  **finished** channel files (never one a producer may still write to).
* :func:`read_new_file_records` — the sanctioned direct reader of FileStore
  blobs + their sidecars, past a set of already-forwarded URIs.

:func:`read_new_file_records` skips a caller-supplied "already forwarded" set of URIs.
Channel segments are forwarded per stream in numeric sequence order: see
:class:`ChannelScanner` and :func:`read_channel_file` (the durable cursor a caller keeps,
see ``testerkit.cli.forward_cmd``, is the highest sequence number sent per stream).
:func:`read_closed_channel_segments` is the older one-shot reader that takes a set of sent
``rel_path`` values.

Two more READ-ONLY verbs (docs/36 P2) support forwarding a bench's compacted
lake artifacts — one finished run's Parquet, and that run's own compacted
events slice — to the central server's ``/ingest/runs`` (a proposed,
not-yet-real endpoint; see ``testerkit.cli.forward_cmd``'s module docstring,
same REVIEW-NEEDED status as ``/ingest/channels``/``/ingest/files``):

* :func:`read_new_run_artifacts` — the sanctioned direct reader of finished
  run Parquet files (already Parquet at rest — no transcode needed for these).
* :func:`read_run_events` — a one-shot, non-incremental read of every WAL
  event belonging to one ``run_id`` (not cursor-based like :func:`read_segments`
  — a finished run's event history is read once, in full, at forward time).
* :func:`run_events_segment_key` — the compacted-events-artifact's dedup
  identity: a deterministic hash of the ``(writer_key, offset-range)`` slices
  the artifact actually covers, NOT a per-event ``id`` set (docs/36 P2:
  "events dedup by segment key... retire per-event dedup reliance").
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path, PurePosixPath
from uuid import uuid4

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.ipc as ipc
import pyarrow.parquet as pq

from testerkit.data import duckdb_manager
from testerkit.data._append_file import (
    AppendRead,
    append_finished,
    has_later_file,
    read_append,
)
from testerkit.data._catalog_keys import CONTENT_FOLDER, FILE_URI_SCHEME
from testerkit.data._duckdb_flight_server import BatchDisposition, FlightPutStream
from testerkit.data._index_epoch import (
    all_run_files,
    loose_run_files,
    run_files,
    runs_scan_roots,
)
from testerkit.data._ipc_writer import read_ipc_batches
from testerkit.data.channels.models import SEGMENT_STEM_RE, segment_stream_stem
from testerkit.data.data_dir import events_folder
from testerkit.data.event_log import _IPC_SCHEMA, EVENT_LOG_SCHEMA_VERSION, read_event_file
from testerkit.data.events import EVENT_CATALOG_VERSION
from testerkit.data.files._backend import SIDECAR_SUFFIX, BlobBackend, files_place
from testerkit.data.files.models import FileArtifactMetadata
from testerkit.data.old_names import upgrade_channel_table, upgrade_event_table

#: The Arrow IPC schema of an event WAL segment (envelope columns + typed payload
#: columns), carrying the two version stamps in its metadata. A replicated segment
#: written by :func:`ingest_replicated` uses this schema so the receiving daemon's
#: version dispatch accepts it.
EVENT_WAL_SCHEMA = _IPC_SCHEMA

# Replicated WAL segments land under this subdir of the receiving events dir; it
# matches the daemon's ``*/*.arrow`` ingest glob, so the background ingest picks
# them up (deduped against the do_put'd rows by ``id``).
_REPLICATED_SUBDIR = "_replicated"


class WalScanner:
    """Remembers what each event WAL file held, so a poll re-reads only files that grew.

    Per file it keeps ``(size, mtime_ns, {writer_key: max event_offset})``. A file whose
    size and mtime are unchanged and whose every writer is at or below the caller's cursor
    is skipped without being opened. After a restart the first pass reads every file once;
    later passes read only files that changed or still hold rows past the cursor.
    """

    def __init__(self) -> None:
        self._files: dict[Path, tuple[int, int, dict[str, int]]] = {}
        #: What the last read could not read to its end, as paths under the events dir
        #: (a folder that cannot be listed ends in ``/``), each with the highest offset read.
        self.incomplete: dict[str, int] = {}
        #: For a caller that sends such files again: each one's state on disk when it was
        #: last sent, so that an unchanged file is not sent on every pass.
        self.sent_again: dict[str, tuple[int, int, int]] = {}

    def read(
        self, events_dir: Path, cursor: dict[str, int], folders: Sequence[Path] | None = None
    ) -> pa.Table | None:
        """Same contract as :func:`read_segments`."""
        tables: list[pa.Table] = []
        seen: set[Path] = set()
        self.incomplete = {}
        # Segments live one directory deep: ``events_dir/<date-or-_replicated>/*.arrow``.
        # ``folders`` narrows the pass to those folders (the forwarder's catch-up window).
        segments, unlisted = _wal_files(events_dir, folders)
        for folder in unlisted:
            self.incomplete[f"{folder.name}/"] = -1
        for seg in sorted(segments):
            seen.add(seg)
            try:
                st = seg.stat()
            except FileNotFoundError:
                continue
            except OSError:
                self.incomplete[seg.relative_to(events_dir).as_posix()] = -1
                continue
            cached = self._files.get(seg)
            if (
                cached is not None
                and cached[0] == st.st_size
                and cached[1] == st.st_mtime_ns
                and all(off <= cursor.get(wk, -1) for wk, off in cached[2].items())
            ):
                continue
            table, complete = read_event_file(seg)
            maxes: dict[str, int] = {}
            # A file from before events were ordered has nothing that can be sent.
            if table is not None and table.num_rows and "event_offset" in table.column_names:
                tables.append(table)
                agg = table.group_by("writer_key").aggregate([("event_offset", "max")])
                for wk, off in zip(
                    agg.column("writer_key").to_pylist(),
                    agg.column("event_offset_max").to_pylist(),
                    strict=True,
                ):
                    if off is not None:
                        maxes[str(wk)] = off
            if complete:
                self._files[seg] = (st.st_size, st.st_mtime_ns, maxes)
            else:
                # Never skipped as unchanged: a permission can return without a new mtime.
                self._files.pop(seg, None)
                self.incomplete[seg.relative_to(events_dir).as_posix()] = max(
                    maxes.values(), default=-1
                )
        for gone in set(self._files) - seen:
            del self._files[gone]
        if not tables:
            return None

        combined = pa.concat_tables(tables, promote_options="default")  # older files too
        writer_keys = combined.column("writer_key").to_pylist()
        offsets = combined.column("event_offset").to_pylist()
        keep = [
            off is not None and off > cursor.get(str(wk), -1)
            for wk, off in zip(writer_keys, offsets, strict=True)
        ]
        if not any(keep):
            return None
        new_rows = combined.filter(keep)
        # Stable order for deterministic forwarding + cursor advancement.
        return new_rows.sort_by([("writer_key", "ascending"), ("event_offset", "ascending")])


def _arrow_files(root: Path, folders: Sequence[Path] | None) -> list[Path]:
    """The ``*.arrow`` files one folder deep under ``root`` — all of them, or only
    those in ``folders`` (a forwarder's window of date folders, looked up by name)."""
    if folders is None:
        return list(root.glob("*/*.arrow"))
    return [seg for folder in folders for seg in folder.glob("*.arrow")]


def _wal_files(root: Path, folders: Sequence[Path] | None) -> tuple[list[Path], list[Path]]:
    """As :func:`_arrow_files`, and the folders that cannot be listed, which a glob would
    call empty."""
    if folders is None:
        folders = [p for p in root.iterdir() if p.is_dir()] if root.is_dir() else []
    files: list[Path] = []
    unlisted: list[Path] = []
    for folder in folders:
        try:
            files.extend(p for p in folder.iterdir() if p.suffix == ".arrow")
        except FileNotFoundError:
            continue
        except OSError:
            unlisted.append(folder)
    return files, unlisted


def event_file_names(folder: Path) -> list[str] | None:
    """The names of ``folder``'s event files; ``None`` when it is missing or cannot be listed."""
    if not folder.is_dir():
        return None
    files, unlisted = _wal_files(folder.parent, [folder])
    return None if unlisted else [seg.name for seg in files]


def read_segments(
    events_dir: Path,
    *,
    cursor: dict[str, int] | None = None,
    scanner: WalScanner | None = None,
    folders: Sequence[Path] | None = None,
) -> pa.Table | None:
    """Read complete event batches from the WAL segments under ``events_dir``,
    keeping only rows past ``cursor`` (``{writer_key: last_event_offset}``).

    Returns a single Arrow table of the new events ordered by
    ``(writer_key, event_offset)`` — the columns a caller needs to compute the
    advanced cursor — or ``None`` if there is nothing new. A torn tail on the
    currently-appended segment is tolerated: only complete batches are returned
    (see :func:`~testerkit.data._ipc_writer.read_ipc_batches`), so the incomplete
    final record is simply picked up on the next read.

    A standing caller passes one long-lived :class:`WalScanner` as ``scanner`` so files
    already fully past the cursor are not re-read on every poll.
    """
    return (scanner or WalScanner()).read(events_dir, cursor or {}, folders)


def select_due_writers(
    table: pa.Table, *, now: float, min_bytes: int, max_age_seconds: float, flush_all: bool = False
) -> pa.Table | None:
    """Keep only the rows of writers whose pending rows are due to send.

    ``table`` is ordered by ``(writer_key, event_offset)`` (as :func:`read_segments`
    returns it). A writer is due when ``flush_all`` is set, when its oldest pending row's
    ``occurred_at`` is at least ``max_age_seconds`` seconds before ``now`` (epoch seconds), or
    when its pending rows serialize to at least ``min_bytes`` of Arrow IPC. A due writer
    keeps ALL its pending rows, so offsets stay ascending and contiguous. Returns ``None``
    when no writer is due; the order of the kept rows is unchanged.
    """
    if flush_all:
        return table
    oldest = table.group_by("writer_key").aggregate([("occurred_at", "min")])
    due: list[str] = []
    for wk, first in zip(
        oldest.column("writer_key").to_pylist(),
        oldest.column("occurred_at_min").to_pylist(),
        strict=True,
    ):
        if first is None or now - first.timestamp() >= max_age_seconds:
            due.append(wk)
        elif min_bytes > 0:
            rows = table.filter(pc.equal(table.column("writer_key"), wk))  # type: ignore[attr-defined]
            if _ipc_stream_nbytes(rows) >= min_bytes:
                due.append(wk)
    if not due:
        return None
    if len(due) == oldest.num_rows:
        return table
    return table.filter(pc.is_in(table.column("writer_key"), value_set=pa.array(due)))  # type: ignore[attr-defined]


def _ipc_stream_nbytes(table: pa.Table) -> int:
    """The exact size, in bytes, of ``table`` serialized as an Arrow IPC stream —
    the wire size a caller POSTs. Used to size chunks against a request budget."""
    sink = pa.BufferOutputStream()
    with ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)
    return sink.getvalue().size


def chunk_table_by_bytes(table: pa.Table, *, max_bytes: int):
    """Yield contiguous, in-order slices of ``table``, each serializing to an
    Arrow IPC stream of at most ``max_bytes`` bytes — the store-and-forward
    chunker that keeps a single events POST safely under a server's request cap
    (Cloud Run ~32 MiB), so a large backlog drains in bounded chunks instead of
    one oversized 413-ing request.

    Per-writer monotonicity (the correctness invariant a per-chunk cursor
    advance depends on) is preserved *because the slices are contiguous and the
    caller passes an already-ordered table*: :func:`read_segments` returns rows
    sorted by ``(writer_key, event_offset)`` and ``pa.Table.filter`` preserves
    that order, so each writer's rows form one ascending run. A contiguous slice
    therefore never carries a writer's higher offset before a lower one, and
    chunk *N*'s rows for any writer all precede chunk *N+1*'s — so
    ``_advance_cursor`` on chunk *N* never moves a writer's high-water backward
    relative to a later chunk. Pass an unordered table and this guarantee is
    void.

    A single row that alone exceeds ``max_bytes`` is yielded as its own
    one-row slice rather than dropped or split into an infinite loop — the
    caller sends it as one (over-budget) request and lets the server decide.
    A small delta that fits the budget is yielded whole, as one chunk (one
    POST), so steady-state liveness is unchanged.
    """
    n = table.num_rows
    if n == 0:
        return
    if max_bytes <= 0:
        yield table
        return
    # In-memory bytes per row is a close, cheap proxy for the IPC per-row size;
    # the estimate only seeds the slice length, which is then verified exactly.
    avg_row = max(1, table.nbytes // n)
    # Aim at ~90% of the budget by estimate, leaving slack for the fixed
    # per-stream schema/framing overhead; verification below corrects any miss.
    budget_rows = max(1, (max_bytes * 9 // 10) // avg_row)
    start = 0
    while start < n:
        remaining = n - start
        length = min(remaining, budget_rows)
        # Shrink until the slice actually fits the budget (or it's a lone row
        # that can't be split further — sent over-budget by the caller).
        while length > 1 and _ipc_stream_nbytes(table.slice(start, length)) > max_bytes:
            length //= 2
        yield table.slice(start, length)
        start += length


def _stamp_replicated(table: pa.Table) -> pa.Table:
    """Return ``table`` with ``replicated: true`` set in every row's ``json``
    payload, so the receiver never leaves these re-ingested events out as late
    (same mechanism as ``derived``)."""
    payloads = table.column("json").to_pylist()
    stamped: list[str] = []
    for raw in payloads:
        try:
            obj = json.loads(raw) if raw else {}
        except (ValueError, TypeError):
            obj = {}
        if not isinstance(obj, dict):
            stamped.append(raw)  # not an event: passed on as it is
            continue
        obj["replicated"] = True
        stamped.append(json.dumps(obj))
    idx = table.schema.get_field_index("json")
    return table.set_column(idx, "json", pa.array(stamped, pa.string()))


def _write_wal_segment(events_dir: Path, table: pa.Table) -> None:
    """Dual-write: persist the replicated events to the receiving WAL so they
    survive an index rebuild (the on-disk daemon index alone is discarded on a
    projection-fingerprint change). Written with :data:`EVENT_WAL_SCHEMA` so the
    version stamps are present; the daemon's background ingest reads it and dedups
    by ``id`` against the do_put'd rows."""
    dest_dir = events_dir / _REPLICATED_SUBDIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    # Atomic publish: write to a temp name, then rename into place, so the ingest
    # glob never sees a half-written segment.
    final = dest_dir / f"{uuid4()}.arrow"
    tmp = final.with_suffix(".arrow.part")
    aligned = table.cast(EVENT_WAL_SCHEMA)
    with pa.OSFile(str(tmp), "wb") as sink, ipc.new_stream(sink, EVENT_WAL_SCHEMA) as writer:
        writer.write_table(aligned)
    tmp.rename(final)


def ingest_replicated(data_dir: Path, table: pa.Table) -> BatchDisposition:
    """Ingest replicated events into the event store under ``data_dir``.

    Marks the events replicated (fence-exempt), do_puts them into the receiving
    events daemon (returning the aggregate :class:`BatchDisposition` from the
    per-batch acks), and dual-writes them to the receiving WAL for
    rebuild-durability. ``id``-keyed dedup makes the whole operation idempotent, so
    a resend after a crash is safe.

    The disposition is authoritative for cursor advancement: advance on
    ``inserted`` + ``deduped`` only, never on ``rejected_ids``.
    """
    if table.num_rows == 0:
        return BatchDisposition()

    events_dir = events_folder(data_dir)
    events_dir.mkdir(parents=True, exist_ok=True)
    # A computer with an older TesterKit sends the names its events were saved with.
    stamped = _stamp_replicated(upgrade_event_table(table))

    # do_put first, WAL second. do_put returns the true inserted/deduped split
    # (the rows aren't in the index yet); writing the WAL first would let the
    # daemon's background ingest land them via the file and report every row as
    # deduped. The events are already durable in the on-disk index after the
    # do_put; the WAL segment (re-read and deduped by the background ingest) adds
    # recovery across a projection-fingerprint rebuild, which discards the index.
    location = duckdb_manager.acquire(events_dir)
    put = FlightPutStream(
        location, "events", "events", reacquire=lambda: duckdb_manager.acquire(events_dir)
    )
    try:
        for batch in stamped.to_batches():
            put.write(batch)
        dispositions = put.drain()
    finally:
        put.close()

    _write_wal_segment(events_dir, stamped)

    total = BatchDisposition()
    for d in dispositions:
        total.inserted += d.inserted
        total.deduped += d.deduped
        total.rejected_ids.extend(d.rejected_ids)
    return total


# --------------------------------------------------------------------------- #
# Channel segments — read-only forwarding surface (docs/22 Part B)            #
# --------------------------------------------------------------------------- #

# Segment filename convention: ``{channel_id}[~{wiring}]_{session8}-{writer8}_{n}.arrow``
# (see ``ChannelStore._ensure_writer`` / ``_ChannelWriter.path``; TesterKit 0.7 files
# have no ``-{writer8}``, and their first file no ``_{n}``), parsed by
# ``SEGMENT_STEM_RE`` — the one pattern shared with the index and retention.
# channel_id may itself contain ``_``, so the name group only works because the
# filename is anchored on the trailing 8-hex-char session and writer (+ optional
# file number); ``~`` never appears in a name.


def _segment_order(seg: Path) -> tuple[str, str, int]:
    """Sort key for a channel segment file: (day dir, stream stem, NUMERIC
    file number). Numbers are not zero-padded (``_2``, ``_10``; a TesterKit 0.7
    first file has none: 0), so a plain string sort puts ``_10`` before ``_2``,
    and the server's per-stream high-water mark would then drop ``_2``–``_9`` as
    already seen."""
    m = SEGMENT_STEM_RE.match(seg.stem)
    if not m:
        return (seg.parent.name, seg.stem, 0)
    return (seg.parent.name, segment_stream_stem(m), int(m["seq"] or 0))


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChannelSegment:
    """The rows of one channel file, or of a part of it, ready to forward.

    ``rel_path`` (POSIX, relative to the channels dir) names the file. A path is never
    reused: a finished file gets no more rows, and no writer takes a name that exists.
    """

    channel_id: str
    rel_path: str
    table: pa.Table


def read_closed_channel_segments(
    channels_dir: Path, sent: set[str] | frozenset[str], folders: Sequence[Path] | None = None
) -> list[ChannelSegment]:
    """Read every FINISHED channel file under ``channels_dir`` not already in ``sent``
    (the caller's durable set of forwarded ``rel_path`` values), each as far as its last
    complete batch.

    The sanctioned direct reader of channel files for forwarding — the channels analogue
    of :func:`read_segments`. A file is finished when it ended with its end marker, or its
    writer has a later one; any other is left for a later call. A file of TesterKit
    0.7, which was written and closed at once, is finished when all of it reads.

    A file with no rows is left out. Channel ids that don't match the expected filename
    convention are skipped (defensive — e.g. a stray non-segment ``.arrow`` file).
    """
    out: list[ChannelSegment] = []
    for seg in sorted(_arrow_files(channels_dir, folders), key=_segment_order):
        rel = seg.relative_to(channels_dir).as_posix()
        if rel in sent:
            continue
        m = SEGMENT_STEM_RE.match(seg.stem)
        if not m:
            continue
        try:
            over = has_later_file(seg)  # before the read
            found = read_append(seg)
            if found is None or not append_finished(seg, found, over):
                continue
        except OSError:
            continue  # the system cannot read it now: a later call tries again
        table = found.table()
        if table.num_rows == 0:
            continue
        out.append(
            ChannelSegment(channel_id=m["name"], rel_path=rel, table=upgrade_channel_table(table))
        )
    return out


def parse_channel_segment_path(rel_path: str) -> tuple[str, str, int] | None:
    """Split a channel segment's ``rel_path``
    (``{date}/{channel}[~{wiring}]_{session8}[-{writer8}][_{n}].arrow``)
    into ``(channel_id, stream, seq)``. ``stream`` is
    ``{date}/{channel}[~{wiring}]_{session8}[-{writer8}]`` — one stream (a channel read
    through one wiring) of one writer in one session on one day, which is one ingest chain
    on the server. ``seq`` is
    the file number (a 0.7 first file has none: 0). ``None`` for a path that does
    not follow the convention."""
    path = PurePosixPath(rel_path)
    m = SEGMENT_STEM_RE.match(path.stem)
    if not m or not path.parent.name or path.parent.name == ".":
        return None
    return m["name"], f"{path.parent.name}/{segment_stream_stem(m)}", int(m["seq"] or 0)


@dataclass(frozen=True)
class ChannelFile:
    """One channel segment file on disk, listed but not opened."""

    channel_id: str
    stream: str
    seq: int
    rel_path: str
    path: Path
    mtime: float
    size: int


def _restated(file: ChannelFile) -> ChannelFile:
    """*file* with its size and time as they are now."""
    try:
        st = file.path.stat()
    except OSError:
        return file
    return replace(file, mtime=st.st_mtime, size=st.st_size)


class ChannelScanner:
    """Lists channel segment files grouped by stream, caching each date directory's
    listing by the directory's mtime so an unchanged directory is not listed again. The
    last file of each stream is looked at again each time: it may have grown.

    A directory whose mtime is under ``settle_s`` old is listed fresh every time: a file
    created within the filesystem's mtime granularity of the last listing would otherwise
    be missed until the directory changed again.
    """

    def __init__(self, *, settle_s: float = 2.0, clock: Callable[[], float] = time.time) -> None:
        self._settle_s = settle_s
        self._clock = clock
        self._dirs: dict[Path, tuple[int, dict[str, list[ChannelFile]]]] = {}

    def streams(
        self, channels_dir: Path, folders: Sequence[Path] | None = None
    ) -> dict[str, list[ChannelFile]]:
        """``{stream: [files in ascending numeric seq]}`` for every stream on disk, or
        only those in ``folders`` (the forwarder's catch-up window of date folders)."""
        out: dict[str, list[ChannelFile]] = {}
        seen: set[Path] = set()
        if folders is not None:
            day_dirs = sorted(folders)
        else:
            try:
                day_dirs = sorted(d for d in channels_dir.iterdir() if d.is_dir())
            except OSError:
                day_dirs = []
        for day in day_dirs:
            seen.add(day)
            try:
                mtime_ns = day.stat().st_mtime_ns
            except OSError:
                continue
            cached = self._dirs.get(day)
            if cached is not None and cached[0] == mtime_ns:
                listing = cached[1]
                # A file grows without its folder changing; only a stream's last can.
                for files in listing.values():
                    files[-1] = _restated(files[-1])
            else:
                listing = self._list_day(channels_dir, day)
                if self._clock() - mtime_ns / 1e9 > self._settle_s:
                    self._dirs[day] = (mtime_ns, listing)
                else:
                    self._dirs.pop(day, None)
            out.update(listing)
        for gone in set(self._dirs) - seen:
            del self._dirs[gone]
        return out

    @staticmethod
    def _list_day(channels_dir: Path, day: Path) -> dict[str, list[ChannelFile]]:
        by_stream: dict[str, list[ChannelFile]] = {}
        for seg in day.glob("*.arrow"):
            rel = seg.relative_to(channels_dir).as_posix()
            parsed = parse_channel_segment_path(rel)
            if parsed is None:
                continue
            try:
                st = seg.stat()
            except OSError:
                continue
            channel_id, stream, seq = parsed
            by_stream.setdefault(stream, []).append(
                ChannelFile(channel_id, stream, seq, rel, seg, st.st_mtime, st.st_size)
            )
        for files in by_stream.values():
            files.sort(key=lambda f: f.seq)
        return by_stream


def read_channel_file(
    file: ChannelFile, start: int = 0, *, max_bytes: int | None = None
) -> AppendRead | None:
    """The complete batches of one channel file past byte ``start``, under the current
    names. ``None`` when the file has no complete schema yet or cannot be read. With
    ``max_bytes``, no further than the batch that reaches that many bytes."""
    try:
        found = read_append(file.path, start, max_bytes)
    except OSError:
        return None
    if found is None:
        return None
    table = found.table()
    upgraded = upgrade_channel_table(table)
    if upgraded is table:
        return found
    # Only a file of an older TesterKit, which is read whole.
    batches = upgraded.combine_chunks().to_batches()
    return replace(
        found, schema=upgraded.schema, batches=batches, offsets=[found.offset] * len(batches)
    )


# --------------------------------------------------------------------------- #
# File blobs — read-only forwarding surface (docs/22 Part B)                  #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class FileRecord:
    """One FileStore artifact (blob bytes + its sidecar) ready to forward.

    ``uri`` (the ``file://...`` URI ``FileStore.write`` returned) is the
    stable per-record identifier a caller's cursor tracks — FileStore never
    reuses or overwrites a key once published (see ``FileStore._claim_key``).
    """

    uri: str
    session_id: str | None
    """``None`` for a file of the content folder, which belongs to no session."""
    name: str
    data: bytes
    metadata: FileArtifactMetadata
    created_at: datetime
    """When the bench created the file: the blob's modification time (UTC) — the same
    time the local files catalog records."""


def read_new_file_records(
    files_dir: Path,
    sent: set[str] | frozenset[str],
    folders: Sequence[Path] | None = None,
    unread: list[str] | None = None,
) -> list[FileRecord]:
    """Read every FileStore artifact of the data folder that holds ``files_dir`` whose
    ``uri`` is not already in ``sent`` (the caller's durable set of forwarded URIs).

    The sanctioned direct reader of FileStore blobs for forwarding — the files
    analogue of :func:`read_segments`. It searches where the files are kept (the
    configured files backend, else ``files_dir``) with the search the files list
    uses, and needs no running service. ``folders`` limits it to the date folders
    of those names.

    A file that cannot be read, or whose sidecar fails to parse, is logged, added to
    ``unread`` when that is given, and left out; the caller then looks for it again.
    Reads the whole blob into memory: fine for typical artifact sizes, a known limitation
    for very large files (see the forward extension's review notes).
    """
    backend = BlobBackend.from_uri(files_place(files_dir))
    dates = (
        backend.all_dates()
        if folders is None
        else backend.existing_dates([folder.name for folder in folders])
    )
    out: list[FileRecord] = []
    # The content folder is no date folder, so every pass reads it, whatever its window.
    for stored in (f for day in [*dates, CONTENT_FOLDER] for f in backend.stored_files(day)):
        uri = f"{FILE_URI_SCHEME}{stored.key}"
        if uri in sent:
            continue
        sidecar = backend.read_bytes(f"{stored.key}{SIDECAR_SUFFIX}")
        data = backend.read_bytes(stored.key)
        try:
            if sidecar is None or data is None:
                raise ValueError("it cannot be read")
            metadata = FileArtifactMetadata.model_validate_json(sidecar)
        except ValueError as exc:
            logger.warning("File %s is not uploaded yet: %s", uri, exc)
            if unread is not None:
                unread.append(uri)
            continue
        out.append(
            FileRecord(
                uri=uri,
                session_id=stored.session_id,
                name=stored.name,
                data=data,
                metadata=metadata,
                created_at=stored.modified_at,
            )
        )
    return out


# --------------------------------------------------------------------------- #
# Run Parquet artifacts — read-only forwarding surface (docs/36 P2)           #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class RunArtifact:
    """One finished run's Parquet artifact, ready to forward.

    ``(run_id, content_hash)`` together are the durable identity a caller's
    ledger tracks — NOT ``path`` alone. A local re-materialization (``#64``
    RE-HYDRATE: a late real ``run.ended`` supersedes an earlier synthetic-abort
    materialization — see ``_runs_duckdb_daemon.RunSaver.save``)
    overwrites the SAME file path with DIFFERENT bytes (``started_at`` is
    unchanged, so ``_run_parquet_filename`` picks the same name), so a
    path-only ledger would wrongly treat the re-materialized run as
    already-sent. Keying on content hash instead means the re-materialized
    run is recognized as genuinely new-to-forward — the local analogue of the
    server's own ``run_id``+hash supersede policy (docs/36 §7.6 G3).
    """

    run_id: str
    content_hash: str
    path: Path
    table: pa.Table


def read_new_run_artifacts(
    runs_dir: Path,
    sent: set[tuple[str, str]] | frozenset[tuple[str, str]],
    folders: Sequence[Path] | None = None,
) -> list[RunArtifact]:
    """:func:`iter_new_run_artifacts` as a list, which holds every run at once."""
    return list(iter_new_run_artifacts(runs_dir, sent, folders))


def iter_new_run_artifacts(
    runs_dir: Path,
    sent: set[tuple[str, str]] | frozenset[tuple[str, str]],
    folders: Sequence[Path] | None = None,
) -> Iterator[RunArtifact]:
    """Read, one at a time, every finished run Parquet of the runs folder ``runs_dir``
    (``<data_dir>/runs``, see :func:`runs_scan_roots`) whose ``(run_id,
    content_hash)`` pair is not already in ``sent`` (the caller's durable set
    of forwarded pairs). A pair found in two files is returned once.

    The sanctioned direct reader of run Parquet for forwarding — the runs
    analogue of :func:`read_closed_channel_segments`. Each write is atomic
    (temp file + ``os.replace`` — see ``ParquetMeasurementWriter.write_batch``
    / ``atomic_write_table``), so unlike a channel segment there is no
    "still being written" race to tolerate: a file that exists is complete.
    A file that fails to parse (read racing an in-flight ``os.replace``, or
    genuine corruption) is skipped and retried on a later poll rather than
    raised, the same tolerance every other reader here applies.
    """
    paths = (
        all_run_files(runs_dir)
        if folders is None
        else [pq for folder in folders for pq in run_files(folder)]
        + [pq for root in runs_scan_roots(runs_dir) for pq in loose_run_files(root)]
    )
    # A file whose hash is listed was sent: its content, the run ID included, is the same.
    seen = {content_hash for _, content_hash in sent}
    for pq_path in sorted(paths):
        try:
            data = pq_path.read_bytes()
        except OSError:
            continue
        content_hash = hashlib.sha256(data).hexdigest()
        if content_hash in seen:
            continue
        try:
            table = _read_parquet_bytes(data)
        except (pa.ArrowException, OSError):
            continue
        run_id = _extract_run_id(table)
        if run_id is None:
            continue
        seen.add(content_hash)
        yield RunArtifact(run_id=run_id, content_hash=content_hash, path=pq_path, table=table)


def _read_parquet_bytes(data: bytes) -> pa.Table:
    return pq.read_table(pa.BufferReader(data))


def _extract_run_id(table: pa.Table) -> str | None:
    """The run's own ``run_id`` (a single-run file — every row shares one),
    read from content rather than the filename (``_run_parquet_filename``
    only carries an 8-char run_id PREFIX — collision-prone as a real
    identifier)."""
    if "run_id" not in table.column_names:
        return None
    for v in table.column("run_id").to_pylist():
        if v:
            return str(v)
    return None


def read_run_events(events_dir: Path, run_id: str) -> pa.Table | None:
    """Every WAL event belonging to ``run_id``, across every writer/segment —
    a one-shot FULL read (not cursor-based like :func:`read_segments`): a
    finished run's event history is read once, in full, at forward time (when
    its run Parquet is discovered ready to forward), not incrementally.
    Returns ``None`` when the run has no events on this bench (already
    pruned, or a run_id that never existed here).

    NOTE (2026-09-23, docs/42 §3.3): no longer called from
    ``testerkit.cli.forward_cmd`` — the per-run compacted-events-artifact pipe
    it fed (``/ingest/runs/{run_id}/events``) was removed as redundant with
    the main WAL forward (``/ingest/events``), which already carries every
    run's events durably. Left in place (not deleted) as a general-purpose
    "read all of one run's WAL events" helper; still exercised by its own
    unit tests.
    """
    tables: list[pa.Table] = []
    for seg in sorted(events_dir.glob("*/*.arrow")):
        table = read_ipc_batches(seg)
        if table is not None and table.num_rows:
            tables.append(table)
    if not tables:
        return None
    combined = pa.concat_tables(tables)
    if "run_id" not in combined.column_names:
        return None
    mask = pc.equal(combined.column("run_id"), run_id)  # type: ignore[attr-defined]  # pyarrow.compute stubs omit `equal`
    filtered = combined.filter(mask)
    if filtered.num_rows == 0:
        return None
    return filtered.sort_by([("writer_key", "ascending"), ("event_offset", "ascending")])


def run_events_segment_key(run_id: str, table: pa.Table) -> str:
    """Deterministic dedup identity for a compacted per-run events artifact
    (docs/36 P2: "events dedup by segment key... retire per-event dedup
    reliance") — a hash of ``run_id`` + the sorted ``(writer_key,
    min_offset-max_offset)`` ranges the artifact actually covers, NOT a
    per-event ``id`` set.

    NOTE (2026-09-23, docs/42 §3.3): no longer called from
    ``testerkit.cli.forward_cmd`` — see :func:`read_run_events`'s note; the
    per-run events-artifact pipe this dedup key was for was removed.

    Two builds over the SAME slice of WAL data always produce the SAME key
    (dedup-safe without hashing row bytes). A re-materialized run's events
    artifact legitimately covers a WIDER offset range — the real terminal's
    events land at HIGHER offsets than the synthetic abort's, since they are
    appended later — so a genuine re-materialization gets a genuinely
    different key, the segment-key analogue of :class:`RunArtifact`'s
    ``(run_id, content_hash)`` pair, keyed on WAL coverage instead of file
    bytes (there is no single file to hash — the artifact is built fresh
    from possibly-multiple WAL segments each forward).
    """
    writer_keys = table.column("writer_key").to_pylist()
    offsets = table.column("event_offset").to_pylist()
    ranges: dict[str, tuple[int, int]] = {}
    for wk, off in zip(writer_keys, offsets, strict=True):
        if off is None:
            continue
        key = str(wk)
        lo, hi = ranges.get(key, (off, off))
        ranges[key] = (min(lo, off), max(hi, off))
    canonical = ",".join(f"{wk}:{lo}-{hi}" for wk, (lo, hi) in sorted(ranges.items()))
    payload = f"{run_id}|{canonical}"
    return hashlib.sha256(payload.encode()).hexdigest()


def events_table_to_parquet_bytes(table: pa.Table) -> bytes:
    """Transcode an events Arrow table to Parquet bytes (docs/36 P2: "Parquet,
    not Arrow — BigQuery can't read Arrow files"). The WAL is Arrow IPC at
    rest (the format every other reader in this module consumes); the
    compacted per-run events artifact this forwards must be Parquet, the only
    format the cloud's BigQuery-load ingest path can read."""
    import io

    buf = io.BytesIO()
    pq.write_table(table, buf)
    return buf.getvalue()


__all__ = [
    "EVENT_CATALOG_VERSION",
    "EVENT_LOG_SCHEMA_VERSION",
    "EVENT_WAL_SCHEMA",
    "BatchDisposition",
    "ChannelFile",
    "ChannelScanner",
    "ChannelSegment",
    "FileRecord",
    "RunArtifact",
    "WalScanner",
    "chunk_table_by_bytes",
    "events_table_to_parquet_bytes",
    "ingest_replicated",
    "iter_new_run_artifacts",
    "parse_channel_segment_path",
    "read_channel_file",
    "read_closed_channel_segments",
    "read_new_file_records",
    "read_new_run_artifacts",
    "read_run_events",
    "read_segments",
    "run_events_segment_key",
    "select_due_writers",
]
