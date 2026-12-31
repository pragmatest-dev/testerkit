"""A run counts when it is not in development and not a rehearsal (Y292)."""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.analysis.history import load_history
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.metrics import calculate_fpy
from testerkit.analysis.runs_query import RunsQuery
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.read_models import InputSetCellsRequest, InputSetValuesRequest
from testerkit.data.run_counts import run_counts
from testerkit.data.run_store import RunStore
from tests.test_read_models import _Meas, _synthetic_run

_SRC = Path(__file__).parent.parent / "src" / "testerkit"


def test_a_run_counts_outside_development_and_outside_a_rehearsal() -> None:
    assert run_counts("production", None)
    assert run_counts(None, None)
    assert not run_counts("production", True)
    assert not run_counts("development", None)


def test_a_rehearsal_is_no_attempt_and_no_failure_even_when_its_phase_is_named() -> None:
    part = f"TEST-REH-{uuid4().hex[:8]}"
    store = RunStore()
    try:
        for hour, outcome, run_rehearsal in ((10, "failed", True), (11, "passed", None)):
            path, _ = _synthetic_run(
                Path("."),
                [_Meas(value=9.9, outcome=outcome)],
                part=part,
                started=datetime(2026, 1, 1, hour, tzinfo=UTC),
                outcome=outcome,
                output_dir=resolve_data_dir() / "runs" / "test-rehearsal",
                serial=f"SN-{part}",
                run_rehearsal=run_rehearsal,
            )
            store.notify_new_run(path)
    finally:
        store.close()

    with MeasurementsQuery() as q:
        for phase in (None, "production", "all"):
            [summary] = q.yield_summary(uut_part_number=part, test_phase=phase)
            assert (summary.total_runs, summary.first_pass_passed) == (1, 1)
            assert q.pareto(uut_part_number=part, test_phase=phase) == []
            [retest] = q.retest(uut_part_number=part, test_phase=phase)
            assert retest.retested_count == 0
            assert [r.total for r in q.trend(uut_part_number=part, test_phase=phase)] == [1]
        [measured] = q.measurement_identities(uut_part_number=part)
        identity = measured.model_dump(exclude={"uut_part_number", "station_hostname"})
        window = {"since": date(2026, 1, 1), "uut_part_number": part, "test_phase": ["production"]}
        [cell] = q.input_set_cells(InputSetCellsRequest(**identity, **window))
        assert (cell.row_count, cell.run_rehearsal) == (1, None)
        values = InputSetValuesRequest(**identity, **window, input_set_code=cell.input_set_code)
        assert len(q.input_set_values(values)) == 1
    with RunsQuery() as rq:
        assert (
            rq.pareto(group_by="uut_part_number", uut_part_number=part, test_phase="production")
            == []
        )
        rows = rq.list_recent(uut_part_number=part)
    assert sorted(r.run_rehearsal is True for r in rows) == [False, True]


def test_a_run_history_holds_the_runs_that_count_and_the_run_itself() -> None:
    part = f"TEST-REH-{uuid4().hex[:8]}"
    run_ids = []
    store = RunStore()
    try:
        for hour, serial, run_rehearsal in ((10, "A", None), (11, "B", True), (12, "C", True)):
            path, table = _synthetic_run(
                Path("."),
                [_Meas(value=9.9, outcome="failed"), _Meas(name="i_in", value=1.0)],
                part=part,
                started=datetime(2026, 1, 1, hour, tzinfo=UTC),
                outcome="failed",
                output_dir=resolve_data_dir() / "runs" / "test-rehearsal",
                serial=f"{part}-{serial}",
                run_rehearsal=run_rehearsal,
            )
            store.notify_new_run(path)
            run_ids.append(table["run_id"][0].as_py())
    finally:
        store.close()

    # Asked about the second rehearsal, then about the run that counts.
    for asked, in_it in ((run_ids[2], ("A", "C")), (run_ids[0], ("A",))):
        history = load_history(asked)
        assert history is not None
        assert history.readings, history.message
        for shown in (history.readings[0].table, history.overview):
            assert [s for s in "ABC" if f"{part}-{s}" in shown] == list(in_it), shown


def test_first_pass_yield_of_loose_rows_leaves_rehearsals_out() -> None:
    rows = [
        {"run_id": "a", "uut_serial_number": "1", "run_outcome": "failed", "run_rehearsal": True},
        {"run_id": "b", "uut_serial_number": "1", "run_outcome": "passed"},
    ]
    assert calculate_fpy(rows) == 1.0


# The layers that read saved runs. Phase policy (execution, pytest_plugin, prompts) asks
# what a run must meet, not whether it counts.
_READERS = ("analysis", "api", "data", "grafana", "mcp", "reports", "ui")
# ``development`` compared, on either side, or the parts of the counting condition used alone.
_NAME = r"""(['"]development['"]|['"]?\{?\bDEVELOPMENT\b\}?['"]?)"""
_DECIDES = re.compile(
    rf"""(==|!=|<>|\b(?i:in)\b|=(?=\s*'))\s*[(\[{{]*\s*{_NAME}"""
    rf"""|{_NAME}\s*[)\]}}]*\s*(==|!=|<>|\b(not )?in\b)"""
    r"""|_not_(rehearsal|development)_sql"""
)
# Not counting decisions. ``has_dev`` asks whether development is in view, rehearsals already out.
_NOT_COUNTING = {
    ("ui/pages/launch.py", '"development" if test_phase == "development"'),
    ("ui/pages/launch.py", 'if form["run_as"] == "development"'),
    ("ui/pages/launch.py", 'name, form["run_as"] == "development", no_profile=not name'),
    ("analysis/measurements_query.py", "= '{DEVELOPMENT}'{other_filters}) AS has_dev"),
    # The editor of the phases themselves: ``development`` needs no entry and keeps its name.
    ("ui/pages/project/editor_data.py", "for name in declared if name != DEVELOPMENT"),
    ("ui/pages/project/editor_data.py", "if phase == DEVELOPMENT:"),
    ("ui/pages/project/editor_data.py", "if HIDDEN in new or new == DEVELOPMENT or"),
    ("ui/pages/project/editor.py", "rename = None if name == DEVELOPMENT else"),
    ("ui/pages/project/editor.py", "if name != DEVELOPMENT:"),
}


@pytest.mark.parametrize(
    "line",
    [
        'return "only" if phases == {"development"} else "hidden"',
        "WHERE test_phase NOT IN ('development')",
        "if r.test_phase in (DEVELOPMENT,):",
        'if "development" != phase:',
        "kept = [p for p in seen if p != DEVELOPMENT]",
        "f\"WHERE phase != '{DEVELOPMENT}'\"",
        "where.append(_not_development_sql(column))",
    ],
)
def test_the_scan_catches_a_reader_that_decides_for_itself(line: str) -> None:
    assert _DECIDES.search(line)


def test_no_reader_decides_whether_a_run_counts_from_its_phase_alone() -> None:
    found = [
        f"{name}: {line.strip()}"
        for layer in _READERS
        for path in (_SRC / layer).rglob("*.py")
        if (name := path.relative_to(_SRC).as_posix()) != "data/run_counts.py"
        for line in path.read_text().splitlines()
        if _DECIDES.search(line)
        and not any(name == where and text in line for where, text in _NOT_COUNTING)
    ]
    assert not found, "use testerkit.data.run_counts: " + "; ".join(found)


def test_dashboard_yields_statistics_and_counts_leave_rehearsals_out() -> None:
    queries = [
        query
        for path in (_SRC / "grafana" / "dashboards").glob("*.json")
        for panel in json.loads(path.read_text()).get("panels", [])
        for target in panel.get("targets", [])
        if re.search(r"FROM (runs|measurement_values)\b", query := target.get("rawSql", ""))
        and re.search(r"count\(\*\)|stddev\(|SELECT value ", query)
    ]
    assert len(queries) >= 15
    missing = [query for query in queries if "run_rehearsal IS NOT TRUE" not in query]
    assert not missing, missing
