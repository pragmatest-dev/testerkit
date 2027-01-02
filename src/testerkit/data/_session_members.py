"""Which processes are running a session: one lock file per member process.

A member (the process that opened the session, and every process attached to run it) holds
``locks/session-<store>-<session>-<member>.lock`` for as long as it lives, in the global
TesterKit home beside the instrument locks: this machine's own disk, because OS locks are
unreliable on the network shares a data folder may be on. ``<store>`` names the data folder
the session is in, ``<member>`` is the machine id and the process uuid. The OS frees the
lock when the process dies, however it dies, so a free lock is a dead member and a reused
pid cannot pass for it. Processes that only write into a session they do not run hold
nothing.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
from pathlib import Path
from uuid import UUID

from filelock import BaseFileLock, FileLock, SoftFileLock, Timeout

from testerkit.data._process import process_uuid
from testerkit.data.data_dir import _global_home, get_or_create_machine_id
from testerkit.instruments.locks import LOCK_DIR_NAME

_UUID_LENGTH = len(str(UUID(int=0)))

logger = logging.getLogger(__name__)
_said_no_lock = False


class _MemberLock(FileLock):  # type: ignore[misc,valid-type]  # FileLock is this OS's class
    def __del__(self) -> None:
        """Left held: ``filelock`` releases, and removes the file, when an object is
        collected, but a member's lock ends with its process."""


_held: dict[Path, BaseFileLock] = {}


def _lock_dir() -> Path:
    return _global_home() / LOCK_DIR_NAME


def _store_prefix(events_dir: Path) -> str:
    """The file name prefix of the sessions in this data folder."""
    data_dir = events_dir.resolve().parent
    return f"session-{hashlib.sha256(str(data_dir).encode()).hexdigest()[:12]}-"


def _lock_path(events_dir: Path, session_id: UUID) -> Path:
    member = f"{get_or_create_machine_id()}-{process_uuid()}"
    return _lock_dir() / f"{_store_prefix(events_dir)}{session_id}-{member}.lock"


def join_session(events_dir: Path, session_id: UUID) -> None:
    """Record this process as running *session_id* until it dies.

    Where no lock can be taken, nothing is recorded and the session is judged by its
    ``lease + grace``: a session never fails to start for it.
    """
    path = _lock_path(events_dir, session_id)
    if path in _held:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = _MemberLock(path, thread_local=False)
        lock.acquire()
    except (OSError, NotImplementedError) as exc:
        _say_no_lock(path, exc)
        # A file left behind would read as a dead member.
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
        return
    if isinstance(lock, SoftFileLock):
        # A filesystem without OS locks: a lock file would outlive its process.
        lock.release()
        return
    _held[path] = lock


def _say_no_lock(path: Path, exc: Exception) -> None:
    """Warn, once per process, that sessions here are judged by their lease."""
    global _said_no_lock
    if not _said_no_lock:
        _said_no_lock = True
        logger.warning(
            "Cannot lock %s (%s); a session is ended after its idle lease and grace instead",
            path,
            exc,
        )


def leave_session(events_dir: Path, session_id: UUID) -> None:
    """Drop this process's lock, once the session's own end is flushed. The member stays on
    record as one no longer running, so the reaper still reads the files before judging."""
    path = _lock_path(events_dir, session_id)
    lock = _held.pop(path, None)
    if lock is not None:
        lock.release()
        path.touch()  # releasing may remove the file


def recorded_members(events_dir: Path) -> dict[str, list[Path]]:
    """The member lock files of this data folder's sessions, by session id."""
    prefix = _store_prefix(events_dir)
    members: dict[str, list[Path]] = {}
    for path in _lock_dir().glob(f"{prefix}*.lock"):
        members.setdefault(path.name[len(prefix) :][:_UUID_LENGTH], []).append(path)
    return members


def _is_held(path: Path) -> bool:
    """Whether the member's process is alive. ``OSError`` when the lock cannot be tried."""
    probe = FileLock(path, thread_local=False)
    try:
        probe.acquire(timeout=0)
    except Timeout:
        return True
    probe.release()
    path.touch()  # releasing may remove the file; the member stays on record
    return False


def any_running(paths: list[Path]) -> bool | None:
    """Whether any of these members is alive; ``None`` when the locks cannot tell."""
    unknown = False
    for path in paths:
        try:
            if _is_held(path):
                return True
        except OSError:
            unknown = True
    return None if unknown or not paths else False


def session_running(events_dir: Path, session_id: str) -> bool | None:
    """Whether a process that runs *session_id* is alive on this machine; ``None`` when no
    lock here can tell."""
    return any_running(recorded_members(events_dir).get(session_id, []))


def forget_members(paths: list[Path]) -> None:
    """Remove the lock files of an ended session's dead members."""
    for path in paths:
        if any_running([path]) is False:
            # One that cannot be removed now is tried again on the next pass.
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
