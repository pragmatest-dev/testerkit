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
from testerkit.ui.editor.references import unsaved_users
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


def test_sidecars_of_one_name_both_count(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    for folder, role in (("a", "spare"), ("b", "meter")):
        path = tmp_path / "tests" / folder / "test_x.yaml"
        path.parent.mkdir(parents=True)
        path.write_text(f"mocks: [{{target: {role}.read, return_value: 1}}]\n", encoding="utf-8")
    assert "tests/a/test_x" in data.Project(ws, "bench").role_users("spare")


def test_a_reading_keeps_its_type(tmp_path: Path) -> None:
    ws = _project(tmp_path)

    def typed(method: str, text: str) -> object:
        _editor(ws).reading("meter", method, text, "")
        return ws.content("station", "bench")["instruments"]["meter"]["mock_config"][method]

    _editor(ws).add_reading("meter")
    assert typed("measure", "true") is True
    assert typed("measure", "false") is False
    assert typed("identify", "0043") == "0043"
    assert typed("identify", "true") == "true"
    _editor(ws).add_reading("meter")
    assert typed("measure_2", "0042") == "0042"


def test_what_a_change_copies_and_takes_back(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    ed = _editor(ws, "two")
    ed.simulate("meter", True)
    assert "copied" in ed.said and "from bench" in ed.said
    _editor(ws, "two").simulate("meter", False)
    assert ws.text("station", "two") == "base: bench\nname: Two\n"
    assert not ws.changed()


def test_a_new_file_can_be_dropped(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    ws.new("station", "extra", {"name": "Extra"})
    _editor(ws).setting("location", "Lab")
    assert ws.is_new("station", "extra") and not ws.is_new("station", "bench")
    _editor(ws, "two").setting("base", "extra")
    assert unsaved_users(ws, "station", "extra") == ["stations/two.yaml"]
    ws.undo()
    assert unsaved_users(ws, "station", "extra") == []
    ws.rename("station", "bench", "bench2")
    assert not ws.is_new("station", "bench2")


def test_a_station_built_on_another(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    two = _editor(ws, "two")
    two.role("spare", "resource_name", "GPIB::1")
    assert data.Station(ws, "two").overrides("spare")
    _editor(ws, "two").back_to_base("spare")
    _editor(ws, "two").delete_role("spare", [])
    assert ws.content("station", "two")["instruments"] == {"spare": None}
    assert data.Station(ws, "two").left_out() == ["spare"]
    _editor(ws, "two").restore("instruments", "spare")
    with pytest.raises(Refused, match="comes from bench"):
        _editor(ws, "two").rename_role("meter", "dvm", [])
    name = _editor(ws, "two").add_role()
    assert name == "new_role"
    _editor(ws, "two").role(name, "serial_number", "SN-9")
    assert "instruments:\n  new_role: {serial_number: SN-9}" in ws.text("station", "two")
    _editor(ws, "two").role(name, "serial_number", "")
    # a role that names nothing yet is for validate to report
    assert [p.field for p in ws.problems() if not p.existed_before] == ["instruments.new_role.type"]


def _words(element: ui.element) -> str:
    """The texts an element shows."""
    found = [element, *element.descendants()]
    return "|".join(str(t) for e in found if (t := getattr(e, "text", "")))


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
        await user.should_see("months left")  # the asset's calibration on the card
        shown = pages[-1]
        assert "months left" in _words(shown.rows["r|meter"])
        # the serial numbers there are assets for, to pick from
        assert [_words(item) for item in user.find(ui.menu_item).elements] == ["SN-1"]
        with user:
            shown._delete_role("meter")
        await user.should_see("meter is used by jig", retries=50)
        with user:
            shown._add_role()
        await user.should_see("Added an instrument", retries=50)
        with user:
            shown._tab("compare")
        await user.should_see("on bench", retries=50)
        compared = next(e for e in user.find(ui.element).elements if "tk-compare" in e.classes)
        assert {"M1", "SN-1"} <= set(_words(compared).split("|"))
        picked = shown.rows["r|meter"]
        with user:
            shown.select("r|meter")
        assert "tk-on" in picked.classes
        with user:
            shown.pick("settings")
        await user.should_see("Computer name", retries=50)
        (tmp_path / "assets/meter.yaml").write_text(
            'instrument: dmm\nserial_number: "SN-1"\ncal_due: 2001-01-01\n', encoding="utf-8"
        )
        await user.open("/stations/two/edit")
        await user.should_see("days overdue", retries=50)
        assert "tk-inh" in pages[-1].rows["r|meter"].classes
        assert "days overdue" in _words(pages[-1].rows["r|meter"])
        with user:
            pages[-1]._tab("compare")
        compared = next(e for e in user.find(ui.element).elements if "tk-compare" in e.classes)
        assert "days overdue" in _words(compared)
        # a role whose definition is gone can still be repaired
        (tmp_path / "stations/lost.yaml").write_text(
            "name: Lost\ninstruments:\n  meter: {definition: gone}\n", encoding="utf-8"
        )
        await user.open("/stations/lost/edit")
        await user.should_see("+ Add an instrument", retries=50)
        # a new file, never saved, can be dropped again
        page_ = pages[-1]
        with user:
            page_.ws.new("station", "extra", {"name": "Extra"})
            page_.id, page_.selected = "extra", "settings"
            page_._changed()
        await user.should_see("Drop this new file", retries=50)
        with user:
            page_.drop_new()
        # Only "extra": from NiceGUI 4 on a simulated user keeps its tab, and the edits above.
        assert not [f for f in page_.ws.changed() if f.id == "extra"]


def test_the_page_names_a_copy_that_leaves_out_an_address(tmp_path: Path) -> None:
    _project(tmp_path)
    (tmp_path / "assets/two.yaml").write_text(
        'station: bench\nserial_number: "2"\n', encoding="utf-8"
    )

    notes = editor.StationEditorPage("bench", tmp_path, "", "").file_notes()

    assert len(notes) == 1
    assert notes[0].startswith("assets/two.yaml: no address for `meter`;")
