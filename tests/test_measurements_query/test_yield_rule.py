"""The yield rule: attempts, a unit's first attempt, final yield, sequences and phases, and the
``sequence`` filter on every surface.

Runs go through the canonical singleton runs daemon, isolated by a unique
``uut_part_number`` per scenario.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.analysis.measurement_facets import YieldRow
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.api.app import create_api_router
from testerkit.cli import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from testerkit.mcp.tools import metrics_tool
from testerkit.ui.pages.metrics_page import _fetch_yield_data
from tests.test_read_models import _Meas, _synthetic_run

_T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)

# (serial, day, outcome, sequence, phase)
_Run = tuple[str, int, str, str | None, str]


def _ingest(
    runs: list[_Run],
    *,
    station: str = "bench-yr",
    part: str | None = None,
    bench: str | None = "STA-RM-1",
) -> str:
    """A new part (or ``part``) holding ``runs``, each on its day after 2026-03-02 (a later entry
    of the same day runs later)."""
    part = part or f"PN-YR-{uuid4().hex[:8]}"
    notifier = RunStore()
    try:
        for order, (serial, day, outcome, sequence_id, phase) in enumerate(runs):
            path, _ = _synthetic_run(
                Path("."),
                [_Meas(value=1.0, outcome=outcome, records=outcome != "errored")],
                part=part,
                station=station,
                bench=bench,
                serial=serial,
                sequence_id=sequence_id,
                phase=phase,
                started=_T0 + timedelta(days=day, minutes=order),
                outcome=outcome,
                output_dir=resolve_data_dir() / "runs" / "test-yield-rule",
            )
            notifier.notify_new_run(path)
    finally:
        notifier.close()
    return part


def _overall(part: str, **filters) -> YieldRow:
    with MeasurementsQuery() as q:
        row = q.yield_overall(uut_part_number=part, **{"test_phase": "all", **filters})
    assert row is not None
    return row


def _units(row: YieldRow) -> tuple[int, int, int]:
    """Units first tested, passed on the first attempt, passed on any attempt."""
    return row.first_pass_total, row.first_pass_passed, row.final_passed


@pytest.fixture(scope="module")
def two_sequences() -> str:
    """One unit passes ICT and fails FCT."""
    return _ingest(
        [("S1", 0, "passed", "ict", "production"), ("S1", 0, "failed", "fct", "production")]
    )


def test_a_unit_that_fails_one_sequence_is_not_good(two_sequences: str) -> None:
    assert _units(_overall(two_sequences)) == (1, 0, 0)
    assert _units(_overall(two_sequences, sequence_id="ict")) == (1, 1, 1)
    assert _units(_overall(two_sequences, sequence_id=["fct"])) == (1, 0, 0)
    with MeasurementsQuery() as q:
        rows = q.yield_summary(uut_part_number=two_sequences)
    assert {r.sequence_id: r.total_yield for r in rows} == {"ict": 1.0, "fct": 0.0}


def test_phases_as_tests_and_no_sequence_give_the_same_answer() -> None:
    part = _ingest([("S1", 0, "passed", None, "ict"), ("S1", 0, "failed", None, "fct")])
    assert _units(_overall(part)) == (1, 0, 0)
    with MeasurementsQuery() as q:
        rows = q.yield_summary(uut_part_number=part)
    assert {r.test_phase: r.total_yield for r in rows} == {"ict": 1.0, "fct": 0.0}
    assert {r.sequence_id for r in rows} == {"(no sequence)"}


def test_errored_is_an_attempt_and_final_yield_is_eventually_passed() -> None:
    part = _ingest(
        [
            # errored before any reading, then passed, then failed again
            ("S1", 0, "errored", "fct", "production"),
            ("S1", 1, "passed", "fct", "production"),
            ("S1", 2, "failed", "fct", "production"),
            # stopped runs are not attempts
            ("S2", 0, "terminated", "fct", "production"),
            ("S2", 1, "passed", "fct", "production"),
            ("S3", 0, "aborted", "fct", "production"),
        ]
    )
    row = _overall(part)
    assert _units(row) == (2, 1, 2)
    assert (row.total_runs, row.attempts, row.passed, row.errored) == (6, 4, 2, 1)
    assert (row.unique_serials, row.attempt_units, row.units_without_attempt) == (3, 2, 1)
    assert (row.total_yield, row.runs_per_unit) == (0.5, 2.0)


def test_dates_pick_units_by_their_first_attempt() -> None:
    part = _ingest(
        [
            # first tested before the range, retested inside it
            ("OLD", 0, "failed", "fct", "production"),
            ("OLD", 5, "passed", "fct", "production"),
            # first tested inside the range, passes after it
            ("NEW", 5, "failed", "fct", "production"),
            ("NEW", 9, "passed", "fct", "production"),
        ]
    )
    row = _overall(part, since="2026-03-06", until="2026-03-08")
    assert _units(row) == (1, 0, 1)
    assert (row.total_runs, row.attempts, row.passed, row.unique_serials) == (2, 2, 1, 2)
    with MeasurementsQuery() as q:
        days = q.yield_summary(uut_part_number=part, since="2026-03-06", until="2026-03-08")
        trend = q.trend(uut_part_number=part, since="2026-03-06", until="2026-03-08")
    assert [_units(r) for r in days] == [(1, 0, 1)]
    assert [(r.total, r.passed) for r in trend] == [(2, 1)]


def test_a_filter_chooses_first_attempts_and_never_makes_one() -> None:
    part = _ingest([("S1", 0, "failed", "fct", "production")], station="bench-1")
    _ingest([("S1", 1, "passed", "fct", "production")], station="bench-2", part=part)
    bench_2 = _overall(part, station_hostname="bench-2")
    assert _units(bench_2) == (0, 0, 0)
    assert (bench_2.total_runs, bench_2.total_yield) == (1, 1.0)
    assert _units(_overall(part, station_hostname="bench-1")) == (1, 0, 1)
    with MeasurementsQuery() as q:
        rows = q.yield_summary(uut_part_number=part)
    assert sum(r.first_pass_total for r in rows) == _overall(part).first_pass_total == 1


def test_a_step_that_never_passes_brings_rolled_yield_to_zero() -> None:
    part = _ingest([("S1", 0, "passed", "fct", "production")])
    path, _ = _synthetic_run(
        Path("."),
        [_Meas(step_path="sum/never", outcome="failed")],
        part=part,
        serial="S2",
        started=_T0,
        outcome="failed",
        output_dir=resolve_data_dir() / "runs" / "test-yield-rule",
    )
    notifier = RunStore()
    notifier.notify_new_run(path)
    notifier.close()
    assert _overall(part).rty == 0.0


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def test_every_metrics_surface_filters_by_sequence(client: TestClient) -> None:
    part = _ingest(
        [("S1", 0, "failed", "ict", "production"), ("S1", 0, "failed", None, "production")]
    )
    runner = CliRunner()
    for action in ("yield", "pareto", "ppk", "trend", "retest", "time-loss"):
        extra = {"min_samples": 1} if action == "ppk" else {}
        for sequence, found in (("ict", True), ("(no sequence)", True), ("nope", False)):
            args = ["metrics", action, "--uut-part-number", part, "--sequence-id", sequence]
            args += ["--min-samples", "1"] if action == "ppk" else []
            cli = runner.invoke(main, [*args, "--json"])
            assert cli.exit_code == 0, cli.output
            assert bool(json.loads(cli.output)) is found, (action, sequence)
            params = {"uut_part_number": part, "sequence_id": sequence, **extra}
            http = client.get(f"/api/metrics/{action}", params=params).json()["data"]
            assert bool(http) is found, (action, sequence)
            tool = metrics_tool(
                action.replace("-", "_"),
                uut_part_number=part,
                sequence_id=sequence,
                min_samples=1,
            )
            assert bool(tool["data"]) is found
    with RunsQuery() as runs, StepsQuery() as steps:
        assert [r["total"] for r in runs.pareto(uut_part_number=part, sequence_id="ict")] == [1]
        assert [
            r["total"] for r in steps.pareto(uut_part_number=part, sequence_id="(no sequence)")
        ] == [1]
        assert runs.count(uut_part_number=part, sequence_id=["ict", "(no sequence)"]) == 2
        assert {"ict", "(no sequence)"} <= set(runs.distinct_filter_values()["sequence_id"])


def test_runs_without_a_reading_hide_development() -> None:
    """Three production runs that errored before their first reading, seven passed development
    runs of the same sequence, and one passed production run of another."""
    runs: list[_Run] = [(f"E{i}", 0, "errored", "ict", "production") for i in range(3)]
    runs += [(f"D{i}", 0, "passed", "ict", "development") for i in range(7)]
    part = _ingest([*runs, ("F", 0, "passed", "fct", "production")])
    with MeasurementsQuery() as q:
        ict = q.yield_overall(uut_part_number=part, sequence_id="ict")
        overall = q.yield_overall(uut_part_number=part)
        table = q.yield_by_sequence(uut_part_number=part)
        trend = q.trend(uut_part_number=part, sequence_id="ict")
        retest = q.retest(uut_part_number=part, sequence_id="ict")
        time_loss = q.time_loss(uut_part_number=part, sequence_id="ict")
        assert q.development_hidden(uut_part_number=part, sequence_id="ict")
        assert not q.only_development_in_view(uut_part_number=part, sequence_id="ict")
        assert not q.development_hidden(uut_part_number=part, sequence_id="ict", readings_only=True)
    assert ict is not None and overall is not None
    assert (ict.total_runs, _units(ict)) == (3, (3, 0, 0))
    assert (overall.total_runs, _units(overall)) == (4, (4, 1, 1))
    assert {r.sequence_id: (r.total_runs, _units(r)) for r in table} == {
        "fct": (1, (1, 1, 1)),
        "ict": (3, (3, 0, 0)),
    }
    assert [(r.total, r.passed) for r in trend] == [(3, 0)]
    assert [r.total_serials for r in retest] == [3]
    assert [r.test_phase for r in time_loss] == ["production"]
    page = _fetch_yield_data(str(resolve_data_dir()), None, [part], None, None, None)
    assert page is not None
    assert page["by_sequence"] == table
