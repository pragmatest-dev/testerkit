"""Tests for ``services.get_run_detail``'s multi-site gate.

Change 4 of the site-model-consolidation contract: the "show the
parallel gantt?" decision moves off ``site_index`` null-ness (no
longer meaningful — site_index is always present) onto session→runs
fan-out. Uses the canonical singleton runs daemon, same pattern as
``tests/test_data/test_run_store.py``.
"""

from __future__ import annotations

import time
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.events import InstrumentConnected, MeasurementRecorded, RunEnded, RunStarted
from testerkit.data.run_store import RunStore
from testerkit.data.schemas import RUN_ROW_SCHEMA
from testerkit.ui.shared.services import aggregate_run_stats, get_run_detail, get_run_mocked_roles
from tests.polling import wait_until


def test_aggregate_run_stats_counts_measurement_outcome() -> None:
    # Measurement rows key their outcome as ``measurement_outcome`` (the
    # ``measurements`` view column), not a bare ``outcome`` — regression guard for
    # the Overview tab reporting 0 passed / 0 failed on runs that had measurements.
    measurements = [
        {"measurement_outcome": "passed"},
        {"measurement_outcome": "passed"},
        {"measurement_outcome": "failed"},
    ]
    steps = [_step("test_a", "passed"), _step("test_b", "failed")]

    stats = aggregate_run_stats(steps, measurements)

    assert stats["total_measurements"] == 3
    assert stats["passed_measurements"] == 2
    assert stats["failed_measurements"] == 1
    assert stats["total_steps"] == 2
    assert stats["steps_by_outcome"] == {"passed": 1, "failed": 1}


def _step(
    name: str, outcome: str | None, *, retry: int = 0, ran: bool = True, ended: bool = True
) -> SimpleNamespace:
    at = datetime(2026, 3, 10, tzinfo=UTC) if ran else None
    return SimpleNamespace(
        run_id="r",
        step_path=name,
        step_target=None,
        vector_outer_index=None,
        step_retry=retry,
        outcome=outcome,
        started_at=at,
        ended_at=at if ended else None,
    )


def test_aggregate_run_stats_counts_each_kind_of_step_once() -> None:
    steps = [
        _step("test_ok", "passed"),
        _step("test_fails", "failed"),
        _step("test_errors", "errored"),
        _step("test_skipped", "skipped", ran=False),
        _step("test_never", None, ran=False),
        _step("test_going", None, ended=False),
        _step("test_cut_off", "aborted", ended=False),  # its run was aborted: it isn't running
        # A retried step counts by its last attempt.
        _step("test_retried", "failed"),
        _step("test_retried", "passed", retry=1),
    ]

    stats = aggregate_run_stats(steps, [])

    assert stats["total_steps"] == 8
    assert stats["steps_by_outcome"] == {
        "passed": 2,
        "failed": 1,
        "errored": 1,
        "skipped": 1,
        "not_started": 1,
        "running": 1,
        "aborted": 1,
    }
    over = aggregate_run_stats(steps, [], ["r"])["steps_by_outcome"]
    assert over["running"] == 0 and over["aborted"] == 2


def _run_row(*, run_id: str, session_id: str, uut_serial: str, site_index: int) -> dict:
    populated: dict = {f.name: None for f in RUN_ROW_SCHEMA}
    populated.update(
        {
            "record_type": "run",
            "run_id": run_id,
            "session_id": session_id,
            "site_index": site_index,
            "run_started_at": datetime(2026, 3, 10, 9, 0, 0, tzinfo=UTC),
            "run_ended_at": datetime(2026, 3, 10, 9, 1, 0, tzinfo=UTC),
            "run_outcome": "passed",
            "uut_serial_number": uut_serial,
            "station_definition": "station-detail",
        }
    )
    return populated


def _write_unified(path: Path, row: dict) -> None:
    cols = {f.name: [row.get(f.name)] for f in RUN_ROW_SCHEMA}
    pq.write_table(pa.table(cols, schema=RUN_ROW_SCHEMA), path)


@pytest.fixture
def runs_store() -> Generator[RunStore]:
    store = RunStore()
    yield store
    store.close()


def _canonical_dir(name: str) -> Path:
    d = resolve_data_dir() / "runs" / "test-run-detail-service" / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def test_single_run_session_is_not_multi_site(runs_store: RunStore) -> None:
    session_id = str(uuid4())
    run_id = str(uuid4())
    runs_dir = _canonical_dir("single")
    pq_path = runs_dir / f"{run_id}_SN001.parquet"
    _write_unified(
        pq_path, _run_row(run_id=run_id, session_id=session_id, uut_serial="SN001", site_index=0)
    )
    runs_store.notify_new_run(pq_path)

    run, _steps, _measurements, is_multi_site = get_run_detail(run_id)

    assert run is not None
    assert run.site_index == 0
    assert is_multi_site is False


def test_two_runs_sharing_session_is_multi_site(runs_store: RunStore) -> None:
    session_id = str(uuid4())
    run_a = str(uuid4())
    run_b = str(uuid4())
    runs_dir = _canonical_dir("multi")
    pq_a = runs_dir / f"{run_a}_SN010.parquet"
    pq_b = runs_dir / f"{run_b}_SN011.parquet"
    _write_unified(
        pq_a, _run_row(run_id=run_a, session_id=session_id, uut_serial="SN010", site_index=0)
    )
    _write_unified(
        pq_b, _run_row(run_id=run_b, session_id=session_id, uut_serial="SN011", site_index=1)
    )
    runs_store.notify_new_run(pq_a)
    runs_store.notify_new_run(pq_b)

    run, _steps, _measurements, is_multi_site = get_run_detail(run_a)

    assert run is not None
    assert is_multi_site is True


def test_launch_sites_lists_every_run_of_the_launch_session(runs_store: RunStore) -> None:
    from testerkit.ui.shared.services import get_launch_sites, resolve_launch_id

    session_id = str(uuid4())
    run_a = str(uuid4())
    run_b = str(uuid4())
    runs_dir = _canonical_dir("launch-sites")
    pq_a = runs_dir / f"{run_a}_SN020.parquet"
    pq_b = runs_dir / f"{run_b}_SN021.parquet"
    _write_unified(
        pq_a, _run_row(run_id=run_a, session_id=session_id, uut_serial="SN020", site_index=0)
    )
    _write_unified(
        pq_b, _run_row(run_id=run_b, session_id=session_id, uut_serial="SN021", site_index=1)
    )
    runs_store.notify_new_run(pq_a)
    runs_store.notify_new_run(pq_b)

    sites = get_launch_sites(session_id)

    assert [(s.run_id, s.uut_serial) for s in sites] == [(run_a, "SN020"), (run_b, "SN021")]
    assert resolve_launch_id(session_id) == session_id
    assert resolve_launch_id(run_b) == session_id


def test_mock_roles_are_visible_per_site_before_the_run_is_archived() -> None:
    session, left, right = uuid4(), uuid4(), uuid4()
    store = EventStore()
    try:
        for site, run_id in enumerate((left, right)):
            store.emit(RunStarted(session_id=session, run_id=run_id, site_index=site))
            for connected in (False, True):
                store.emit(
                    InstrumentConnected(
                        session_id=session,
                        run_id=run_id,
                        role="dmm",
                        resource_name="SIM::1",
                        mocked=run_id == right,
                        connected=connected,
                    )
                )
        store.flush()
        wait_until(
            lambda: len(store.events(run_id=right, event_type="instrument.connected")) == 2,
            timeout=10.0,
            what="both instrument events for the second site",
        )
        roles = get_run_mocked_roles([str(left), str(right)])
        assert roles == {str(left): (), str(right): ("dmm",)}
    finally:
        for run_id in (left, right):
            store.emit(RunEnded(session_id=session, run_id=run_id, outcome="passed"))
        store.close()


def test_a_run_that_is_still_going_shows_the_measurements_taken_so_far() -> None:
    session_id, run_id = uuid4(), uuid4()
    store = EventStore()
    try:
        store.emit(
            RunStarted(
                session_id=session_id,
                run_id=run_id,
                station_definition="station-detail",
                site_index=0,
            )
        )
        store.emit(
            MeasurementRecorded(
                session_id=session_id,
                run_id=run_id,
                step_name="t",
                step_index=0,
                step_path="t",
                measurement_name="v",
                value=3.3,
            )
        )
        store.flush()
        until = time.monotonic() + 10
        run, _steps, measured, _ = get_run_detail(str(run_id))
        while not measured and time.monotonic() < until:
            time.sleep(0.05)
            run, _steps, measured, _ = get_run_detail(str(run_id))
        assert run is not None and run.ended_at is None
        assert [(m["measurement_name"], m["measurement_value"]) for m in measured] == [("v", 3.3)]
    finally:
        store.emit(RunEnded(session_id=session_id, run_id=run_id, outcome="passed"))
        store.close()
