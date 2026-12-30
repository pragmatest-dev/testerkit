"""A query during an index build gives everything or an error, never a part (Y335).

A service that builds an index counts the files it has read (:class:`IndexBuild`). Its clients
ask for that count before they query, and wait (:func:`wait_until_built`). How they wait, and
when they give up, is the :class:`WaitPolicy` of the caller: Python code, a command, the HTTP
API and the MCP tools, or a screen, which doesn't wait.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import pyarrow as pa
from pyarrow import flight

from testerkit.config_errors import show_warning

#: The ``do_action`` with which a client asks a service how far its index is built.
INDEX_STATUS_ACTION = "index_status"

_POLL_SECONDS = 0.25


class IndexStatus(NamedTuple):
    """How far an index is built. ``files_total`` is ``None`` while the files are listed."""

    built: bool
    files_read: int = 0
    files_total: int | None = None

    def counts(self) -> str:
        if self.files_total is None:
            return "the files are being listed"
        return f"{self.files_read} of {self.files_total} files read"


class IndexNotReadyError(RuntimeError):
    """An index is still being built, and the wait for it ended without a result.

    Attributes:
        store: ``runs``, ``events``, ``channels`` or ``files``.
        files_read: The files the index has read.
        files_total: The files it has to read; ``None`` while they are being listed.
    """

    def __init__(self, store: str, status: IndexStatus) -> None:
        self.store = store
        self.files_read = status.files_read
        self.files_total = status.files_total
        super().__init__(
            f"The {store} index is not ready: {status.counts()}. The data is not affected. "
            f"Try again later; if the count does not move, run `testerkit service stop {store}`: "
            "the service starts again by itself and goes on building."
        )


class IndexBuild:
    """The progress of one service's index build, as the service counts it."""

    def __init__(self, *, built: bool) -> None:
        self._status = IndexStatus(built)
        self._lock = threading.Lock()

    @property
    def status(self) -> IndexStatus:
        return self._status

    def listed(self, *, total: int, already_read: int = 0) -> None:
        """The build has listed its files. Ignored once built: later scans only catch up."""
        with self._lock:
            if not self._status.built:
                self._status = IndexStatus(False, already_read, total)

    def advance(self, files: int) -> None:
        with self._lock:
            if not self._status.built:
                read = self._status.files_read + files
                self._status = self._status._replace(files_read=read)

    def done(self) -> None:
        with self._lock:
            self._status = self._status._replace(built=True)

    def action(self, _body: bytes) -> bytes:
        """The handler of :data:`INDEX_STATUS_ACTION`."""
        return json.dumps(self._status._asdict()).encode()


def read_status(client: flight.FlightClient) -> IndexStatus:
    """What the service behind *client* says of its index. A service without the question
    builds no index of its own, such as a server that samples are sent to."""
    # Lazy: the query client imports this module.
    from testerkit.data._flight_query import call_options

    try:
        replies = list(
            client.do_action(
                flight.Action(INDEX_STATUS_ACTION, pa.py_buffer(b"")), options=call_options()
            )
        )
    except flight.FlightServerError as exc:
        if INDEX_STATUS_ACTION in str(exc):
            return IndexStatus(True)
        raise
    return IndexStatus(**json.loads(replies[0].body.to_pybytes()))


@dataclass(frozen=True)
class WaitPolicy:
    """How a caller waits for an index.

    ``stall_seconds`` ends a wait in which no further file was read, ``limit_seconds`` the
    whole wait. ``waits`` is ``False`` for a screen, which shows what has been read.
    """

    waits: bool = True
    stall_seconds: float | None = None
    limit_seconds: float | None = None
    report: Callable[[str], Callable[[IndexStatus, float], None]] | None = None


def _warn_once(store: str) -> Callable[[IndexStatus, float], None]:
    said = False

    def report(status: IndexStatus, _seconds: float) -> None:
        nonlocal said
        if not said and not status.built:
            said = True
            show_warning(f"Waiting for the {store} index to be built: {status.counts()}.")

    return report


def _error_line(store: str) -> Callable[[IndexStatus, float], None]:
    """One line on the error output, rewritten in a terminal and repeated now and then
    elsewhere."""
    shown_at: float | None = None

    def report(status: IndexStatus, seconds: float) -> None:
        nonlocal shown_at
        live = sys.stderr.isatty()
        if not (live or status.built or shown_at is None or seconds - shown_at >= 10):
            return
        shown_at = seconds
        counts = "all files read" if status.built else status.counts()
        line = f"Building the {store} index: {counts}, {seconds:.0f} s"
        end = "\n" if status.built or not live else ""
        sys.stderr.write(("\r" if live else "") + line + end)
        sys.stderr.flush()

    return report


PYTHON = WaitPolicy(stall_seconds=60, report=_warn_once)
COMMAND = WaitPolicy(stall_seconds=60, report=_error_line)
#: The HTTP API and the MCP tools: their callers have time limits of their own.
SERVER = WaitPolicy(limit_seconds=10)
SCREEN = WaitPolicy(waits=False)

_default = PYTHON
_policy: ContextVar[WaitPolicy | None] = ContextVar("index_wait_policy", default=None)


def current_policy() -> WaitPolicy:
    return _policy.get() or _default


def set_policy(policy: WaitPolicy | None) -> None:
    """Set the policy of this context, such as of one request."""
    _policy.set(policy)


@contextmanager
def using(policy: WaitPolicy | None) -> Iterator[None]:
    """Within, callers of this context wait as *policy* says."""
    token = _policy.set(policy)
    try:
        yield
    finally:
        _policy.reset(token)


def set_default_policy(policy: WaitPolicy) -> None:
    """How every caller of this process waits that says nothing else."""
    global _default
    _default = policy


@contextmanager
def screens() -> Iterator[None]:
    """Within, this process serves screens: nothing waits unless it says so."""
    previous = _default
    set_default_policy(SCREEN)
    try:
        with using(None):
            yield
    finally:
        set_default_policy(previous)


def wait_until_built(status: Callable[[], IndexStatus], store: str) -> bool:
    """Wait, as the caller's policy says, until the index of *store* is built.

    Returns ``False`` without waiting for a screen, and when the service cannot be asked: the
    query that follows says so.

    Raises:
        IndexNotReadyError: The wait ended first, or the service stopped during it.
    """
    policy = current_policy()
    if not policy.waits:
        return False
    try:
        now = status()
    except (flight.FlightError, OSError):
        return False
    if now.built:
        return True
    report = policy.report(store) if policy.report else None
    started = moved = time.monotonic()
    while not now.built:
        seconds = time.monotonic() - started
        if report:
            report(now, seconds)
        if (policy.limit_seconds is not None and seconds >= policy.limit_seconds) or (
            policy.stall_seconds is not None and time.monotonic() - moved >= policy.stall_seconds
        ):
            raise IndexNotReadyError(store, now)
        time.sleep(_POLL_SECONDS)
        try:
            new = status()
        except flight.FlightTimedOutError:
            continue  # a busy service: the stall limit still counts
        except (flight.FlightError, OSError) as exc:
            raise IndexNotReadyError(store, now) from exc
        if new.files_read > now.files_read or new.files_total != now.files_total:
            moved = time.monotonic()
        now = new
    if report:
        report(now, time.monotonic() - started)
    return True


def indexes_being_built(data_dir: Path) -> dict[str, IndexStatus]:
    """The index of each running service of *data_dir* that is not built yet. Starts nothing."""
    from testerkit.data._flight_query import _get_pooled_client
    from testerkit.data._services import service_managers

    found: dict[str, IndexStatus] = {}
    for store, manager in service_managers().items():
        folder = data_dir / store
        if not folder.is_dir():
            continue
        service = manager(folder)
        location = service.read_state().get("location")
        if not location or service.running() is None:
            continue
        try:
            status = read_status(_get_pooled_client(location))
        except (flight.FlightError, OSError):
            continue
        if not status.built:
            found[store] = status
    return found
