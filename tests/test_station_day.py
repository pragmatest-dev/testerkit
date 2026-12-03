"""D28 P1b — summary days are the station's local calendar date.

The day of a run is `date(run_started_at + station_utc_offset_minutes)`, computed on the UTC
instant (UTC when the offset is null) and independent of any session time zone. Pure DuckDB
over real run Parquet from the event pipeline: no daemon, no data dir.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from testerkit.analysis.measurements_query import _TREND_SQL, _build_where, _period_col
from testerkit.data import read_models
from testerkit.data._runs_duckdb_daemon import (
    _bulk_insert_measurement_rows,
    _bulk_insert_runs,
    _bulk_insert_steps,
    _create_inflight_tables,
    _create_views,
    _ensure_schema,
)
from tests.test_read_models import (
    _Meas,
    _single_set,
    _summary,
    _synthetic_run,
    _synthetic_run_table,
)


def _station_day(instant: datetime, offset: int | None, *, session_zone: str) -> date:
    con = duckdb.connect()
    try:
        con.execute(f"SET TimeZone='{session_zone}'")
        con.execute("CREATE TABLE t (started TIMESTAMPTZ, off INTEGER)")
        con.execute("INSERT INTO t VALUES (?, ?)", [instant, offset])
        expr = read_models.station_day_expr("started", "off")
        return con.execute(f"SELECT {expr} FROM t").fetchone()[0]  # type: ignore[index]
    finally:
        con.close()


# (instant UTC, offset minutes, expected station day)
_DAY_CASES = [
    # Los Angeles summer, -07:00: 02:00Z is still the previous local evening.
    (datetime(2026, 7, 2, 2, 0, tzinfo=UTC), -420, date(2026, 7, 1)),
    # Tokyo, +09:00: 20:00Z is already the next local morning.
    (datetime(2026, 7, 1, 20, 0, tzinfo=UTC), 540, date(2026, 7, 2)),
    # Nepal +05:45 and India +05:30: 18:15Z / 18:30Z cross local midnight exactly.
    (datetime(2026, 7, 1, 18, 14, tzinfo=UTC), 345, date(2026, 7, 1)),
    (datetime(2026, 7, 1, 18, 15, tzinfo=UTC), 345, date(2026, 7, 2)),
    (datetime(2026, 7, 1, 18, 29, tzinfo=UTC), 330, date(2026, 7, 1)),
    (datetime(2026, 7, 1, 18, 30, tzinfo=UTC), 330, date(2026, 7, 2)),
    # The extremes: -12:00 and +14:00.
    (datetime(2026, 7, 1, 11, 59, tzinfo=UTC), -720, date(2026, 6, 30)),
    (datetime(2026, 7, 1, 12, 0, tzinfo=UTC), -720, date(2026, 7, 1)),
    (datetime(2026, 7, 1, 9, 59, tzinfo=UTC), 840, date(2026, 7, 1)),
    (datetime(2026, 7, 1, 10, 0, tzinfo=UTC), 840, date(2026, 7, 2)),
    # No offset recorded: the UTC day.
    (datetime(2026, 7, 1, 23, 30, tzinfo=UTC), None, date(2026, 7, 1)),
    (datetime(2026, 7, 2, 0, 30, tzinfo=UTC), None, date(2026, 7, 2)),
]


@pytest.mark.parametrize("session_zone", ["America/Denver", "Asia/Tokyo", "UTC"])
@pytest.mark.parametrize(("instant", "offset", "expected"), _DAY_CASES)
def test_station_day_expr_is_the_local_date_whatever_the_session_zone(
    instant: datetime, offset: int | None, expected: date, session_zone: str
) -> None:
    assert _station_day(instant, offset, session_zone=session_zone) == expected


def test_station_day_expr_has_a_bigquery_form_with_the_same_shape() -> None:
    duck = read_models.station_day_expr("run_started_at", "station_utc_offset_minutes")
    bq = read_models.station_day_expr(
        "run_started_at", "station_utc_offset_minutes", dialect="bigquery"
    )
    assert "COALESCE(station_utc_offset_minutes, 0)" in duck
    assert "COALESCE(station_utc_offset_minutes, 0)" in bq
    assert "MINUTE" in duck and "MINUTE" in bq
    assert "TIMESTAMP_ADD(run_started_at" in bq
    assert "timezone('UTC', run_started_at)" in duck
    assert "AS DATE" in duck and "AS DATE" in bq


# -- the per-run summary day ---------------------------------------------------------------


def _summary_day(tmp_path: Path, started: datetime, offset: int | None) -> date:
    (row,) = _summary(tmp_path, _single_set(), started=started, offset=offset)
    return row.day


def test_summary_day_is_the_station_day_of_the_runs_own_offset(tmp_path: Path) -> None:
    late = datetime(2026, 9, 27, 3, 0, tzinfo=UTC)
    assert _summary_day(tmp_path, late, -420) == date(2026, 9, 26)
    assert _summary_day(tmp_path, late, None) == date(2026, 9, 27)
    evening = datetime(2026, 9, 26, 20, 0, tzinfo=UTC)
    assert _summary_day(tmp_path, evening, 540) == date(2026, 9, 27)


@pytest.mark.parametrize("session_zone", ["America/Denver", "Asia/Tokyo"])
def test_summary_day_ignores_the_duckdb_session_time_zone(
    tmp_path: Path, session_zone: str
) -> None:
    started = datetime(2026, 9, 26, 23, 30, tzinfo=UTC)
    table = _synthetic_run_table(tmp_path, _single_set(), started=started, offset=-420)
    con = duckdb.connect()
    try:
        con.execute(f"SET TimeZone='{session_zone}'")
        con.register("run_src", table)
        src = "(SELECT *, '' AS filename FROM run_src)"
        day = con.sql(read_models.measurements_run_summary_select(src)).to_arrow_table()
        assert day.column("day").to_pylist()[0] == date(2026, 9, 26)
    finally:
        con.close()


# 2026-11-01 America/Los_Angeles falls back at 09:00Z (02:00 PDT -> 01:00 PST); 2026-03-08 it
# springs forward at 10:00Z. Two runs on the same local date, on either side of the switch.
# (instant UTC, true offset, local date, the stale offset a switch-blind capture would use,
#  the date that stale offset gives)
_DST_RUNS = [
    # fall back: 01:30 PDT, and 23:30 PST the same local date (a stale -420 gives 00:30 Nov 2)
    (datetime(2026, 11, 1, 8, 30, tzinfo=UTC), -420, date(2026, 11, 1), -480, date(2026, 11, 1)),
    (datetime(2026, 11, 2, 7, 30, tzinfo=UTC), -480, date(2026, 11, 1), -420, date(2026, 11, 2)),
    # spring forward: 01:30 PST, 23:30 PDT the same local date, then 00:30 PDT the next date
    # (a stale -480 gives 23:30 the evening before)
    (datetime(2026, 3, 8, 9, 30, tzinfo=UTC), -480, date(2026, 3, 8), -420, date(2026, 3, 8)),
    (datetime(2026, 3, 9, 6, 30, tzinfo=UTC), -420, date(2026, 3, 8), -480, date(2026, 3, 8)),
    (datetime(2026, 3, 9, 7, 30, tzinfo=UTC), -420, date(2026, 3, 9), -480, date(2026, 3, 8)),
]


@pytest.mark.parametrize(("instant", "offset", "local", "stale", "stale_day"), _DST_RUNS)
def test_runs_either_side_of_a_dst_switch_land_on_their_own_local_day(
    tmp_path: Path, instant: datetime, offset: int, local: date, stale: int, stale_day: date
) -> None:
    assert _summary_day(tmp_path, instant, offset) == local
    # The control: the same instant with the other side's offset is bucketed wrongly.
    assert _summary_day(tmp_path, instant, stale) == stale_day


def test_a_session_can_span_a_dst_change_two_runs_two_offsets(tmp_path: Path) -> None:
    before = _summary(
        tmp_path, _single_set(), started=datetime(2026, 11, 1, 8, 30, tzinfo=UTC), offset=-420
    )
    after = _summary(
        tmp_path, _single_set(), started=datetime(2026, 11, 1, 10, 30, tzinfo=UTC), offset=-480
    )
    assert before[0].day == after[0].day == date(2026, 11, 1)


# -- the offset reaches every row that carries the run -------------------------------------


def test_offset_and_zone_reach_the_run_row_and_the_at_rest_rows(tmp_path: Path) -> None:
    table = _synthetic_run_table(
        tmp_path,
        [_Meas(inputs={"vin": 5.0})],
        offset=345,
        zone="Asia/Kathmandu",
    )
    derived = read_models.derive_run(table)
    holders: list[Any] = [
        derived.run,
        derived.runs_at_rest[0],
        derived.steps_at_rest[0],
        derived.measurements_at_rest[0],
    ]
    for holder in holders:
        assert holder.station_utc_offset_minutes == 345, type(holder).__name__
        assert holder.station_timezone == "Asia/Kathmandu", type(holder).__name__


def test_run_without_a_recorded_offset_carries_nulls(tmp_path: Path) -> None:
    derived = read_models.derive_run(_synthetic_run_table(tmp_path, [_Meas()]))
    assert derived.run.station_utc_offset_minutes is None
    assert derived.run.station_timezone is None
    assert derived.measurements_at_rest[0].station_utc_offset_minutes is None


# -- the day label -------------------------------------------------------------------------


def _label(*rows: tuple[str | None, int | None, str | None]) -> str:
    return read_models.station_day_label(
        [
            read_models.StationTimeRow(
                station_hostname=host, station_utc_offset_minutes=offset, station_timezone=zone
            )
            for host, offset, zone in rows
        ]
    ).label


_LA = "America/Los_Angeles"


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        # no offset recorded anywhere: the UTC day
        ([], "UTC day"),
        ([("b1", None, None), ("b2", None, _LA)], "UTC day"),
        # one name, however many offsets it had (a DST change in the window)
        ([("b1", -420, _LA)], "Day (station time, America/Los_Angeles)"),
        ([("b1", -420, _LA), ("b1", -480, _LA)], "Day (station time, America/Los_Angeles)"),
        ([("b1", -420, _LA), ("b2", -420, _LA)], "Day (station time, America/Los_Angeles)"),
        # runs with no offset sit on UTC days beside those that have one: the label says so
        (
            [("b1", -420, _LA), ("b1", None, None)],
            "Day (station time, America/Los_Angeles; older runs in UTC)",
        ),
        (
            [("b1", -420, _LA), ("b2", 540, "Asia/Tokyo"), ("b3", None, None)],
            "Day (each station's local time; older runs in UTC)",
        ),
        (
            [("b1", 330, None), ("b2", None, None)],
            "Day (station time, UTC+05:30; older runs in UTC)",
        ),
        (
            [("b1", -420, None), ("b1", -480, None), ("b1", None, None)],
            "Day (station time; older runs in UTC)",
        ),
        # a named station and an unnamed one on another offset: the name is not everyone's
        ([("b1", -420, _LA), ("b2", 345, None)], "Day (each station's local time)"),
        # offset only, one offset
        ([("b1", -420, None)], "Day (station time, UTC−07:00)"),
        ([("b1", 345, None)], "Day (station time, UTC+05:45)"),
        ([("b1", 330, None), ("b2", 330, None)], "Day (station time, UTC+05:30)"),
        ([("b1", 0, None)], "Day (station time, UTC+00:00)"),
        # offsets that differ across a DST change, no name: one station
        ([("b1", -420, None), ("b1", -480, None)], "Day (station time)"),
        # several zones
        ([("b1", -420, _LA), ("b2", 540, "Asia/Tokyo")], "Day (each station's local time)"),
        ([("b1", -420, None), ("b2", 540, None)], "Day (each station's local time)"),
    ],
)
def test_day_label_rule(
    rows: list[tuple[str | None, int | None, str | None]], expected: str
) -> None:
    assert _label(*rows) == expected


# -- raw values and /metrics buckets over the daemon's own schema --------------------------

# Tokyo (+540) at 20:00Z on Sat 09-26 is Sun 09-27 05:00 there; Los Angeles (-420) at 03:00Z on
# Mon 09-28 is Sun 09-27 20:00 there, a week earlier than the UTC date puts it.
_TOKYO_RUN = datetime(2026, 9, 26, 20, 0, tzinfo=UTC)
_LA_RUN = datetime(2026, 9, 28, 3, 0, tzinfo=UTC)


def _index_runs(con: duckdb.DuckDBPyConnection, tmp_path: Path) -> str:
    """Index a Tokyo and a Los Angeles run as the daemon does; return the input set's code."""
    code = ""
    for started, offset, zone, host in (
        (_TOKYO_RUN, 540, "Asia/Tokyo", "bench-tokyo"),
        (_LA_RUN, -420, "America/Los_Angeles", "bench-la"),
    ):
        path, table = _synthetic_run(
            tmp_path,
            _single_set(),
            started=started,
            offset=offset,
            zone=zone,
            station=host,
            output_dir=tmp_path / host,
        )
        fkey = str(path)
        _bulk_insert_runs(con, [fkey])
        _bulk_insert_steps(con, [fkey])
        _bulk_insert_measurement_rows(con, fkey)
        code = read_models.derive_run(table).measurements_run_summary[0].input_set_code
    return code


@pytest.mark.parametrize("session_zone", ["America/Denver", "Asia/Tokyo", "UTC"])
def test_raw_values_and_metrics_buckets_ignore_the_session_time_zone(
    tmp_path: Path, session_zone: str
) -> None:
    con = duckdb.connect(":memory:")
    try:
        con.execute(f"SET TimeZone='{session_zone}'")
        _ensure_schema(con)
        _create_inflight_tables(con)
        _create_views(con)
        code = _index_runs(con, tmp_path)

        def raw_rows(day: date) -> int:
            request = read_models.InputSetValuesRequest(
                step_path="sum/step",
                measurement_name="v_out",
                input_set_code=code,
                since=date(2026, 9, 1),
                day=day,
            )
            return len(con.execute(read_models.local_input_set_values_select(request)).fetchall())

        # Tokyo's run is on 09-27 (its UTC date is 09-26); LA's on 09-27 (its UTC date is 09-28)
        assert raw_rows(date(2026, 9, 27)) == 2
        assert raw_rows(date(2026, 9, 26)) == 0
        assert raw_rows(date(2026, 9, 28)) == 0

        def trend(period: str) -> dict[str, date]:
            sql = _TREND_SQL.format(
                period_expr=_period_col(period),
                where=_build_where(since="2026-09-01"),
            )
            return {row[1]: row[3] for row in con.execute(sql).fetchall()}

        assert trend("day") == {"bench-tokyo": date(2026, 9, 27), "bench-la": date(2026, 9, 27)}
        # both Sunday 09-27 locally: the week of Monday 09-21 (LA's UTC date is Monday 09-28)
        assert trend("week") == {"bench-tokyo": date(2026, 9, 21), "bench-la": date(2026, 9, 21)}
    finally:
        con.close()
