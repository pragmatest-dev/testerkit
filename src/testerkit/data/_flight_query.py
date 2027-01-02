"""Shared Flight query helper with classified retry logic.

Used by EventStore, RunStore, RunsQuery, StepsQuery,
MeasurementsQuery — every read path that talks to a testerkit service
over Flight.

Two responsibilities, both shared across the site:

1. **Channel pooling**: one ``flight.FlightClient`` per location
   per process. ``testerkit serve`` constructs fresh
   ``RunsQuery`` / ``StepsQuery`` / ``EventStore`` per page
   render — without pooling, each construction opened a new gRPC
   channel + client thread pool. ``FlightClient.close()`` doesn't
   release gRPC C++ thread resources synchronously, so threads
   accumulated monotonically with UI activity until the serve
   process aborted with ``std::system_error: Resource temporarily
   unavailable``. Pooling keeps ONE client per daemon location
   for the lifetime of the process; ``FlightQueryClient.close()``
   is a no-op on the underlying client.

2. **Selective retry**: errors are classified via
   :mod:`testerkit.data._flight_errors` and routed through
   :func:`testerkit.data._flight_retry.with_retry`. Transient
   failures (daemon mid-restart, gRPC deadline) retry with
   exponential backoff. Permanent failures (Binder Error,
   Catalog Error, syntax) raise immediately. The legacy
   "retry everything" loop turned a single bad column into a
   ~7s page hang; classified retry returns in milliseconds with
   a typed exception the caller can render.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import pyarrow as pa
import pyarrow.flight as flight

from testerkit.data._flight_retry import with_retry
from testerkit.data.index_wait import read_status, wait_until_built

# Default deadline for one-shot request/response Flight calls (queries +
# one-shot puts). Local calls are milliseconds, so this only ever fires on a
# wedged or dead daemon — converting an otherwise-infinite hang into a
# FlightTimedOutError that ``with_retry`` classifies TRANSIENT and recovers
# from. NOT applied to long-lived streams (subscriptions, the channels held
# do_put writer), where a deadline would wrongly tear the stream down.
# Client-side by necessity: a wedged server can't enforce its own timeout.
# Phase F (remote backend) will source this from ProjectConfig per deployment.
DEFAULT_DAEMON_TIMEOUT_S = 30.0

# The events daemon's ``do_action`` that reads named event files into its index.
INGEST_FILES_ACTION = "ingest_event_files"
# The events daemon's ``do_action`` that says whether the event files on disk are all read.
CAUGHT_UP_ACTION = "event_files_read"


def call_options(timeout_s: float = DEFAULT_DAEMON_TIMEOUT_S) -> flight.FlightCallOptions:
    """FlightCallOptions carrying a client deadline for one-shot calls."""
    return flight.FlightCallOptions(timeout=timeout_s)


# Process-wide pool: one ``FlightClient`` per ``location``.
# Reused across every ``FlightQueryClient`` that targets the same
# daemon. Lock guards both the dict and the "client is alive"
# invariant against concurrent reset/close attempts.
_CLIENT_POOL: dict[str, flight.FlightClient] = {}
_CLIENT_POOL_LOCK = threading.Lock()


def _get_pooled_client(location: str) -> flight.FlightClient:
    """Return the process-wide ``FlightClient`` for ``location``, creating one if needed."""
    with _CLIENT_POOL_LOCK:
        client = _CLIENT_POOL.get(location)
        if client is None:
            client = flight.connect(location)
            _CLIENT_POOL[location] = client
        return client


def probe_sql(
    location: str, db_name: str, timeout_s: float = 5.0, *, payload: str = "SELECT 1"
) -> bool:
    """Liveness probe for a DuckDBFlightServer daemon (events / runs / files /
    channels).

    Tests CONNECTIVITY, not data — any result (or an empty one) counts as alive;
    only an exception (dead Flight thread, deadline on a wedged daemon) marks it
    down, and the broken client is dropped so the next caller reconnects. Short
    deadline so a wedged daemon fails fast. ``payload`` is the do_get body: a
    SQL-backed db uses the default ``SELECT 1``; a query-hook db (channels) passes
    a dedicated lock-free verb so the probe never contends on a store lock under
    load (which would falsely declare a busy daemon dead).
    """
    try:
        client = _get_pooled_client(location)
        client.do_get(
            flight.Ticket(f"{db_name}\0{payload}".encode()), options=call_options(timeout_s)
        ).read_all()
        return True
    except Exception:  # noqa: BLE001 — any failure means "respawn it"
        _drop_pooled_client(location)
        return False


def _drop_pooled_client(location: str) -> None:
    """Remove a pooled client (e.g. after a transient gRPC failure).

    Lets the next ``_get_pooled_client(location)`` reconnect. The
    dropped client is closed best-effort — gRPC C++ shutdown is
    eventual, but we don't block the caller.
    """
    with _CLIENT_POOL_LOCK:
        client = _CLIENT_POOL.pop(location, None)
    if client is not None:
        try:
            client.close()
        except (flight.FlightError, OSError, pa.ArrowException):
            pass


class FlightQueryClient:
    """Lazy Flight client with retrying SQL queries.

    Parameters:
        location: gRPC location string (e.g. "grpc://127.0.0.1:12345").
        ticket_prefix: Prefix for SQL tickets (e.g. "events", "runs").
        reacquire: Called on transient failure to get a fresh location.
        label: Human label for warning messages (e.g. "EventStore").
        store: The index named to a caller who waits for it; ``ticket_prefix`` if not given.
    """

    __slots__ = ("_built_at", "_label", "_location", "_reacquire", "_store", "_ticket_prefix")

    def __init__(
        self,
        location: str,
        ticket_prefix: str,
        *,
        reacquire: Callable[[], str] | None = None,
        label: str = "FlightQueryClient",
        store: str | None = None,
    ) -> None:
        self._location = location
        self._built_at: str | None = None  # the location whose index was found built
        self._ticket_prefix = ticket_prefix
        self._store = store or ticket_prefix
        self._reacquire = reacquire
        self._label = label

    @property
    def location(self) -> str:
        return self._location

    def get_client(self) -> flight.FlightClient:
        """Get the process-wide Flight client for this location."""
        return _get_pooled_client(self._location)

    def query(self, sql: str) -> list[dict[str, Any]]:
        """Execute a SQL query via Flight and return list of dicts.

        Retry and error classification are those of :meth:`query_arrow`.
        """
        return self.query_arrow(sql).to_pylist()

    def query_arrow(self, sql: str) -> pa.Table:
        """Execute a SQL query via Flight and return the Arrow result table.

        Selective retry: TRANSIENT errors (daemon mid-restart,
        gRPC channel torn) retry up to 3× with exponential
        backoff + jitter. PERMANENT errors (Binder Error, Catalog
        Error, syntax) raise immediately as
        :class:`FlightPermanentError`. EMPTY_OK errors (cold-start
        ``measurements`` view) return ``[]``. See
        :mod:`testerkit.data._flight_errors` for the classification.
        """

        def _do_query() -> pa.Table:
            client = _get_pooled_client(self._location)
            self._wait_for_index(client)
            ticket = flight.Ticket(f"{self._ticket_prefix}\0{sql}".encode())
            reader = client.do_get(ticket, options=call_options())
            return reader.read_all()

        def _drop() -> None:
            _drop_pooled_client(self._location)

        def _reacquire() -> None:
            if self._reacquire is not None:
                try:
                    self._location = self._reacquire()
                except (ValueError, OSError):
                    pass

        return with_retry(
            _do_query,
            on_drop=_drop,
            on_reacquire=_reacquire,
            on_empty=lambda: pa.table({}),
            label=self._label,
        )

    def _wait_for_index(self, client: flight.FlightClient) -> None:
        """Wait, as the caller's policy says, until the service's index is built."""
        if self._built_at == self._location:
            return
        if wait_until_built(lambda: read_status(client), self._store):
            self._built_at = self._location

    def index_built(self) -> bool:
        """Whether the service's index is built. Never waits."""

        def _ask() -> bool:
            return read_status(_get_pooled_client(self._location)).built

        def _drop() -> None:
            _drop_pooled_client(self._location)

        return with_retry(_ask, on_drop=_drop, on_reacquire=self._find_service, label=self._label)

    def _find_service(self) -> None:
        if self._reacquire is not None:
            try:
                self._location = self._reacquire()
            except (ValueError, OSError, RuntimeError):  # none is running now
                pass

    def action(self, name: str, body: bytes = b"") -> bytes:
        """The daemon's first reply to a ``do_action``, reconnecting as queries do."""

        def _do_action() -> bytes:
            client = _get_pooled_client(self._location)
            replies = list(
                client.do_action(flight.Action(name, pa.py_buffer(body)), options=call_options())
            )
            return replies[0].body.to_pybytes()

        def _drop() -> None:
            _drop_pooled_client(self._location)

        def _reacquire() -> None:
            if self._reacquire is not None:
                try:
                    self._location = self._reacquire()
                except (ValueError, OSError, RuntimeError):  # none is running now
                    pass

        return with_retry(_do_action, on_drop=_drop, on_reacquire=_reacquire, label=self._label)

    def reset(self) -> None:
        """Drop the pooled client for this location so the next query reconnects."""
        _drop_pooled_client(self._location)

    def close(self) -> None:
        """No-op on the pooled client.

        The pooled ``FlightClient`` is shared across every
        ``FlightQueryClient`` instance targeting the same
        location. Closing here would invalidate everyone else's
        next query and reintroduce the per-call thread churn that
        made ``testerkit serve`` abort. The pool is released only at
        process exit (via gRPC's shutdown path) or on a transient
        gRPC error (via :func:`_drop_pooled_client`).
        """
        return
