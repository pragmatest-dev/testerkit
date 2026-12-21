"""Fixture Edit page: Add Connection keeps the name; odd values render, not crash (L1-11)."""

from __future__ import annotations

from asyncio import sleep
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction
from nicegui.testing.user_simulation import user_simulation

from testerkit.store import get_fixture

_MAIN = Path(__file__).parent / "fixture_edit_page_main.py"

_STATION = """\
name: Bench
instruments:
  dmm:
    type: dmm
    mock: true
    definition: generic_dmm
"""

_PART = "name: Board\npart_number: board\n"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    for folder, name, text in (
        ("stations", "bench", _STATION),
        ("parts", "board", _PART),
    ):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / f"{name}.yaml").write_text(text)
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "generic_dmm.yaml").write_text(
        "manufacturer: A\nmodel: B\ntype: dmm\n"
    )
    return tmp_path


async def test_add_connection_keeps_name_and_autosaves(project: Path) -> None:
    (project / "fixtures" / "f1.yaml").write_text("name: F1\nparts: [board]\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/fixtures/f1/edit")
        await user.should_see("Add Connection", retries=50)
        user.find("Add Connection").click()
        await user.should_see("Connection Name", retries=50)
        inputs = list(user.find(kind=ui.input).elements)
        name_input = next(i for i in inputs if i.props.get("placeholder") == "e.g., vout_measure")
        name_input.set_value("vout")
        # The button that says exactly "Add", not the one that opened the dialog.
        add = next(b for b in user.find(kind=ui.button).elements if b.text == "Add")
        UserInteraction(user, {add}, None).click()
        await user.should_see("vout", retries=50)
        await sleep(1.6)
    saved = get_fixture("f1")
    assert saved is not None
    assert saved.connections["vout"].name == "vout"


@pytest.mark.parametrize(
    "text",
    [
        "name: F\n",
        "name: F\nparts: [not_a_part]\n",
        "name: F\nparts: [board]\nconnections:\n  c:\n    instrument_role: ghost\n",
    ],
    ids=["no-part", "part-not-a-part", "instrument-on-no-station"],
)
async def test_edit_page_renders_values_outside_the_options(project: Path, text: str) -> None:
    (project / "fixtures" / "f2.yaml").write_text(text)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/fixtures/f2/edit")
        await user.should_see("Fixture Information", retries=50)


async def test_detail_page_shows_parts_stations_and_connections_by_key(project: Path) -> None:
    (project / "fixtures" / "f3.yaml").write_text(
        "name: F3\nparts: [board]\nstations: [bench]\n"
        "connections:\n  vout_measure:\n    uut_pin: TP1\n    instrument_role: dmm\n"
    )
    main = Path(__file__).parent / "fixture_detail_page_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/fixtures/f3")
        await user.should_see("board", retries=50)
        await user.should_see("Stations", retries=50)
        await user.should_see("bench", retries=50)
        await user.should_see("vout_measure", retries=50)
