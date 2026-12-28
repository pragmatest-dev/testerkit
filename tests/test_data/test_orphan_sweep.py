"""Replica-aware orphan sweep (GH-64) — the fork-free half.

``_classify_orphan`` is the pure sweep decision, extracted from the daemon's
``daemon_run`` closure so it is importable and unit-testable without a daemon or a
live pool. The :class:`AccumulatorPool` now caches the producer host + uuid and
stamps the inactivity clock from ``occurred_at`` (source time), so the sweep can:

- gate pid liveness on LOCALITY — a replicated/foreign session's pid is
  meaningless in this process and must never be pid-checked here;
- short-circuit a verified-live LOCAL producer even if it has been quiet past the
  timeout (a busy-but-silent run must not be aborted — this also fixes a
  pre-existing local bug);
- measure inactivity from source time, so a replayed backlog / forwarder lag is
  not mistaken for inactivity.

The synthetic-abort SUPERSEDE path (tombstone vs re-hydrate) is a separate OPEN
design decision and is NOT covered here.
"""

from __future__ import annotations

import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import duckdb
import pytest

from testerkit.api import run_status as run_status_module
from testerkit.data._accumulator_pool import AccumulatorPool, OpenRun
from testerkit.data._duckdb_daemon import _ensure_schema, _ingest_named_files
from testerkit.data._ipc_writer import read_ipc_batches
from testerkit.data._runs_duckdb_daemon import _classify_orphan, _sweep_once
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.event_log import EventLog
from testerkit.data.events import EventBase, RunEnded, RunStarted, SessionEnded, SessionStarted
from testerkit.models.data_options import (
    RUN_ORPHAN_TIMEOUT_ENV,
    RUN_ORPHAN_TIMEOUT_SECONDS,
    resolve_orphan_timeout,
)

HOST = "bench-01"
NOW = datetime(2026, 9, 13, 12, 0, 0, tzinfo=UTC)


def _never(_pid: int) -> bool | None:
    raise AssertionError("pid_liveness must not be called here")


def _open_run(**kw: object) -> OpenRun:
    defaults: dict[str, object] = {
        "run_id": "R1",
        "acc": EventAccumulator(),
        "pid": 1234,
        "station_hostname": HOST,
        "process_uuid": "u-1",
        "last_event_at": NOW - timedelta(seconds=10),
    }
    defaults.update(kw)
    return OpenRun(**defaults)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# _classify_orphan (pure)                                                      #
# --------------------------------------------------------------------------- #


def test_local_dead_pid_is_orphan():
    run = _open_run()
    is_orphan, reason = _classify_orphan(
        run, now=NOW, orphan_timeout=900, local_hostname=HOST, pid_liveness=lambda _p: False
    )
    assert is_orphan is True
    assert "no longer exists" in reason


def test_local_live_pid_quiet_past_timeout_is_not_orphan():
    # Short-circuit: a verified-live LOCAL producer, silent for an hour, must NOT
    # be aborted (the pre-existing local bug this fixes).
    run = _open_run(last_event_at=NOW - timedelta(hours=1))
    is_orphan, _ = _classify_orphan(
        run, now=NOW, orphan_timeout=900, local_hostname=HOST, pid_liveness=lambda _p: True
    )
    assert is_orphan is False


@pytest.mark.parametrize(
    ("alive", "quiet", "orphan"), [(False, 10, True), (True, 10, False), (True, 3600, True)]
)
def test_a_run_whose_session_has_ended(alive: bool, quiet: int, orphan: bool):
    # A dead pid settles it at once; a live one may be another process by now (#121).
    run = _open_run(session_open=False, last_event_at=NOW - timedelta(seconds=quiet))
    is_orphan, _ = _classify_orphan(
        run, now=NOW, orphan_timeout=900, local_hostname=HOST, pid_liveness=lambda _p: alive
    )
    assert is_orphan is orphan


def test_non_local_session_skips_pid_liveness():
    # Foreign host: the pid is meaningless here, so pid_liveness is never called;
    # within the timeout the run is not an orphan.
    called: list[int] = []

    def _spy(pid: int) -> bool | None:
        called.append(pid)
        return False

    run = _open_run(station_hostname="other-bench", last_event_at=NOW - timedelta(seconds=10))
    is_orphan, _ = _classify_orphan(
        run, now=NOW, orphan_timeout=900, local_hostname=HOST, pid_liveness=_spy
    )
    assert called == []
    assert is_orphan is False


def test_non_local_past_timeout_is_orphan():
    run = _open_run(station_hostname="other-bench", last_event_at=NOW - timedelta(hours=1))
    is_orphan, reason = _classify_orphan(
        run, now=NOW, orphan_timeout=900, local_hostname=HOST, pid_liveness=lambda _p: True
    )
    assert is_orphan is True
    assert "no events" in reason


def test_indeterminate_liveness_falls_back_to_inactivity():
    run = _open_run(last_event_at=NOW - timedelta(hours=1))
    is_orphan, _ = _classify_orphan(
        run, now=NOW, orphan_timeout=900, local_hostname=HOST, pid_liveness=lambda _p: None
    )
    assert is_orphan is True  # can't verify liveness → the stale inactivity clock governs


def test_no_pid_uses_inactivity_only():
    run = _open_run(pid=None, last_event_at=NOW - timedelta(seconds=10))
    is_orphan, _ = _classify_orphan(
        run, now=NOW, orphan_timeout=900, local_hostname=HOST, pid_liveness=_never
    )
    assert is_orphan is False


def test_no_last_event_is_not_orphan():
    run = _open_run(pid=None, last_event_at=None)
    is_orphan, _ = _classify_orphan(run, now=NOW, orphan_timeout=900, local_hostname=HOST)
    assert is_orphan is False


# --------------------------------------------------------------------------- #
# AccumulatorPool identity caching + occurred_at clock                         #
# --------------------------------------------------------------------------- #


def _dispatch(pool: AccumulatorPool, evt: object) -> None:
    pool.dispatch(evt.model_dump())  # type: ignore[attr-defined]


def test_pool_caches_host_uuid_and_stamps_occurred_at():
    pool = AccumulatorPool()
    sid, rid = uuid4(), uuid4()
    _dispatch(
        pool,
        SessionStarted(session_id=sid, pid=4321, station_hostname=HOST, process_uuid="u-9"),
    )
    occurred = datetime(2026, 9, 13, 10, 0, 0, tzinfo=UTC)
    _dispatch(pool, RunStarted(session_id=sid, run_id=rid, occurred_at=occurred))

    (r,) = pool.open_runs()
    assert r.run_id == str(rid)
    assert r.pid == 4321
    assert r.station_hostname == HOST
    assert r.process_uuid == "u-9"
    assert r.last_event_at == occurred  # source time, NOT now()


@pytest.mark.parametrize("synthetic_first", [False, True])
def test_a_synthetic_abort_never_replaces_the_runs_own_end(synthetic_first: bool):
    # The sweep can find the producer gone while its run.ended is still on the way, so the
    # synthetic abort lands after (or before) the real one. The real one stands either way.
    session_id, run_id = uuid4(), uuid4()
    own = RunEnded(session_id=session_id, run_id=run_id, outcome="terminated")
    synthetic = RunEnded(session_id=session_id, run_id=run_id, outcome="aborted", derived=True)
    pool = AccumulatorPool()
    _dispatch(pool, RunStarted(session_id=session_id, run_id=run_id))
    for event in (synthetic, own) if synthetic_first else (own, synthetic):
        _dispatch(pool, event)

    [row] = pool.snapshot_run_rows()
    assert (row["outcome"], row["ended_at"]) == ("terminated", own.occurred_at)


class _Events:
    """The events side as the sweep and run status see it: rows to query, what was asked
    to be read, events emitted."""

    def __init__(self, rows: list[dict[str, Any]] | None = None, *, reads: bool = True) -> None:
        self.rows = rows or []
        self.reads = reads
        self.read_all = True  # the events service has read every event file
        self.asked: list[Path] = []
        self.emitted: list[EventBase] = []

    def events(self, **kw: Any) -> list[dict[str, Any]]:
        kind = kw.get("event_type")
        return [r for r in self.rows if kind is None or r["event_type"] == kind]

    def caught_up(self) -> bool:
        return self.read_all

    def ingest_files(self, paths: list[Path]) -> bool:
        self.asked += paths
        return self.reads

    def emit(self, event: EventBase) -> None:
        self.emitted.append(event)


DEAD_PID = 4242


def _event_file(
    monkeypatch, root: Path, session_id: UUID, *batches: list[EventBase], pid: int = DEAD_PID
) -> Path:
    """The event file the process *pid* wrote: one batch per list, one writer per call."""
    with monkeypatch.context() as patch:
        patch.setattr("os.getpid", lambda: pid)
        log = EventLog(root, session_id)
    for batch in batches:
        for event in batch:
            log.emit(event)
        log.flush()
    log.close()
    return log.path


def _sweep(monkeypatch, root: Path, events: _Events, *opened: EventBase) -> list[str | None]:
    """One sweep by a runs daemon that was sent *opened* and no end; every process is dead."""

    def no_such_process(pid: int, sig: int) -> None:
        raise ProcessLookupError

    pool = AccumulatorPool()
    for event in opened:
        _dispatch(pool, event)
    monkeypatch.setattr("os.kill", no_such_process)
    _sweep_once(events, pool, root, orphan_timeout=3600)
    return [e.outcome for e in events.emitted if isinstance(e, RunEnded)]


def _opened(session_id: UUID, run_id: UUID) -> list[EventBase]:
    host = socket.gethostname()
    return [
        SessionStarted(session_id=session_id, pid=DEAD_PID, station_hostname=host),
        RunStarted(session_id=session_id, run_id=run_id, pid=DEAD_PID, station_hostname=host),
    ]


@pytest.mark.parametrize(
    "case",
    ["no end", "not read yet", "no file", "end on disk", "end in an earlier segment",
     "end before a torn tail", "another session's end", "second writer's end", "still reading"],
)  # fmt: skip
def test_the_sweep_ends_only_a_run_whose_files_are_read_and_hold_no_end(
    tmp_path: Path, monkeypatch, case: str
):
    session_id, run_id = uuid4(), uuid4()
    opened = _opened(session_id, run_id)
    end = RunEnded(session_id=session_id, run_id=run_id, outcome="passed")
    events = _Events(reads=case != "not read yet")

    def write(*batches: list[EventBase], sid: UUID = session_id) -> Path:
        return _event_file(monkeypatch, tmp_path, sid, *batches)

    events.read_all = case != "still reading"
    if case in ("no end", "not read yet", "still reading"):
        write(opened)
    elif case == "end on disk":
        write([*opened, end])
    elif case == "end in an earlier segment":
        first = write([end])
        first.rename(first.with_name(f"{first.stem}_0001.arrow"))
        write(opened)
    elif case == "end before a torn tail":
        path = write([*opened, end], _opened(session_id, uuid4()))
        path.write_bytes(path.read_bytes()[:-400])  # cut inside the second batch's body
        table = read_ipc_batches(path)
        assert table is not None and table.num_rows == 3
    elif case == "another session's end":
        write(opened)
        write([end], sid=uuid4())
    elif case == "second writer's end":  # two writers of one process share its file name
        first = write(opened)
        first.rename(first.with_name(f"{first.stem}_0001.arrow"))
        write([end])

    aborts = case in ("no end", "no file", "another session's end")
    assert _sweep(monkeypatch, tmp_path, events, *opened) == (["aborted"] if aborts else [])
    assert all(str(session_id) in path.name for path in events.asked)


def test_a_sites_run_is_judged_by_its_own_process_not_the_sessions(monkeypatch):
    session_id, run_id = uuid4(), uuid4()
    pool = AccumulatorPool()
    _dispatch(pool, SessionStarted(session_id=session_id, pid=1, station_hostname="owner"))
    _dispatch(
        pool,
        RunStarted(session_id=session_id, run_id=run_id, pid=DEAD_PID, station_hostname="site"),
    )

    [run] = pool.open_runs()

    assert (run.pid, run.station_hostname) == (DEAD_PID, "site")


def test_a_replayed_run_is_not_judged_by_a_pid_that_may_be_reused(tmp_path: Path, monkeypatch):
    # A restarted runs daemon is replayed the run's rows and no session.started.
    session_id, run_id = uuid4(), uuid4()
    [_, started] = _opened(session_id, run_id)
    end = RunEnded(session_id=session_id, run_id=run_id, outcome="passed")
    path = _event_file(monkeypatch, tmp_path, session_id, [started, end])
    pool = AccumulatorPool()
    _dispatch(pool, started)

    [run] = pool.open_runs()
    events = _Events()
    _sweep_once(events, pool, tmp_path, orphan_timeout=-1)  # quiet past the timeout

    assert not run.session_open
    assert events.asked == [path] and not events.emitted  # its file is still read first


@pytest.mark.parametrize("sealed", [False, True])
def test_the_events_daemon_reads_named_files_and_reports_the_rows_it_added(
    tmp_path: Path, monkeypatch, sealed: bool
):
    session_id, run_id = uuid4(), uuid4()
    path = _event_file(monkeypatch, tmp_path, session_id, _opened(session_id, run_id))
    conn = duckdb.connect()
    _ensure_schema(conn)
    if sealed:  # these rows are late and left out; the file still counts as read
        conn.execute("INSERT INTO sealed_sessions VALUES (?, 0, '', 0)", [str(session_id)])

    read, added = _ingest_named_files(conn, [path])
    again = _ingest_named_files(conn, [path])

    assert read and (added.num_rows if added is not None else 0) == (0 if sealed else 2)
    assert again == (True, None)


def test_run_status_reads_the_runs_own_end_over_a_later_sweep_end(monkeypatch):
    session_id, run_id = uuid4(), uuid4()
    events = [
        RunStarted(session_id=session_id, run_id=run_id, occurred_at=NOW),
        RunEnded(session_id=session_id, run_id=run_id, outcome="passed", occurred_at=NOW),
        RunEnded(
            session_id=session_id,
            run_id=run_id,
            outcome="aborted",
            derived=True,
            occurred_at=NOW + timedelta(seconds=1),
        ),
    ]
    index = _Events([e.model_dump(mode="json") for e in events])
    monkeypatch.setattr(run_status_module.EventStore, "get_shared", lambda _dir: index)

    status = run_status_module.run_status(str(run_id))

    assert status is not None and status.outcome == "passed"


@pytest.mark.parametrize("case", ["session ended first", "service restarted"])
def test_a_killed_run_ends_at_the_next_sweep(tmp_path: Path, monkeypatch, case: str):
    # The events daemon notices the dead process too, and may end the session first. A
    # restarted runs daemon is replayed the run's rows and no session.started (#121).
    session_id, run_id = uuid4(), uuid4()
    opened = _opened(session_id, run_id)
    _event_file(monkeypatch, tmp_path, session_id, opened)
    seen = opened[1:]
    if case == "session ended first":
        seen = [*opened, SessionEnded(session_id=session_id, derived=True)]

    assert _sweep(monkeypatch, tmp_path, _Events(), *seen) == ["aborted"]


def test_mark_session_ended_clears_identity():
    pool = AccumulatorPool()
    sid = uuid4()
    _dispatch(pool, SessionStarted(session_id=sid, pid=1, station_hostname=HOST, process_uuid="u"))
    pool.mark_session_ended(str(sid))
    # A run that states no process of its own resolves to no producer identity.
    _dispatch(pool, RunStarted(session_id=sid, run_id=uuid4()))
    (r,) = pool.open_runs()
    assert (r.pid, r.station_hostname, r.process_uuid, r.session_open) == (None, None, None, False)


# --------------------------------------------------------------------------- #
# resolve_orphan_timeout                                                       #
# --------------------------------------------------------------------------- #


def test_resolve_orphan_timeout_default(monkeypatch):
    monkeypatch.delenv(RUN_ORPHAN_TIMEOUT_ENV, raising=False)
    assert resolve_orphan_timeout() == RUN_ORPHAN_TIMEOUT_SECONDS


def test_resolve_orphan_timeout_env_override(monkeypatch):
    monkeypatch.setenv(RUN_ORPHAN_TIMEOUT_ENV, "5")
    assert resolve_orphan_timeout() == 5.0


def test_resolve_orphan_timeout_invalid_falls_back(monkeypatch):
    monkeypatch.setenv(RUN_ORPHAN_TIMEOUT_ENV, "not-a-number")
    assert resolve_orphan_timeout() == RUN_ORPHAN_TIMEOUT_SECONDS
