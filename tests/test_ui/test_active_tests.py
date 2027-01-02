"""The tests that run now, in the header beside the bell (Y366, #363, #367)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.shared import layout
from testerkit.ui.shared.services import LaunchSite


async def _read_directly(read: Any, *args: Any) -> Any:
    """In place of NiceGUI's background read, which swallows the cancel that ends a test: a timer
    this fast would then never stop."""
    return read(*args)


def _site(run_id: str, serial: str = "", done: int = 6) -> LaunchSite:
    return LaunchSite(
        run_id=run_id,
        site="0",
        uut_serial=serial,
        station="Bench 1",
        steps_done=done,
        steps_total=10,
    )


def test_every_running_launch_counts_once(monkeypatch: pytest.MonkeyPatch) -> None:
    launches = {
        "launch": SimpleNamespace(status="running"),
        "new": SimpleNamespace(status="pending"),
        "over": SimpleNamespace(status="completed"),
    }
    monkeypatch.setattr(layout, "get_runner", lambda: SimpleNamespace(runs=launches))

    active = layout._active_launches([("left", "launch"), ("right", "launch"), ("terminal", "s1")])

    assert active == {"launch": ["left", "right"], "s1": ["terminal"], "new": []}


def test_a_click_opens_the_launch_with_all_its_sites() -> None:
    assert (
        layout._running_test_address("l", [_site("r1"), _site("r2")])
        == "/results/r1?tab=Measurements&site=all"
    )
    assert layout._running_test_address("l", [_site("r1")]) == "/results/r1?tab=Measurements"
    assert layout._running_test_address("l", []) == "/results/l"


@pytest.mark.parametrize(
    ("sites", "waits", "said"),
    [
        ([_site("r", "SN1")], False, ("SN1", "step 7 of 10 · Bench 1")),
        ([_site("r", "SN1", done=10)], False, ("SN1", "step 10 of 10 · Bench 1")),
        ([_site("r", "SN1")], True, ("SN1", "waits for an answer · Bench 1")),
        ([_site("r", "SN1"), _site("q", "SN2")], False, ("SN1 and 1 more", "2 sites · Bench 1")),
        ([], False, ("New test", "starting")),
    ],
)
def test_the_list_names_the_unit_never_the_run_id(
    sites: list[LaunchSite], waits: bool, said: tuple[str, str]
) -> None:
    assert layout._running_test_text(sites, waits) == said


async def test_the_header_shows_running_tests_only_while_they_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    running = [("r1", "s1"), ("r2", "s2")]
    reads: list[list[str]] = []
    timer = layout.PageTimer

    def sites(run_ids: list[str]) -> list[LaunchSite]:
        reads.append(run_ids)
        return [_site(r, f"SN-{r}") for r in run_ids]

    monkeypatch.setattr(layout.run, "io_bound", _read_directly)
    monkeypatch.setattr(layout, "PageTimer", lambda _seconds, callback: timer(0.01, callback))
    monkeypatch.setattr(layout, "get_runner", lambda: SimpleNamespace(runs={}))
    monkeypatch.setattr(layout, "_read_running_runs", lambda: list(running))
    monkeypatch.setattr(layout, "_read_running_sites", sites)
    monkeypatch.setattr(layout, "get_prompt_counts_by_run", lambda: {"r2": 1})

    async with user_simulation(root=lambda: None) as user:
        ui.page("/shell")(lambda: layout.create_layout("shell"))
        await user.open("/shell")
        await user.should_see("2 running", retries=20)
        assert reads == []  # a closed list costs nothing

        for menu in user.find(kind=ui.menu).elements:  # a click opens it in the browser itself
            menu.open()
        await user.should_see("SN-r1", retries=20)
        links = sorted(user.find(kind=ui.link).elements, key=lambda link: link.id)
        opens = [str(link.props["href"]) for link in links]
        # The one that waits for an answer comes first.
        assert [a for a in opens if a.startswith("/results/")] == [
            "/results/r2?tab=Measurements",
            "/results/r1?tab=Measurements",
        ]

        running.clear()
        await user.should_not_see("2 running", retries=20)
