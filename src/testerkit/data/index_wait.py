"""A query during an index build gives everything or an error, never a part (Y335).

A service that builds an index counts the files it has read (:class:`IndexBuild`). Its clients
ask for that count before they query, and wait (:func:`wait_until_built`). How they wait, and
when they give up, is the :class:`WaitPolicy` of the caller: Python code, a command, the HTTP
API and the MCP tools, or a screen, which doesn't wait.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple, TypeVar

import pyarrow as pa
from pyarrow import flight

from testerkit.config_errors import show_warning

#: The ``do_action`` with which a client asks a service how far its index is built.
INDEX_STATUS_ACTION = "index_status"

_POLL_SECONDS = 0.25

logger = logging.getLogger(__name__)

_File = TypeVar("_File")
#: Told the status, the seconds waited, and whether the wait ends without the index.
_Report = Callable[..., None]


class IndexStatus(NamedTuple):
    """How far an index is built. ``files_total`` is ``None`` while the files are listed.

    ``files_looked`` counts every step of the present attempt over a file or folder, so that a
    slow one shows that it goes on; ``files_found`` counts each file once, as it is listed.
    ``error`` is what the service last met. ``unreadable`` names the files the system did not
    let it read, which it goes past and tries again; it stays when the index is built.
    """

    built: bool
    files_read: int = 0
    files_total: int | None = None
    files_looked: int = 0
    error: str = ""
    files_found: int = 0
    unreadable: str = ""

    def unreadable_advice(self) -> str:
        """What to tell about the files in ``unreadable``; empty without any."""
        if not self.unreadable:
            return ""
        return (
            f" The system cannot read {self.unreadable}. Fix what stops it, such as the file's "
            "permissions, and the file is read."
        )

    def counts(self) -> str:
        if self.files_total is None:
            found = f", {self.files_found} found so far" if self.files_found else ""
            return f"the files are being listed{found}"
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
        met = f" The service met this error: {status.error}." if status.error else ""
        advice = status.unreadable_advice() or (
            f" Try again later; if the count does not move, run `testerkit service stop {store}`: "
            "the service starts again by itself and goes on building."
        )
        super().__init__(
            f"The {store} index is not ready: {status.counts()}.{met} The data is not affected."
            f"{advice}"
        )


class IndexBuild:
    """The progress of one service's index build, as the service counts it."""

    def __init__(self, *, built: bool = False) -> None:
        self._status = IndexStatus(built)
        self._lock = threading.Lock()

    @property
    def status(self) -> IndexStatus:
        return self._status

    def opened(self, *, with_index: bool) -> None:
        """The service opened its index. One that was built before counts as built while the
        service reads what is new. To make such a catch-up waited for too, do nothing here."""
        if with_index:
            self.done()

    def started(self) -> None:
        """An attempt to read the files begins."""
        with self._lock:
            if not self._status.built:
                self._status = self._status._replace(files_looked=0, files_found=0)

    def look(self, files: int = 1) -> None:
        with self._lock:
            if not self._status.built:
                looked = self._status.files_looked + files
                self._status = self._status._replace(files_looked=looked)

    def looking(self, files: Iterable[_File]) -> Iterator[_File]:
        """*files*, each counted as it is taken."""
        for file in files:
            self.look()
            yield file

    def found(self, files: int = 1) -> None:
        with self._lock:
            if not self._status.built:
                found = self._status.files_found + files
                self._status = self._status._replace(files_found=found)

    def finding(self, files: Iterable[_File]) -> Iterator[_File]:
        """*files* as they are listed, each counted once."""
        for file in self.looking(files):
            self.found()
            yield file

    def failed(self, cause: str) -> None:
        with self._lock:
            self._status = self._status._replace(error=cause)

    def cannot_read(self, files: str) -> None:
        """The files the system did not let a scan read; empty when it read them all."""
        with self._lock:
            self._status = self._status._replace(unreadable=files)

    def listed(self, *, total: int, already_read: int = 0) -> None:
        """The build has listed its files. Ignored once built: later scans only catch up."""
        with self._lock:
            if not self._status.built:
                self._status = self._status._replace(files_read=already_read, files_total=total)

    def advance(self, files: int) -> None:
        with self._lock:
            if not self._status.built:
                read = self._status.files_read + files
                self._status = self._status._replace(files_read=read)

    def done(self) -> None:
        with self._lock:
            self._status = self._status._replace(built=True, error="")

    def action(self, _body: bytes) -> bytes:
        """The handler of :data:`INDEX_STATUS_ACTION`."""
        return json.dumps(self._status._asdict()).encode()


def build_until_done(
    scan: Callable[[], object], build: IndexBuild, store: str, *, retry_seconds: float = 5.0
) -> None:
    """Run *scan* until it ends without an error. What it meets is logged, and told to whoever
    waits; a file that can't be read is left out by the scan itself."""
    while True:
        build.started()
        try:
            scan()
            return
        except Exception as exc:  # noqa: BLE001 - a thread that ends leaves every query waiting
            build.failed(str(exc))
            logger.warning("Building the %s index failed, trying again: %s", store, exc)
        time.sleep(retry_seconds)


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
    report: Callable[[str], _Report] | None = None


def _warn_once(store: str) -> _Report:
    said = False

    def report(status: IndexStatus, _seconds: float, _over: bool = False) -> None:
        nonlocal said
        if not said and not status.built:
            said = True
            show_warning(f"Waiting for the {store} index to be built: {status.counts()}.")

    return report


def _error_line(store: str) -> _Report:
    """One line on the error output, rewritten in a terminal and repeated now and then
    elsewhere."""
    shown_at: float | None = None
    width = 0

    def report(status: IndexStatus, seconds: float, over: bool = False) -> None:
        nonlocal shown_at, width
        live = sys.stderr.isatty()
        if over:  # the wait ends without the index: what follows starts on its own line
            if live and width:
                sys.stderr.write("\n")
                sys.stderr.flush()
                width = 0
            return
        if not (live or status.built or shown_at is None or seconds - shown_at >= 10):
            return
        shown_at = seconds
        counts = "all files read" if status.built else status.counts()
        line = f"Building the {store} index: {counts}, {seconds:.0f} s"
        if live:  # cover what a longer line left behind
            line, width = line.ljust(width), len(line)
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

    Returns ``False`` without waiting for a screen.

    Raises:
        IndexNotReadyError: The wait ended first, or the service stopped during it.
        pyarrow.flight.FlightError, OSError: The service can't be asked. It is never taken
            as built.
    """
    policy = current_policy()
    if not policy.waits:
        return False
    started = time.monotonic()
    now = _first_status(status, store, policy)
    if now.built:
        return True
    report = policy.report(store) if policy.report else None
    moved = time.monotonic()
    read, looked, listed = now.files_read, now.files_looked, now.files_total is not None
    try:
        while not now.built:
            seconds = time.monotonic() - started
            if report:
                report(now, seconds)
            if (policy.limit_seconds is not None and seconds >= policy.limit_seconds) or (
                policy.stall_seconds is not None
                and time.monotonic() - moved >= policy.stall_seconds
            ):
                raise IndexNotReadyError(store, now)
            time.sleep(_POLL_SECONDS)
            try:
                now = status()
            except flight.FlightTimedOutError:
                continue  # a busy service: the stall limit still counts
            except (flight.FlightError, OSError) as exc:
                raise IndexNotReadyError(store, now) from exc
            # Against the highest counts seen: a build that starts over is no progress.
            listing_done = not listed and now.files_total is not None
            if now.files_read > read or now.files_looked > looked or listing_done:
                moved = time.monotonic()
            read, looked = max(read, now.files_read), max(looked, now.files_looked)
            listed = listed or now.files_total is not None
    except BaseException:
        if report:
            report(now, time.monotonic() - started, True)
        raise
    if report:
        report(now, time.monotonic() - started)
    return True


def _first_status(status: Callable[[], IndexStatus], store: str, policy: WaitPolicy) -> IndexStatus:
    """A service too busy to answer is asked again, within the caller's limit."""
    started = time.monotonic()
    limit = policy.limit_seconds if policy.limit_seconds is not None else policy.stall_seconds
    while True:
        try:
            return status()
        except flight.FlightTimedOutError as exc:
            if limit is not None and time.monotonic() - started >= limit:
                unknown = IndexStatus(False, error="it did not answer")
                raise IndexNotReadyError(store, unknown) from exc
        time.sleep(_POLL_SECONDS)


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
