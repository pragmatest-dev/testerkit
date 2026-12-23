"""A session is ended for its opener only when no process running it is alive.

Members hold a lock file until they die; the reaper judges by those locks, and by
``lease + grace`` only where it has none. No daemon: the reaper's inputs are the index
connection, the lock files and a ``read_files`` callable.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from testerkit.data._session_members import (
    any_running,
    join_session,
    leave_session,
    recorded_members,
)
from testerkit.data._session_reaper import find_to_reap
from tests.test_data.test_session_reaper import _T0, _conn, _ended, _started

_OVERDUE = _T0 + timedelta(days=30)
_SOON = _T0 + timedelta(seconds=1)

# Joins the session in argv[2] and lives until its stdin closes.
_MEMBER = """
import sys
from pathlib import Path
from uuid import UUID
from testerkit.data._session_members import join_session
join_session(Path(sys.argv[1]), UUID(sys.argv[2]))
print("joined", flush=True)
sys.stdin.read()
"""


def _spawn(events_dir: Path, sids: list[UUID]) -> list[subprocess.Popen[str]]:
    """One member process per session id, started together, each holding its lock."""
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", _MEMBER, str(events_dir), str(sid)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        for sid in sids
    ]
    for proc in procs:
        assert proc.stdout is not None and proc.stdout.readline() == "joined\n"
    return procs


def _kill(proc: subprocess.Popen[str]) -> None:
    proc.kill()
    proc.communicate()  # waits, and closes its pipes


@pytest.fixture(scope="module")
def members(tmp_path_factory: pytest.TempPathFactory):
    """Sessions with their members, spawned once for the module: one live, one dead, one
    whose opener is dead while an attached process lives, and one that has ended."""
    events_dir = tmp_path_factory.mktemp("events")
    live, dead, orphaned, ended = uuid4(), uuid4(), uuid4(), uuid4()
    procs = _spawn(events_dir, [live, orphaned, dead, orphaned, ended])
    for proc in procs[2:]:
        _kill(proc)
    yield events_dir, live, dead, orphaned, ended
    for proc in procs[:2]:
        _kill(proc)


def _reap(conn, events_dir: Path, now, read: bool = True) -> list[str]:
    return [sid for sid, _ in find_to_reap(conn, events_dir, now=now, read_files=lambda _: read)]


def _open(*sids: UUID):
    conn = _conn()
    for sid in sids:
        _started(conn, sid)
    return conn


def test_quiet_session_with_a_live_member_is_never_ended(members):
    events_dir, live, _, orphaned, _ = members
    assert _reap(_open(live, orphaned), events_dir, _OVERDUE) == []


def test_dead_members_end_the_session_once_its_files_are_read(members):
    events_dir, _, dead, _, _ = members
    conn = _open(dead)
    assert _reap(conn, events_dir, _OVERDUE, read=False) == []
    # Judged again on the next pass: a probe leaves the member on record. No time rule,
    # and a new process under the dead one's pid holds no lock of its.
    assert _reap(conn, events_dir, _SOON) == [str(dead)]


def test_the_openers_own_end_found_in_its_file_stands(members):
    events_dir, _, dead, _, _ = members
    conn = _open(dead)

    def read(_paths) -> bool:
        _ended(conn, dead, _SOON)
        return True

    assert find_to_reap(conn, events_dir, now=_SOON, read_files=read) == []


def test_session_with_no_member_on_this_host_keeps_the_lease_rule(members):
    events_dir = members[0]
    sid = uuid4()
    conn = _open(sid)
    assert _reap(conn, events_dir, _SOON) == []
    assert _reap(conn, events_dir, _OVERDUE) == [str(sid)]


def test_ended_sessions_dead_members_are_removed(members):
    events_dir, ended = members[0], members[4]
    conn = _open(ended)
    _ended(conn, ended, _SOON)
    assert _reap(conn, events_dir, _SOON) == []
    assert str(ended) not in recorded_members(events_dir)


def test_a_member_holds_until_it_leaves(tmp_path):
    sid = uuid4()
    join_session(tmp_path, sid)
    join_session(tmp_path, sid)
    assert any_running(recorded_members(tmp_path)[str(sid)]) is True
    leave_session(tmp_path, sid)
    assert any_running(recorded_members(tmp_path).get(str(sid), [])) is not True
