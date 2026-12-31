"""``--since`` / ``--until`` select the same runs in ``testerkit metrics`` as in ``testerkit runs``.

The computer and the station are seven hours behind UTC, so an evening there is already the
next day in UTC. Runs go through the canonical runs daemon, isolated by a unique part number.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from click.testing import CliRunner

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.cli import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from testerkit.ui.pages.metrics_page import _fetch_run_level_counts
from tests.test_read_models import _Meas, _synthetic_run

# Serial -> start. Local time is UTC-7: Thursday 2026-03-12 at 01:00, 16:00, 17:52 and 23:30.
# The first two are on the 12th in UTC too, the last two are already on the 13th there.
_STARTS = {
    "night": datetime(2026, 3, 12, 8, 0, tzinfo=UTC),
    "afternoon": datetime(2026, 3, 12, 23, 0, tzinfo=UTC),
    "evening": datetime(2026, 3, 13, 0, 52, tzinfo=UTC),
    "late": datetime(2026, 3, 13, 6, 30, tzinfo=UTC),
}


@pytest.fixture(autouse=True)
def _utc_minus_7(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "Etc/GMT+7")
    monkeypatch.delenv("TESTERKIT_UTC", raising=False)
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture(scope="module")
def window_part() -> str:
    name = f"PN-WINDOW-{uuid4().hex[:8]}"
    runs_dir = resolve_data_dir() / "runs" / "test-time-window"
    for serial, started in _STARTS.items():
        path, _ = _synthetic_run(
            Path("."),
            [_Meas(value=9.9, outcome="failed")],
            part=name,
            serial=serial,
            started=started,
            offset=-420,
            zone="Etc/GMT+7",
            output_dir=runs_dir,
            outcome="failed",
        )
        notifier = RunStore()
        try:
            notifier.notify_new_run(path)
        finally:
            notifier.close()
    return name


def _listed(part: str, *window: str) -> set[str]:
    """The serials ``testerkit runs`` lists."""
    result = CliRunner().invoke(main, ["runs", "--uut-part-number", part, *window])
    assert result.exit_code == 0, result.output
    return {serial for serial in _STARTS if f" {serial} " in result.output}


def _metric(part: str, command: str, *args: str) -> list[dict]:
    result = CliRunner().invoke(
        main,
        ["metrics", command, "--uut-part-number", part, "--test-phase", "all", *args, "--json"],
    )
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


@pytest.mark.parametrize(
    ("window", "expected"),
    [
        # After UTC midnight, still the 12th here.
        (("--since", "2026-03-12T17:30:00"), {"evening", "late"}),
        # Before UTC midnight.
        (("--since", "2026-03-12T16:59:30"), {"evening", "late"}),
        (("--until", "2026-03-12T01:00:00"), {"night"}),
        (("--since", "2026-03-12"), {"night", "afternoon", "evening", "late"}),
        (("--since", "2026-03-13"), set()),
        # A date includes its day, so the run at 23:30 local time counts.
        (("--until", "2026-03-12"), {"night", "afternoon", "evening", "late"}),
        (("--until", "2026-03-11"), set()),
        (("--until", "2026-03-12", "--utc"), {"night", "afternoon"}),
        (("--since", "2026-03-13", "--utc"), {"evening", "late"}),
        (("--since", "2026-03-12T23:30:00+00:00"), {"evening", "late"}),
    ],
)
def test_metrics_counts_the_runs_that_runs_lists(
    window_part: str, window: tuple[str, ...], expected: set[str]
) -> None:
    part = window_part
    assert _listed(part, *window) == expected
    n = len(expected)
    assert sum(r["total_runs"] for r in _metric(part, "yield", *window)) == n
    assert sum(r["total"] for r in _metric(part, "trend", *window)) == n
    assert sum(r["total_serials"] for r in _metric(part, "retest", *window)) == n
    assert bool(_metric(part, "time-loss", *window)) is bool(n)
    assert sum(r["n"] for r in _metric(part, "ppk", "--min-samples", "1", *window)) == n
    for group_by, key in (("part", "total"), ("step", "total"), ("measurement", "total")):
        rows = _metric(part, "pareto", "--group-by", group_by, *window)
        assert sum(r[key] for r in rows) == n, group_by


@pytest.mark.parametrize(
    ("zone", "day", "n"),
    [
        ("Etc/GMT+7", "2026-03-11", 0),
        ("Etc/GMT+7", "2026-03-12", 4),
        # Nine hours ahead of UTC: only the first run started on the 12th by that clock.
        ("Etc/GMT-9", "2026-03-11", 0),
        ("Etc/GMT-9", "2026-03-12", 1),
        ("Etc/GMT-9", "2026-03-13", 4),
    ],
)
def test_an_until_date_includes_that_day_on_this_computer(
    window_part: str, monkeypatch: pytest.MonkeyPatch, zone: str, day: str, n: int
) -> None:
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    assert len(_listed(window_part, "--until", day)) == n
    assert sum(r["total_runs"] for r in _metric(window_part, "yield", "--until", day)) == n
    for group_by in ("part", "step", "measurement"):
        rows = _metric(window_part, "pareto", "--group-by", group_by, "--until", day)
        assert sum(r["total"] if "total" in r else r["total_count"] for r in rows) == n
    if zone == "Etc/GMT-9" and day == "2026-03-12":
        # Both ends are the same clock's day.
        rows = _metric(window_part, "yield", "--since", day, "--until", day)
        assert sum(r["total_runs"] for r in rows) == 1


@pytest.mark.parametrize("period", ["week", "month"])
@pytest.mark.parametrize("command", ["yield", "trend", "retest", "time-loss"])
def test_a_period_that_starts_before_the_window_shows_the_runs_inside(
    window_part: str, command: str, period: str
) -> None:
    part = window_part
    # One day's window, Thursday: the week began on Monday the 9th, the month on the 1st.
    rows = _metric(
        part, command, "--period", period, "--since", "2026-03-12", "--until", "2026-03-12"
    )
    assert [r["period"] for r in rows] == ["2026-03-09" if period == "week" else "2026-03-01"]
    if command == "yield":
        assert rows[0]["total_runs"] == 4


def test_a_bare_date_stays_a_station_day_and_a_time_an_instant(window_part: str) -> None:
    """The HTTP API, the MCP tool and Python: a date is the station's day, itself included."""
    part = window_part
    with MeasurementsQuery() as q:
        day = q.yield_overall(
            uut_part_number=part, test_phase="all", since="2026-03-12", until="2026-03-12"
        )
        instant = q.yield_overall(
            uut_part_number=part, test_phase="all", since="2026-03-13T00:00:00+00:00"
        )
    assert day is not None and day.total_runs == 4
    assert instant is not None and instant.total_runs == 2
    with RunsQuery() as runs, StepsQuery() as steps:
        for rows in (
            runs.pareto(uut_part_number=part, test_phase="all", since="2026-03-13T00:00:00"),
            steps.pareto(uut_part_number=part, test_phase="all", since="2026-03-13T00:00:00"),
        ):
            assert [r["total"] for r in rows] == [2]


@pytest.mark.parametrize(
    ("since", "until", "n"),
    [
        (None, "2026-03-12", 4),
        ("2026-03-12", "2026-03-12", 4),
        (None, "2026-03-11", 0),
        # A date with a time is that moment, UTC without an offset.
        (None, "2026-03-13T00:52:00", 3),
        ("2026-03-13T00:52:00", None, 2),
        (None, "2026-03-12T17:52:00-07:00", 3),
    ],
)
def test_python_lists_and_counts_the_runs_of_a_date(
    window_part: str, since: str | None, until: str | None, n: int
) -> None:
    with RunsQuery() as q:
        assert len(q.list_recent(uut_part_number=window_part, since=since, until=until)) == n
        assert q.count(uut_part_number=window_part, since=since, until=until) == n


def test_the_metrics_screen_counts_the_runs_of_the_until_date(window_part: str) -> None:
    counts = _fetch_run_level_counts(
        str(resolve_data_dir()), "all", window_part, None, "2026-03-12", "2026-03-12"
    )
    assert counts["failed"] == 4
