"""Designer: Add Instrument, URL restores the station, and nothing writes a file (Y256)."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import events, ui
from nicegui.testing.user_interaction import UserInteraction
from nicegui.testing.user_simulation import user_simulation

from testerkit.store import copy_instrument_template, get_catalog_entry

_MAIN = Path(__file__).parent / "designer_page_main.py"

_STATION = (
    "name: {n}\ninstruments:\n  dmm:\n    type: dmm\n    mock: true\n    definition: generic_dmm\n"
)

_PART = """\
name: Board
pins:
  VOUT:
    designator: J1.1
    net: VOUT
characteristics:
  rail:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
"""

_FIXTURE = """\
name: Board fixture
parts: [board]
connections:
  vout:
    uut_pin: VOUT
    instrument_role: dmm
    instrument_channel: "1"
    description: output rail
    function: dc_voltage
    route:
      switch_role: matrix
      channels: ["r0c0"]
      settling_seconds: 0.01
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "alpha.yaml").write_text(_STATION.format(n="Alpha"))
    (tmp_path / "stations" / "beta.yaml").write_text(_STATION.format(n="Beta"))
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "fixtures" / "board.yaml").write_text(_FIXTURE)
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "board.yaml").write_text(_PART)
    copy_instrument_template("generic_dmm", project_root=tmp_path)
    return tmp_path


async def test_url_names_the_station_the_page_shows(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scripts: list[str] = []
    monkeypatch.setattr(ui, "run_javascript", lambda code, **_kw: scripts.append(code))
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/designer?station=alpha")
        await user.should_see("System Designer", retries=50)
        station = next(
            e for e in user.find(kind=ui.select).elements if e.props.get("label") == "Station"
        )
        assert station.value == "alpha"
        station.set_value("beta")
    assert any("station=beta" in code for code in scripts)


async def test_add_instrument_with_catalog_models(project: Path) -> None:
    assert get_catalog_entry("generic_dmm") is not None
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/designer?station=alpha")
        await user.should_see("Add Instrument", retries=50)
        user.find("Add Instrument").click()
        await user.should_see("designer view only", retries=50)
        picker = next(
            e
            for e in user.find(kind=ui.select).elements
            if e.props.get("label") == "Instrument Type (optional)"
        )
        picker.set_value("dmm")
        role = next(
            i for i in user.find(kind=ui.input).elements if i.props.get("label") == "Role Name"
        )
        role.set_value("psu")
        # The button that says exactly "Add", not the one that opened the dialog.
        add = next(b for b in user.find(kind=ui.button).elements if b.text == "Add")
        UserInteraction(user, {add}, None).click()
        await user.should_see("2 instruments", retries=50)


def _files(project: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in project.rglob("*.yaml")}


def _press(button: ui.element) -> None:
    """Run a button's click handler. ``user.find(...).click()`` fails when the handler rebuilds
    the panel that holds the button."""
    (listener,) = list(button._event_listeners.values())
    with button:
        events.handle_event(
            listener.handler,
            events.GenericEventArguments(sender=button, client=button.client, args={}),
        )


def _button(user, text: str) -> ui.button:
    return next(b for b in user.find(kind=ui.button).elements if b.text == text)


async def test_wiring_changes_write_no_file(project: Path) -> None:
    before = _files(project)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/designer?part=board&station=alpha")
        await user.should_see("Nothing on this page is saved", retries=50)
        _press(_button(user, "Auto-Match"))
        await user.should_see("Auto-matched", retries=50)
        _press(_button(user, "Clear All"))
        await user.should_see("All connections cleared", retries=50)
    assert _files(project) == before
