"""What a retest is (Y391): a further attempt of the same unit with the same sequence."""

from __future__ import annotations

from uuid import uuid4

from testerkit.analysis.measurements_query import MeasurementsQuery

from .test_yield_rule import _ingest, _Run


def _retest(part: str, **filters) -> list[tuple[str, str, int, int, float | None]]:
    with MeasurementsQuery() as q:
        rows = q.retest(uut_part_number=part, test_phase="all", **filters)
    return [
        (r.station_hostname, str(r.period), r.total_serials, r.retested_count, r.avg_retries)
        for r in rows
    ]


def test_a_retest_on_another_day_and_station_counts_where_the_unit_was_first_tested() -> None:
    part = f"PN-RT-{uuid4().hex[:8]}"
    first: list[_Run] = [
        ("SN1", 0, "failed", "ict", "production"),
        ("SN2", 0, "passed", "ict", "production"),
    ]
    _ingest(first, station="rt-a", part=part)
    _ingest([("SN1", 1, "passed", "ict", "production")], station="rt-b", part=part)

    assert _retest(part) == [("rt-a", "2026-03-02", 2, 1, 0.5)]
    # A filter chooses units by their first attempt; it never makes a retest into one.
    assert _retest(part, station_hostname="rt-a") == [("rt-a", "2026-03-02", 2, 1, 0.5)]
    assert _retest(part, station_hostname="rt-b") == []
    assert _retest(part, since="2026-03-03") == []


def test_two_sequences_run_once_each_are_no_retest_and_the_unit_counts_once() -> None:
    part = _ingest(
        [("SN1", 0, "passed", "ict", "production"), ("SN1", 1, "passed", "fct", "production")]
    )

    assert _retest(part) == [("bench-yr", "2026-03-02", 1, 0, 0.0)]


def test_an_errored_run_is_an_attempt_and_a_stopped_one_is_not() -> None:
    part = _ingest(
        [
            ("SN1", 0, "errored", None, "production"),
            ("SN1", 0, "passed", None, "production"),
            ("SN2", 0, "terminated", None, "production"),
            ("SN2", 0, "passed", None, "production"),
        ]
    )

    assert _retest(part) == [("bench-yr", "2026-03-02", 2, 1, 0.5)]
