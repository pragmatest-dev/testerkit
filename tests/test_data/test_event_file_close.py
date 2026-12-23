"""A process keeps a session's event file open only while it runs that session."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from testerkit.data.event_store import EventStore
from testerkit.data.events import SessionEnded
from testerkit.replication import read_segments


def _open_event_files(store: EventStore) -> int:
    """Event files this process has open for writing."""
    count = 0
    for fd in Path("/proc/self/fd").iterdir():
        try:
            target = os.readlink(fd)
            flags = Path(f"/proc/self/fdinfo/{fd.name}").read_text().split("flags:")[1]
        except OSError:  # closed while listing (the fd that lists the folder)
            continue
        if target.startswith(str(store._events_dir)) and target.endswith(".arrow"):
            count += int(flags.split()[0], 8) & os.O_ACCMODE != os.O_RDONLY
    return count


def _end(store: EventStore, session_id: UUID, reason: str) -> None:
    # ``derived``, as the reaper's: the daemon rejects a producer's event after a SessionEnded.
    store.emit(SessionEnded(session_id=session_id, reason=reason, derived=True))


def _copy_session_files(store: EventStore, session_id: UUID, into: Path) -> Path:
    """This session's event files alone, for the forwarder's reader: the shared events
    folder holds every other test's files."""
    for source in store._events_dir.glob(f"*/{session_id}-*.arrow"):
        (into / source.parent.name).mkdir(parents=True, exist_ok=True)
        shutil.copy(source, into / source.parent.name / source.name)
    return into


@pytest.mark.skipif(sys.platform != "linux", reason="counts open files through /proc")
def test_emitting_into_other_sessions_keeps_no_file_open() -> None:
    with EventStore() as store:
        before = _open_event_files(store)
        sessions = [uuid4() for _ in range(20)]
        for sid in sessions:
            _end(store, sid, "normal")
        store.flush()  # a buffered event has no file yet
        assert _open_event_files(store) == before
        assert [len(store.events(session_id=sid)) for sid in sessions] == [1] * 20


@pytest.mark.skipif(sys.platform != "linux", reason="counts open files through /proc")
def test_later_writes_keep_earlier_rows_in_forwarder_order(tmp_path: Path) -> None:
    """Each write is a new file of one writer: nothing is overwritten, offsets continue."""
    reasons = ["first", "second", "third"]
    with EventStore() as store:
        before = _open_event_files(store)
        sid = uuid4()
        cursor: dict[str, int] = {}
        forwarded: list[tuple[str, int]] = []
        for reason in reasons:
            _end(store, sid, reason)
            store.flush()
            assert _open_event_files(store) == before
            table = read_segments(_copy_session_files(store, sid, tmp_path), cursor=cursor)
            assert table is not None
            for row in table.to_pylist():
                forwarded.append((row["writer_key"], row["event_offset"]))
                cursor[row["writer_key"]] = row["event_offset"]

        assert [offset for _, offset in forwarded] == [0, 1, 2]
        assert len({key for key, _ in forwarded}) == 1
        on_disk = read_segments(tmp_path)
        assert on_disk is not None
        assert on_disk.num_rows == 3
        assert [e["reason"] for e in store.events(session_id=sid)] == reasons


@pytest.mark.skipif(sys.platform != "linux", reason="counts open files through /proc")
def test_the_session_a_store_runs_keeps_its_one_file_open() -> None:
    with EventStore() as store:
        before = _open_event_files(store)
        sid = uuid4()
        log = store.get_event_log(sid)
        _end(store, sid, "first")
        store.flush()
        _end(store, sid, "second")
        store.flush()
        assert _open_event_files(store) == before + 1
        assert len(list(store._events_dir.glob(f"*/{sid}-*.arrow"))) == 1
        log.close()
        assert _open_event_files(store) == before
