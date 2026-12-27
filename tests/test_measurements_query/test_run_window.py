"""The coarse ``run_started_at`` bounds that let the metric scans prune by time."""

from __future__ import annotations

from testerkit.analysis.measurements_query import (
    _TIME_LOSS_SQL,
    _TREND_SQL,
    _filter_runs_scan,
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


def test_bounds_land_in_the_scan_before_the_distinct_on() -> None:
    sql = _filter_runs_scan(_TREND_SQL, "2026-03-10", None)
    scan = sql.split("FROM measurement_facts")[1].split("ORDER BY run_id")[0]
    assert "run_started_at >= '2026-03-09'" in scan


def test_bounds_join_an_existing_where() -> None:
    sql = _filter_runs_scan(_TIME_LOSS_SQL, "2026-03-10", "2026-03-12")
    scan = sql.split("FROM measurement_facts")[1].split("ORDER BY run_id")[0]
    assert scan.count("WHERE") == 1
    assert "run_started_at < '2026-03-14'" in scan and "run_ended_at IS NOT NULL" in scan


def test_no_bounds_leaves_the_sql_alone() -> None:
    assert _filter_runs_scan(_TREND_SQL, None, None) == _TREND_SQL
