"""The run page while its run goes on: the step it is at, the step in progress as a row of
the measurements, the questions waiting and the tab it opens on (#388)."""

from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import create_autospec
from uuid import uuid4

import pytest
from nicegui import Client, ui
from nicegui.testing.user_interaction import UserInteraction
from nicegui.testing.user_simulation import user_simulation

from testerkit.analysis.steps_query import StepRow
from testerkit.data.event_store import EventStore
from testerkit.data.models import RunSummary
from testerkit.prompts.relay import OpenPrompts
from testerkit.ui.components.event_timeline import all_kinds, kind_shown
from testerkit.ui.pages.results import detail, live_parts
from testerkit.ui.shared import dialogs as dialogs_module
from testerkit.ui.shared import services
from testerkit.ui.shared.services import LaunchSite

_MAIN = Path(__file__).parent / "run_page_main.py"
_T = datetime(2026, 1, 1, tzinfo=UTC)


def _site(run_id: str, step: str, index: int) -> LaunchSite:
    return LaunchSite(
        run_id=run_id,
        site=run_id,
        current_step=step,
        running_step=step,
        steps_done=index,
        steps_total=10,
    )


def test_the_steps_in_progress_are_the_last_rows() -> None:
    def measured(run_id: str, step: str, index: int) -> detail._RunData:
        rows = [{"step_path": step, "step_name": step, "step_index": index, "name": step}]
        return detail._RunData(RunSummary(run_id=run_id), [], rows, detail._saved([], []))

    data = [measured("a", "dropout", 1), measured("b", "line", 2)]
    live = live_parts.step_rows(
        [_site("a", "dropout", 1)], {"a": "left", "b": "right"}, {"a": object()}
    )
    rows = detail._site_meas_rows(data, {"a": "left", "b": "right"}, live)
    assert [(r["site"], r["step"], r.get("live", False)) for r in rows] == [
        ("left", "dropout", False),
        ("right", "line", False),
        ("left", "dropout", True),
    ]
    assert rows[2]["outcome"] == "waiting"
    assert live_parts.step_rows([_site("a", "x", 0)], {}, {})[0]["outcome"] == "running…"
    assert live_parts.step_of(_site("a", "line", 6)) == ("line", "step 7 of 10")
    assert live_parts.reached([_site("a", "x", 6), _site("b", "y", 2)]) == 0.4


@pytest.fixture
def page(monkeypatch: pytest.MonkeyPatch):
    """The run page of one run that goes on until ``run["ended_at"]`` is set."""
    run_id = str(uuid4())
    run: dict[str, Any] = {"run_id": run_id, "session_id": str(uuid4()), "started_at": _T}

    def summary() -> RunSummary:
        return RunSummary(**run, uut_serial_number="LP-201")

    steps = [StepRow(run_id=run_id, step_name="line_regulation", step_index=6, started_at=_T)]
    progress = _site(run_id, "line_regulation", 6)
    monkeypatch.setattr(services, "get_run_detail", lambda _: (summary(), steps, [], False))
    monkeypatch.setattr(services, "get_launch_runs", lambda _: [summary()])
    monkeypatch.setattr(services, "get_run_vectors", lambda _: [])
    monkeypatch.setattr(services, "get_run_warnings", lambda _: [])
    monkeypatch.setattr(services, "get_running_sites", lambda ids: [progress] if ids else [])
    questions = OpenPrompts()
    monkeypatch.setattr(dialogs_module, "_watched", questions)
    monkeypatch.setattr(dialogs_module, "_store", create_autospec(EventStore, instance=True))
    yield run, questions
    monkeypatch.undo()
    sys.modules.pop("testerkit.ui.pages.results.detail", None)


def _open_tab(user: Any) -> str:
    return next(iter(user.find(kind=ui.tab_panels).elements)).value


async def test_a_running_run_opens_on_its_readings_with_its_step_and_question(
    page: tuple[dict[str, Any], OpenPrompts],
) -> None:
    run, questions = page
    questions.apply(
        {
            "event_type": "prompt.opened",
            "prompt_id": str(uuid4()),
            "prompt_type": "confirm",
            "title": "Confirm",
            "message": "Connect the leads",
            "session_id": run["session_id"],
            "run_id": run["run_id"],
        }
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/results/{run['run_id']}")
        await user.should_see(", step 7 of 10", retries=50)
        assert _open_tab(user) == "Measurements"
        await user.should_see("Answer")
        rows = [t.rows for t in user.find(kind=ui.table).elements if t.rows]
        assert any(r[-1].get("live") and r[-1]["outcome"] == "waiting" for r in rows)


async def test_an_ended_run_opens_on_its_overview_with_no_step(
    page: tuple[dict[str, Any], OpenPrompts],
) -> None:
    run, _ = page
    run.update(ended_at=_T, outcome="passed")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/results/{run['run_id']}")
        await user.should_see("PASSED", retries=50)
        assert _open_tab(user) == "Overview"
        await user.should_not_see(", step 7 of 10")
        await user.should_not_see("Answer")


async def test_an_old_live_address_opens_the_run_page(
    page: tuple[dict[str, Any], OpenPrompts],
) -> None:
    run, _ = page
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{run['run_id']}")
        await user.should_see(", step 7 of 10", retries=50)


async def test_a_launch_with_no_run_yet_names_the_cause_and_asks_its_question(
    page: tuple[dict[str, Any], OpenPrompts], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, questions = page
    launch = str(uuid4())
    monkeypatch.setattr(services, "get_run_detail", lambda _: (None, [], [], False))
    monkeypatch.setattr(services, "get_launch_sites", lambda _: [])
    monkeypatch.setattr(live_parts, "is_launch", lambda _: True)
    questions.apply(
        {
            "event_type": "prompt.opened",
            "prompt_id": str(uuid4()),
            "prompt_type": "choice",
            "title": "Select",
            "message": "Lamp colour?",
            "choices": ["green", "amber"],
            "session_id": launch,
        }
    )
    answers: list[int | None] = []
    monkeypatch.setattr(
        dialogs_module, "offer_answer", lambda _log, _prompt, answer: answers.append(answer.choice)
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/results/{launch}")
        await user.should_see("No site has started its run yet.", retries=50)
        await user.should_see(kind=ui.radio, retries=50)
        radio = next(iter(user.find(ui.radio).elements))
        assert radio.value is None  # a choice has no answer picked for the operator
        user.find("OK").click()
        await user.should_see("Pick an answer.")
        assert answers == []
        radio.set_value(1)
        user.find("OK").click()
        assert answers == [1]


def test_a_kind_switched_off_hides_its_events_and_an_unknown_kind_always_shows() -> None:
    kinds = all_kinds() - {"channel"}
    assert not kind_shown("channel.started", kinds)
    assert kind_shown("step.started", kinds) and kind_shown("lamp.lit", kinds)


async def test_a_run_whose_end_reaches_the_index_late_stops_reading_running(
    page: tuple[dict[str, Any], OpenPrompts], monkeypatch: pytest.MonkeyPatch
) -> None:
    run, _ = page
    late: list[str] = []
    fresh = services.get_launch_runs

    def read(of: RunSummary) -> list[RunSummary]:
        found = fresh(of)
        late.append("read")
        # The end is in the index only after the reads that ``run.ended`` set off.
        if len(late) == 3:
            run.update(ended_at=_T, outcome="passed")
        return found

    monkeypatch.setattr(services, "get_launch_runs", read)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/results/{run['run_id']}")
        await user.should_see("PASSED", retries=60)


async def test_a_reader_away_from_the_end_is_left_there_and_one_at_it_sees_the_last_page(
    page: tuple[dict[str, Any], OpenPrompts], monkeypatch: pytest.MonkeyPatch
) -> None:
    run, questions = page
    measured = [{"step_name": "ramp", "measurement_name": f"m{i}"} for i in range(60)]
    found = services.get_run_detail("")
    monkeypatch.setattr(services, "get_run_detail", lambda _: (found[0], found[1], measured, False))
    scrolls: list[str] = []
    monkeypatch.setattr(
        Client,
        "run_javascript",
        lambda _self, code, **_kw: scrolls.append(code) if "scrollTop = " in code else None,
    )

    def ask() -> None:
        questions.apply(
            {
                "event_type": "prompt.opened",
                "prompt_id": str(uuid4()),
                "prompt_type": "confirm",
                "title": "Confirm",
                "message": "Connect the leads",
                "session_id": run["session_id"],
                "run_id": run["run_id"],
            }
        )

    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/results/{run['run_id']}")
        await user.should_see(", step 7 of 10", retries=50)
        table = next(t for t in user.find(kind=ui.table).elements if len(t.rows) > 50)
        for _ in range(50):
            if scrolls:
                break
            await asyncio.sleep(0.1)
        assert table.pagination["page"] == 2 and len(scrolls) == 1

        UserInteraction(user, {table}, None).trigger("tk_at_end", False)
        ask()  # the row in progress now waits: the rows are drawn again
        await user.should_see("Answer", retries=50)
        await asyncio.sleep(0.2)
        assert table.rows[-1]["outcome"] == "waiting"
        assert len(scrolls) == 1  # still on the last page, but scrolled up: left there
