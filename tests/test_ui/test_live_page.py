"""The live page of a launch follows the launch session: every site's status and prompts
in one sites table, one results link per site (Y218 (97))."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.api.dialogs import ConfirmDialog, DialogResponse, get_dialog_manager
from testerkit.ui.pages import live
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
def launched(monkeypatch: pytest.MonkeyPatch) -> list[LaunchSite]:
    sites = _sites()

    def fake_sites(_launch_id: str) -> list[LaunchSite]:
        return sites

    monkeypatch.setattr(services, "get_launch_sites", fake_sites)
    monkeypatch.setattr(services, "resolve_launch_id", lambda any_id: any_id)
    return sites


def test_site_rows_show_each_sites_status_step_and_pending_question() -> None:
    sites = _sites()
    dialog = ConfirmDialog(title="Site right", message="Connect the probe", run_id=sites[1].run_id)
    manager = get_dialog_manager()
    manager.register_dialog(dialog)
    try:
        rows = {r["site"]: r for r in live.site_rows(sites)}
    finally:
        manager.respond(dialog.id, DialogResponse(dialog_id=dialog.id, confirmed=True))
    assert rows["left"]["status"] == "Running" and rows["left"]["question"] == ""
    assert rows["right"]["question"] == "Connect the probe"
    assert rows["right"]["dialog_id"] == str(dialog.id)
    assert rows["right"]["progress"] == "rail_check (3/5)"
    assert rows["left"]["serial"] == "SN-LEFT"


async def test_a_two_site_launch_shows_both_sites_and_a_pending_question(
    launched: list[LaunchSite],
) -> None:
    dialog = ConfirmDialog(
        title="Site right", message="Connect the probe", run_id=launched[1].run_id
    )
    manager = get_dialog_manager()
    manager.register_dialog(dialog)
    try:
        async with user_simulation(main_file=_MAIN) as user:
            await user.open(f"/live/{uuid4()}")
            await user.should_see(kind=ui.table, retries=50)
            tables = list(user.find(ui.table).elements)
            assert len(tables) == 1
            rows = {r["site"]: r for r in tables[0].rows}
            assert set(rows) == {"left", "right"}
            assert rows["left"]["serial"] == "SN-LEFT" and rows["left"]["status"] == "Running"
            assert rows["right"]["serial"] == "SN-RIGHT" and rows["right"]["status"] == "Running"
            assert rows["left"]["question"] == ""
            assert rows["right"]["question"] == "Connect the probe"
            assert rows["right"]["dialog_id"] == str(dialog.id)
    finally:
        manager.respond(dialog.id, DialogResponse(dialog_id=dialog.id, confirmed=True))


async def test_with_no_site_started_the_page_names_the_cause(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(services, "get_launch_sites", lambda _id: [])
    monkeypatch.setattr(services, "resolve_launch_id", lambda any_id: any_id)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/live/{uuid4()}")
        await user.should_see("No site has started its run yet.", retries=50)
