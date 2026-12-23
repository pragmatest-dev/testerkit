"""Which processes are running a session: one lock file per member process.

A member (the process that opened the session, and every process attached to run it) holds
``events/_members/{host}/{session_id}.{process_uuid}.lock`` for as long as it lives. The OS
frees the lock when the process dies, however it dies, so a free lock is a dead member and a
reused pid cannot pass for it. Processes that only write into a session they do not run hold
nothing. Locks are only judged on the host that took them.
"""

from __future__ import annotations

import socket
from pathlib import Path
from uuid import UUID

from filelock import BaseFileLock, FileLock, SoftFileLock, Timeout

from testerkit.data._process import process_uuid

_MEMBERS_DIR = "_members"


class _MemberLock(FileLock):  # type: ignore[misc,valid-type]  # FileLock is this OS's class
    def __del__(self) -> None:
        """Left held: ``filelock`` releases, and removes the file, when an object is
        collected, but a member's lock ends with its process."""


_held: dict[Path, BaseFileLock] = {}


def _host_dir(events_dir: Path) -> Path:
    return events_dir / _MEMBERS_DIR / socket.gethostname()


def _lock_path(events_dir: Path, session_id: UUID) -> Path:
    return _host_dir(events_dir) / f"{session_id}.{process_uuid()}.lock"


def join_session(events_dir: Path, session_id: UUID) -> None:
    """Record this process as running *session_id* until it dies."""
    path = _lock_path(events_dir, session_id)
    if path in _held:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = _MemberLock(path, thread_local=False)
    lock.acquire()
    if isinstance(lock, SoftFileLock):
        # A filesystem without OS locks: a lock file would outlive its process.
        lock.release()
        return
    _held[path] = lock


def leave_session(events_dir: Path, session_id: UUID) -> None:
    """Drop this process's lock, once the session's own end is on disk."""
    lock = _held.pop(_lock_path(events_dir, session_id), None)
    if lock is not None:
        lock.release()


def recorded_members(events_dir: Path) -> dict[str, list[Path]]:
    """The member lock files taken on this host, by session id."""
    members: dict[str, list[Path]] = {}
    for path in _host_dir(events_dir).glob("*.lock"):
        members.setdefault(path.name.split(".", 1)[0], []).append(path)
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


def forget_members(paths: list[Path]) -> None:
    """Remove the lock files of an ended session's dead members."""
    for path in paths:
        if any_running([path]) is False:
            path.unlink(missing_ok=True)
