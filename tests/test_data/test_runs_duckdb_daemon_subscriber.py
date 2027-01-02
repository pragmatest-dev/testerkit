"""End-to-end test for the runs daemon's live event subscriber.

The runs daemon is supposed to:

* Subscribe to the EventStore (cross-process) on startup.
* On ``run.started``, UPSERT a partial row into the ``runs`` table
  (``ended_at IS NULL``, ``outcome IS NULL``).
* On ``run.ended``, UPSERT the matching row to set ``ended_at`` and
  ``outcome``.

Without this, the operator UI's "Running" chip never appears for an
in-flight run — which is exactly what was reported. These tests pin
the wiring end-to-end: real events daemon, real runs daemon, real
Flight RPCs, real watcher loop. No mocks of subscription plumbing.

Latency budget per assertion: the test flushes events to the events
daemon, which stamps each with a monotonic position; the runs daemon's
watcher receives them over a held-open push stream (no poll). The only
cold-start cost is the attach handshake — the runs daemon's attach loop
notices a fresh events daemon within ~0.5s, then subscribes and replays
anything already in flight. We poll the query side with a generous
timeout rather than sleeping a fixed duration.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from testerkit.analysis.runs_query import RunRow, RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    SessionStarted,
    StepEnded,
    StepStarted,
)
from testerkit.data.run_store import RunStore

_LANDING_TIMEOUT_S = 10.0


@pytest.fixture
def aborted_run_cleanup():
    """Track in-flight runs and emit ``RunEnded(aborted)`` at teardown.

    Tests that exercise the in-flight path (RunStarted with no RunEnded)
    leak zombie runs into the events DB unless they finalize on the way
    out. Real abandoned runs are operator-visible signals — they should
    never be filtered out — but tests that *deliberately* create the
    in-flight state owe the framework a teardown so the events DB
    doesn't accumulate fake zombies across CI cycles.

    Usage::

        def test_something_in_flight(self, aborted_run_cleanup):
            store = EventStore()
            session_id, run_id = uuid4(), uuid4()
            _emit_session(store, session_id)
            _emit_run_started(store, session_id=session_id, run_id=run_id, ...)
            aborted_run_cleanup.track(store, session_id, run_id)
            store.flush()
            # ... assertions ...

    On teardown the fixture emits ``RunEnded(aborted)`` for every
    tracked ``(store, session_id, run_id)`` triple, then flushes. Tests
    that emit RunEnded themselves don't need the fixture.
    """

    class _Tracker:
        def __init__(self) -> None:
            self._tracked: list[tuple[EventStore, UUID, UUID]] = []

        def track(self, store: EventStore, session_id: UUID, run_id: UUID) -> None:
            self._tracked.append((store, session_id, run_id))

    tracker = _Tracker()
    yield tracker
    for store, session_id, run_id in tracker._tracked:
        try:
            _emit_run_ended(
                store,
                session_id=session_id,
                run_id=run_id,
                ended_at=datetime.now(UTC),
                outcome="aborted",
            )
            store.flush()
        except Exception:
            # Teardown is best-effort; if the store is already closed or the
            # daemon is unreachable, the zombie persists this run but won't
            # block the test result.
            pass


def _wait_for_run(
    run_id: str,
    *,
    predicate,
    timeout: float = _LANDING_TIMEOUT_S,
) -> RunRow | None:
    """Poll ``RunsQuery.get(run_id)`` until ``predicate`` matches.

    Returns the matching ``RunRow`` on success, or ``None`` on timeout.
    Uses direct primary-key lookup (``get``) rather than
    ``list_recent`` because the canonical singleton store can hold
    many concurrent in-flight runs from other tests / the UI; a
    LIMIT-50 sorted scan can miss this test's run when the pool is
    busy. ``get(run_id)`` is O(1) and finds it regardless.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with RunsQuery() as q:
            row = q.get(run_id)
        if row is not None and predicate(row):
            return row
        time.sleep(0.2)
    return None


def _emit_session(store: EventStore, session_id: UUID) -> None:
    """Emit the ``session.started`` event the test runner would normally emit."""
    store.emit(
        SessionStarted(
            session_id=session_id,
            station_definition="bench-01",
            station_name="Bench 1",
            station_hostname="bench-01.local",
            session_type="test",
            pid=os.getpid(),
        )
    )


def _emit_run_started(
    store: EventStore,
    *,
    session_id: UUID,
    run_id: UUID,
    started_at: datetime,
) -> None:
    """Emit a minimal ``run.started`` — what the pytest plugin emits at session start."""
    store.emit(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            occurred_at=started_at,
            station_definition="bench-01",
            station_name="Bench 1",
            station_hostname="bench-01.local",
            uut_serial_number="SN-LIVE-001",
            uut_part_number="PN-100",
            test_phase="production",
            project_name="demo",
            pid=os.getpid(),
        )
    )


def _emit_run_ended(
    store: EventStore,
    *,
    session_id: UUID,
    run_id: UUID,
    ended_at: datetime,
    outcome: str,
) -> None:
    """Emit ``run.ended`` — the pytest plugin's session-end finalize."""
    store.emit(
        RunEnded(
            session_id=session_id,
            run_id=run_id,
            occurred_at=ended_at,
            outcome=outcome,  # type: ignore[arg-type]
        )
    )


class TestLiveRunVisibility:
    """End-to-end: events emitted by the test process land in the daemon's runs table."""

    def test_run_started_inserts_partial_row(self, aborted_run_cleanup):
        """``RunStarted`` → daemon UPSERTs a partial row (``ended_at IS NULL``)."""
        store = EventStore()

        # Force the runs daemon to start by opening a query connection;
        # its event subscriber attaches as part of ``daemon_run``.
        with RunsQuery():
            pass

        session_id = uuid4()
        run_id = uuid4()
        started = datetime.now(UTC)

        _emit_session(store, session_id)
        _emit_run_started(
            store,
            session_id=session_id,
            run_id=run_id,
            started_at=started,
        )
        # Register for teardown finalization — this test deliberately leaves
        # the run in flight to exercise the partial-row path; the fixture
        # emits RunEnded(aborted) at teardown so the events DB doesn't grow
        # a zombie on every CI cycle.
        aborted_run_cleanup.track(store, session_id, run_id)
        store.flush()

        row = _wait_for_run(
            str(run_id),
            predicate=lambda r: r.ended_at is None and r.outcome is None,
        )

        assert row is not None, (
            f"Daemon did not surface in-flight run {run_id} within "
            f"{_LANDING_TIMEOUT_S}s of RunStarted. Live-data path is broken."
        )
        assert row.run_id == str(run_id)
        assert row.ended_at is None
        assert row.outcome is None
        assert row.uut_serial_number == "SN-LIVE-001"
        assert row.station_hostname == "bench-01.local"

    def test_run_ended_finalizes_row(self):
        """``RunStarted`` then ``RunEnded`` → row gets ``outcome`` and ``ended_at``."""
        store = EventStore()

        with RunsQuery():
            pass

        session_id = uuid4()
        run_id = uuid4()
        started = datetime.now(UTC)

        _emit_session(store, session_id)
        _emit_run_started(
            store,
            session_id=session_id,
            run_id=run_id,
            started_at=started,
        )
        store.flush()

        partial = _wait_for_run(
            str(run_id),
            predicate=lambda r: r.ended_at is None,
        )
        assert partial is not None, f"RunStarted never landed for run_id={run_id}"

        ended = datetime.now(UTC)
        _emit_run_ended(
            store,
            session_id=session_id,
            run_id=run_id,
            ended_at=ended,
            outcome="passed",
        )
        store.flush()
        store.close()

        finalized = _wait_for_run(
            str(run_id),
            predicate=lambda r: r.outcome == "passed" and r.ended_at is not None,
        )
        assert finalized is not None, (
            "RunEnded never updated the partial row — daemon's _upsert_run_ended "
            "is not firing or the watcher loop is missing the event."
        )

    def test_a_retried_step_keeps_the_run_listed(self, aborted_run_cleanup):
        """A step's ``retry`` is its attempt number and does not take the run off the list."""
        store = EventStore()
        with RunsQuery():
            pass

        session_id, run_id = uuid4(), uuid4()
        _emit_session(store, session_id)
        _emit_run_started(store, session_id=session_id, run_id=run_id, started_at=datetime.now(UTC))
        aborted_run_cleanup.track(store, session_id, run_id)
        step = {"session_id": session_id, "run_id": run_id, "step_name": "flaky", "step_index": 0}
        store.emit(StepStarted(**step, step_path="flaky"))
        store.emit(StepEnded(**step, step_path="flaky", outcome="errored"))
        store.emit(StepStarted(**step, step_path="flaky", step_retry=1))
        store.flush()

        row = _wait_for_run(str(run_id), predicate=lambda r: r.num_steps == 2)

        assert row is not None and row.ended_at is None
        with RunsQuery() as q:
            listed = q.list_recent(limit=500, include_incomplete=True)
        assert str(run_id) in [r.run_id for r in listed]
        with StepsQuery() as q:
            attempts = q.list_for_run(str(run_id), include_incomplete=True)
        assert [(a.outcome, a.ended_at is None) for a in attempts] == [
            ("errored", False),
            (None, True),
        ]

    def test_default_query_excludes_in_flight_partial(self, aborted_run_cleanup):
        """``include_incomplete=False`` (default) filters out partial rows.

        The streaming UPSERT and the parquet path write to the same
        table; the query layer is the gate that hides in-flight rows
        from analytics callers. Pin that the gate works.
        """
        store = EventStore()

        with RunsQuery():
            pass

        session_id = uuid4()
        run_id = uuid4()
        _emit_session(store, session_id)
        _emit_run_started(
            store,
            session_id=session_id,
            run_id=run_id,
            started_at=datetime.now(UTC),
        )
        aborted_run_cleanup.track(store, session_id, run_id)
        store.flush()

        # Wait for the partial row to land via include_incomplete=True.
        partial = _wait_for_run(
            str(run_id),
            predicate=lambda r: r.ended_at is None,
        )
        assert partial is not None, "RunStarted never landed (precondition)"

        # Now confirm the default (``include_incomplete=False``) hides it.
        with RunsQuery() as q:
            visible_ids = [r.run_id for r in q.list_recent(limit=50)]
        assert str(run_id) not in visible_ids


@pytest.mark.parametrize("outcome", ["passed", "failed", "errored"])
def test_run_ended_outcomes(outcome: str):
    """Each canonical ``RunEnded`` outcome lands in the table verbatim."""
    store = EventStore()

    with RunsQuery():
        pass

    session_id = uuid4()
    run_id = uuid4()
    started = datetime.now(UTC)

    _emit_session(store, session_id)
    _emit_run_started(
        store,
        session_id=session_id,
        run_id=run_id,
        started_at=started,
    )
    _emit_run_ended(
        store,
        session_id=session_id,
        run_id=run_id,
        ended_at=datetime.now(UTC),
        outcome=outcome,
    )
    store.flush()
    store.close()

    row = _wait_for_run(
        str(run_id),
        predicate=lambda r: r.outcome == outcome,
    )
    assert row is not None, f"outcome={outcome!r} never landed"
    assert row.outcome == outcome
    assert row.ended_at is not None


def test_real_completion_right_behind_synthetic_abort_wins():
    """The other ordering: the real run.ended is emitted back-to-back with the
    synthetic abort, so it can land while the accumulator is still in the pool
    (or after ``run.materialized`` evicted it). Either way the run ends
    ``passed``, never stuck at ``aborted``."""
    store = EventStore()
    with RunsQuery():
        pass

    session_id, run_id = uuid4(), uuid4()
    _emit_session(store, session_id)
    _emit_run_started(store, session_id=session_id, run_id=run_id, started_at=datetime.now(UTC))
    store.emit(
        RunEnded(
            session_id=session_id,
            run_id=run_id,
            occurred_at=datetime.now(UTC),
            outcome="aborted",
            derived=True,
        )
    )
    _emit_run_ended(
        store,
        session_id=session_id,
        run_id=run_id,
        ended_at=datetime.now(UTC),
        outcome="passed",
    )
    store.flush()
    store.close()

    row = _wait_for_run(str(run_id), predicate=lambda r: r.outcome == "passed")
    if row is None:
        with RunsQuery() as q:
            final = q.get(str(run_id))
        raise AssertionError(
            f"real completion lost behind the synthetic abort; row={final and final.outcome}"
        )


def test_real_completion_supersedes_synthetic_abort():
    """GH-64 RE-HYDRATE: the orphan sweep force-closed a run as a synthetic abort
    (derived=True), then the producer came back and finished for real. The real
    run.ended must re-hydrate the run from the durable log and overwrite the
    aborted row with the true outcome — not leave it stuck at ``aborted``."""
    store = EventStore()
    with RunsQuery():
        pass

    session_id, run_id = uuid4(), uuid4()
    materialized = threading.Event()
    unsubscribe = store.on_event(
        lambda _evt: materialized.set(), event_type="run.materialized", run_id=run_id
    )
    _emit_session(store, session_id)
    _emit_run_started(store, session_id=session_id, run_id=run_id, started_at=datetime.now(UTC))
    # Synthetic abort — exactly what the sweep emits (derived rides the fence).
    store.emit(
        RunEnded(
            session_id=session_id,
            run_id=run_id,
            occurred_at=datetime.now(UTC),
            outcome="aborted",
            derived=True,
        )
    )
    store.flush()
    # Force the order: wait until THIS run's run.materialized is announced, so
    # the real end arrives after the synthetic abort was materialized. (The
    # runs daemon may or may not have evicted the accumulator yet — both are
    # handled and both must end in ``passed``.)
    assert materialized.wait(_LANDING_TIMEOUT_S), "synthetic abort never materialized"
    unsubscribe()
    aborted = _wait_for_run(str(run_id), predicate=lambda r: r.outcome in ("aborted", "passed"))
    assert aborted is not None

    # The producer returns and completes the run for real.
    _emit_run_ended(
        store,
        session_id=session_id,
        run_id=run_id,
        ended_at=datetime.now(UTC),
        outcome="passed",
    )
    store.flush()
    store.close()

    superseded = _wait_for_run(str(run_id), predicate=lambda r: r.outcome == "passed")
    assert superseded is not None, "real completion must supersede the synthetic abort"
    assert superseded.outcome == "passed"


def test_already_materialized_run_without_event_is_announced_once():
    """A run whose index rows exist but whose ``run.materialized`` was never
    emitted (crash between COMMIT and emit) must be announced on re-dispatch,
    so it leaves the events daemon's unmaterialized set instead of being
    replayed and its parquet rewritten on every attach."""
    store = EventStore()
    with RunsQuery():
        pass

    session_id, run_id = uuid4(), uuid4()
    started = datetime.now(UTC)
    events = [
        StepStarted(
            session_id=session_id,
            run_id=run_id,
            step_name="test_x",
            step_index=0,
            step_path="test_x",
            occurred_at=started,
        ),
        StepEnded(
            session_id=session_id,
            run_id=run_id,
            step_name="test_x",
            step_index=0,
            step_path="test_x",
            outcome="passed",
            occurred_at=started,
        ),
        RunEnded(
            session_id=session_id,
            run_id=run_id,
            occurred_at=started,
            outcome="aborted",
            derived=True,  # synthetic terminal: not the supersede path
        ),
    ]
    run_started = RunStarted(
        session_id=session_id,
        run_id=run_id,
        occurred_at=started,
        station_definition="bench-01",
        uut_serial_number="SN-ALREADY-001",
        pid=os.getpid(),
    )

    # Seed: parquet written and indexed, but no run.materialized event.
    acc = EventAccumulator()
    for evt in (run_started, *events):
        acc.on_event(evt)
    runs_dir = resolve_data_dir() / "runs"
    parquet = materialize_run_to_parquet(acc, runs_dir, outcome="aborted")
    assert parquet is not None
    with RunStore() as run_store:
        run_store.notify_new_run(parquet)

    announced: list[dict] = []
    unsubscribe = store.on_event(announced.append, event_type="run.materialized", run_id=run_id)
    _emit_session(store, session_id)
    store.emit(run_started)
    for evt in events:
        store.emit(evt)
    store.flush()

    deadline = time.monotonic() + _LANDING_TIMEOUT_S
    while not announced and time.monotonic() < deadline:
        time.sleep(0.1)
    time.sleep(1.5)  # a duplicate announcement would land here
    unsubscribe()
    assert len(announced) == 1, f"expected exactly one run.materialized, got {len(announced)}"
    mtime = parquet.stat().st_mtime_ns

    # Second attach: the run is no longer in the replay set, so nothing is
    # replayed and the parquet is not rewritten.
    replayed: list[dict] = []
    unsubscribe = store.on_event(replayed.append, run_id=run_id, replay="unmaterialized_runs")
    time.sleep(2.0)
    unsubscribe()
    store.close()
    assert [e for e in replayed if e.get("run_id") == str(run_id)] == []
    assert parquet.stat().st_mtime_ns == mtime


def test_a_step_running_when_its_run_was_aborted_is_listed_with_its_readings():
    """Docs issues 42 and 60: it read as never run and its readings were hidden."""
    store = EventStore()
    with RunsQuery():
        pass
    session_id, run_id = uuid4(), uuid4()
    _emit_session(store, session_id)
    _emit_run_started(store, session_id=session_id, run_id=run_id, started_at=datetime.now(UTC))
    step = {"session_id": session_id, "run_id": run_id, "step_name": "cut_off", "step_index": 0}
    store.emit(StepStarted(**step, step_path="cut_off"))
    store.emit(
        MeasurementRecorded(
            **step, step_path="cut_off", measurement_name="v", value=9.0, outcome="failed"
        )
    )
    _emit_run_ended(
        store,
        session_id=session_id,
        run_id=run_id,
        ended_at=datetime.now(UTC),
        outcome="aborted",
    )
    store.flush()
    assert _wait_for_run(str(run_id), predicate=lambda r: r.outcome == "aborted")

    deadline = time.monotonic() + _LANDING_TIMEOUT_S
    rows = []
    while not rows and time.monotonic() < deadline:
        with StepsQuery() as q:
            rows = q.list_for_run(str(run_id))  # finalized records only
        time.sleep(0.1)
    assert [(r.step_name, r.outcome, r.measurement_count) for r in rows] == [
        ("cut_off", "aborted", 1)
    ]


def test_a_swept_step_cut_off_after_an_earlier_call_is_aborted_with_every_reading():
    """Docs issues 42 and 60: it read as the earlier calls left it, and was hidden."""
    store = EventStore()
    with RunsQuery():
        pass
    session_id, run_id = uuid4(), uuid4()
    _emit_session(store, session_id)
    _emit_run_started(store, session_id=session_id, run_id=run_id, started_at=datetime.now(UTC))
    step = {"session_id": session_id, "run_id": run_id, "step_name": "swept", "step_index": 0}
    store.emit(StepStarted(**step, step_path="swept"))
    reading = {**step, "step_path": "swept", "measurement_name": "v"}
    store.emit(MeasurementRecorded(**reading, value=1.0, outcome="passed"))
    store.emit(StepEnded(**step, step_path="swept", outcome="passed"))
    time.sleep(0.01)
    store.emit(StepStarted(**step, step_path="swept"))
    store.emit(MeasurementRecorded(**reading, value=9.0, outcome="failed"))
    _emit_run_ended(
        store,
        session_id=session_id,
        run_id=run_id,
        ended_at=datetime.now(UTC),
        outcome="aborted",
    )
    store.flush()
    assert _wait_for_run(str(run_id), predicate=lambda r: r.outcome == "aborted")

    deadline = time.monotonic() + _LANDING_TIMEOUT_S
    rows = []
    while not rows and time.monotonic() < deadline:
        with StepsQuery() as q:
            rows = q.list_for_run(str(run_id), include_incomplete=True)
        time.sleep(0.1)
    assert [(r.step_name, r.outcome, r.measurement_count) for r in rows] == [
        ("swept", "aborted", 2)
    ]
