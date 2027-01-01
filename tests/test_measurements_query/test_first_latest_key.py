"""First-pass / final yield key: ``(uut_part_number, uut_serial_number, test_phase,
sequence_id)`` — a later run of another sequence does not replace an earlier sequence's
result, a bare run (null ``sequence_id``) is its own group, and station is not in the key.

Runs go through the canonical singleton runs daemon (never a per-test daemon), isolated by a
unique ``uut_part_number`` per test.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from tests.test_read_models import _Meas, _synthetic_run

_T0 = datetime(2026, 9, 26, 10, 0, tzinfo=UTC)


def _ingest(
    part: str,
    *,
    serial: str,
    minutes: int,
    outcome: str,
    sequence_id: str | None = None,
    station: str = "bench-fl",
) -> None:
    path, _ = _synthetic_run(
        Path("."),
        [_Meas(value=1.0, vector_index=0, inputs={"vin": 5.0})],
        part=part,
        station=station,
        started=_T0 + timedelta(minutes=minutes),
        output_dir=resolve_data_dir() / "runs" / "test-first-latest-key",
        outcome=outcome,
        serial=serial,
        sequence_id=sequence_id,
    )
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()


def _part() -> str:
    return f"PN-FL-{uuid4().hex[:8]}"


def test_later_run_of_another_sequence_does_not_replace_earlier_result() -> None:
    part = _part()
    _ingest(part, serial="S1", minutes=0, outcome="passed", sequence_id="seq-a")
    _ingest(part, serial="S1", minutes=10, outcome="failed", sequence_id="seq-b")
    with MeasurementsQuery() as q:
        overall = q.yield_overall(uut_part_number=part, test_phase="all")
        by_sequence = {
            r.sequence_id: r for r in q.yield_summary(uut_part_number=part, test_phase="all")
        }
    assert overall is not None
    # One result per sequence, and the unit is good only if both passed.
    assert (overall.first_pass_total, overall.first_pass_passed, overall.final_passed) == (1, 0, 0)
    assert (by_sequence["seq-a"].final_passed, by_sequence["seq-b"].final_passed) == (1, 0)


def test_bare_run_does_not_hide_a_sequenced_run() -> None:
    part = _part()
    _ingest(part, serial="S2", minutes=0, outcome="failed", sequence_id="seq-a")
    _ingest(part, serial="S2", minutes=10, outcome="passed", sequence_id=None)
    with MeasurementsQuery() as q:
        overall = q.yield_overall(uut_part_number=part, test_phase="all")
        by_sequence = {
            r.sequence_id: r for r in q.yield_summary(uut_part_number=part, test_phase="all")
        }
    assert overall is not None
    assert (overall.first_pass_passed, overall.final_passed) == (0, 0)
    # The bare run is its own group: the first run there, so it counts as a first pass.
    assert by_sequence["(no sequence)"].first_pass_passed == 1
    assert by_sequence["seq-a"].first_pass_passed == 0


def test_retest_on_another_station_is_a_retest_not_a_second_first_pass() -> None:
    part = _part()
    _ingest(part, serial="S3", minutes=0, outcome="failed", station="bench-a")
    _ingest(part, serial="S3", minutes=10, outcome="passed", station="bench-b")
    with MeasurementsQuery() as q:
        rows = q.yield_summary(uut_part_number=part, test_phase="all")
    by_station = {r.station_hostname: r for r in rows}
    assert by_station["bench-a"].first_pass_total == 1
    assert by_station["bench-b"].first_pass_total == 0
    # The later pass counts for the unit where it was first tested.
    assert (by_station["bench-a"].final_passed, by_station["bench-b"].final_passed) == (1, 0)
    assert by_station["bench-b"].passed == 1
