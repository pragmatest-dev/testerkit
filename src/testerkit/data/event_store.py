"""Storage-agnostic event API.

Callers use ``emit()``, ``events()``, ``on_event()`` — never see paths,
files, or SQL.  Storage details (Arrow IPC files, DuckDB queries)
are internal.

Dual-write pattern: emit() writes Arrow IPC file (crash safety) and
pushes to in-memory DuckDB daemon via Flight (immediate queryability).

Usage::

    from testerkit.data.event_store import EventStore

    store = EventStore()          # resolves storage location automatically
    store.emit(some_event)        # write + notify in-process subscribers
    store.events(instrument_role="dmm")  # query
    unsub = store.on_event(cb)   # catch-up subscription
    unsub()                       # stop receiving
    store.close()
"""

from __future__ import annotations

import json as json_mod
import logging
import threading
import weakref
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pyarrow as pa
import pyarrow.flight as flight

from testerkit.config_errors import frames_to_caller, show_warning, warn
from testerkit.data import duckdb_manager
from testerkit.data._daemon_lifecycle import TesterKitUpdatedError
from testerkit.data._duckdb_flight_server import FlightPutStream
from testerkit.data._event_filters import event_matches_role
from testerkit.data._event_json import read_event_json, write_event_json
from testerkit.data._flight_query import (
    CAUGHT_UP_ACTION,
    INGEST_FILES_ACTION,
    FlightQueryClient,
    call_options,
)
from testerkit.data._sql_helpers import sql_escape as _sql_escape
from testerkit.data.data_dir import events_folder, resolve_data_dir
from testerkit.data.event_log import EventLog
from testerkit.data.events import KEEPS_RUN_OPEN, SAVE_RETRIED, EventBase
from testerkit.data.index_wait import (
    SCREEN,
    IndexNotReadyError,
    current_policy,
    set_policy,
    using,
)
from testerkit.data.models import as_time, ensure_utc
from testerkit.data.old_names import check_event_type, is_unknown_event_type
from testerkit.execution.step_timeout import held_step_timeout
from testerkit.utils.renamed_keywords import renamed_keywords

logger = logging.getLogger(__name__)


# Narrow projection — the typed payload columns exist purely to push down WHERE filters;
# their values are duplicates of fields inside ``json``, and parsing JSON reconstitutes the
# full event. ``SELECT *`` would ship every typed column back over Flight (mostly NULL) and
# inflate row size. Envelope-only keeps the network payload constant regardless of how many
# typed columns we add later.
_PROJECTION = (
    "id, event_type, event_number, occurred_at, received_at, "
    "session_id, run_id, writer_key, event_offset, json"
)


def _parse_event_row(row: dict[str, Any]) -> dict[str, Any]:
    """Return the parsed event dict from a DB row, falling back to the raw row.

    ``writer_key`` and ``event_offset`` are column-level (the writer stamps
    them at append; they are not inside the JSON payload), so merge them onto
    the parsed event. Consumers order by ``(writer_key, event_offset)`` for
    emit order — the order survives the do_put/ingest insert race.
    """
    json_str = row.get("json")
    if json_str:
        try:
            parsed = read_event_json(json_str)
            for col in ("writer_key", "event_offset"):
                if col in row:
                    parsed[col] = row[col]
            return parsed
        except (ValueError, TypeError):  # also a whole number too long to read
            pass
    return row


def _index_state(client: flight.FlightClient) -> dict[str, Any]:
    """What the events service says about its index: ``caught_up`` and ``index`` (its id)."""
    replies = list(
        client.do_action(flight.Action(CAUGHT_UP_ACTION, pa.py_buffer(b"")), options=call_options())
    )
    return json_mod.loads(replies[0].body.to_pybytes())


def _parse_timestamp(ts: object) -> datetime | None:
    """Parse a timestamp value to a UTC-aware datetime. Returns None if unparseable."""
    if isinstance(ts, datetime):
        return ensure_utc(ts)
    if isinstance(ts, str):
        try:
            return ensure_utc(datetime.fromisoformat(ts))
        except ValueError:
            return None
    return None


def _is_before(evt: dict, cutoff: datetime) -> bool:
    """Return True if the event's timestamp is before ``cutoff``."""
    ts = evt.get("received_at") or evt.get("occurred_at")
    if ts is None:
        return False
    parsed = _parse_timestamp(ts)
    return parsed is not None and parsed < cutoff


def _finalize_event_store(put_stream, watcher_stop, event_logs):
    """Best-effort teardown for an EventStore that was never close()d.
    Bound via weakref.finalize to the resource objects, never to self."""
    watcher_stop.set()  # the daemon watcher thread exits on its next poll
    for log in list(event_logs.values()):
        try:
            log.close()
        except Exception:
            pass
    event_logs.clear()
    try:
        put_stream.close()
    except Exception:
        pass


class _Watcher:
    """One cross-process watcher thread, with the means to retire it when nobody listens."""

    __slots__ = ("reader", "retire", "thread")

    def __init__(self) -> None:
        self.retire = threading.Event()
        self.reader: Any = None
        self.thread: threading.Thread | None = None

    def stop(self) -> None:
        """Ask the thread to end and cancel the stream it may be blocked reading."""
        self.retire.set()
        reader = self.reader
        if reader is not None:
            try:
                reader.cancel()
            except Exception:  # noqa: BLE001 — best-effort: the thread also exits on retire
                pass


class _Subscription:
    """Internal subscription record."""

    __slots__ = ("callback", "event_type", "instrument_role", "run_id", "session_id", "since")

    def __init__(
        self,
        callback: Callable[[dict], None],
        *,
        event_type: str | None = None,
        instrument_role: str | None = None,
        session_id: UUID | None = None,
        run_id: UUID | None = None,
        since: datetime | None = None,
    ) -> None:
        self.callback = callback
        self.event_type = event_type
        self.instrument_role = instrument_role
        self.session_id = session_id
        self.run_id = run_id
        self.since = since

    def matches(self, evt: dict) -> bool:
        if self.event_type and evt.get("event_type") != self.event_type:
            return False
        if self.instrument_role and not event_matches_role(evt, self.instrument_role):
            return False
        if self.session_id and evt.get("session_id") != str(self.session_id):
            return False
        if self.run_id and evt.get("run_id") != str(self.run_id):
            return False
        if self.since and _is_before(evt, self.since):
            return False
        return True


_said_unknown_types: set[str] = set()  # each name is said once in a process


class EventStore:
    """Storage-agnostic event API. Callers never see paths, files, or SQL.

    Construct once and reuse. ``close()`` / ``with`` are optional — the
    service is a separate process that self-manages via PID-ref and idle
    timeout. Use ``get_shared()`` to share the watcher thread across callers
    in the same process.
    """

    _shared: dict[Path, EventStore] = {}

    @classmethod
    def get_shared(cls, data_dir: Path | None = None) -> EventStore:
        """Return a process-wide shared instance for ``data_dir``.

        Multiple callers for the same directory share one watcher thread
        instead of each spawning their own. UI page handlers should use
        this instead of ``EventStore(...)`` so the thread count stays flat.
        """
        key = resolve_data_dir(data_dir)
        if key not in cls._shared:
            cls._shared[key] = cls(_data_dir=key)
        return cls._shared[key]

    def __init__(self, *, _data_dir: Path | str | None = None, _start_daemon: bool = True) -> None:
        self._data_dir = resolve_data_dir(_data_dir)
        self._events_dir = events_folder(self._data_dir)
        self._events_dir.mkdir(parents=True, exist_ok=True)

        # Start daemon and get gRPC location for Flight queries. The runs daemon passes
        # ``_start_daemon=False``: it only uses a daemon that is running, now and on reconnect.
        acquire = duckdb_manager.acquire if _start_daemon else duckdb_manager.acquire_running
        self._acquire = acquire
        self._location = acquire(self._events_dir)

        # Capture as a local so the reacquire lambdas close over a Path, not
        # self — breaking the reference cycle that would prevent GC from
        # collecting this EventStore when the user forgets to call close().
        _events_dir = self._events_dir

        # Flight query client (shared retry logic with RunStore)
        self._flight = FlightQueryClient(
            self._location,
            "events",
            reacquire=lambda: acquire(_events_dir),
            label="EventStore",
        )

        # Persistent do_put stream (for writes). Same reacquire as the query
        # client so the write path self-heals across a daemon restart: the
        # stream reacquires a fresh daemon and resends un-acked batches
        # (idempotent — the events insert is ON CONFLICT (id) DO NOTHING).
        self._put_stream = FlightPutStream(
            self._location,
            "events",
            "events",
            reacquire=lambda: acquire(_events_dir),
        )

        # One writer per session this store has written to. ``_held`` are the sessions
        # this process runs (get_event_log): only those keep their event file open.
        self._event_logs: dict[UUID, EventLog] = {}
        self._held: set[UUID] = set()

        # In-process subscriptions
        self._subscriptions: list[_Subscription] = []
        self._lock = threading.RLock()

        # Track event IDs delivered in-process to avoid duplicate delivery
        # from the cross-process watcher. Bounded LRU (FIFO eviction) so
        # long-running orchestrators don't leak memory; the watcher receives a
        # held-open push stream from an ``event_number`` cursor, so old IDs are
        # never re-delivered and don't need to be retained beyond the window.
        self._delivered_ids: OrderedDict[str, None] = OrderedDict()
        self._delivered_ids_max = 10000

        # Cross-process watcher
        self._watcher: _Watcher | None = None
        self._watcher_stop = threading.Event()

        # weakref.finalize fires on GC OR interpreter exit, so the lazy notebook
        # path (never close()) is covered without a separate atexit.
        self._finalizer = weakref.finalize(
            self, _finalize_event_store, self._put_stream, self._watcher_stop, self._event_logs
        )

    def _flight_query(self, sql: str) -> list[dict[str, Any]]:
        """Execute a SQL query via Flight and return list of dicts.

        Retry policy lives in :class:`FlightQueryClient` —
        TRANSIENT errors retry with exponential backoff, PERMANENT
        errors (Binder, Catalog, syntax) raise immediately as
        :class:`FlightPermanentError`.
        """
        return self._flight.query(sql)

    @property
    def events_dir(self) -> Path:
        """The folder this store's event files are in."""
        return self._events_dir

    def ingest_files(self, paths: list[Path]) -> bool:
        """Have the events service read the event files at *paths* into its index now.

        True when it has read every one of them.
        """
        return bool(self._ingest(paths)["read"])

    def files_not_taken(self, paths: list[Path]) -> list[Path]:
        """:meth:`ingest_files`, giving the files whose events the index still does not hold:
        those it could not read."""
        return [Path(p) for p in self._ingest(paths)["unread"]]

    def _ingest(self, paths: list[Path]) -> dict:
        body = json_mod.dumps([str(p) for p in paths]).encode()
        return json_mod.loads(self._flight.action(INGEST_FILES_ACTION, body))

    def index_built(self) -> bool:
        """Whether the events index is built, without waiting for it. It stays true while a
        running service only reads new files. A service that starts again is not built until it
        has read the files written while none ran.

        Until then a query waits for it.
        """
        return self._flight.index_built()

    def caught_up(self) -> bool:
        """Whether the events service has read every event file on disk into its index.
        Until then an event that is missing from a query may still be there."""
        try:
            return bool(json_mod.loads(self._flight.action(CAUGHT_UP_ACTION))["caught_up"])
        except Exception as exc:  # noqa: BLE001 — "not known" is answered as "not yet"
            logger.debug("events service did not say whether it caught up: %s", exc)
            return False

    def _flight_put(self, batch: pa.RecordBatch) -> None:
        """Push an Arrow batch to the daemon via persistent do_put stream.

        Does not block for server confirmation — call ``_drain_puts()``
        before querying for read-after-write consistency.
        """
        try:
            self._put_stream.write(batch)
        except TesterKitUpdatedError as exc:
            # Logged, not a warning: a project with ``filterwarnings = error`` keeps its run.
            logger.warning("%s", exc)
        except Exception as exc:
            # Non-fatal: data is in IPC file, daemon will rebuild on restart
            warn(f"Flight put failed (non-fatal): {exc}", stacklevel=2)

    # -- Write path ----------------------------------------------------------

    def _take_delivery(self, event_id: str, evt_dict: dict) -> list[_Subscription]:
        """Note the event as delivered and return who wants it (caller holds the lock)."""
        self._delivered_ids[event_id] = None
        while len(self._delivered_ids) > self._delivered_ids_max:
            self._delivered_ids.popitem(last=False)
        return [sub for sub in self._subscriptions if sub.matches(evt_dict)]

    def _dispatch_to_subscribers(self, subs: list[_Subscription], evt_dict: dict) -> None:
        """Call each subscriber, holding no lock: one that hangs stops nobody else."""
        for sub in subs:
            if sub not in self._subscriptions:  # unsubscribed since the event was matched
                continue
            try:
                sub.callback(evt_dict)
            except Exception as exc:
                warn(
                    f"Event subscriber failed: {exc}",
                    stacklevel=2,
                )

    def _notify_subscribers(self, event: EventBase) -> None:
        """Notify in-process subscribers about a new event."""
        evt_dict = read_event_json(write_event_json(event))
        event_id = str(event.id)
        with held_step_timeout(), self._lock:
            subs = self._take_delivery(event_id, evt_dict)
        self._dispatch_to_subscribers(subs, evt_dict)

    def get_event_log(self, session_id: UUID) -> EventLog:
        """Get or create the EventLog of a session this process runs.

        Its event file stays open until the log or this store is closed. A process
        that only adds an event to another session uses :meth:`emit`.

        The returned EventLog is wired to notify this store's subscribers
        on every emit, bridging per-session writes to store-level subscriptions.
        """
        self._held.add(session_id)
        return self._event_log(session_id)

    def _event_log(self, session_id: UUID) -> EventLog:
        if session_id not in self._event_logs:
            self._event_logs[session_id] = EventLog(
                self._events_dir,
                session_id,
                on_emit=self._notify_subscribers,
                on_flush=self._flight_put,
            )
        return self._event_logs[session_id]

    def emit(self, event: EventBase, *, session_id: UUID | None = None) -> None:
        """Write an event to its session's log and push it to DuckDB.

        For a session this process runs (see :meth:`get_event_log`) the event is
        buffered for a batched write. For any other session it is written and the
        event file closed before this returns.

        Dual-write: Arrow IPC file for crash safety, Flight do_put for
        queryability.
        """
        sid = session_id or getattr(event, "session_id", None)
        if sid is None:
            raise ValueError("Event must have session_id or pass session_id to emit()")

        log = self._event_log(sid)
        if sid in self._held:
            log.emit(event)
        else:
            log.emit_and_release(event)

        # Note: _notify_subscribers is called by EventLog.on_emit callback,
        # and _flight_put is called by EventLog.on_flush callback.

    def flush(self) -> None:
        """Flush all buffered events to IPC files and Flight.

        Call this after emitting events that must be visible to other
        processes immediately (e.g., sync events). Drains the
        persistent do_put stream too so the events service has acked
        every batch before flush returns — without that drain, IPC is
        on disk but the events service's table may not yet contain the
        rows that subsequent cross-process queries / subscribers
        depend on.
        """
        for log in list(self._event_logs.values()):
            log.flush()
        try:
            self._put_stream.drain()
        except Exception as exc:  # noqa: BLE001 — never fails the caller; data is in IPC
            # Said aloud: a session ended by another process would refuse these events later.
            logger.warning(
                "The events service did not acknowledge %d event(s) (%s); they are in the "
                "event files under %s",
                self._put_stream.unacked_rows,
                exc,
                self._events_dir,
            )

    # -- Read path -----------------------------------------------------------

    @renamed_keywords({"role": "instrument_role"})
    def events(
        self,
        *,
        session_id: UUID | None = None,
        run_id: UUID | None = None,
        event_type: str | None = None,
        instrument_role: str | None = None,
        since: datetime | str | None = None,
        until: str | None = None,
        until_event_number: int | None = None,
        limit: int | None = None,
        run_id_prefix: str | None = None,
        session_id_prefix: str | None = None,
        flush: bool = True,
    ) -> list[dict]:
        """Query events from the DuckDB index via Flight.

        ``flush=False`` skips flushing this process's buffered events first: a reader that
        only watches other processes' runs (a status poll) has none to flush.

        ``run_id_prefix`` / ``session_id_prefix`` match ids that start with
        the given text (the CLI's short ids), filtered in SQL.

        ``limit`` pushes the row cap into the SQL so the service
        returns at most ``limit`` rows instead of streaming the
        full event log over Flight. Critical for projects with
        large IPC histories — without it, even a "show me the
        latest 100 events" page pulls millions of rows.

        ``limit`` is applied to the rows that arrived last, by their
        event number, oldest first in the answer. ``None`` returns all
        matching rows.

        ``since`` takes a ``datetime`` or text such as ``"2026-12-24"``; without an
        offset the time is UTC.

        An empty answer for a name that no event type has gives a warning.

        Raises:
            ConfigError: *event_type* is an old name of an event type, or a removed one.
            ValueError: ``since`` is text that is not a date or a time.
        """
        unknown = is_unknown_event_type(event_type)
        if not unknown:
            check_event_type(event_type)
        since = as_time(since, "since")
        if flush:
            self._flush_buffered()
        conditions = self._conditions(
            session_id=session_id,
            run_id=run_id,
            event_type=event_type,
            instrument_role=instrument_role,
            since=since,
            until=until,
            until_event_number=until_event_number,
            run_id_prefix=run_id_prefix,
            session_id_prefix=session_id_prefix,
        )
        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""

        # Latest-N pushdown: SQL sorts by event_number DESC under the
        # LIMIT, then re-sorts ASC in the outer SELECT. Without this,
        # "show me the last 100 events" pulls every event over Flight.
        if limit is not None and limit > 0:
            rows = self._latest_rows(_PROJECTION, conditions, int(limit))
        else:
            sql = f"""
                SELECT {_PROJECTION}
                FROM events
                {where}
                ORDER BY received_at ASC, event_number ASC
            """
            rows = self._flight_query(sql)

        if unknown and not rows and event_type not in _said_unknown_types:
            _said_unknown_types.add(str(event_type))
            show_warning(f'No event type named "{event_type}".', stacklevel=frames_to_caller())
        return [_parse_event_row(row) for row in rows]

    def _page(
        self,
        *,
        limit: int,
        before: int | None = None,
        session_id: UUID | None = None,
        event_type: str | None = None,
        instrument_role: str | None = None,
        since: datetime | None = None,
        until: str | None = None,
    ) -> tuple[list[dict], int | None]:
        """The newest ``limit`` matching events, oldest first, or with ``before`` the newest
        ones that arrived before that event number. The second value is the number that the
        next page is before, or ``None`` when there is no older event. A ``limit`` below 1
        gives nothing.

        Raises:
            ConfigError: *event_type* is an old name, or no event type.
        """
        check_event_type(event_type)
        self._flush_buffered()
        if limit < 1:
            return [], None
        conditions = self._conditions(
            session_id=session_id,
            event_type=event_type,
            instrument_role=instrument_role,
            since=since,
            until=until,
        )
        if before is not None:
            conditions.append(f"event_number < {int(before)}")
        rows = self._latest_rows(_PROJECTION, conditions, limit + 1, newest=before)
        older = None
        if len(rows) > limit:
            rows = rows[-limit:]
            older = int(rows[0]["event_number"])
        return [_parse_event_row(row) for row in rows], older

    def _count(
        self,
        *,
        session_id: UUID | None = None,
        event_type: str | None = None,
        instrument_role: str | None = None,
        since: datetime | None = None,
        until: str | None = None,
    ) -> int:
        """How many events match the filters of :meth:`_page`."""
        check_event_type(event_type)
        self._flush_buffered()
        conditions = self._conditions(
            session_id=session_id,
            event_type=event_type,
            instrument_role=instrument_role,
            since=since,
            until=until,
        )
        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = self._flight_query(f"SELECT COUNT(*) AS n FROM events{where}")
        return int(rows[0]["n"]) if rows else 0

    def _flush_buffered(self) -> None:
        """Flush this process's buffered events to IPC + Flight before a query."""
        for log in list(self._event_logs.values()):
            log.flush()
        try:
            self._put_stream.drain()
        except Exception as exc:  # noqa: BLE001
            logger.debug("put-stream drain failed (non-fatal): %s", exc)

    def _conditions(
        self,
        *,
        session_id: UUID | None = None,
        run_id: UUID | None = None,
        event_type: str | None = None,
        instrument_role: str | None = None,
        since: datetime | None = None,
        until: str | None = None,
        until_event_number: int | None = None,
        run_id_prefix: str | None = None,
        session_id_prefix: str | None = None,
    ) -> list[str]:
        """The SQL conditions of the filters of an events query."""
        # Build SQL via f-string — safe because inputs are typed:
        # session_id is UUID (validated by caller), event_type is a known
        # enum string, since is a datetime. sql_escape guards against quotes.
        # Flight do_get does not support parameterized queries.
        conditions: list[str] = []
        if session_id:
            conditions.append(f"session_id = '{_sql_escape(str(session_id))}'")
        if run_id:
            conditions.append(f"run_id = '{_sql_escape(str(run_id))}'")
        if run_id_prefix:
            conditions.append(f"starts_with(run_id, '{_sql_escape(run_id_prefix)}')")
        if session_id_prefix:
            conditions.append(f"starts_with(session_id, '{_sql_escape(session_id_prefix)}')")
        if event_type:
            conditions.append(f"event_type = '{_sql_escape(event_type)}'")
        if since:
            conditions.append(f"received_at >= '{_sql_escape(since.isoformat())}'")
        if until:
            conditions.append(f"received_at <= '{_sql_escape(until)}'")
        if until_event_number is not None:
            conditions.append(f"event_number <= {int(until_event_number)}")
        if instrument_role:
            # Mirrors :func:`event_matches_role` in SQL: ``instrument_role``
            # and the ``channel_id`` prefix both qualify. Both are promoted
            # typed columns, so the daemon plans an index/columnar scan on
            # each branch — no per-row Python parse.
            r = _sql_escape(instrument_role)
            conditions.append(f"(instrument_role = '{r}' OR channel_id LIKE '{r}.%')")
        return conditions

    def open_prompt_events(
        self, *, session_id: UUID | None = None, run_id: UUID | None = None
    ) -> list[dict]:
        """The ``prompt.opened`` events of the questions open now, from ONE query.

        A question is open while its ``prompt.opened`` has no ``prompt.answered`` and neither
        its run nor its session has ended. The index answers it in place, so what crosses the
        wire (and what the caller holds) is the open questions, whatever the project's age.
        Narrowed to one session and/or run when given. A pure reader: this process's buffered
        events are not flushed first.
        """
        narrow = ""
        if session_id is not None:
            narrow += f" AND o.session_id = '{_sql_escape(str(session_id))}'"
        if run_id is not None:
            narrow += f" AND o.run_id = '{_sql_escape(str(run_id))}'"
        rows = self._flight_query(f"""
            SELECT o.id, o.event_type, o.event_number, o.occurred_at, o.received_at,
                   o.session_id, o.run_id, o.writer_key, o.event_offset, o.json
            FROM open_prompts d JOIN events o ON o.id = d.id
            WHERE true{narrow}
            ORDER BY o.received_at ASC, o.event_number ASC
        """)
        return [_parse_event_row(row) for row in rows]

    def _file_stream_events(
        self, *, session_id: str | None = None, run_id: str | None = None
    ) -> list[dict]:
        """The ``file.started`` / ``file.ended`` events of one session and/or run, each with
        ``session_ended``. With neither given: those of sessions that have not ended, and
        the ``file.started`` of each stream that never got a ``file.ended``. That answer
        stays small, but the query reads every stream event to find it. A pure reader:
        this process's buffered events are not flushed first.
        """
        conditions = ["event_type IN ('file.started', 'file.ended')"]
        if session_id:
            conditions.append(f"session_id = '{_sql_escape(session_id)}'")
        if run_id:
            conditions.append(f"run_id = '{_sql_escape(run_id)}'")
        ended = "coalesce(session_id IN (SELECT session_id FROM sealed_sessions), false)"
        if not (session_id or run_id):
            conditions.append(
                f"(NOT {ended} OR (event_type = 'file.started' AND NOT EXISTS "
                "(SELECT 1 FROM events AS closed WHERE closed.event_type = 'file.ended' "
                "AND closed.file_id = events.file_id)))"
            )
        rows = self._flight_query(f"""
            SELECT {_PROJECTION}, {ended} AS session_ended
            FROM events
            WHERE {" AND ".join(conditions)}
            ORDER BY received_at ASC, event_number ASC
        """)
        return [{**_parse_event_row(row), "session_ended": row["session_ended"]} for row in rows]

    def _ended_file_ids(self, file_ids: list[str]) -> set[str]:
        """Which of ``file_ids`` have a ``file.ended``. A pure reader."""
        found: set[str] = set()
        for i in range(0, len(file_ids), 200):
            ids = ", ".join(f"'{_sql_escape(f)}'" for f in file_ids[i : i + 200])
            rows = self._flight_query(
                f"SELECT file_id FROM events WHERE event_type = 'file.ended' AND file_id IN ({ids})"
            )
            found.update(row["file_id"] for row in rows)
        return found

    def _latest_rows(
        self, projection: str, conditions: list[str], limit: int, *, newest: int | None = None
    ) -> list[dict]:
        """The ``limit`` most recent rows matching ``conditions``, oldest first.

        ``event_number`` grows with every insert, so the newest rows sit in the top of its
        range: look at the last ``limit * 4`` numbers first and widen (x8) only while that
        window holds fewer than ``limit`` matches. The cost follows the window the answer
        lives in, not the size of the log. ``newest`` starts the window at that number.
        """
        if newest is None:
            top = self._flight_query("SELECT max(event_number) AS n FROM events")
            newest = int(top[0]["n"]) if top and top[0]["n"] is not None else 0
        span = max(limit * 4, 2000)
        while True:
            floor = newest - span
            windowed = [*conditions, f"event_number > {floor}"] if floor > 0 else conditions
            where = f" WHERE {' AND '.join(windowed)}" if windowed else ""
            rows = self._flight_query(f"""
                SELECT * FROM (
                    SELECT {projection}
                    FROM events
                    {where}
                    ORDER BY event_number DESC
                    LIMIT {limit}
                )
                ORDER BY event_number ASC
            """)
            if len(rows) >= limit or floor <= 0:
                return rows
            span *= 8

    def sessions(
        self,
        *,
        session_id: UUID | None = None,
        since: datetime | str | None = None,
        limit: int | None = None,
    ) -> list[dict]:
        """List known sessions with metadata from SessionStarted events.

        ``limit`` returns the most recent N (pushed into SQL); ``session_id``
        looks one session up. Clients pass one — a bare call returns every
        session ever.
        """
        return self.events(
            event_type="session.started", session_id=session_id, since=since, limit=limit
        )

    def _unsaved_runs(self) -> list[dict]:
        """``run_id``, ``session_id`` and ``files`` (the ``file://`` links of its events) of
        each run that started and has no saved run file, for ``data prune``. Only these are
        read, not the events: a run can have very many."""
        self._flush_buffered()
        return self._flight_query("""
            SELECT run_id, session_id,
                   list_distinct(flatten(list(
                       regexp_extract_all(json, 'file://[^"\\\\]+')
                   ) FILTER (WHERE contains(json, 'file://')))) AS files
            FROM events
            WHERE run_id IN (SELECT run_id FROM unmaterialized_runs)
            GROUP BY run_id, session_id
        """)

    def events_for_unmaterialized_runs(
        self,
        *,
        since: datetime | None = None,
        until: str | None = None,
        until_event_number: int | None = None,
    ) -> list[dict]:
        """Return events for runs that have ``RunStarted`` but no ``RunMaterialized``.

        The dual of "runs whose derived view is durable in a query-optimized
        backend." A run is either:

        * **Materialized** — a ``RunMaterialized`` event exists. The run is
          durably stored somewhere (today: parquet ingested into the runs
          service's ``runs_materialized`` table; future: Postgres, Snowflake,
          etc.). The materializer pool no longer needs to track it.
        * **Unmaterialized** — no ``RunMaterialized`` yet. The run's events
          are persisted in the EventStore but no derived view exists. The
          materializer pool tracks it via per-run accumulator state.

        A run whose file could not be written stays in this set; its ``RunMaterialized``
        comes last, so a reader sees it after the run it is about.

        Called by the runs service on attach to replay the unmaterialized set
        into its in-memory accumulator pool. The replay set is naturally
        bounded by the rate at which runs are materialized; in production
        steady state, it's the count of currently-in-flight runs plus a
        small tail of just-finished runs awaiting materialization.

        ``since`` further bounds the result to events received after that
        timestamp.
        """
        for log in list(self._event_logs.values()):
            log.flush()
        try:
            self._put_stream.drain()
        except Exception as exc:  # noqa: BLE001
            logger.debug("put-stream drain failed (non-fatal): %s", exc)
        clauses: list[str] = []
        if since:
            clauses.append(f"received_at >= '{_sql_escape(since.isoformat())}'")
        if until:
            clauses.append(f"received_at <= '{_sql_escape(until)}'")
        if until_event_number is not None:
            clauses.append(f"event_number <= {int(until_event_number)}")
        where_extra = (" AND " + " AND ".join(clauses)) if clauses else ""
        # Envelope-only projection — see ``events()`` for the rationale.
        sql = f"""
            SELECT id, event_type, event_number, occurred_at, received_at,
                   session_id, run_id, writer_key, event_offset, json
            FROM events
            WHERE run_id IS NOT NULL
              AND run_id IN (SELECT run_id FROM unmaterialized_runs){where_extra}
            ORDER BY event_type = 'run.materialized', writer_key, event_offset
        """
        events = [_parse_event_row(row) for row in self._flight_query(sql)]
        # A run here is open, so a mark that closed it is out of date: only the marks that
        # keep it open are sent, and every event of such a run says it is being tried again.
        retried = {
            e.get("run_id")
            for e in events
            if e.get("event_type") == "run.materialized" and e.get("materializer") in KEEPS_RUN_OPEN
        }
        return [
            {**e, SAVE_RETRIED: True} if e.get("run_id") in retried else e
            for e in events
            if e.get("event_type") != "run.materialized" or e.get("materializer") in KEEPS_RUN_OPEN
        ]

    # -- Watch path ----------------------------------------------------------

    def _index_is_built(self) -> bool:
        try:
            return self._flight.index_built()
        except Exception as exc:  # noqa: BLE001 - "not known" is answered as "not yet"
            logger.debug("events service did not say whether its index is built: %s", exc)
            return False

    @renamed_keywords({"role": "instrument_role"})
    def on_event(
        self,
        callback: Callable[[dict], None],
        *,
        event_type: str | None = None,
        instrument_role: str | None = None,
        session_id: UUID | None = None,
        run_id: UUID | None = None,
        since: datetime | str | None = None,
        replay: str = "matching",
    ) -> Callable[[], None]:
        """Catch-up subscription.

        Replays past events on attach, then pushes new ones as they arrive.

        ``replay`` controls the catch-up strategy:

        * ``"matching"`` (default) — replay every event matching the
          ``event_type`` / ``instrument_role`` / ``session_id`` / ``since`` filters.
        * ``"unmaterialized_runs"`` — replay events for runs with
          ``RunStarted`` but no ``RunMaterialized``. The materializer's
          replay set: every run still tracked in-memory because its
          derived view hasn't been written yet. See
          :meth:`events_for_unmaterialized_runs`.
        * ``"none"`` — skip replay entirely; deliver only future events. Raises when the
          cursor that marks "future" cannot be read, rather than stream the whole log.

        In-process: instant dispatch on ``emit()``.
        Cross-process: a held-open push stream delivers new events as they land.
        No lock is held during a call, so two threads can call *callback* at the same time.

        Subscribing never waits for an index. The replay of past events is a query and waits
        for it in the background, as the caller would.

        Returns an unsubscribe callable. A call that has begun may still end after it.
        """
        check_event_type(event_type)
        since = as_time(since, "since")
        # Capture the watcher's cursor BEFORE running replay. The cursor
        # is a monotonic ``event_number`` (insert-order sequence stamped
        # by the events daemon's ``nextval('event_seq')`` under the
        # same lock as the INSERT). Replay covers
        # ``event_number <= snapshot``; the watcher receives
        # ``event_number > snapshot`` live. ``event_number`` is bulletproof
        # against the wall-clock race ``received_at`` had — two
        # put-hook batches under the same lock can finish out of order
        # vs. their transaction-start timestamps, but ``nextval()``
        # advances under the lock and is strictly monotonic with
        # commit order.
        # Asked before the position is read: what the service reads from its files after that
        # is not pushed, so the replay of an index that was not built takes its end later.
        whole = replay == "none" or self._index_is_built()
        # A subscription never waits for the index: it needs events from here on, and this
        # position. What the service reads later has a higher position and is pushed.
        try:
            with using(SCREEN):
                cursor_rows = self._flight_query("SELECT MAX(event_number) AS m FROM events")
            cursor_event_number = (
                int(cursor_rows[0]["m"]) if cursor_rows and cursor_rows[0].get("m") else 0
            )
        except Exception as exc:  # noqa: BLE001
            if replay == "none":
                # Without a cursor the watcher would stream the whole log, which "no
                # replay" promises not to: fail the subscribe, let the caller retry.
                raise
            logger.debug("Cursor snapshot before replay failed: %s", exc)
            cursor_event_number = 0

        # Register the subscription and start the watcher BEFORE running
        # replay. New events arriving from the cursor onwards flow through
        # the watcher into the callback immediately. Historical (pre-cursor)
        # events flow through replay in a background thread.
        #
        # Why async replay: when the events DB has accumulated many
        # unmaterialized runs (e.g., a long-running dev environment with
        # historical test cruft), synchronous replay can take seconds-to-
        # minutes before the watcher gets started. New events emitted
        # during that window aren't visible to the subscriber until
        # replay completes — which can cause test timeouts and operator
        # UI staleness on cold daemon start. Decoupling lets the live
        # path keep up with real-time events while the materializer
        # catches up on backlog in the background.
        #
        # ``_delivered_ids`` deduplicates between the two paths: each
        # dispatched event id is stamped, and both paths check before
        # delivering, so each event reaches the callback exactly once
        # regardless of which path saw it first.
        # What this subscription was given live, while its replay may overlap it.
        given: set[str] | None = None if whole else set()

        def live(evt: dict) -> None:
            seen = given
            if seen is not None:
                seen.add(str(evt.get("id") or ""))
            callback(evt)

        sub = _Subscription(
            callback if whole else live,
            event_type=event_type,
            instrument_role=instrument_role,
            session_id=session_id,
            run_id=run_id,
            since=since,
        )
        with self._lock:
            self._subscriptions.append(sub)

        self._ensure_watcher(initial_cursor=cursor_event_number)

        if replay != "none":
            # Replay covers event_number <= cursor (inclusive); watcher
            # covers event_number > cursor. No boundary overlap (replay
            # is ``<=``, watcher is ``>``) — ``_delivered_ids`` still
            # dedups any in-process emit that raced replay.
            replay_until_event_number = cursor_event_number
            # Past events are a query: it waits as the caller of the subscription would.
            policy = current_policy()

            def _replay_in_background() -> None:
                nonlocal given, replay_until_event_number
                set_policy(policy)
                try:
                    if not whole:  # waits for the index, then replays all it holds
                        newest = self._flight_query("SELECT MAX(event_number) AS m FROM events")
                        replay_until_event_number = max(
                            cursor_event_number, int(newest[0]["m"] or 0) if newest else 0
                        )
                    if replay == "unmaterialized_runs":
                        existing = self.events_for_unmaterialized_runs(
                            until_event_number=replay_until_event_number,
                        )
                    else:
                        existing = self.events(
                            session_id=session_id,
                            run_id=run_id,
                            event_type=event_type,
                            instrument_role=instrument_role,
                            since=since,
                            until_event_number=replay_until_event_number,
                        )
                except IndexNotReadyError as exc:
                    warn(f"Event subscriber: past events were not replayed. {exc}", stacklevel=2)
                    return
                # Dispatch each event to the new subscriber's callback,
                # then stamp ``_delivered_ids`` so the watcher dedups
                # against the boundary on the first pushed batch. Mirrors the
                # sync-replay behaviour, just in a background thread so
                # the watcher can serve real-time events concurrently.
                for evt in existing:
                    if given is not None and str(evt.get("id") or "") in given:
                        continue
                    try:
                        callback(evt)
                        evt_id = str(evt.get("id") or "")
                        if evt_id:
                            with self._lock:
                                self._delivered_ids[evt_id] = None
                                while len(self._delivered_ids) > self._delivered_ids_max:
                                    self._delivered_ids.popitem(last=False)
                    except Exception as exc:  # noqa: BLE001
                        warn(
                            f"Event subscriber failed during replay: {exc}",
                            stacklevel=2,
                        )
                given = None

            threading.Thread(
                target=_replay_in_background,
                daemon=True,
                name=f"event-replay-{replay}",
            ).start()

        def unsubscribe() -> None:
            idle: _Watcher | None = None
            with self._lock:
                try:
                    self._subscriptions.remove(sub)
                except ValueError:
                    pass
                if not self._subscriptions and self._watcher is not None:
                    # Nobody is listening: stop receiving every event of the project.
                    idle, self._watcher = self._watcher, None
            if idle is not None:
                idle.stop()

        return unsubscribe

    def _ensure_watcher(self, *, initial_cursor: int = 0) -> None:
        """Start the cross-process file watcher thread if not already running.

        ``initial_cursor`` seeds ``_watch_loop`` to a known
        ``event_number`` from the caller — the monotonic insert-order
        sequence stamped by the events daemon under the put-hook lock.
        The watcher streams ``WHERE event_number > initial_cursor`` so
        any event with a higher position is picked up. Position values
        are strictly monotonic with commit order, so there's no
        boundary race against wall-clock ordering.
        """
        with self._lock:
            if self._watcher is not None:
                return
            self._watcher_stop.clear()
            watcher = _Watcher()
            self._watcher = watcher
        watcher.thread = threading.Thread(
            target=self._watch_loop,
            args=(initial_cursor, watcher),
            daemon=True,
            name="testerkit-event-watcher",
        )
        watcher.thread.start()

    def _watch_loop(self, initial_cursor: int, watcher: _Watcher) -> None:
        """Receive cross-process events via a held-open push stream (no poll).

        Opens a ``__SUBSCRIBE__`` do_get on the events daemon: the server
        replays every row past the cursor from the warm index, then pushes
        each new row as it lands — the blocking iterator is woken by the
        server, so there is no 500ms floor.

        Each delivered row carries ``event_number``; the highest seen is
        the reconnection cursor. If the daemon dies or restarts, the
        reader re-acquires the daemon location and re-subscribes from that
        cursor — the server's replay fills the downtime gap, so delivery
        is lossless across restarts (overlap deduped by ``_delivered_ids``).

        ``initial_cursor`` is the ``on_event`` snapshot: history at or
        below it is delivered by the background replay there; this stream
        carries everything strictly past it.
        """
        # Ticket: ``events\0__SUBSCRIBE__\0cursor=<n>`` — see DuckDBFlightServer.
        last_event_number: int = initial_cursor
        index: str | None = None  # the index the cursor counts in
        watching_since = datetime.now(UTC)
        not_before: datetime | None = None  # set when the index was built again
        location = self._location
        backoff = 0.1

        def stopped() -> bool:
            return self._watcher_stop.is_set() or watcher.retire.is_set()

        while not stopped():
            client: flight.FlightClient | None = None
            try:
                conn = flight.connect(location)
                client = conn  # retained for the finally-block close
                current = self._index_id(conn)
                if index is not None and current is not None and current != index:
                    # A new index numbers from 1: read it from the start, and leave out
                    # what happened before this watcher was there to see it.
                    last_event_number, not_before = 0, watching_since
                index = current or index
                ticket = flight.Ticket(
                    f"events\0__SUBSCRIBE__\0cursor={int(last_event_number)}".encode()
                )
                reader = conn.do_get(ticket)
                watcher.reader = reader
                if stopped():
                    watcher.stop()
                backoff = 0.1  # connected — reset backoff
                for chunk in reader:
                    if stopped():
                        break
                    for row in chunk.data.to_pylist():
                        happened = row.get("occurred_at")
                        if not_before and happened and happened < not_before:
                            last_event_number = max(
                                last_event_number, int(row.get("event_number") or 0)
                            )
                            continue
                        last_event_number = self._deliver_watched_row(row, last_event_number)
            except Exception as exc:  # noqa: BLE001 — reconnect on any stream error
                if stopped():
                    break
                logger.debug("Event subscription dropped (will reconnect): %s", exc)
                try:
                    location = self._acquire(self._events_dir)
                except TesterKitUpdatedError as updated:
                    logger.warning("%s", updated)
                    break  # asking again cannot work until this program is restarted
                except Exception as racq:  # noqa: BLE001 — keep old location, retry
                    logger.debug("Re-acquire events service failed: %s", racq)
                self._watcher_stop.wait(timeout=backoff)
                backoff = min(backoff * 2, 5.0)
            finally:
                if client is not None:
                    try:
                        client.close()
                    except Exception:  # noqa: BLE001 — best-effort close
                        pass

    def _index_id(self, client: flight.FlightClient) -> str | None:
        try:
            return _index_state(client).get("index")
        except Exception as exc:  # noqa: BLE001 — an older service does not say
            logger.debug("events service did not name its index: %s", exc)
            return None

    def _deliver_watched_row(self, row: dict, last_event_number: int) -> int:
        """Dispatch one pushed/replayed event row; return the advanced cursor.

        Deduped against in-process delivery (``_notify_subscribers``) and
        replay by event id, so each event reaches subscribers once.
        """
        evt = _parse_event_row(row)
        event_id = str(evt.get("id") or row.get("id", ""))
        try:
            with self._lock:
                new = event_id not in self._delivered_ids
                subs = self._take_delivery(event_id, evt) if new else []
            self._dispatch_to_subscribers(subs, evt)
        except Exception as exc:  # noqa: BLE001 — never let one bad dispatch kill the watcher
            logger.debug("Watcher dispatch failed for event id=%s: %s", event_id, exc)
        en = row.get("event_number")
        if en is not None:
            return max(last_event_number, int(en))
        return last_event_number

    # -- Lifecycle -----------------------------------------------------------

    def close(self) -> None:
        """Stop watchers, release resources. Safe to call multiple times."""
        self._finalizer.detach()
        self._watcher_stop.set()
        with self._lock:
            watcher, self._watcher = self._watcher, None
        if watcher is not None:
            watcher.stop()
            if watcher.thread is not None:
                watcher.thread.join(timeout=2.0)

        # Close event logs — their on_flush callback pushes final batches to Flight
        for log in list(self._event_logs.values()):
            try:
                log.close()
            except Exception as exc:
                warn(f"EventLog close failed: {exc}", stacklevel=2)
        self._event_logs.clear()
        self._held.clear()

        try:
            self._put_stream.close()
        except Exception as exc:
            warn(f"FlightPutStream close failed: {exc}", stacklevel=2)

        with self._lock:
            self._subscriptions.clear()
            self._delivered_ids.clear()

        try:
            self._flight.close()
        except Exception as exc:
            warn(f"FlightQueryClient close failed: {exc}", stacklevel=2)
        try:
            duckdb_manager.release(self._events_dir)
        except Exception as exc:
            warn(f"duckdb_manager.release failed: {exc}", stacklevel=2)

    def __enter__(self) -> EventStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
