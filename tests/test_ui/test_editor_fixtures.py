"""The fixture editor: what each action writes, what it refuses, and the page itself.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.editing import Workspace
from testerkit.ui.editor.page import open_page
from testerkit.ui.editor.references import wire_key
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.fixtures import editor
from testerkit.ui.pages.fixtures import editor_data as data
from testerkit.ui.pages.fixtures import wiring_drawing as wiring

_METER = """\
manufacturer: A
model: M1
name: Meter
type: dmm
channels: {a: {terminals: [hi, lo]}}
capabilities:
  - function: dc_voltage
    direction: input
    signals: {voltage: {range: {low: 0, high: 100, unit: V}}}
"""
_MUX = """\
manufacturer: A
model: X
name: Mux
type: switch
channels: {ch1: {}, ch2: {}}
capabilities: []
"""
_FILES = {
    "testerkit.yaml": "name: example\n",
    "instruments/meter.yaml": _METER,
    "instruments/mux.yaml": _MUX,
    "stations/bench.yaml": """\
name: Bench
instruments:
  dmm: {type: dmm, definition: meter, mock: true}
  mux: {type: switch, definition: mux, mock: true}
""",
    "parts/board.yaml": """\
name: Board
pins:
  VOUT: {designator: J1, net: V3}
  VAUX: {designator: J2}
  GND: {designator: J3, type: ground}
characteristics:
  rail: {function: dc_voltage, direction: output, unit: V, pin: VOUT, bands: [{nominal: 3.3}]}
  aux:
    function: dc_voltage
    direction: output
    unit: V
    pin: VAUX
    signals: {voltage: {range: {low: 0, high: 500, unit: V}}}
    bands: [{nominal: 3}]
""",
    "fixtures/jig.yaml": """\
name: Jig
parts: [board]
stations: [bench]
connections:
  rail:
    uut_pin: VOUT  # the rail
    instrument_role: dmm
    instrument_channel: a
    instrument_terminal: hi
    route: {switch_role: mux, channels: [ch1]}
sites:
  - name: left
  - name: right
""",
}


def _project(root: Path, monkeypatch: pytest.MonkeyPatch, **more: str) -> Workspace:
    monkeypatch.chdir(root)  # definitions are looked up from the working folder, as served
    for name, text in {**_FILES, **more}.items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return Workspace(root)


def _open(ws: Workspace, id: str = "jig") -> tuple[data.Project, data.Editor]:
    ws.open("fixture", id)
    return data.Project(ws, id), data.Editor(data.Fixture(ws, id))


def _hi(channel: str = "a", terminal: str = "hi") -> data.Terminal:
    return data.Terminal(role="dmm", channel=channel, terminal=terminal)


def test_wiring_a_pin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = _project(tmp_path, monkeypatch)
    project, ed = _open(ws)
    fixture = ed.fixture
    capabilities = project.capabilities(fixture)
    assert project.fit(fixture, capabilities, "VOUT", _hi()).functions == ("dc_voltage",)
    assert project.fit(fixture, capabilities, "VAUX", _hi()).why == "Its range does not cover aux"
    mux = data.Terminal(role="mux", channel="ch1")
    assert not project.fit(fixture, capabilities, "VOUT", mux).ok
    assert project.fit(fixture, capabilities, "GND", _hi()).ok
    served = project.served(fixture, None)
    assert served.specs == {"rail": [("board", "rail")]}
    assert served.missing == ["VAUX has a spec but no wire."]

    # a terminal already switched is reached through the switch's next free channel
    assert ed.wire(project, "VAUX", _hi()) == "vaux"
    assert ed.said == "Wired VAUX to dmm a hi through mux ch2"
    assert ed.fixture.wires()["rail"]["route"]["channels"] == ["ch1"]
    project, ed = _open(ws)
    assert wiring.shorts(ed.fixture.wires(), project.pins(ed.fixture)) == []
    with pytest.raises(Refused, match="needs its own function"):
        ed.wire(project, "VOUT", _hi(terminal="lo"))
    assert "# the rail" in ws.text("fixture", "jig")
    ed.route("vaux", "switch_role", "", None)
    wires = data.Fixture(ws, "jig").wires()
    assert "route" not in wires["vaux"]
    assert wiring.shorts(wires, project.pins(ed.fixture)) == [("rail", "vaux")]


def test_a_meter_with_relays_is_wired_to_and_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jig = _FILES["fixtures/jig.yaml"].replace("switch_role: mux", "switch_role: dmm")
    project, ed = _open(_project(tmp_path, monkeypatch, **{"fixtures/jig.yaml": jig}))
    roles = {r.name: (r.switch, r.routed) for r in project.roles(ed.fixture)}
    assert roles == {"dmm": (False, True), "mux": (True, False)}


def test_drawing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = _project(tmp_path, monkeypatch)
    project, ed = _open(ws)
    pins, roles = project.pins(ed.fixture), project.roles(ed.fixture)
    wires = ed.fixture.wires()
    listed = wiring.lines(roles, wires)
    assert [x.terminal.words if x.terminal else x.head for x in listed] == [
        "dmm",
        "dmm a hi",
        "dmm a lo",
    ]
    assert len(wiring.lines(roles, wires, only_used=True)) == 2
    drawn = wiring.drawing(pins, listed, wires, (38, 62))
    assert [(b.role, b.wires) for b in drawn.boxes] == [("mux", (("rail", "ch1"),))]
    start = f"M0 {(drawn.pin_offset + 0.5) * 100:.0f}C"
    assert drawn.paths[0].d.startswith(start) and drawn.paths[0].d.endswith(" 100 150")
    twice = {"a": wires["rail"] | {"route": None}, "b": wires["rail"] | {"uut_pin": "VAUX"}}
    assert wiring.shorts(twice, pins) == [("a", "b")]


def test_sites_state_only_what_differs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ws = _project(tmp_path, monkeypatch)
    _, ed = _open(ws)
    ed.move_wire("rail", _hi(terminal="lo"), 1)
    assert ed.fixture.wires()["rail"]["instrument_terminal"] == "hi"
    _, ed = _open(ws)
    assert ed.fixture.sites[1]["connections"] == {"rail": {"instrument_terminal": "lo"}}
    ed.shared_again("rail", "instrument_terminal", 1)
    _, ed = _open(ws)
    assert "connections" not in ed.fixture.sites[1]
    with pytest.raises(Refused, match="only a number"):
        ed.rename_site(0, "7", [])
    with pytest.raises(Refused, match="named by meter"):
        ed.remove_site(0, ["meter"])
    ed.remove_site(0, [])  # one site is no sites
    assert "sites" not in ws.text("fixture", "jig")


def test_what_would_break_another_file_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = _project(
        tmp_path,
        monkeypatch,
        **{
            "fixtures/spare.yaml": "base: jig\nname: Spare\nconnections: {rail: null}\n",
            "sequences/s.yaml": (
                "steps:\n  - {name: t, test: tests/test_a.py::test_a, connections: [rail]}\n"
            ),
        },
    )
    project, ed = _open(ws)
    users = project.wire_users("rail")
    assert users == ["sequences/s"]
    with pytest.raises(Refused, match="used by sequences/s"):
        ed.delete_wire("rail", users)
    with pytest.raises(Refused, match="used by sequences/s"):
        ed.rename_wire("rail", "v3", users)
    with pytest.raises(Refused, match="fixtures/spare builds on this"):
        ed.delete_wire("rail", [])
    assert project.named_by() == ["fixtures/spare"]
    ed.setting("name", "Jig 2")
    assert wire_key("connections.rail.instrument_role") == "w|rail"
    assert wire_key("fixture 'jig' connection 'rail'") == "w|rail"
    assert wire_key("stations") == "settings"


@pytest.mark.asyncio
async def test_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _project(tmp_path, monkeypatch)
    pages: list[editor.FixtureEditorPage] = []

    async def page(fixture_id: str) -> None:
        pages.append(editor.FixtureEditorPage(fixture_id, tmp_path, "", ""))
        await open_page(pages[-1])

    async with user_simulation(root=lambda: None) as user:
        ui.page("/fixtures/{fixture_id}/edit")(page)
        await user.open("/fixtures/jig/edit")
        await user.should_see("VAUX has a spec but no wire.", retries=50)
        shown = pages[-1]
        assert shown.selected == "w|rail"
        with user:
            shown.pick("n|VAUX")
        await user.should_see("Not wired yet. It has aux.")
        with user:
            shown.wire("VAUX", _hi())
        await user.should_see("Wired VAUX to dmm a hi through mux ch2", retries=50)
        with user:
            shown._tab("s1")
        await user.should_see("Site right uses the shared wires", retries=50)
        with user:
            shown.select("w|vaux")
            shown.wire("VAUX", _hi(terminal="lo"))
        await user.should_see("vaux goes to dmm a lo at this site", retries=50)
        assert shown.wires["vaux"]["instrument_terminal"] == "lo"
        with user:
            shown._tab("all")
        assert shown.wires["vaux"]["instrument_terminal"] == "hi"
        with user:
            shown.pick("settings")
        await user.should_see("Sites", retries=50)
        with user:
            shown.new_file()
        assert shown.ws.content("fixture", "new_fixture") == {
            "name": "New fixture",
            "parts": ["board"],
            "stations": ["bench"],
        }
