"""The live page of a launch follows the launch session: every site's status and prompts
in one sites table, one results link per site (Y218 (97))."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import create_autospec
from uuid import uuid4

import pytest
from nicegui import ElementFilter, events, ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.api.runner import get_runner
from testerkit.data.event_store import EventStore
from testerkit.prompts.relay import OpenPrompts
from testerkit.ui.pages import live
from testerkit.ui.shared import dialogs as dialogs_module
from testerkit.ui.shared import services
from testerkit.ui.shared.services import LaunchSite

_MAIN = Path(__file__).parent / "live_page_main.py"
_NOW = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


def _sites(*, ended: bool = False) -> list[LaunchSite]:
    return [
        LaunchSite(
            run_id="aaaa1111-0000-0000-0000-000000000001",
            site="left",
            uut_serial="SN-LEFT",
            started_at=_NOW,
            ended_at=_NOW if ended else None,
            outcome="passed" if ended else None,
            current_step="rail_check",
            steps_done=2,
            steps_total=5,
        ),
        LaunchSite(
            run_id="bbbb2222-0000-0000-0000-000000000002",
            site="right",
            uut_serial="SN-RIGHT",
            started_at=_NOW,
            ended_at=_NOW if ended else None,
            outcome="failed" if ended else None,
            current_step="rail_check",
            steps_done=3,
            steps_total=5,
        ),
    ]


@pytest.fixture
def launched(monkeypatch: pytest.MonkeyPatch):
    sites = _sites()

    def fake_sites(_launch_id: str) -> list[LaunchSite]:
        return sites

    monkeypatch.setattr(services, "get_launch_sites", fake_sites)
    monkeypatch.setattr(services, "resolve_launch_id", lambda any_id: any_id)
    yield sites
    # The page module binds the services at import; leave it bound to the real ones.
    monkeypatch.undo()
    sys.modules.pop("testerkit.ui.pages.live", None)


@pytest.fixture()
def questions(monkeypatch: pytest.MonkeyPatch) -> OpenPrompts:
    """The open questions this UI process sees (what the event log's ``prompt.opened`` gives)."""
    state = OpenPrompts()
    monkeypatch.setattr(dialogs_module, "_watched", state)
    monkeypatch.setattr(
        dialogs_module, "_store", create_autospec(EventStore, instance=True)
    )  # the log the subscription reads
    return state


def _ask(
    state: OpenPrompts,
    *,
    session: str,
    message: str,
    title: str = "Confirm",
    run: str | None = None,
) -> str:
    prompt_id = str(uuid4())
    state.apply(
        {
            "event_type": "prompt.opened",
            "prompt_id": prompt_id,
            "prompt_type": "confirm",
            "title": title,
            "message": message,
            "session_id": session,
            "run_id": run,
        }
    )
    return prompt_id


def test_site_rows_show_each_sites_status_step_and_pending_question(
    questions: OpenPrompts,
) -> None:
    sites = _sites()
    launch = str(uuid4())
    prompt_id = _ask(
        questions,
        session=launch,
        title="Site right",
        message="Connect the probe",
        run=sites[1].run_id,
    )
    rows = {r["site"]: r for r in live.site_rows(sites, launch)}
    assert rows["left"]["status"] == "Running" and rows["left"]["question"] == ""
    assert rows["right"]["question"] == "Connect the probe"
    assert rows["right"]["prompt_id"] == prompt_id
    assert rows["right"]["progress"] == "rail_check (3/5)"
    assert rows["left"]["serial"] == "SN-LEFT"


async def test_a_two_site_launch_shows_both_sites_and_a_pending_question(
    launched: list[LaunchSite], questions: OpenPrompts
) -> None:
    launch = str(uuid4())
    prompt_id = _ask(
        questions,
        session=launch,
        title="Site right",
        message="Connect the probe",
        run=launched[1].run_id,
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{launch}")
        await user.should_see(kind=ui.table, retries=50)
        tables = list(user.find(ui.table).elements)
        assert len(tables) == 1
        rows = {r["site"]: r for r in tables[0].rows}
        assert set(rows) == {"left", "right"}
        assert rows["left"]["serial"] == "SN-LEFT" and rows["left"]["status"] == "Running"
        assert rows["right"]["serial"] == "SN-RIGHT" and rows["right"]["status"] == "Running"
        assert rows["left"]["question"] == ""
        assert rows["right"]["question"] == "Connect the probe"
        assert rows["right"]["prompt_id"] == prompt_id


async def test_with_no_site_started_the_page_names_the_cause(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(services, "get_launch_sites", lambda _id: [])
    monkeypatch.setattr(services, "resolve_launch_id", lambda any_id: any_id)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{uuid4()}")
        await user.should_see("No site has started its run yet.", retries=50)


async def test_a_site_filter_in_the_url_opens_the_page(launched: list[LaunchSite]) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{uuid4()}?site=left")
        await user.should_see(kind=ui.table, retries=50)
        select = next(iter(user.find(ui.select).elements))
        assert select.value == "left"
        assert "left" in select.options and "right" in select.options


async def test_a_site_deep_link_with_no_such_site_still_opens(launched: list[LaunchSite]) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{uuid4()}?site=nowhere")
        await user.should_see(kind=ui.table, retries=50)


async def test_a_one_site_launch_has_no_site_filter_or_column(
    launched: list[LaunchSite],
) -> None:
    del launched[1:]
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{uuid4()}")
        await user.should_see(kind=ui.table, retries=50)
        table = next(iter(user.find(ui.table).elements))
        assert [c["name"] for c in table.columns][0] == "serial"
        with user:  # ``user.find`` skips hidden elements in newer NiceGUI
            select = next(iter(ElementFilter(kind=ui.select)))
        assert select.parent_slot is not None and not select.parent_slot.parent.visible


async def test_a_launch_that_ended_links_each_sites_results(launched: list[LaunchSite]) -> None:
    for ended in _sites(ended=True):
        launched[[s.site for s in launched].index(ended.site)] = ended
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{uuid4()}")
        await user.should_see("Site left results", retries=50)
        await user.should_see("Site right results")


async def test_a_one_site_launch_that_ended_has_one_results_link(
    launched: list[LaunchSite],
) -> None:
    only = _sites(ended=True)[0]
    launched[:] = [only]
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{uuid4()}")
        await user.should_see("View Full Results", retries=50)


async def test_a_run_that_stopped_early_keeps_its_bar_where_it_ended(
    launched: list[LaunchSite],
) -> None:
    launched[:] = _sites(ended=True)  # 2 and 3 of 5 steps ran
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{uuid4()}")
        await user.should_see("PASSED / FAILED", retries=50)
        await user.should_see("5 of 10 steps")
        bar = next(iter(user.find(kind=ui.linear_progress).elements))
        assert bar.value == 0.5


async def test_a_launch_that_stopped_early_names_how_far_it_got(
    launched: list[LaunchSite], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _stopped(_launch_id: str):
        yield {
            "type": "complete",
            "status": "ended",
            "outcome": "failed",
            "message": "run stopped after `rail` failed",
        }

    launched[:] = _sites(ended=True)[:1]
    monkeypatch.setattr(get_runner(), "stream", _stopped)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{uuid4()}")
        await user.should_see("2 of 5 steps · run stopped after `rail` failed", retries=50)
        bar = next(iter(user.find(kind=ui.linear_progress).elements))
        assert bar.value == 0.4


async def test_a_prompt_asked_before_its_run_exists_shows_by_launch_session(
    launched: list[LaunchSite], questions: OpenPrompts
) -> None:
    launch = str(uuid4())
    _ask(questions, session=launch, title="Site left", message="Scan the serial")
    _ask(questions, session=str(uuid4()), title="Elsewhere", message="Not this launch")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{launch}")
        await user.should_see("Scan the serial", retries=50)
        await user.should_not_see("Not this launch")


async def test_the_answer_button_opens_that_sites_question(
    launched: list[LaunchSite], questions: OpenPrompts
) -> None:
    launch = str(uuid4())
    _ask(
        questions,
        session=launch,
        title="Site left",
        message="Left question",
        run=launched[0].run_id,
    )
    second = _ask(
        questions,
        session=launch,
        title="Site right",
        message="Right question",
        run=launched[1].run_id,
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{launch}")
        await user.should_see("Left question", retries=50)
        table = next(iter(user.find(ui.table).elements))
        for listener in table._event_listeners.values():
            if listener.type == "answer":
                events.handle_event(
                    listener.handler,
                    events.GenericEventArguments(
                        sender=table, client=table.client, args={"prompt_id": second}
                    ),
                )
        await user.should_see("Right question", retries=50)


async def test_a_choice_question_has_no_preselected_answer(
    launched: list[LaunchSite], questions: OpenPrompts, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers: list[int | None] = []
    monkeypatch.setattr(
        dialogs_module, "offer_answer", lambda _log, _dialog, answer: answers.append(answer.choice)
    )
    launch = str(uuid4())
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
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{launch}")
        await user.should_see(kind=ui.radio, retries=50)  # the bell lists the question first
        radio = next(iter(user.find(ui.radio).elements))
        assert radio.value is None
        user.find("OK").click()
        await user.should_see("Pick an answer.")
        assert answers == []
        radio.set_value(1)
        user.find("OK").click()
        assert answers == [1]


async def _gives_up_waiting(_launch_id: str):
    """A launch stream that completes with a run record that never ended (the cap)."""
    yield {
        "type": "complete",
        "status": "running",
        "outcome": None,
        "message": "the launch ended but the run's record had not ended after 60 s",
    }


async def test_after_the_stream_gives_up_the_header_follows_the_sites_table(
    launched: list[LaunchSite], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cap leaves the header at RUNNING; once the runs daemon's sweep (or the run) ends the
    sites, the sites table shows it and the header follows, instead of disagreeing."""
    monkeypatch.setattr(get_runner(), "stream", _gives_up_waiting)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{uuid4()}")
        await user.should_see("RUNNING", retries=50)
        launched[:] = _sites(ended=True)
        await user.should_see("PASSED / FAILED", retries=100)
        await user.should_not_see("RUNNING")


async def test_a_run_started_elsewhere_shows_its_progress_and_keeps_listening(
    launched: list[LaunchSite], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run this server did not launch (a terminal, an editor) has no stream here. The header
    follows the run's record, and the page listens to its events until the page is left."""
    launched[:] = _sites()[:1]
    closed: list[EventStore] = []
    real_close = EventStore.close

    def close(self: EventStore) -> None:
        closed.append(self)
        real_close(self)

    async with user_simulation(main_file=_MAIN) as user:
        monkeypatch.setattr(sys.modules["testerkit.ui.pages.live"].EventStore, "close", close)
        await user.open(f"/live/{uuid4()}")
        await user.should_see("RUNNING", retries=50)
        await user.should_not_see("Starting...")
        assert not closed
        launched[:] = _sites(ended=True)[:1]
        await user.should_see("PASSED", retries=100)
        assert user.client is not None
        user.client.delete()
        assert len(closed) == 1
