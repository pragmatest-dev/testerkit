"""Every list of runs says the phase of each run, a rehearsal marked."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.data.models import RunSummary
from testerkit.ui.pages import dashboard
from testerkit.ui.pages.results import detail as run_page
from testerkit.ui.pages.stations import detail as station_page


def _run(run_id: str, rehearsal: bool = False) -> RunSummary:
    return RunSummary(
        run_id=run_id,
        started_at=datetime(2030, 1, 1, tzinfo=UTC),
        ended_at=datetime(2030, 1, 1, tzinfo=UTC),
        uut_serial_number="SN1",
        station_definition="bench",
        outcome="passed",
        test_phase="production",
        run_rehearsal=rehearsal,
    )


@pytest.mark.parametrize(
    ("known", "said"),
    [
        (
            {"station_name": "Power bench", "station_serial_number": "BENCH-1"},
            "Power bench · BENCH-1",
        ),
        ({"station_name": "Power bench"}, "Power bench"),
        ({"station_serial_number": "BENCH-1"}, "bench · BENCH-1"),
        ({}, "bench"),
        ({"station_definition": ""}, ""),  # no station: the hostname never stands in
    ],
)
def test_a_station_is_its_name_and_serial_number(known: dict[str, str], said: str) -> None:
    fields = {"station_definition": "bench", "station_hostname": "lab-pc", **known}
    assert RunSummary.model_validate({"run_id": "r", **fields}).station_label == said


async def test_two_benches_of_one_design_differ_on_the_dashboard() -> None:
    runs = [
        _run(serial).model_copy(update={"station_serial_number": serial}) for serial in ("B1", "B2")
    ]
    async with user_simulation(root=lambda: dashboard._render_recent_runs(runs)) as user:
        await user.open("/")
        (table,) = user.find(kind=ui.table).elements
        assert [row["station"] for row in table.rows] == ["bench · B1", "bench · B2"]


_RUNS = [_run("counted"), _run("tried", rehearsal=True)]


async def _phases(draw: Callable[[], None], *first: str) -> list[str]:
    """The Phase column of the one table that ``draw`` puts on a page, whose columns start with
    ``first``: what a phone has in sight."""
    async with user_simulation(root=draw) as user:
        await user.open("/")
        (table,) = user.find(kind=ui.table).elements
        assert [column["label"] for column in table.columns][: len(first)] == list(first)
        return [row["phase"] for row in table.rows]


async def test_recent_runs_on_the_dashboard() -> None:
    said = await _phases(lambda: dashboard._render_recent_runs(_RUNS), "UUT", "Outcome", "Phase")
    assert said == ["production", "Rehearsal of production"]


async def test_the_unit_history_of_a_run() -> None:
    history = run_page._UnitHistory(runs=_RUNS, more=[])
    said = await _phases(
        lambda: run_page._render_history_tab(ui.column(), [_run("shown")], history),
        "Started",
        "Outcome",
        "Phase",
    )
    assert said == ["production", "Rehearsal of production"]


async def test_recent_runs_of_a_station(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(station_page.ParquetBackend, "list_runs", lambda self, limit: _RUNS)
    said = await _phases(lambda: station_page._render_runs_tab("bench"), "UUT", "Outcome", "Phase")
    assert said == ["production", "Rehearsal of production"]


async def test_the_history_of_several_units_starts_with_the_serial() -> None:
    history = run_page._UnitHistory(runs=_RUNS, more=[])
    shown = [_run("a"), _run("b")]
    await _phases(
        lambda: run_page._render_history_tab(ui.column(), shown, history),
        "Serial",
        "Started",
        "Outcome",
        "Phase",
    )
