"""Station days over the local index (D28 P1b): the drill-down, the /metrics buckets and the
day label, with runs whose station is not on UTC.

Runs go through the canonical singleton runs daemon (never a per-test daemon), isolated by a
unique ``uut_part_number`` per module.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.data import read_models
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from tests.test_read_models import _Meas, _synthetic_run

# Three runs of one part at a station on Japan time (+540): at 20:00Z on 09-26 it is already
# 05:00 on 09-27 there; and three on Los Angeles time (-420): at 03:00Z on 09-27 it is still
# 20:00 on 09-26. By station day, 09-26 holds the LA runs and 09-27 the Tokyo ones.
_TOKYO = datetime(2026, 9, 26, 20, 0, tzinfo=UTC)
_LA = datetime(2026, 9, 27, 3, 0, tzinfo=UTC)


def _ingest(
    part: str, *, started: datetime, offset: int | None, zone: str | None, host: str
) -> None:
    runs_dir = resolve_data_dir() / "runs" / "test-station-day"
    path, _ = _synthetic_run(
        Path("."),
        [_Meas(value=1.0, vector_index=0, inputs={"vin": 5.0})],
        part=part,
        station=host,
        started=started,
        offset=offset,
        zone=zone,
        output_dir=runs_dir,
        outcome="failed",
    )
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()


@pytest.fixture(scope="module")
def zoned_part() -> str:
    part = f"PN-DAY-{uuid4().hex[:8]}"
    for _ in range(3):
        _ingest(part, started=_TOKYO, offset=540, zone="Asia/Tokyo", host="bench-tokyo")
        _ingest(part, started=_LA, offset=-420, zone="America/Los_Angeles", host="bench-la")
    return part


def _cells_request(part: str, **kw: object) -> read_models.InputSetCellsRequest:
    return read_models.InputSetCellsRequest(
        step_path="sum/step",
        measurement_name="v_out",
        since=date(2026, 9, 20),
        uut_part_number=part,
        **kw,  # type: ignore[arg-type]
    )


def test_day_cells_are_split_by_station_day(zoned_part: str) -> None:
    with MeasurementsQuery() as q:
        days = q.input_set_days(_cells_request(zoned_part))
    by_day = {(d.day, d.station_hostname): d.row_count for d in days}
    assert by_day == {
        (date(2026, 9, 26), "bench-la"): 3,
        (date(2026, 9, 27), "bench-tokyo"): 3,
    }


def test_every_day_cell_drills_to_exactly_its_row_count_at_a_non_zero_offset(
    zoned_part: str,
) -> None:
    with MeasurementsQuery() as q:
        days = q.input_set_days(_cells_request(zoned_part))
        assert days
        for cell in days:
            request = read_models.InputSetValuesRequest.model_validate(
                {
                    **_cells_request(zoned_part).model_dump(),
                    "input_set_code": cell.input_set_code,
                    "day": cell.day,
                    "station_hostname": cell.station_hostname,
                    "measurement_outcome": cell.measurement_outcome,
                }
            )
            rows = q.input_set_values(request)
            assert len(rows) == cell.row_count, (cell.day, cell.station_hostname)


def test_window_bounds_are_station_days_passed_through(zoned_part: str) -> None:
    # `since` = 09-27 keeps only the station-day-09-27 cell: the Tokyo runs (UTC date 09-26
    # for all of them, so a UTC cut would drop them and keep the LA runs, whose UTC date is 09-27).
    with MeasurementsQuery() as q:
        days = q.input_set_days(_cells_request(zoned_part))
        later = q.input_set_days(
            _cells_request(zoned_part).model_copy(update={"since": date(2026, 9, 27)})
        )
        earlier = q.input_set_days(
            _cells_request(zoned_part).model_copy(update={"until": date(2026, 9, 26)})
        )
    assert {d.station_hostname for d in later} == {"bench-tokyo"}
    assert {d.station_hostname for d in earlier} == {"bench-la"}
    assert len(days) == len(later) + len(earlier)


def test_metrics_daily_buckets_follow_station_days(zoned_part: str) -> None:
    with MeasurementsQuery() as q:
        rows = q.trend(uut_part_number=zoned_part, test_phase="all", since="2026-09-20")
    # Yield trend rows are keyed by (station, day): LA runs on 09-26, Tokyo runs on 09-27.
    days = {(r.station_hostname, str(r.period)) for r in rows}
    assert days == {("bench-la", "2026-09-26"), ("bench-tokyo", "2026-09-27")}


def test_metrics_since_and_until_are_station_days(zoned_part: str) -> None:
    with MeasurementsQuery() as q:
        la_only = q.trend(uut_part_number=zoned_part, test_phase="all", until="2026-09-26")
        tokyo_only = q.trend(uut_part_number=zoned_part, test_phase="all", since="2026-09-27")
        weekly = q.trend(uut_part_number=zoned_part, test_phase="all", period="week")
        overall = q.yield_overall(uut_part_number=zoned_part, test_phase="all", since="2026-09-27")
    assert {r.station_hostname for r in la_only} == {"bench-la"}
    assert {r.station_hostname for r in tokyo_only} == {"bench-tokyo"}
    # 2026-09-26 and 09-27 are a Saturday and a Sunday: one ISO week (Mon 09-21) on station days.
    assert {str(r.period) for r in weekly} == {"2026-09-21"}
    assert overall is not None and overall.total_runs == 3


def test_pareto_by_part_and_by_step_cut_on_station_days(zoned_part: str) -> None:
    with RunsQuery() as q:
        by_station = q.pareto(
            group_by="station_hostname",
            uut_part_number=zoned_part,
            test_phase="all",
            until="2026-09-26",
        )
        assert {r["bucket"]: r["total"] for r in by_station} == {"bench-la": 3}
        later = q.pareto(
            group_by="station_hostname",
            uut_part_number=zoned_part,
            test_phase="all",
            since="2026-09-27",
        )
        assert {r["bucket"]: r["total"] for r in later} == {"bench-tokyo": 3}
    with StepsQuery() as q:
        steps = q.pareto(uut_part_number=zoned_part, test_phase="all", until="2026-09-26")
        assert sum(r["failed_count"] for r in steps) == 3
        steps = q.pareto(uut_part_number=zoned_part, test_phase="all", since="2026-09-27")
        assert sum(r["failed_count"] for r in steps) == 3


def test_label_names_the_zones_of_the_stations_in_view(zoned_part: str) -> None:
    with MeasurementsQuery() as q:
        both = q.station_day_label(uut_part_number=zoned_part)
        la = q.station_day_label(uut_part_number=zoned_part, station_hostname="bench-la")
        nowhere = q.station_day_label(uut_part_number=zoned_part, station_hostname="nowhere")
    assert both.label == "Day (each station's local time)"
    assert la.label == "Day (station time, America/Los_Angeles)"
    assert nowhere.label == "UTC day"


def test_label_takes_lists_of_stations_and_parts() -> None:
    # Three stations in three zones; a fourth run of another part.
    part = f"PN-DAY-LIST-{uuid4().hex[:8]}"
    other = f"PN-DAY-LIST-OTHER-{uuid4().hex[:8]}"
    for host, offset, zone in (
        ("bench-la", -420, "America/Los_Angeles"),
        ("bench-tokyo", 540, "Asia/Tokyo"),
        ("bench-berlin", 120, "Europe/Berlin"),
    ):
        _ingest(part, started=_LA, offset=offset, zone=zone, host=host)
    _ingest(other, started=_LA, offset=-300, zone="America/Chicago", host="bench-la")
    with MeasurementsQuery() as q:
        two = q.station_day_label(
            uut_part_number=part, station_hostname=["bench-la", "bench-tokyo"]
        )
        one = q.station_day_label(uut_part_number=part, station_hostname=["bench-la"])
        assert two.label == "Day (each station's local time)"
        assert one.label == "Day (station time, America/Los_Angeles)"
        # Two stations that share a zone name are one zone: Berlin plus none other.
        assert (
            q.station_day_label(
                uut_part_number=part, station_hostname=["bench-berlin", "nowhere"]
            ).label
            == "Day (station time, Europe/Berlin)"
        )
        # Parts narrow the same way; an empty list means no filter.
        both = q.station_day_label(uut_part_number=[part, other], station_hostname="bench-la")
        assert both.label == "Day (each station's local time)"
        assert q.station_day_label(uut_part_number=[part], station_hostname=[]).label == (
            "Day (each station's local time)"
        )


def test_label_is_scoped_to_the_since_until_window() -> None:
    # One pre-upgrade run (no offset) on 2026-08-01 and one zoned run on station day 09-26.
    part = f"PN-DAY-WINDOW-{uuid4().hex[:8]}"
    _ingest(
        part,
        started=datetime(2026, 8, 1, 12, 0, tzinfo=UTC),
        offset=None,
        zone=None,
        host="bench-la",
    )
    _ingest(part, started=_LA, offset=-420, zone="America/Los_Angeles", host="bench-la")
    zoned = "Day (station time, America/Los_Angeles)"
    with MeasurementsQuery() as q:
        assert (
            q.station_day_label(uut_part_number=part).label == f"{zoned[:-1]}; older runs in UTC)"
        )
        # The old run is outside the window: no suffix.
        assert q.station_day_label(uut_part_number=part, since="2026-09-20").label == zoned
        # Both inside: the suffix returns.
        both = q.station_day_label(uut_part_number=part, since="2026-07-01", until="2026-09-30")
        assert both.label == f"{zoned[:-1]}; older runs in UTC)"
        # Only the old run in the window: UTC day.
        assert q.station_day_label(uut_part_number=part, until="2026-08-31").label == "UTC day"
        # The bounds are station days: 09-26 holds the LA run (UTC date 09-27).
        assert q.station_day_label(uut_part_number=part, until="2026-09-26").label.endswith("UTC)")
        assert q.station_day_label(uut_part_number=part, since="2026-09-27").label == "UTC day"


def test_runs_without_an_offset_stay_on_their_utc_day() -> None:
    part = f"PN-DAY-NOOFF-{uuid4().hex[:8]}"
    _ingest(part, started=_LA, offset=None, zone=None, host="bench-old")
    with MeasurementsQuery() as q:
        (cell,) = q.input_set_days(_cells_request(part))
        assert cell.day == date(2026, 9, 27)  # the UTC date of 03:00Z
        assert q.station_day_label(uut_part_number=part).label == "UTC day"
