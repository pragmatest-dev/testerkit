"""UUT History lists the other runs of one unit: serial number and part number."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import duckdb
import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.ui.pages.results.detail import _load_unit_history
from testerkit.ui.shared import services


@pytest.fixture
def add_run(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Adds a run to a ``runs`` table in memory that the page's run query reads."""
    db = duckdb.connect()
    db.execute(
        "CREATE TABLE runs (run_id VARCHAR, uut_serial_number VARCHAR, "
        "uut_part_number VARCHAR, started_at TIMESTAMP, ended_at TIMESTAMP)"
    )

    class Runs(RunsQuery):
        def __init__(self) -> None:
            pass

        def _query_dicts(self, sql: str) -> list[dict[str, Any]]:
            result = db.execute(sql)
            names = [column[0] for column in result.description]
            return [dict(zip(names, row, strict=True)) for row in result.fetchall()]

        def close(self) -> None:
            pass

    monkeypatch.setattr(services, "RunsQuery", Runs)

    def add(run_id: str, serial: str, part: str | None) -> None:
        count = len(db.execute("SELECT run_id FROM runs").fetchall())
        at = datetime(2026, 3, 10) + timedelta(minutes=count)
        db.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?)", [run_id, serial, part, at, at])

    return add


def _shown(run_id: str) -> services.RunSummary:
    (run,) = [r for r in services.list_all_runs(100) if r.test_run_id == run_id]
    return run


def test_history_lists_the_runs_of_one_unit(add_run: Any) -> None:
    add_run("oldest", "SN1", "A")
    add_run("other-part", "SN1", "B")
    add_run("newer", "SN1", "A")
    for number in range(3):  # runs of other units, newer than the oldest
        add_run(f"unit-{number}", "SN2", "A")
    add_run("own", "SN1", "A")
    shown = [_shown("own")]

    history = _load_unit_history(shown, limit=2)
    assert [r.test_run_id for r in history.runs] == ["newer", "oldest"]
    assert history.more == []

    history = _load_unit_history(shown, limit=1)
    assert [r.test_run_id for r in history.runs] == ["newer"]
    assert history.more == ["SN1"]


def test_a_run_without_a_part_number_lists_the_runs_without_one(add_run: Any) -> None:
    add_run("older", "SN1", None)
    add_run("with-part", "SN1", "A")
    add_run("newer", "SN1", "")
    add_run("own", "SN1", None)
    shown = [_shown("own")]

    history = _load_unit_history(shown)
    assert [r.test_run_id for r in history.runs] == ["newer", "older"]
    assert history.more == []
    assert _load_unit_history(shown, limit=1).more == ["SN1"]
