"""The coarse ``run_started_at`` bounds that let the metric scans prune by time."""

from __future__ import annotations

from testerkit.analysis.measurements_query import (
    _run_window_clauses,
)


def test_day_window_covers_a_stations_utc_offset() -> None:
    assert _run_window_clauses("2026-03-10", "2026-03-12") == [
        "run_started_at >= '2026-03-09'",
        "run_started_at < '2026-03-14'",
    ]


def test_a_time_bounds_the_scan_by_its_utc_day() -> None:
    assert _run_window_clauses("2026-03-10T23:30:00-07:00", "2026-03-12T01:00:00+00:00") == [
        "run_started_at >= '2026-03-10'",
        "run_started_at < '2026-03-14'",
    ]


def test_open_ended_and_unparseable_bounds_add_no_clause() -> None:
    assert _run_window_clauses(None, None) == []
    assert _run_window_clauses("2026-03-10", None) == ["run_started_at >= '2026-03-09'"]
    assert _run_window_clauses("last week", "2026-03-12") == []
