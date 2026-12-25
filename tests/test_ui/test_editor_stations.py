"""The station editor: what each action writes, who uses a role, and the page itself.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.editing import Workspace
from testerkit.ui.editor.page import open_page
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.stations import editor
from testerkit.ui.pages.stations import editor_data as data

_FILES = {
    "testerkit.yaml": "name: example\ndefault_station: bench\n",
    "instruments/dmm.yaml": (
        "manufacturer: A\nmodel: M1\ntype: dmm\nchannels: {a: {terminals: [hi]}}\n"
    ),
    "assets/meter.yaml": 'instrument: dmm\nserial_number: "SN-1"\ncal_due: 2099-01-01\n',
    "stations/bench.yaml": """\
name: Bench
instruments:
  meter:  # the multimeter
    definition: dmm
    serial_number: "SN-1"
    resource_name: GPIB::2
    mock_config:
      measure_dc_voltage: {nominal: 3.3, sigma: 0.01}  # noisy
      identify: Acme
  spare: {type: psu, mock: true}
""",
    "stations/two.yaml": "base: bench\nname: Two\n",
    "fixtures/jig.yaml": """\
stations: [bench]
connections:
  rail: {uut_pin: VOUT, instrument_role: meter, instrument_channel: a}
""",
    "sequences/rail.yaml": """\
steps:
  - name: check_rail
    test: tests/test_rail.py::test_rail
    mocks: [{target: meter.measure_dc_voltage, return_value: 1}]
""",
}


def _project(root: Path) -> Workspace:
    for name, text in _FILES.items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return Workspace(root)


def _editor(ws: Workspace, id: str = "bench") -> data.Editor:
    ws.open("station", id)
    return data.Editor(data.Station(ws, id))


def test_roles_their_users_and_readings(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    ws.open("station", "bench")
    project = data.Project(ws, "bench")
    station = data.Station(ws, "bench")
    card = project.card("bench", "meter", station.roles["meter"], False)
    assert (card.what, card.asset, card.channels) == ("M1, A M1", "meter", (("a", "VOUT"),))
    assert project.role_users("meter") == ["jig › rail", "sequences/rail"]
    assert project.role_users("spare") == []
    assert project.named_by() == ["fixtures/jig", "stations/two", "testerkit.yaml"]
    with pytest.raises(Refused, match="meter is used by jig"):
        _editor(ws).rename_role("meter", "dvm", project.role_users("meter"))
    assert _editor(ws).rename_role("spare", "supply 2", []) == "supply_2"

    assert [r.spread for r in data.readings(station.roles["meter"])] == ["0.01", ""]
    _editor(ws).reading("meter", "measure_dc_voltage", "3.4", "0.01")
    _editor(ws).rename_reading("meter", "identify", "idn")
    text = ws.text("station", "bench")
    assert "nominal: 3.4" in text and "# noisy" in text and "idn: Acme" in text
    assert "# the multimeter" in text
    _editor(ws).add_reading("meter")
    _editor(ws).delete_reading("meter", "measure")
    _editor(ws).definition("meter", "", "dmm")
    assert ws.content("station", "bench")["instruments"]["meter"]["type"] == "dmm"
    _editor(ws).definition("meter", "dmm", "dmm")
    assert [p for p in ws.problems() if not p.existed_before] == []


def test_a_station_built_on_another(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    two = _editor(ws, "two")
    two.role("spare", "resource_name", "GPIB::1")
    assert data.Station(ws, "two").overrides("spare")
    _editor(ws, "two").back_to_base("spare")
    _editor(ws, "two").delete_role("spare", [])
    assert ws.content("station", "two")["instruments"] == {"spare": None}
    assert data.Station(ws, "two").left_out() == ["spare"]
    _editor(ws, "two").restore("spare")
    with pytest.raises(Refused, match="comes from bench"):
        _editor(ws, "two").rename_role("meter", "dvm", [])
    name = _editor(ws, "two").add_role()
    assert name == "new_role"
    _editor(ws, "two").role(name, "serial_number", "SN-9")
    assert 'instruments:\n  new_role: {serial_number: "SN-9"}' in ws.text("station", "two")
    _editor(ws, "two").role(name, "serial_number", "")
    # a role that names nothing yet is for validate to report
    assert [p.field for p in ws.problems() if not p.existed_before] == ["instruments.new_role.type"]


async def test_the_page(tmp_path: Path, monkeypatch: Any) -> None:
    _project(tmp_path)
    monkeypatch.chdir(tmp_path)
    pages: list[editor.StationEditorPage] = []

    async def page(station_id: str) -> None:
        pages.append(editor.StationEditorPage(station_id, Path.cwd(), "", ""))
        await open_page(pages[-1])

    async with user_simulation(root=lambda: None) as user:
        ui.page("/stations/{station_id}/edit")(page)
        await user.open("/stations/bench/edit")
        await user.should_see("+ Add an instrument", retries=50)
        await user.should_see("jig › rail")
        shown = pages[-1]
        with user:
            shown._delete_role("meter")
        await user.should_see("meter is used by jig", retries=50)
        with user:
            shown._add_role()
        await user.should_see("Added an instrument", retries=50)
        with user:
            shown._tab("compare")
        await user.should_see("on bench", retries=50)
        with user:
            shown.pick("settings")
        await user.should_see("Computer name", retries=50)
