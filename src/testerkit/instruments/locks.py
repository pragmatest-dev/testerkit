"""Per-resource file locking for instrument coordination.

Uses OS-level file locks (via ``filelock``) so that locks auto-release on
process death (including SIGKILL). Lock files live under ``TESTERKIT_HOME/locks/``
which is machine-global — different projects on the same machine share the
same lock namespace because they share physical instruments.

Limitation: ``filelock`` uses ``fcntl.flock()`` on Linux/macOS, which only
works on a single machine. Cross-machine coordination is future work.
"""

from __future__ import annotations

import os
import re
import signal
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from types import FrameType
from typing import Any
from uuid import UUID

import platformdirs
from filelock import BaseFileLock, FileLock, Timeout
from pydantic import AliasChoices, BaseModel, Field

from testerkit.execution.step_timeout import held_step_timeout
from testerkit.signals import STOP_SIGNALS


def _testerkit_home() -> Path:
    return Path(os.environ.get("TESTERKIT_HOME", platformdirs.user_data_dir("testerkit")))


LOCK_DIR_NAME = "locks"


def _lock_dir() -> Path:
    d = _testerkit_home() / LOCK_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sanitize_resource(resource: str) -> str:
    """Turn a resource address into a safe filename component."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", resource.replace("::", "__").replace("/", "_"))


class ResourceMeta(BaseModel):
    """Metadata written into lock files for diagnostics."""

    pid: int
    session_id: UUID
    # Old notes wrote ``station_id``: read for one release.
    station_definition: str = Field(
        validation_alias=AliasChoices("station_definition", "station_id")
    )
    role: str
    acquired_at: datetime
    site: str = ""
    run_id: str = ""  # the holder's run; empty for a script
    connection: str = ""
    channel: str = ""
    # The lock key (``<resource_name>#ch#<n>``, ``#gate``, ``#all``). Old notes wrote
    # ``resource``: read for one release.
    key: str = Field(default="", validation_alias=AliasChoices("key", "resource"))


class ResourceInUse(Exception):
    """Raised when a resource is locked by another process."""

    def __init__(self, key: str, holder: ResourceMeta | None = None) -> None:
        self.key = key
        self.holder = holder
        if holder:
            site = f"site={holder.site!r}, " if holder.site else ""
            msg = (
                f"Resource {key!r} in use by PID {holder.pid} "
                f"(station_definition={holder.station_definition!r}, {site}role={holder.role!r}, "
                f"since {holder.acquired_at.isoformat()})"
            )
        else:
            msg = f"Resource {key!r} is in use by another process"
        super().__init__(msg)


class ReservationError(Exception):
    """Raised when a reservation cannot be taken for a reason other than the resource being
    in use: the instrument server's reply was an error, the server went away, or the lock
    library refused the acquisition (a deadlock inside one process)."""


def _turn_path(key: str) -> Path:
    """The turn lock of *key*: whoever waits for the key holds it, so nobody overtakes."""
    return _lock_dir() / f"{_sanitize_resource(key)}.turn.lock"


def _deliver(stops: list[tuple[int, Any, FrameType | None]]) -> None:
    """Hand each held stop to the handler it was for, once; one that raises drops no other."""
    if not stops:
        return
    signum, handler, frame = stops[0]
    try:
        if handler == signal.SIG_DFL:
            signal.raise_signal(signum)
        else:
            handler(signum, frame)
    finally:
        _deliver(stops[1:])


@contextmanager
def _stops_held() -> Iterator[dict[int, FrameType | None] | None]:
    """Hold the stop signals back for the block; yields the ones that came in so far.

    Their Python handlers are swapped, not the signal mask: with a second thread in the process
    a masked signal reaches that thread and its handler still runs on the main one. Off the main
    thread no handler runs, so there is nothing to hold: yields ``None``. An ignored signal, or
    one whose handler Python did not install, is left alone.
    """
    if threading.current_thread() is not threading.main_thread():
        yield None
        return
    held: dict[int, FrameType | None] = {}
    previous: dict[int, Any] = {}
    holding = True

    def hold(signum: int, frame: FrameType | None) -> None:
        if holding:
            held.setdefault(signum, frame)
        else:  # an interrupted restore left this handler in place
            _deliver([(signum, previous[signum], frame)])

    try:
        for signum in STOP_SIGNALS:
            handler = signal.getsignal(signum)
            if callable(handler) or handler == signal.SIG_DFL:
                previous[signum] = handler
                signal.signal(signum, hold)
        yield held
    finally:
        try:
            holding = False
            _restore(list(previous.items()))
        finally:  # a stop that lands during the restore may raise: the held ones still go
            _deliver([(signum, previous[signum], frame) for signum, frame in held.items()])


def _restore(handlers: list[tuple[int, Any]]) -> None:
    """Put each signal's handler back; a stop that raises meanwhile leaves none behind."""
    if not handlers:
        return
    signum, handler = handlers[0]
    try:
        signal.signal(signum, handler)
    except BaseException:  # ``signal.signal`` ran a pending handler before it swapped
        signal.signal(signum, handler)
        raise
    finally:
        _restore(handlers[1:])


def _take(lock: BaseFileLock, timeout: float, record: Callable[[], None] | None = None) -> None:
    """Acquire *lock* and *record* it as one step that no interruption can split.

    ``filelock`` strands a lock it is interrupted in, so a stop and a step timeout are held for
    the whole call. One that comes while the lock is busy ends the call, with nothing taken,
    and is delivered at once; if a stop's handler does not raise (a sequence holding it for its
    cleanup steps), the wait goes on.

    Raises:
        Timeout: The lock stayed busy for *timeout* seconds (``-1`` waits without limit).
    """
    deadline = time.monotonic() + timeout
    while True:
        left = timeout if timeout < 0 else max(deadline - time.monotonic(), 0)
        # The stops are inside: one that interrupts ends the clock, which then raises nothing.
        with held_step_timeout() as overdue, _stops_held() as stops:

            def interrupted() -> bool:
                return bool(stops) or (overdue is not None and overdue())

            try:
                lock.acquire(
                    timeout=left,
                    cancel_check=None if stops is None and overdue is None else interrupted,
                )
            except Timeout:
                if not interrupted():
                    raise
            else:
                if record is not None:
                    record()
                return


_registry: dict[tuple[str, int, UUID], tuple[int, BaseFileLock]] = {}
_lock_to_key: dict[int, tuple[str, int, UUID]] = {}
_registry_lock = threading.Lock()


def _holder_key(key: str, meta: ResourceMeta) -> tuple[str, int, UUID]:
    """Who holds *key*: a process and session, not a role. Two roles that name one resource
    share its reservation rather than contend for it."""
    return (key, meta.pid, meta.session_id)


def acquire_resource(key: str, meta: ResourceMeta, timeout: float = 0) -> BaseFileLock:
    """Acquire a file lock for a lock key (a resource, one of its channels, its gate).

    Re-entrant for the same holder: if ``(pid, session_id)`` already
    holds *key* (under any role: two roles on one resource share it), the
    acquisition increments a refcount and returns immediately without
    contending — enabling nested steps where a
    class-container step holds the lease while a method step re-acquires the
    same instrument.  N acquires from the same holder require N calls to
    :func:`release_resource`; the underlying ``fcntl.flock`` is released only
    when the refcount reaches zero.

    A *different* holder contends normally: ``timeout=0`` raises
    :exc:`ResourceInUse` immediately; ``timeout>0`` waits up to that many
    seconds; ``timeout=-1`` blocks indefinitely until the current holder
    releases (an interrupt, such as the operator's Stop, ends the wait).
    Dead-holder recovery on the ``timeout=-1`` path requires no
    heartbeat watchdog because ``fcntl.flock`` auto-releases on process death
    (including SIGKILL) — the file-lock substrate handles it at the OS level.
    The server-path heartbeat/timeout split is a separate concern addressed in
    a later phase.

    Args:
        key: Lock key: a resource address (e.g. ``GPIB::16::INSTR``) or a
            channel, gate or whole-switch key built from one.
        meta: Metadata about the acquirer (written into lock file).
        timeout: Seconds to wait for a live holder.  ``0`` = fail immediately;
            positive = bounded wait; ``-1`` = wait forever.

    Returns:
        The held ``FileLock`` — caller must keep a reference and pass it to
        :func:`release_resource`.

    Raises:
        ResourceInUse: If the lock is held by a different holder and
            ``timeout`` expires before it is released.
        ReservationError: If the lock library refuses the acquisition (a deadlock inside
            one process).
    """
    holder_key = _holder_key(key, meta)

    with _registry_lock:
        if holder_key in _registry:
            refcount, existing_lock = _registry[holder_key]
            _registry[holder_key] = (refcount + 1, existing_lock)
            return existing_lock

    lock_path = _lock_dir() / f"{_sanitize_resource(key)}.lock"
    lock = FileLock(lock_path, thread_local=False)  # a server may take it over
    turn = FileLock(_turn_path(key))
    deadline = time.monotonic() + timeout

    def record() -> None:
        _write_holder(key, meta)
        with _registry_lock:
            _lock_to_key[id(lock)] = holder_key
            _registry[holder_key] = (1, lock)

    try:
        try:
            _take(turn, timeout)
            left = timeout if timeout < 0 else max(deadline - time.monotonic(), 0)
            _take(lock, left, record)
            turn.release()
        except BaseException:  # a Ctrl-C may land between any two of these
            _abandon(holder_key, lock, turn)
            raise
    except Timeout:
        holder = lock_holder(key)
        raise ResourceInUse(key, holder) from None
    except RuntimeError as exc:
        raise ReservationError(f"cannot lock {key!r}: {exc}") from exc

    return lock


def _abandon(holder_key: tuple[str, int, UUID], lock: BaseFileLock, turn: BaseFileLock) -> None:
    """Undo an acquisition that did not finish: nothing stays locked, recorded or noted.

    ``force=True``: an interrupt inside ``filelock`` can leave its counter at zero with the
    file still locked, which a plain release leaves locked.
    """
    turn.release(force=True)
    with _registry_lock:
        _registry.pop(holder_key, None)
        _lock_to_key.pop(id(lock), None)
    if lock.is_locked:
        key, pid, session_id = holder_key
        note = lock_holder(key)
        # A dead holder's note stays: it says what to recover.
        if note is not None and (note.pid, note.session_id) == (pid, session_id):
            clear_holder(key)
    lock.release(force=True)


# The run each session of this process has open, for the holder notes.
_session_runs: dict[UUID, str] = {}


def note_run(session_id: UUID, run_id: UUID | None) -> None:
    """From here on the holder notes of *session_id* in this process name the run, also those
    of the locks it took before the run had its id. ``None``: its run has no id yet, and an
    earlier run's is forgotten."""
    with _registry_lock:
        if run_id is None:
            _session_runs.pop(session_id, None)
            return
        _session_runs[session_id] = str(run_id)
        for key, pid, session in _registry:
            if session != session_id:
                continue
            note = lock_holder(key)
            if note is not None and (note.pid, note.session_id) == (pid, session):
                with suppress(OSError):
                    named = note.model_copy(update={"run_id": str(run_id)})
                    _holder_path(key).write_text(named.model_dump_json())


def _write_holder(key: str, meta: ResourceMeta) -> None:
    """Write the holder note of *key*: since when the holder has it, not since it began waiting."""
    run_id = meta.run_id
    if not run_id and meta.pid == os.getpid():  # not a note written for a server's client
        run_id = _session_runs.get(meta.session_id, "")
    try:
        granted = meta.model_copy(
            update={"key": key, "acquired_at": datetime.now(UTC), "run_id": run_id}
        )
        _holder_path(key).write_text(granted.model_dump_json())
    except OSError:
        pass


class ServedKeys:
    """The lock files an instrument server holds for its clients.

    A client of a served instrument never takes a lock file itself: the server takes the
    machine's lock file for it, so a separate process that uses the same resource through
    lock files waits for the client, and the server waits for that process. Each key is held by
    the server, not by one thread (a grant and its release run on different handler threads),
    and not through the per-process registry (every site shares one session id, and the server
    has already decided who holds what). The holder note names the client, not the server.
    A key is freed by :meth:`drop`, by :meth:`drop_all` when the server stops, or by the
    operating system when the server's process dies.
    """

    def __init__(self) -> None:
        self._held: dict[str, BaseFileLock] = {}
        self._mutex = threading.Lock()
        self._turns: dict[str, BaseFileLock] = {}  # keys a client of this server waits for

    def take(self, key: str, meta: ResourceMeta, timeout: float = 0) -> None:
        """Take *key* for the client *meta* names; a key the server already holds is kept.

        Raises:
            ResourceInUse: Another process holds the key and *timeout* ran out.
        """
        with self._mutex:
            if key in self._held:
                return
        lock = FileLock(_lock_dir() / f"{_sanitize_resource(key)}.lock", thread_local=False)

        def record() -> None:
            _write_holder(key, meta)
            with self._mutex:
                self._held[key] = lock

        try:
            _take(lock, timeout, record)
        except Timeout:
            raise ResourceInUse(key, lock_holder(key)) from None

    def adopt(self, key: str, lock: BaseFileLock) -> None:
        """Go on holding *key* with the lock this process already has, so it is never free."""
        with self._mutex:
            self._held[key] = lock

    def forget(self, key: str) -> None:
        """Undo :meth:`adopt`: whoever lent the lock still has it."""
        with self._mutex:
            self._held.pop(key, None)

    def take_in_turn(self, key: str, meta: ResourceMeta) -> None:
        """One attempt at *key*, in turn. Refused, the turn is kept: no other process can take
        the key before this server does, until :meth:`give_up_turn`."""
        if key not in self._turns:
            turn = FileLock(_turn_path(key), thread_local=False)
            try:
                _take(turn, 0, lambda: self._turns.update({key: turn}))
            except Timeout:
                raise ResourceInUse(key, lock_holder(key)) from None
        self.take(key, meta, timeout=0)
        self.give_up_turn(key)

    def give_up_turn(self, key: str) -> None:
        """Nobody here waits for *key* any more."""
        turn = self._turns.pop(key, None)
        if turn is not None:
            turn.release()

    def holds(self, key: str) -> bool:
        """True when the server holds *key*."""
        with self._mutex:
            return key in self._held

    def keys(self) -> set[str]:
        """Every key the server holds."""
        with self._mutex:
            return set(self._held)

    def drop(self, key: str, *, keep_holder: bool = False) -> None:
        """Free *key* and erase its holder note; ``keep_holder`` keeps the note (see
        :func:`release_resource`). A key the server does not hold is left alone."""
        with self._mutex:
            lock = self._held.pop(key, None)
        if lock is None:
            return
        if not keep_holder:
            clear_holder(key)
        lock.release()


def disown(lock: BaseFileLock) -> None:
    """The registry forgets *lock*, still locked: an instrument server goes on holding it."""
    with _registry_lock:
        key = _lock_to_key.pop(id(lock), None)
        if key is not None:
            del _registry[key]


def release_resource(resource: str, lock: BaseFileLock, *, keep_holder: bool = False) -> None:
    """Release a resource lock.

    Decrements the re-entrancy refcount for the holder associated with *lock*.
    The underlying ``fcntl.flock`` is released only when the refcount reaches
    zero, that is, after as many :func:`release_resource` calls as there were
    :func:`acquire_resource` calls from the same holder.

    A final release deletes the holder note; ``keep_holder=True`` keeps it
    for a channel whose relay may still be closed, so the next acquirer opens it first.
    """
    should_release = False
    dropped_entry = False
    with _registry_lock:
        key = _lock_to_key.get(id(lock))
        if key is not None and key[0] == resource:
            refcount, _ = _registry[key]
            if refcount > 1:
                _registry[key] = (refcount - 1, lock)
            else:
                del _registry[key]
                del _lock_to_key[id(lock)]
                should_release = True
                dropped_entry = True
        else:
            should_release = True

    if should_release:
        # Only the release that dropped the entry owned the note; a stray release of an
        # unknown lock must not delete the note of whoever holds the resource now.
        if dropped_entry and not keep_holder:
            clear_holder(resource)
        lock.release()


def _holder_path(resource: str) -> Path:
    """Where the holder details of *resource* live.

    Beside the lock file, not in it: ``filelock`` truncates the lock file each
    time anyone tries to take it, which would erase the holder's details.
    """
    return _lock_dir() / f"{_sanitize_resource(resource)}.holder"


def describe_holder(meta: ResourceMeta) -> str:
    """``pid 4812 (station bench_07, site left, connection 'rail_5v0', since 14:02:11Z)``."""
    since = meta.acquired_at.astimezone(UTC).strftime("%H:%M:%SZ")
    facts = [
        f"station {meta.station_definition}" if meta.station_definition else "",
        f"site {meta.site}" if meta.site else "",
        f"run {meta.run_id}" if meta.run_id else "",
        f"connection '{meta.connection}'" if meta.connection else "",
        f"since {since}",
    ]
    return f"pid {meta.pid} ({', '.join(fact for fact in facts if fact)})"


def note_file(key: str) -> Path:
    """The file that holds the holder details of lock *key*."""
    return _holder_path(key)


def lock_holder(key: str) -> ResourceMeta | None:
    """Read the holder details of lock *key*. Returns None if absent or unreadable."""
    try:
        text = _holder_path(key).read_text().strip()
        if text:
            return ResourceMeta.model_validate_json(text)
    except (OSError, ValueError):
        pass
    return None


def clear_holder(resource: str) -> None:
    """Erase the holder details of *resource*.

    Call while holding the lock, just before releasing it, so a free key with
    details left behind can only mean its holder died (an orphan).
    """
    _holder_path(resource).unlink(missing_ok=True)


def _keys_under(prefix: str) -> list[tuple[Path, ResourceMeta]]:
    """The lock file and holder details of every key under *prefix* that has details."""
    found: list[tuple[Path, ResourceMeta]] = []
    for details in sorted(_lock_dir().glob(f"{_sanitize_resource(prefix)}*.holder")):
        try:
            meta = ResourceMeta.model_validate_json(details.read_text())
        except (OSError, ValueError):
            continue
        if meta.key.startswith(prefix):
            found.append((details.with_suffix(".lock"), meta))
    return found


def _is_held(path: Path) -> bool:
    """True when some process holds the lock file (a non-blocking probe)."""
    probe = FileLock(path)
    try:
        probe.acquire(timeout=0)
    except Timeout:
        return True
    probe.release()
    return False


def owned_keys(prefix: str) -> list[ResourceMeta]:
    """Holder details of every key under *prefix* that is held right now."""
    return [meta for path, meta in _keys_under(prefix) if _is_held(path)]


def orphaned_keys(prefix: str) -> list[ResourceMeta]:
    """Holder details of every key under *prefix* that is free but still has details.

    Only a holder that died without :func:`clear_holder` leaves one behind.
    """
    return [meta for path, meta in _keys_under(prefix) if not _is_held(path)]
