"""The instrument definition editor: what each action writes, what it refuses, and the page.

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
from testerkit.ui.pages.instruments import editor
from testerkit.ui.pages.instruments import editor_data as data

_FILES = {
    "testerkit.yaml": "name: example\n",
    "instruments/psu.yaml": """\
manufacturer: A
model: P1
type: psu
channels:
  CH1: {terminals: [hi, lo]}  # front
  CH2: {terminals: [hi, lo]}
capabilities:
  # the rail
  - function: dc_voltage
    direction: output
    channels: [CH1, CH2]
    signals:
      voltage:
        range: {low: 0, high: 30, unit: V}  # front panel
  - function: dc_current
    direction: output
    signals:
      current:
        range: {low: 0, high: 3, unit: A}
""",
    "instruments/child.yaml": "base: psu\nmodel: P2\n",
    "stations/bench.yaml": """\
name: Bench
instruments:
  supply: {type: psu, definition: child, mock: true}
""",
    "fixtures/jig.yaml": """\
connections:
  rail: {uut_pin: VIN, instrument_role: supply, instrument_channel: CH1}
""",
    "parts/board.yaml": """\
pins: {VIN: {designator: J1}}
characteristics:
  rail: {function: dc_voltage, direction: input, unit: V, pin: VIN, bands: [{value: 40}]}
""",
}


def _project(root: Path) -> Workspace:
    for name, text in _FILES.items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return Workspace(root)


def _editor(ws: Workspace, id: str = "psu") -> data.Editor:
    ws.open("instrument", id)
    return data.Editor(data.Instrument(ws, id))


def test_numbers() -> None:
    assert data.engineering(0.0001) == "100µ"
    assert data.engineering(100_000_000) == "100M"
    assert data.engineering(1000) == "1000"
    assert data.from_engineering("100u") == 0.0001
    assert data.from_engineering(" 1.5 M ") == 1_500_000
    assert data.from_engineering("") is None
    assert data.with_unit(0.0001, "V") == "100 µV"
    with pytest.raises(Refused):
        data.from_engineering("1,5")
    signal = {"range": {"high": 10, "unit": "V"}, "accuracy": {"pct_reading": 1, "pct_range": 1}}
    assert data.accuracy_rows(signal)[1] == ("5 V", "±150 mV")


def test_ranges_and_channels(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    _editor(ws).range_value(0, "high", 36)
    text = ws.text("instrument", "psu")
    assert "high: 36" in text and "# front panel" in text and "# the rail" in text
    project = data.Project(ws, "psu")
    # a part asks for 40 V, so the mark is there to be judged against 36
    assert project.needs({"function": "dc_voltage", "direction": "output"}) == [
        ("board › rail", 40.0, "V")
    ]
    # a role of a variant uses this definition's channels; its file name is what it names
    assert project.channel_wires("CH1") == ["bench › supply › VIN"]
    assert project.stations_using() == ["bench"]
    assert project.named_by() == ["child"]
    with pytest.raises(Refused, match="CH1 is used by bench"):
        _editor(ws).rename_channel("CH1", "OUT", project.channel_users("CH1"))
    assert _editor(ws).rename_channel("CH2", "OUT", project.channel_users("CH2")) == "OUT"
    assert "channels: [CH1, OUT]" in ws.text("instrument", "psu")
    _editor(ws).delete_capability(1)
    _editor(ws).delete_channel("OUT", [])
    assert "dc_current" not in ws.text("instrument", "psu")
    assert ws.problems() == []


def test_a_variant_copies_the_list_it_changes(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    _editor(ws, "child").range_value(1, "high", 5)
    assert [c["function"] for c in ws.content("instrument", "child")["capabilities"]] == [
        "dc_voltage",
        "dc_current",
    ]
    project = data.Project(ws, "child")
    assert project.builds_on() == ["psu"]
    child = _editor(ws, "child")
    child.delete_channel("CH2", [])
    assert ws.content("instrument", "child")["channels"] == {"CH2": None}
    assert data.Instrument(ws, "child").left_out() == [("channels", "CH2")]
    assert ws.problems() == []


async def test_the_page(tmp_path: Path, monkeypatch: Any) -> None:
    _project(tmp_path)
    monkeypatch.chdir(tmp_path)
    pages: list[editor.InstrumentEditorPage] = []

    async def page(instrument_id: str) -> None:
        pages.append(editor.InstrumentEditorPage(instrument_id, Path.cwd(), "", ""))
        await open_page(pages[-1])

    async with user_simulation(root=lambda: None) as user:
        ui.page("/instruments/{instrument_id}/edit")(page)
        await user.open("/instruments/psu/edit")
        await user.should_see("+ Add something it measures or supplies", retries=50)
        await user.should_see("board › rail")
        shown = pages[-1]
        with user:
            shown.pick("h|CH1")
            shown._rename_channel("CH1", "OUT")
        await user.should_see("CH1 is used by bench", retries=50)
        with user:
            shown._tab("channels")
            shown._add(lambda ed: ed.add_channel())
        await user.should_see("Added channel 3", retries=50)
        with user:
            shown.pick("settings")
        await user.should_see("Stations", retries=50)
