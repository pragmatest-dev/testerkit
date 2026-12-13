"""The Results page names refused runs and lets the operator try adding them again (Y218 163)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.analysis.runs_query import RefusedRun, RefusedRunFiles
from testerkit.data._run_refusals import RefusalReason
from testerkit.data.refused_runs import (
    TryAddingAgainOutcome,
    TryAddingAgainResult,
    TryAddingAgainRun,
)
from testerkit.ui.shared import services

_MAIN = Path(__file__).parent / "results_page_main.py"

_RUN = RefusedRun(
    run_id="ab12cd34",
    started_at=datetime(2026, 12, 1, 10, 15, tzinfo=UTC),
    uut_serial_number="SN-SHOWN-7",
    project_name="demo",
    station_name="bench-1",
    reason=RefusalReason.NOT_STORED,
    error="permission denied: [Errno 13]",
    file="2026-12-01/20261201T101500Z_ab12cd34_SN-SHOWN-7.parquet",
    file_path="/secret/data/runs/2026-12-01/20261201T101500Z_ab12cd34_SN-SHOWN-7.parquet",
)


@pytest.fixture
def refused(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every run file refused (empty list), one run "not added"; records the button press."""
    calls: list[str] = []
    monkeypatch.setattr(services, "get_recent_runs", lambda **_: [])
    monkeypatch.setattr(services, "count_recent_runs", lambda **_: 0)
    monkeypatch.setattr(services, "get_refused_run_files", lambda: RefusedRunFiles(not_stored=1))
    monkeypatch.setattr(services, "get_refused_runs", lambda: [_RUN])

    def try_again() -> TryAddingAgainResult:
        calls.append("tried")
        return TryAddingAgainResult(
            added=1,
            runs=[
                TryAddingAgainRun(file=_RUN.file, outcome=TryAddingAgainOutcome.ADDED),
            ],
        )

    monkeypatch.setattr(services, "try_refused_runs_again", try_again)
    return calls


async def test_the_banner_offers_show_runs_and_no_table_until_asked(refused: list[str]) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/results")
        await user.should_see("could not be added to the results list", retries=50)
        await user.should_see("Show runs")
        await user.should_not_see("SN-SHOWN-7")
        await user.should_not_see("Try adding again")


async def test_show_runs_expands_the_table_without_a_file_path(refused: list[str]) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/results")
        await user.should_see("Show runs", retries=50)
        user.find("Show runs").click()
        await user.should_see("Try adding again", retries=50)
        (table,) = user.find(kind=ui.table).elements
        assert [r["serial"] for r in table.rows] == ["SN-SHOWN-7"]
        assert [r["reason"] for r in table.rows] == ["Not added"]
        assert "/secret" not in str(table.rows)


async def test_try_adding_again_calls_the_service(refused: list[str]) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/results")
        await user.should_see("Show runs", retries=50)
        user.find("Show runs").click()
        await user.should_see("Try adding again", retries=50)
        user.find("Try adding again").click()
        await user.should_see("1 added", retries=50)
    assert refused == ["tried"]


def test_the_toast_after_trying_again_counts_each_outcome() -> None:
    result = TryAddingAgainResult(added=2, still_not_added=1, no_longer_on_disk=1)
    result.runs = [TryAddingAgainRun(file="f", outcome=TryAddingAgainOutcome.ADDED)]

    from testerkit.ui.pages.results import list as results_page

    assert (
        results_page._try_again_message(result)
        == "2 added, 1 still not added, 1 no longer on disk."
    )
    assert results_page._try_again_message(TryAddingAgainResult()) == "No refused runs to add."


def test_the_table_rows_name_the_run_and_never_a_path() -> None:
    from testerkit.ui.pages.results import list as results_page

    (row,) = results_page._refused_rows([_RUN])

    assert (row["serial"], row["project"], row["station"], row["reason"]) == (
        "SN-SHOWN-7",
        "demo",
        "bench-1",
        "Not added",
    )
    assert "/secret" not in str(row)
