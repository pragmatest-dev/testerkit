"""The development-phase default of the measurements analytics (D28 P2).

With no phase given, ``development`` is hidden only when the data in view (under the other
filters) holds another phase; a view that holds only ``development`` shows it. Each test scopes
to a unique ``uut_part_number`` so the canonical singleton runs daemon's other data never leaks in.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from tests.test_measurements_query.test_measurements_query_sql import _row, _write_measurements
from tests.test_read_models import _Meas, _synthetic_run


def _runs(part: str, phases: list[str]):
    return [
        _row(
            run_id=f"dev-rule-{uuid4()}",
            uut_part_number=part,
            uut_serial=f"SN-{i}",
            run_started_at=f"2026-01-0{i + 1}T10:00:00",
            run_ended_at=f"2026-01-0{i + 1}T10:05:00",
            value=3.3 + i * 0.01,
            test_phase=phase,
        )
        for i, phase in enumerate(phases)
    ]


def _ingest(part: str, phases: list[str]) -> str:
    runs_dir = resolve_data_dir() / "runs" / "test-dev-rule"
    _write_measurements(runs_dir, _runs(part, phases), filename=f"{part}.parquet")
    return part


def _ingest_failing(part: str, phases: list[str]) -> str:
    """One failed run per phase on consecutive days (event pipeline: carries the steps table)."""
    runs_dir = resolve_data_dir() / "runs" / "test-dev-rule"
    for i, phase in enumerate(phases):
        path, _ = _synthetic_run(
            Path("."),
            [_Meas(value=9.9, outcome="failed")],
            part=part,
            started=datetime(2026, 1, 1 + i, 10, 0, tzinfo=UTC),
            phase=phase,
            outcome="failed",
            output_dir=runs_dir,
        )
        notifier = RunStore()
        try:
            notifier.notify_new_run(path)
        finally:
            notifier.close()
    return part


@pytest.fixture(scope="module")
def mixed_part() -> str:
    """Two production runs and one development run."""
    return _ingest(
        f"TEST-DEVRULE-MIX-{uuid4().hex[:8]}", ["production", "production", "development"]
    )


@pytest.fixture(scope="module")
def dev_only_part() -> str:
    """Two development runs and nothing else."""
    return _ingest(f"TEST-DEVRULE-DEV-{uuid4().hex[:8]}", ["development", "development"])


def test_development_hidden_when_other_phases_exist(mixed_part: str) -> None:
    with MeasurementsQuery() as q:
        overall = q.yield_overall(uut_part_number=mixed_part)
    assert overall is not None
    assert overall.total_runs == 2


def test_only_development_is_shown(dev_only_part: str) -> None:
    with MeasurementsQuery() as q:
        overall = q.yield_overall(uut_part_number=dev_only_part)
    assert overall is not None
    assert overall.total_runs == 2


def test_other_filters_decide_whether_another_phase_exists(
    mixed_part: str, dev_only_part: str
) -> None:
    """The check runs under the other filters: one part's production data does not hide
    another part's development data, and a date window with only development shows it."""
    with MeasurementsQuery() as q:
        both = q.yield_summary(uut_part_number=[mixed_part, dev_only_part])
        window = q.yield_summary(uut_part_number=mixed_part, since="2026-01-03", until="2026-01-03")
    assert {r.test_phase for r in both} == {"production"}  # production exists in view: dev hidden
    assert {r.test_phase for r in window} == {"development"}  # only the third (development) run


def test_explicit_phase_still_wins(mixed_part: str) -> None:
    with MeasurementsQuery() as q:
        dev = q.yield_overall(uut_part_number=mixed_part, test_phase="development")
        every = q.yield_overall(uut_part_number=mixed_part, test_phase="all")
    assert dev is not None and dev.total_runs == 1
    assert every is not None and every.total_runs == 3


def test_ppk_development_hidden_when_other_phases_exist(mixed_part: str) -> None:
    with MeasurementsQuery() as q:
        rows = q.ppk(uut_part_number=mixed_part, min_samples=1)
    assert [r.n for r in rows] == [2]


def test_ppk_only_development_is_shown(dev_only_part: str) -> None:
    with MeasurementsQuery() as q:
        rows = q.ppk(uut_part_number=dev_only_part, min_samples=1)
    assert [r.n for r in rows] == [2]


def test_yield_summary_development_hidden_when_other_phases_exist(mixed_part: str) -> None:
    with MeasurementsQuery() as q:
        rows = q.yield_summary(uut_part_number=mixed_part)
    assert {r.test_phase for r in rows} == {"production"}


def test_yield_summary_only_development_is_shown(dev_only_part: str) -> None:
    with MeasurementsQuery() as q:
        rows = q.yield_summary(uut_part_number=dev_only_part)
    assert {r.test_phase for r in rows} == {"development"}


def test_trend_development_hidden_when_other_phases_exist(mixed_part: str) -> None:
    with MeasurementsQuery() as q:
        rows = q.trend(uut_part_number=mixed_part)
    assert {r.test_phase for r in rows} == {"production"}


def test_trend_only_development_is_shown(dev_only_part: str) -> None:
    with MeasurementsQuery() as q:
        rows = q.trend(uut_part_number=dev_only_part)
    assert {r.test_phase for r in rows} == {"development"}


# Pareto by Part (RunsQuery) and by Step (StepsQuery) follow the same rule: they are what the
# metrics page and ``testerkit metrics pareto --group-by part|step`` call.


@pytest.fixture(scope="module")
def failing_mixed_part() -> str:
    """Two failing production runs and one failing development run."""
    return _ingest_failing(
        f"TEST-DEVRULE-FMIX-{uuid4().hex[:8]}", ["production", "production", "development"]
    )


@pytest.fixture(scope="module")
def failing_dev_only_part() -> str:
    """Two failing development runs and nothing else."""
    return _ingest_failing(f"TEST-DEVRULE-FDEV-{uuid4().hex[:8]}", ["development", "development"])


def _run_pareto_totals(part: str, **kw) -> list[int]:
    with RunsQuery() as q:
        return [r["total"] for r in q.pareto(uut_part_number=part, **kw)]


def _step_pareto_totals(part: str, **kw) -> list[int]:
    with StepsQuery() as q:
        return [r["total"] for r in q.pareto(uut_part_number=part, **kw)]


@pytest.mark.parametrize("totals", [_run_pareto_totals, _step_pareto_totals])
def test_pareto_hides_development_when_other_phases_exist(totals, failing_mixed_part: str) -> None:
    assert totals(failing_mixed_part) == [2]


@pytest.mark.parametrize("totals", [_run_pareto_totals, _step_pareto_totals])
def test_pareto_only_development_is_shown(totals, failing_dev_only_part: str) -> None:
    assert totals(failing_dev_only_part) == [2]


@pytest.mark.parametrize("totals", [_run_pareto_totals, _step_pareto_totals])
def test_pareto_explicit_phase_still_wins(totals, failing_mixed_part: str) -> None:
    assert totals(failing_mixed_part, test_phase="development") == [1]
    assert totals(failing_mixed_part, test_phase="all") == [3]
    assert totals(failing_mixed_part, test_phase=["all"]) == [3]


@pytest.mark.parametrize("totals", [_run_pareto_totals, _step_pareto_totals])
def test_pareto_other_filters_decide_whether_another_phase_exists(
    totals, failing_mixed_part: str
) -> None:
    """A date window holding only the development run shows it."""
    assert totals(failing_mixed_part, since="2026-01-03", until="2026-01-03") == [1]


@pytest.mark.parametrize("totals", [_run_pareto_totals, _step_pareto_totals])
def test_pareto_until_day_is_inclusive(totals, failing_mixed_part: str) -> None:
    """``until`` is a day, like the measurement tabs: a run at 10:00 on the Until day is in.

    The development run starts 2026-01-03 10:00; a timestamp comparison against the bare day
    would stop at midnight and drop it (and its effect on the development check)."""
    assert totals(failing_mixed_part, until="2026-01-03", test_phase="development") == [1]
    assert totals(failing_mixed_part, until="2026-01-02", test_phase="all") == [2]


@pytest.fixture(scope="module")
def errored_production_part() -> str:
    """One failing development run, and one production run that errored before recording any
    measurement. Another phase exists among the runs but not among the measurements."""
    part = f"TEST-DEVRULE-ERR-{uuid4().hex[:8]}"
    runs_dir = resolve_data_dir() / "runs" / "test-dev-rule"
    for i, (phase, meas) in enumerate(
        [
            ("development", _Meas(value=9.9, outcome="failed")),
            ("production", _Meas(records=False)),
        ]
    ):
        path, _ = _synthetic_run(
            Path("."),
            [meas],
            part=part,
            started=datetime(2026, 1, 1 + i, 10, 0, tzinfo=UTC),
            phase=phase,
            outcome="failed" if phase == "development" else "errored",
            output_dir=runs_dir,
        )
        notifier = RunStore()
        try:
            notifier.notify_new_run(path)
        finally:
            notifier.close()
    return part


@pytest.mark.parametrize("totals", [_run_pareto_totals, _step_pareto_totals])
def test_pareto_hides_development_beside_a_run_without_a_reading(
    totals, errored_production_part: str
) -> None:
    """The errored production run counts, so development is hidden. A metric that counts only
    readings sees no other phase."""
    with MeasurementsQuery() as q:
        assert q.development_hidden(uut_part_number=errored_production_part)
        assert not q.only_development_in_view(uut_part_number=errored_production_part)
        assert not q.development_hidden(uut_part_number=errored_production_part, readings_only=True)
        assert q.only_development_in_view(
            uut_part_number=errored_production_part, readings_only=True
        )
    assert totals(errored_production_part) == [1]
