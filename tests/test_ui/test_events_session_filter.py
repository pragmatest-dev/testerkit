"""The Events page filters by session, listed by start time and program."""

from __future__ import annotations

import re
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.data import event_store
from testerkit.mcp.tools import events_query
from testerkit.ui.pages.events import list as page


def _session(session_id: str, client: str, at: str) -> dict[str, Any]:
    return {"session_id": session_id, "client": client, "occurred_at": at}


def test_a_chosen_session_older_than_the_list_is_shown_as_chosen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    older = _session("old", "jupyter", "2025-01-02T03:04:05+00:00")
    newer = _session("new", "pytest", "2025-01-03T03:04:05+00:00")
    found = {"old": older, "new": newer}
    monkeypatch.setattr(page, "query_sessions", lambda: {"sessions": [newer]})
    monkeypatch.setattr(page, "get_session", found.get)

    options = page._session_options(["old", "missing"])

    assert list(options) == ["new", "old", "missing"]
    assert options["old"].endswith("• jupyter")
    assert options["missing"] == "Session not found"


def test_events_of_the_chosen_sessions_are_merged_newest_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events = {
        "a": [{"occurred_at": "2025-01-01T00:00:00+00:00"}],
        "b": [{"occurred_at": "2025-01-02T00:00:00+00:00"}],
    }
    monkeypatch.setattr(page, "get_session", events.get)
    monkeypatch.setattr(
        page, "query_events", lambda session_id, **_: {"events": events[session_id]}
    )

    merged = page._events_of(
        ["a", "b"], event_type=None, instrument_role=None, since=None, limit=10
    )
    assert merged == events["b"] + events["a"]
    assert (
        page._events_of(["a", "b"], event_type=None, instrument_role=None, since=None, limit=1)
        == events["b"]
    )
    assert (
        page._events_of(["missing"], event_type=None, instrument_role=None, since=None, limit=5)
        == []
    )


async def test_since_is_read_in_the_browser_zone_and_the_sessions_on_load_and_refresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[str | None] = []
    addresses: list[dict[str, Any]] = []
    reads: list[int] = []

    def query_events(**filters: Any) -> dict[str, Any]:
        asked.append(filters["since"])
        return {"events": []}

    def query_sessions() -> dict[str, Any]:
        reads.append(1)
        return {"sessions": []}

    monkeypatch.setattr(page, "create_layout", lambda _: None)
    monkeypatch.setattr(page, "query_events", query_events)
    monkeypatch.setattr(page, "query_sessions", query_sessions)
    monkeypatch.setattr(page, "push_url_state", lambda _, params: addresses.append(params))
    monkeypatch.setattr(page, "browser_zone", lambda: ZoneInfo("Asia/Tokyo"), raising=False)

    async with user_simulation(root=lambda: None) as user:
        ui.page("/events")(page.events_page)
        await user.open("/events?since=2026-")
        await user.should_see("Not a date and time")
        assert asked == [None] and addresses[-1]["since"] == ""
        assert len(reads) == 1

        [field] = [i for i in user.find(ui.input).elements if i.props.get("label") == "Since (ISO)"]
        assert field.props["error"] is True  # without it a browser hides the message
        field.value = "2026-03-10T09:00"
        assert asked[-1] == "2026-03-10T00:00:00+00:00"
        assert addresses[-1]["since"] == "2026-03-10T09:00:00+09:00"
        await user.should_not_see("Not a date and time")
        assert len(reads) == 1

        user.find(content="Refresh").click()
        assert len(reads) == 2


def test_events_of_one_time_are_newest_first_too() -> None:
    at = "2025-01-01T00:00:00+00:00"
    events = [{"occurred_at": at, "n": 1}, {"occurred_at": at, "n": 2}]
    assert [e["n"] for e in page._newest_first(events)] == [2, 1]


@pytest.mark.parametrize("limit", [0, -1])
def test_a_limit_of_nothing_returns_no_events(limit: int, monkeypatch: pytest.MonkeyPatch) -> None:
    class Store:
        def __init__(self, **_: Any) -> None:
            pass

        def _page(self, *, limit: int, **_: Any) -> tuple[list[dict[str, Any]], None]:
            return ([{"event_type": "session.started"}] if limit > 0 else []), None

        def _count(self, **_: Any) -> int:
            return 1

        def close(self) -> None:
            pass

    monkeypatch.setattr(event_store, "EventStore", Store)

    assert events_query(limit=limit) == {"events": [], "total": 1}


async def test_the_first_visit_reads_since_in_the_browser_zone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A first request has no cookie: the browser is asked before the address is rewritten."""
    asked: list[str | None] = []
    addresses: list[dict[str, Any]] = []

    def query_events(**filters: Any) -> dict[str, Any]:
        asked.append(filters["since"])
        return {"events": []}

    monkeypatch.setattr(page, "create_layout", lambda _: None)
    monkeypatch.setattr(page, "query_events", query_events)
    monkeypatch.setattr(page, "query_sessions", lambda: {"sessions": []})
    monkeypatch.setattr(page, "push_url_state", lambda _, params: addresses.append(params))

    async with user_simulation(root=lambda: None) as user:
        user.javascript_rules[re.compile(".*timeZone")] = lambda _: "Asia/Tokyo"
        ui.page("/events")(page.events_page)
        await user.open("/events?since=2026-03-10T09:00")
        await user.should_see("event(s)")

    assert asked == ["2026-03-10T00:00:00+00:00"]
    assert [a["since"] for a in addresses] == ["2026-03-10T09:00:00+09:00"]


async def test_an_unknown_zone_is_not_written_to_the_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    addresses: list[dict[str, Any]] = []

    async def no_answer() -> None: ...

    monkeypatch.setattr(page, "create_layout", lambda _: None)
    monkeypatch.setattr(page, "query_events", lambda **_: {"events": []})
    monkeypatch.setattr(page, "query_sessions", lambda: {"sessions": []})
    monkeypatch.setattr(page, "ask_browser_zone", no_answer)
    monkeypatch.setattr(page, "push_url_state", lambda _, params: addresses.append(params))

    async with user_simulation(root=lambda: None) as user:
        ui.page("/events")(page.events_page)
        await user.open("/events?since=2026-03-10T09:00")
        await user.should_see("event(s)")

    assert [a["since"] for a in addresses] == ["2026-03-10T09:00"]
