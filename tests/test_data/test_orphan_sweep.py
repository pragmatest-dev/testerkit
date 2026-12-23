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
from uuid import uuid4

import pytest

from testerkit.api import run_status as run_status_module
from testerkit.data._accumulator_pool import AccumulatorPool, OpenRun
from testerkit.data._ipc_writer import read_ipc_batches
from testerkit.data._runs_duckdb_daemon import _classify_orphan, _sweep_once
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.event_log import EventLog
from testerkit.data.events import EventBase, RunEnded, RunStarted, SessionStarted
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


class _Index:
    """The events side as the sweep and run status see it: rows indexed, events emitted."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.emitted: list[EventBase] = []

    def events(self, **kw: Any) -> list[dict[str, Any]]:
        kind = kw.get("event_type")
        return [r for r in self.rows if kind is None or r["event_type"] == kind]

    def emit(self, event: EventBase) -> None:
        self.emitted.append(event)


@pytest.mark.parametrize(
    ("ended", "indexed", "aborts"),
    [
        (True, False, False),  # its end is on disk and still on the way
        (False, False, False),  # the file is not read to its end yet
        (False, True, True),  # read to its end, and no end: abandoned
    ],
)
def test_the_sweep_ends_only_a_run_whose_file_is_read_and_holds_no_end(
    tmp_path: Path, monkeypatch, ended: bool, indexed: bool, aborts: bool
):
    session_id, run_id = uuid4(), uuid4()
    host = socket.gethostname()
    dead_pid = 4242

    def no_such_process(pid: int, sig: int) -> None:
        raise ProcessLookupError

    opened = [
        SessionStarted(session_id=session_id, pid=dead_pid, station_hostname=host),
        RunStarted(session_id=session_id, run_id=run_id, pid=dead_pid),
    ]
    last = [RunEnded(session_id=session_id, run_id=run_id, outcome="passed")] if ended else []
    with monkeypatch.context() as patch:
        patch.setattr("os.getpid", lambda: dead_pid)
        log = EventLog(tmp_path, session_id)
    for event in [*opened, *last]:
        log.emit(event)
    log.close()
    pool = AccumulatorPool()
    for event in opened:  # the end has not been dispatched to this daemon
        _dispatch(pool, event)
    table = read_ipc_batches(log.path)
    assert table is not None
    rows = table.select(["event_type", "writer_key", "event_offset"]).to_pylist()
    index = _Index(rows if indexed else rows[:1])

    monkeypatch.setattr("os.kill", no_such_process)
    _sweep_once(index, pool, tmp_path, orphan_timeout=3600)

    assert [e.outcome for e in index.emitted if isinstance(e, RunEnded)] == (
        ["aborted"] if aborts else []
    )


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
    index = _Index([e.model_dump(mode="json") for e in events])
    monkeypatch.setattr(run_status_module.EventStore, "get_shared", lambda _dir: index)

    status = run_status_module.run_status(str(run_id))

    assert status is not None and status.outcome == "passed"


def test_mark_session_ended_clears_identity():
    pool = AccumulatorPool()
    sid = uuid4()
    _dispatch(pool, SessionStarted(session_id=sid, pid=1, station_hostname=HOST, process_uuid="u"))
    pool.mark_session_ended(str(sid))
    # A run for the now-forgotten session resolves to no producer identity.
    _dispatch(pool, RunStarted(session_id=sid, run_id=uuid4()))
    (r,) = pool.open_runs()
    assert r.pid is None
    assert r.station_hostname is None
    assert r.process_uuid is None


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
