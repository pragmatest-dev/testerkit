"""A session is ended for its opener only when no process running it is alive.

Members hold a lock file until they die; the reaper judges by those locks, and by
``lease + grace`` only where it has none. No daemon and no child process: a live member
is this process's lock, and a dead one is what a dead process leaves, a lock file nobody
holds. The reaper's other inputs are the index connection and ``read_session``.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow as pa
import pytest

from testerkit.data import _session_members
from testerkit.data._session_members import (
    any_running,
    join_session,
    leave_session,
    recorded_members,
)
from testerkit.data._session_reaper import find_to_reap
from testerkit.execution.session_scope import open_session
from tests.test_data.test_session_reaper import _T0, _conn, _ended, _started

_OVERDUE = _T0 + timedelta(days=30)
_SOON = _T0 + timedelta(seconds=1)


@pytest.fixture
def own_home(tmp_path, monkeypatch):
    """A lock folder of the test's own. Not for a test that opens an EventStore: a daemon
    it started would keep this home after the folder is gone."""
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "testerkit_home"))


def _dead_member(events_dir: Path, sid: UUID) -> Path:
    prefix = _session_members._store_prefix(events_dir)
    path = _session_members._lock_dir() / f"{prefix}{sid}-{uuid4()}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    return path


def _reap(conn, events_dir: Path, now, read: bool = True) -> list[str]:
    return [sid for sid, _ in find_to_reap(conn, events_dir, now=now, read_session=lambda _: read)]


def _open(*sids: UUID):
    conn = _conn()
    for sid in sids:
        _started(conn, sid)
    return conn


@pytest.mark.usefixtures("own_home")
def test_quiet_session_with_a_live_member_is_never_ended(tmp_path):
    alone, orphaned = uuid4(), uuid4()  # one live opener; a dead opener and a live attached
    join_session(tmp_path, alone)
    join_session(tmp_path, orphaned)
    _dead_member(tmp_path, orphaned)
    assert _reap(_open(alone, orphaned), tmp_path, _OVERDUE) == []
    leave_session(tmp_path, alone)
    leave_session(tmp_path, orphaned)


@pytest.mark.usefixtures("own_home")
def test_dead_members_end_the_session_once_its_files_are_read(tmp_path):
    dead = uuid4()
    _dead_member(tmp_path, dead)
    conn = _open(dead)
    assert _reap(conn, tmp_path, _OVERDUE, read=False) == []
    # Judged again on the next pass: a probe leaves the member on record. No time rule.
    assert _reap(conn, tmp_path, _SOON) == [str(dead)]


@pytest.mark.usefixtures("own_home")
def test_two_dead_sessions_are_ended_in_one_pass(tmp_path):
    """Reading a session's files registers a table, which an open query refuses."""
    dead = [uuid4(), uuid4()]
    for sid in dead:
        _dead_member(tmp_path, sid)
    conn = _open(*dead)

    def read(_session_id: str) -> bool:
        conn.register("_named_ids", pa.table({"id": ["x"]}))
        conn.unregister("_named_ids")
        return True

    reaped = find_to_reap(conn, tmp_path, now=_SOON, read_session=read)
    assert {sid for sid, _ in reaped} == {str(sid) for sid in dead}


@pytest.mark.usefixtures("own_home")
def test_the_openers_own_end_found_in_its_file_stands(tmp_path):
    sid = uuid4()
    _dead_member(tmp_path, sid)
    conn = _open(sid)

    def read(_session_id: str) -> bool:
        _ended(conn, sid, _SOON)
        return True

    assert find_to_reap(conn, tmp_path, now=_SOON, read_session=read) == []


@pytest.mark.usefixtures("own_home")
def test_session_with_no_member_on_this_machine_keeps_the_lease_rule(tmp_path):
    sid = uuid4()
    conn = _open(sid)
    assert _reap(conn, tmp_path, _SOON) == []
    assert _reap(conn, tmp_path, _OVERDUE) == [str(sid)]


@pytest.mark.usefixtures("own_home")
def test_ended_sessions_dead_members_are_removed(tmp_path):
    sid = uuid4()
    _dead_member(tmp_path, sid)
    conn = _open(sid)
    _ended(conn, sid, _SOON)
    assert _reap(conn, tmp_path, _SOON) == []
    assert recorded_members(tmp_path) == {}


@pytest.mark.usefixtures("own_home")
def test_a_lock_file_that_cannot_be_removed_does_not_stop_reaping(tmp_path, monkeypatch):
    stuck, dead = uuid4(), uuid4()
    held_back = _dead_member(tmp_path, stuck)
    _dead_member(tmp_path, dead)
    conn = _open(stuck, dead)
    _ended(conn, stuck, _SOON)

    def refuse(self, missing_ok=False):
        raise PermissionError(self)

    monkeypatch.setattr(Path, "unlink", refuse)
    assert _reap(conn, tmp_path, _SOON) == [str(dead)]
    assert held_back.exists()


@pytest.mark.usefixtures("own_home")
def test_a_member_is_running_from_join_to_leave_and_stays_on_record(tmp_path):
    sid = uuid4()
    join_session(tmp_path, sid)
    join_session(tmp_path, sid)
    assert any_running(recorded_members(tmp_path)[str(sid)]) is True
    leave_session(tmp_path, sid)
    assert any_running(recorded_members(tmp_path)[str(sid)]) is False


@pytest.mark.usefixtures("own_home")
def test_locks_sit_in_the_homes_lock_folder_and_each_store_lists_its_own(tmp_path):
    sid = uuid4()
    mine, other = tmp_path / "a" / "events", tmp_path / "b" / "events"
    join_session(mine, sid)
    (path,) = recorded_members(mine)[str(sid)]
    assert path.parent == tmp_path / "testerkit_home" / "locks"
    assert recorded_members(other) == {}
    leave_session(mine, sid)


@pytest.mark.usefixtures("own_home")
@pytest.mark.parametrize("error", [OSError, NotImplementedError])
def test_where_no_lock_can_be_taken_nothing_is_recorded(tmp_path, monkeypatch, caplog, error):
    def refuse(self, *args, **kwargs):
        Path(self.lock_file).touch()  # opened before the lock call failed
        raise error("no locks here")

    monkeypatch.setattr(_session_members._MemberLock, "acquire", refuse)
    monkeypatch.setattr(_session_members, "_said_no_lock", False)
    first, second = uuid4(), uuid4()
    join_session(tmp_path, first)
    join_session(tmp_path, second)
    assert recorded_members(tmp_path) == {}
    assert len(caplog.records) == 1
    assert _reap(_open(first), tmp_path, _OVERDUE) == [str(first)]  # the lease rule


@pytest.mark.parametrize("opener", [True, False])
def test_the_lock_is_left_only_after_the_openers_end_is_flushed(opener, monkeypatch):
    sid = uuid4()
    scope = open_session(None, session_id=sid, emit_lifecycle=opener)
    events_dir = scope.event_store.events_dir
    members = recorded_members(events_dir)[str(sid)]
    held_at_flush: list[bool | None] = []
    flush = scope.event_store.flush

    def watched_flush() -> None:
        held_at_flush.append(any_running(members))
        flush()

    monkeypatch.setattr(scope.event_store, "flush", watched_flush)
    scope.emit_ended()
    scope.close_stores()
    assert held_at_flush == ([True] if opener else [])
    assert any_running(members) is (not opener)  # an attached process holds until it dies
    leave_session(events_dir, sid)
    for path in members:
        path.unlink()
