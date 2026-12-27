"""Which kind of file an editor shows, and the menu item marked for the page shown."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from nicegui import Client, ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.editor import page as editor_page
from testerkit.ui.editor.page import open_page
from testerkit.ui.pages.stations import editor
from testerkit.ui.shared.layout import create_layout


def _marked(user) -> list[str]:
    return [
        link.props["href"]
        for link in user.find(ui.link).elements
        if link.props.get("aria-current") == "page"
    ]


@pytest.mark.asyncio
async def test_kind_and_menu(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations/bench.yaml").write_text("name: Bench\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    async def station(station_id: str) -> None:
        await open_page(editor.StationEditorPage(station_id, tmp_path, "", ""))

    def plain() -> None:
        create_layout()

    async with user_simulation(root=lambda: None) as user:
        ui.page("/stations/{station_id}/edit")(station)
        for path in ("/", "/results/{run_id}", "/assets/edit", "/resultsx"):
            ui.page(path)(plain if "{" not in path else lambda run_id: create_layout())
        await user.open("/stations/bench/edit")
        await user.should_see("Station", retries=50)
        labels = user.find(ui.label).elements
        assert [
            x.text for x in labels if x.parent_slot and "tk-kind" in x.parent_slot.parent.classes
        ] == ["Station"]
        picker = next(iter(user.find(ui.select).elements))
        assert picker.props["aria-label"] == "Station file"
        assert _marked(user) == ["/stations"]
        await user.open("/")
        assert _marked(user) == ["/"]
        await user.open("/results/1")
        assert _marked(user) == ["/results"]
        await user.open("/assets/edit")
        assert _marked(user) == []
        await user.open("/resultsx")  # the same first letters, another page
        assert _marked(user) == []


@pytest.mark.asyncio
async def test_a_page_nobody_opens_does_not_wait_forever(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A link preview or curl fetches the page and never connects."""
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations/bench.yaml").write_text("name: Bench\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(editor_page, "_CONNECTS_WITHIN", 0.05, raising=False)

    async def station() -> None:
        await open_page(editor.StationEditorPage("bench", tmp_path, "", ""))

    async with user_simulation(root=lambda: None) as user:
        ui.page("/edit")(station)
        before = set(Client.instances)
        response = await user.http_client.get("/edit")
        assert response.status_code == 200
        assert set(Client.instances) - before
        await asyncio.sleep(0.5)
        assert not set(Client.instances) - before
