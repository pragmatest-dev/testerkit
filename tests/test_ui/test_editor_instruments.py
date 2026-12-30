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
  rail: {function: dc_voltage, direction: input, unit: V, pin: VIN, bands: [{nominal: 40}]}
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


def test_another_function_keeps_only_numbers_of_the_same_unit(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    ed = _editor(ws)
    ed.range_value(0, "unit", "mV")
    _editor(ws).accuracy(0, "pct_reading", 1)
    signals = data.Project(ws, "psu").signals
    _editor(ws).function(0, "ac_voltage", signals | {"ac_voltage": ("voltage", "V")})
    signal = data.Instrument(ws, "psu").capabilities[0]["signals"]["voltage"]
    assert signal["range"] == {"low": 0, "high": 30, "unit": "mV"}
    assert signal["accuracy"] == {"pct_reading": 1}
    _editor(ws).function(0, "dc_current", signals)
    signal = data.Instrument(ws, "psu").capabilities[0]["signals"]["current"]
    assert signal == {"range": {"unit": "A"}}
    ed = _editor(ws)
    ed.function(1, "temperature", {})
    assert data.Instrument(ws, "psu").capabilities[1]["signals"]["current"] == {"range": {}}
    assert "cleared" in ed.said


def test_accuracy_in_its_own_unit() -> None:
    signal = {"range": {"high": 10, "unit": "V"}, "accuracy": {"absolute": 5, "unit": "mV"}}
    assert data.fixed_unit(signal) == "mV"
    assert data.accuracy_table(signal)[0][0] == ("10 V", "±5 mV")
    signal["accuracy"]["unit"] = "A"
    rows, reason = data.accuracy_table(signal)
    assert rows == [] and "A" in reason
    assert data.from_engineering("5μ") == 0.000005
    assert data.to_base(500, "mV") == (0.5, "V")
    with pytest.raises(Refused, match="unit is picked"):
        data.from_engineering("3 mV")


@pytest.mark.parametrize(
    "users",
    [
        {"profiles/p.yaml": "steps:\n  s:\n    connections: {supply: [CH2]}\n"},
        {"tests/test_x.yaml": "test_x:\n  connections: {supply: [CH1, CH2]}\n"},
        {
            "fixtures/mux.yaml": """\
instruments:
  mux: {type: switch, definition: psu, mock: true}
connections:
  rail: {instrument_role: supply, route: {switch_role: mux, channels: [CH2]}}
"""
        },
    ],
)
def test_who_uses_a_channel(tmp_path: Path, users: dict[str, str]) -> None:
    ws = _project(tmp_path)
    for name, text in users.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    assert data.Project(ws, "psu").channel_users("CH2")


def test_a_capability_keeps_a_channel(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    ed = _editor(ws)
    ed.commit("x", [ed._set(("capabilities", 0, "channels"), ["CH1", "CH2"])])
    _editor(ws).rename_channel("CH2", "OUT", [])
    assert ws.content("instrument", "psu")["capabilities"][0]["channels"] == ["CH1", "OUT"]
    _editor(ws).delete_channel("OUT", [])
    with pytest.raises(Refused, match="dc voltage"):
        _editor(ws).delete_channel("CH1", [])
    ws.discard()
    child = _editor(ws, "child")
    child.delete_channel("CH2", [])  # the base's ranges are copied to leave it out
    assert ws.content("instrument", "child")["capabilities"][0]["channels"] == ["CH1"]
    assert "copied" in child.said


def test_every_condition_row_is_marked(tmp_path: Path) -> None:
    ws = _project(tmp_path)
    (tmp_path / "parts/hot.yaml").write_text(
        """\
pins: {VIN: {designator: J1}}
characteristics:
  rail:
    pin: VIN
    function: dc_voltage
    direction: input
    unit: V
    bands:
      - {nominal: 5, when: {temperature: {low: 0, high: 50, unit: degC}}}
      - {nominal: 5, when: {temperature: {low: 51, high: 60, unit: degC}}}
      - {nominal: 2000, when: {temperature: {low: 61, high: 80, unit: degC}}}
  out: {function: dc_voltage, direction: output, unit: V, pin: VIN, bands: [{nominal: 7}]}
""",
        encoding="utf-8",
    )
    project = data.Project(ws, "psu")
    supplies = {"function": "dc_voltage", "direction": "output"}
    # what a part takes in is what a supply gives; what it puts out is for a meter
    assert [(n, v) for n, v, _ in project.needs(supplies) if n.startswith("hot")] == [
        ("hot › rail", 5.0),
        ("hot › rail", 2000.0),
    ]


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
    assert data.accuracy_table(signal)[0][1] == ("5 V", "±150 mV")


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
        # the part's 40 V is marked on the 0 to 30 V ruler, in red
        rulers = [e.content for e in user.find(ui.html).elements if "tk-ruler" in e.content]
        assert any('class="tk-bad"' in r and "board › rail: 40 V" in r for r in rulers)
        with user:
            shown.pick("k|0")
            shown.apply(lambda ed: ed.accuracy(0, "absolute", 5))
            shown.apply(lambda ed: ed.range_value(0, "unit", "mV"))
        await user.should_see("Fixed, mV", retries=50)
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
        for odd in ("k|abc", "k", "zz"):
            shown.selected = odd
            assert shown.selection() == "h|CH1", odd
        await user.open("/instruments/child/edit")
        await user.should_see("P2", retries=50)
        assert "tk-inh" in pages[-1].rows["k|0"].classes
