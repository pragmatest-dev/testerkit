"""The fixture editor agrees with what a run does: which wire a step takes, what uses a wire or
a site, and what is drawn when a file does not load.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.cli.validate import validate
from testerkit.editing import Workspace
from testerkit.models.enums import MeasurementFunction
from testerkit.ui.editor.page import open_page
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.fixtures import editor
from testerkit.ui.pages.fixtures import editor_data as data
from testerkit.ui.pages.fixtures import wiring_drawing as wiring

_DC, _AC = MeasurementFunction.DC_VOLTAGE, MeasurementFunction.AC_VOLTAGE


def _capability(function: str, direction: str, unit: str, signal: str = "voltage") -> str:
    return (
        f"  - function: {function}\n    direction: {direction}\n"
        f"    signals: {{{signal}: {{range: {{low: 0, high: 100, unit: {unit}}}}}}}\n"
    )


def _spec(function: str, direction: str, unit: str, pin: str) -> str:
    return (
        f"{{function: {function}, direction: {direction}, unit: {unit}, pin: {pin},"
        " bands: [{nominal: 1}]}"
    )


def _wire(pin: str, channel: str = "a", terminal: str = "hi", more: str = "") -> str:
    return (
        f"{{uut_pin: {pin}, instrument_role: dmm, instrument_channel: {channel},"
        f" instrument_terminal: {terminal}{more}}}"
    )


_FILES = {
    "testerkit.yaml": "name: example\n",
    "instruments/meter.yaml": (
        "manufacturer: A\nmodel: M1\nname: Meter\ntype: dmm\n"
        "channels: {a: {terminals: [hi, lo]}, b: {terminals: [hi, lo]}}\ncapabilities:\n"
        + _capability("dc_voltage", "input", "V")
        + _capability("ac_voltage", "input", "V")
        + _capability("dc_current", "input", "A", "current")
    ),
    "instruments/supply.yaml": (
        "manufacturer: A\nmodel: P1\nname: Supply\ntype: psu\n"
        "channels: {o1: {terminals: [hi, lo]}, o2: {terminals: [hi, lo]}}\ncapabilities:\n"
        + _capability("dc_voltage", "output", "V")
        + _capability("dc_current", "output", "A", "current")
    ),
    "instruments/mux.yaml": (
        "manufacturer: A\nmodel: X\nname: Mux\ntype: switch\n"
        "channels: {ch1: {}, ch2: {}, ch3: {}}\ncapabilities: []\n"
    ),
    "stations/bench.yaml": (
        "name: Bench\ninstruments:\n"
        "  dmm: {type: dmm, definition: meter, mock: true}\n"
        "  psu: {type: psu, definition: supply, mock: true}\n"
        "  mux: {type: switch, definition: mux, mock: true}\n"
    ),
    "parts/board.yaml": (
        "name: Board\npins:\n  VIN: {designator: J1, net: VIN}\n"
        "  V33: {designator: J2, net: V33}\n  V33_TP: {designator: J3, net: V33}\n"
        "  V09: {designator: J4, net: V09}\n  V18: {designator: J5}\ncharacteristics:\n"
        f"  vin: {_spec('dc_voltage', 'input', 'V', 'VIN')}\n"
        f"  idle: {_spec('dc_current', 'input', 'A', 'VIN')}\n"
        f"  rail: {_spec('dc_voltage', 'output', 'V', 'V33')}\n"
        f"  ripple: {_spec('ac_voltage', 'output', 'V', 'V33')}\n"
        f"  core: {_spec('dc_voltage', 'output', 'V', 'V09')}\n"
    ),
    "fixtures/jig.yaml": (
        "name: Jig\nparts: [board]\nstations: [bench]\nconnections:\n"
        f"  v33: {_wire('V33', more=', net: V33')}\n"
    ),
}


def _open(
    root: Path, monkeypatch: pytest.MonkeyPatch, id: str = "jig", **files: str
) -> tuple[Workspace, data.Project, data.Editor]:
    monkeypatch.chdir(root)  # definitions are looked up from the working folder, as served
    for name, text in {
        **_FILES,
        **{k.replace("__", "/") + ".yaml": v for k, v in files.items()},
    }.items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    ws = Workspace(root)
    ws.open("fixture", id)
    return ws, *_again(ws, id)


def _again(ws: Workspace, id: str = "jig") -> tuple[data.Project, data.Editor]:
    return data.Project(ws, id), data.Editor(data.Fixture(ws, id))


def _end(role: str = "dmm", channel: str = "a", terminal: str = "hi") -> data.Terminal:
    return data.Terminal(role=role, channel=channel, terminal=terminal)


def _taken(project: data.Project, pin: str, function: Any, net: str, id: str = "jig") -> str:
    """The wire a run takes for a pin."""
    wire = project.fixtures[id].connection_for_pin(pin, function, net)
    return wire.name if wire else ""


def test_a_wire_moved_to_another_pin_serves_that_pin_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws, _, ed = _open(tmp_path, monkeypatch)
    ed.set_wire("v33", {"uut_pin": "V09"}, None)
    project, ed = _again(ws)
    assert _taken(project, "V33", _DC, "V33") == ""
    assert _taken(project, "V09", _DC, "V09") == "v33"
    ed.set_wire("v33", {"uut_pin": "V18"}, None)  # a pin with no net
    assert "net" not in data.Fixture(ws, "jig").wires()["v33"]


def test_a_second_wire_leaves_the_first_what_it_measured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws, project, ed = _open(tmp_path, monkeypatch)
    assert ed.wire(project, "V33", _end(terminal="lo")) == "ripple"
    assert "v33 is for dc voltage only now" in ed.said
    project, ed = _again(ws)
    assert _taken(project, "V33", _DC, "V33") == "v33"
    assert _taken(project, "V33", _AC, "V33") == "ripple"
    # an input's current goes to a meter beside its supply
    ed.wire(project, "VIN", _end("psu", "o1"))
    project, ed = _again(ws)
    name = ed.wire(project, "VIN", _end(channel="b"))
    assert data.Fixture(ws, "jig").wires()[name]["function"] == "dc_current"
    assert data.Fixture(ws, "jig").wires()["vin"]["function"] == "dc_voltage"


def test_a_wire_or_site_that_is_named_elsewhere_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws, project, ed = _open(
        tmp_path,
        monkeypatch,
        fixtures__jig=_FILES["fixtures/jig.yaml"] + "sites: [{name: left}, {name: right}]\n",
        fixtures__panel="base: jig\nname: Panel\n",
        fixtures__other=f"name: Other\nconnections:\n  v33: {_wire('V33')}\n",
        sequences__s="steps:\n  - {name: t, test: tests/test_a.py::t, connections: [v33]}\n",
        assets__panel_1=(
            "fixture: panel\nserial_number: '1'\nsites: {right: {uut_resource_name: COM2}}\n"
        ),
    )
    users = project.wire_users("v33")
    assert users == ["sequences/s"]
    for change in (lambda: ed.delete_wire("v33", users), lambda: ed.rename_wire("v33", "x", users)):
        with pytest.raises(
            Refused, match="used by sequences/s.*test code is not|test code are not"
        ):
            change()
    assert project.site_users("right") == ["panel_1"]
    with pytest.raises(Refused, match="named by panel_1"):
        ed.rename_site(1, "door", project.site_users("right"))
    (tmp_path / "fixtures" / "panel.yaml").write_text(
        "base: jig\nname: Panel\nsites: [{name: a}, {name: b}]\n", encoding="utf-8"
    )
    result = CliRunner().invoke(validate, [str(tmp_path)])
    assert result.exit_code == 1
    assert "'right' is not a site of fixture 'panel'" in result.output


def test_what_does_not_load_is_named_and_not_drawn_from(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws, project, ed = _open(
        tmp_path,
        monkeypatch,
        stations__aaa="name: [\n",
        fixtures__jig=_FILES["fixtures/jig.yaml"].replace("[bench]", "[aaa, bench]"),
    )
    # one broken station file does not stop the editor
    ed.setting("manufacturer", "ACME")
    assert data.Fixture(ws, "jig").all["manufacturer"] == "ACME"
    assert ed.wire(project, "V09", _end(channel="b")) == "core"
    project, ed = _again(ws)
    assert project.station_of(ed.fixture) == "bench"
    notes = project.notes(ed.fixture)
    assert notes[0].startswith("stations/aaa.yaml does not load: ")
    assert project.drawn_note(ed.fixture) == (
        "These are the instruments of Bench. The fixture also lists aaa."
    )

    (tmp_path / "fixtures" / "one.yaml").write_text(
        "name: One\nparts: [board]\nstations: [aaa]\n", encoding="utf-8"
    )
    ws.open("fixture", "one")
    project, ed = _again(ws, "one")
    assert project.station_of(ed.fixture) == "aaa"  # never a station it does not list
    assert project.roles(ed.fixture) == []
    fit = project.fit(ed.fixture, project.capabilities(ed.fixture), "V09", _end())
    assert fit.why == "stations/aaa.yaml does not load"
    (tmp_path / "parts" / "board.yaml").write_text("name: [\n", encoding="utf-8")
    project, ed = _again(ws, "jig")
    assert any(n.startswith("parts/board.yaml does not load") for n in project.notes(ed.fixture))
    fit = project.fit(ed.fixture, project.capabilities(ed.fixture), "V09", _end())
    assert not fit.ok


def test_a_template_station_is_not_drawn_for_want_of_a_choice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, project, ed = _open(
        tmp_path,
        monkeypatch,
        stations__a_design="name: Design\ninstruments: {dmm: {type: dmm}}\n",
        stations__bench="base: a_design\n" + _FILES["stations/bench.yaml"],
        fixtures__jig="name: Jig\nparts: [board]\n",
    )
    assert project.station_of(ed.fixture) == "bench"


def test_the_pins_show_what_a_run_takes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, project, ed = _open(
        tmp_path,
        monkeypatch,
        fixtures__jig=_FILES["fixtures/jig.yaml"].replace("V33}\n", "V33, function: dc_voltage}\n"),
    )
    served = project.served(ed.fixture, None)
    assert served.pins == {"V33": ["v33"]}
    assert "V33 is wired, but not for ac voltage (ripple)." in served.missing
    assert served.missing[-1] == "VIN, V09 have specs but no wire."


def test_an_instrument_with_no_definition_keeps_its_channel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws, project, ed = _open(
        tmp_path,
        monkeypatch,
        stations__bench="name: Bench\ninstruments: {dmm: {type: dmm}, two: {type: dmm}}\n",
    )
    two = next(r for r in project.roles(ed.fixture) if r.name == "two")
    ed.pick_instrument("v33", two, None)
    wire = data.Fixture(ws, "jig").wires()["v33"]
    assert (wire["instrument_role"], wire["instrument_channel"]) == ("two", "a")


def test_what_is_copied_from_a_base_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jig = _FILES["fixtures/jig.yaml"] + "sites: [{name: left}, {name: right}]\n"
    ws, _, ed = _open(
        tmp_path,
        monkeypatch,
        "panel",
        fixtures__jig=jig,
        fixtures__panel="base: jig\nname: Panel\n",
    )
    ed.set_wire("v33", {"instrument_terminal": "lo"}, 1)
    assert re.search(r"\d+ lines copied into this file from jig", ed.said)
    ws.undo()
    _, ed = _again(ws, "panel")
    ed.set_wire("v33", {"instrument_terminal": "lo"}, None)
    assert "copied into this file from jig" in ed.said
    # leaving out, then building on nothing: the empty entry goes with the base
    ws.undo()
    _, ed = _again(ws, "panel")
    ed.delete_wire("v33", [])
    _, ed = _again(ws, "panel")
    ed.build_on("")
    assert "v33" not in ws.text("fixture", "panel")


def test_what_can_never_be_right_is_refused_or_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws, _, ed = _open(tmp_path, monkeypatch)
    ed.route("v33", "switch_role", "mux", None)
    held = [p for p in ws.problems() if not p.existed_before]
    assert [p.problem for p in held] == ["the switch route closes no channel"]
    _, ed = _again(ws)
    with pytest.raises(Refused, match="has no channel 'ch9'; it has ch1, ch2, ch3"):
        ed.route("v33", "channels", "ch1, ch9", None)
    ed.route("v33", "channels", "ch1", None)
    assert ws.problems() == []
    with pytest.raises(Refused, match="closes no channel"):
        _again(ws)[1].route("v33", "channels", "", None)
    _, ed = _again(ws)
    with pytest.raises(Refused, match="wait below zero"):
        ed.route("v33", "settling_seconds", "-0.005", None)
    with pytest.raises(Refused, match="Another site is already called left"):
        ed.add_site()
        _, ed = _again(ws)
        ed.rename_site(1, "left", [])


def test_a_new_wire_behind_a_switch_says_what_it_could_not_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    switched = ", route: {switch_role: mux, channels: %s}"
    two = _wire("V33", more=switched % "[ch1, ch3]")
    ws, project, ed = _open(
        tmp_path,
        monkeypatch,
        fixtures__jig=_FILES["fixtures/jig.yaml"].split("  v33")[0] + f"  v33: {two}\n",
    )
    ed.wire(project, "V09", _end())
    assert ed.said.endswith("through mux. Say which channels it closes")
    assert data.Fixture(ws, "jig").wires()["core"]["route"]["channels"] == []

    ws.discard()
    path = tmp_path / "fixtures" / "jig.yaml"
    full = "".join(
        f"  w{n}: {_wire(pin, 'a' if n == 1 else 'b', more=switched % f'[ch{n}]')}\n"
        for n, pin in enumerate(("V33", "VIN", "V18"), 1)
    )
    path.write_text(path.read_text().split("  v33")[0] + full, encoding="utf-8")
    ws.open("fixture", "jig")
    project, ed = _again(ws)
    ed.wire(project, "V09", _end())
    assert ed.said.endswith("mux has no free channel, so it goes directly to the terminal")


def test_the_fixtures_own_controller_is_a_role_under_its_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jig = (
        "name: Jig\nparts: [board]\ndriver: builtins.object\nresource_name: X\n"
        "connections:\n  v: {uut_pin: V33, instrument_role: jig, instrument_channel: '1',"
        " route: {switch_role: jig, channels: [k1]}}\n"
    )
    ws, project, ed = _open(tmp_path, monkeypatch, fixtures__jig=jig)
    role = next(r for r in project.roles(ed.fixture) if r.name == "jig")
    assert role.driver
    listed = wiring.lines(project.roles(ed.fixture), ed.fixture.wires())
    assert "not an instrument of this station" not in [x.what for x in listed]
    with pytest.raises(Refused, match="one board only"):
        ed.add_site()
    assert ed.rename_file("jig2", []) == "jig2"
    text = ws.text("fixture", "jig2")
    assert "instrument_role: jig2" in text and "switch_role: jig2" in text
    switch = wiring.lines(
        project.roles(ed.fixture), {"x": {"instrument_role": "mux", "instrument_channel": "ch1"}}
    )
    assert "a switch" in [x.what for x in switch]


# -- the drawing ----------------------------------------------------------------


def _rows(path: str, left: float, right: float) -> list[float]:
    """The heights, in rows, a wire's path has between ``left`` and ``right``."""
    found: list[float] = []
    at = (0.0, 0.0)
    for command, numbers in re.findall(r"([MCL])([^MCL]*)", path):
        values = [float(v) for v in numbers.split()]
        points = list(zip(values[::2], values[1::2], strict=True))
        if command == "M":
            at = points[0]
            continue
        control = [at, *points] if command == "C" else [at, at, points[0], points[0]]
        for step in range(201):
            t = step / 200
            w = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3)
            x = sum(k * p[0] for k, p in zip(w, control, strict=True))
            if left <= x <= right:
                found.append(sum(k * p[1] for k, p in zip(w, control, strict=True)) / 100)
        at = points[-1]
    return found


def test_direct_wires_pass_a_switch_above_or_below(tmp_path: Path) -> None:
    pins = [data.Pinned(name=f"P{n:02}", net=f"N{n}") for n in range(12)]
    listed = [wiring.Line(terminal=_end(channel=str(n))) for n in range(12)]
    wires: dict[str, dict[str, Any]] = {
        f"w{n}": {
            "uut_pin": f"P{n:02}",
            "instrument_role": "dmm",
            "instrument_channel": str(n),
            "instrument_terminal": "hi",
        }
        for n in range(12)
    }
    # two wires that cross, through the middle where the switch is
    wires["w3"]["instrument_channel"], wires["w8"]["instrument_channel"] = "8", "3"
    for n, name in enumerate(("w4", "w5", "w6"), 1):
        wires[name]["route"] = {"switch_role": "mux", "channels": [f"ch{n}"]}
    for edges in ((38.0, 62.0), (26.0, 74.0)):
        drawn = wiring.drawing(pins, listed, wires, edges)
        box = drawn.boxes[0]
        for path in drawn.paths:
            if path.wire not in ("w4", "w5", "w6"):
                behind = [y for y in _rows(path.d, *edges) if box.top <= y <= box.top + box.height]
                assert not behind, (path.wire, edges)
        # one wire less moves no other
        fewer = {k: v for k, v in wires.items() if k != "w2"}
        again = {p.wire: p.d for p in wiring.drawing(pins, listed, fewer, edges).paths}
        assert again == {p.wire: p.d for p in drawn.paths if p.wire != "w2"}
    assert wiring.closes("ch1") == "ch1"
    assert wiring.closes("r0c0+r0c1+r1c4") == "r0c0 +2"


def test_wires_on_one_terminal_are_named_together() -> None:
    pins = [data.Pinned(name=n, net=net) for n, net in (("A", "1"), ("B", "2"), ("C", "3"))]
    pins += [data.Pinned(name=n, net="G") for n in ("G1", "G2")]
    end = {"instrument_role": "dmm", "instrument_channel": "a", "instrument_terminal": "hi"}
    wires = {n.lower(): {**end, "uut_pin": n} for n in ("A", "B", "C")}
    assert wiring.short_warnings(wires, pins) == [
        "a, b and c join three pins at one terminal, with nothing to switch between them."
    ]
    ground = {n.lower(): {**end, "uut_pin": n} for n in ("G1", "G2")}
    assert wiring.shorts(ground, pins) == []


def test_what_an_edit_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    switched = ", net: V33, route: {switch_role: mux, channels: [ch1]}"
    jig = (
        "name: Jig\nparts: [board]\nstations: [bench, other]\nconnections:\n"
        f"  v33: {_wire('V33', more=switched)}\n"
        f"  v09: {_wire('V09', more=switched.replace('V33', 'V09').replace('ch1', 'ch2'))}\n"
        "sites:\n  - {name: left, connections: {v33: {instrument_terminal: lo}}}\n"
        "  - {name: right}\n"
    )
    ws, project, ed = _open(
        tmp_path,
        monkeypatch,
        stations__other=_FILES["stations/bench.yaml"],
        parts__board=_FILES["parts/board.yaml"]
        + f"  probe: {_spec('dc_voltage', 'output', 'V', 'V33_TP')}\n",
        fixtures__jig=jig,
        fixtures__child="base: jig\nname: Child\n",
    )
    assert project.station_of(ed.fixture) == "bench"  # the first listed, not the last
    # a wire that reaches a pin by its net leaves nothing missing there
    assert "V33_TP" not in " ".join(project.served(ed.fixture, None).missing)
    # the switch box lists its wires in the order of the pins
    pins, wires = project.pins(ed.fixture), ed.fixture.wires()
    listed = wiring.lines(project.roles(ed.fixture), wires)
    shuffled = dict(reversed(wires.items()))
    box = wiring.drawing(pins, listed, shuffled, (38, 62)).boxes[0]
    assert [name for name, _ in box.wires] == ["v33", "v09"]

    ed.route("v09", "settling_seconds", "0.025", None)
    assert data.Fixture(ws, "jig").wires()["v09"]["route"]["settling_seconds"] == 0.025
    project, ed = _again(ws)
    ed.rename_wire("v33", "rail", [])
    assert data.Fixture(ws, "jig").wires(0)["rail"]["instrument_terminal"] == "lo"
    assert "v33" not in ws.text("fixture", "jig")
    ws.open("fixture", "child")
    _, ed = _again(ws, "child")
    ed.delete_wire("v09", [])
    assert ws.content("fixture", "child")["connections"] == {"v09": None}


def _drawn(page: editor.FixtureEditorPage) -> dict[str, set[str]]:
    """The classes of each pin, terminal and wire of the wide drawing."""
    found = {}
    for element in page.frame.list.descendants():
        key = element.props.get("data-keep") or ""
        if key.startswith("tk-desk "):
            found[key.removeprefix("tk-desk ")] = set(element.classes)
    wide = next(e for e in page.frame.list.descendants() if "tk-desk" in e.classes)
    for element in wide.descendants():
        if "data-wire" in element.props:
            found[f"wire {element.props['data-wire']}"] = set(element.classes)
    return found


@pytest.mark.asyncio
async def test_what_the_page_shows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    jig = (
        "name: Jig\nparts: [board]\nstations: [bench]\n"
        "instruments:\n  relay: {type: dmm, definition: meter, mock: true}\n"
        "connections:\n"
        f"  v33: {_wire('V33')}\n  v09: {_wire('V09')}\n  odd: {_wire('NOPE', 'b')}\n"
    )
    sites = (
        "name: Sites\nparts: [board]\nstations: [bench]\nconnections:\n"
        f"  v33: {_wire('V33')}\n  v09: {_wire('V09', 'b')}\n"
        "sites:\n  - {name: left, connections: {v33: {instrument_terminal: lo}}}\n"
        "  - {name: right}\n"
    )
    ws, _, _ = _open(
        tmp_path,
        monkeypatch,
        fixtures__jig=jig.replace("odd: " + _wire("NOPE", "b"), "odd: " + _wire("V18", "b")),
        fixtures__two=sites,
        parts__board=_FILES["parts/board.yaml"].replace(
            "  core: ", f"  far: {_spec('dc_voltage', 'output', 'V', 'V18')}\n  core: "
        ),
    )
    pages: list[editor.FixtureEditorPage] = []

    async def page(fixture_id: str) -> None:
        pages.append(editor.FixtureEditorPage(fixture_id, tmp_path, "", ""))
        await open_page(pages[-1])

    async with user_simulation(root=lambda: None) as user:
        ui.page("/fixtures/{fixture_id}/edit")(page)
        await user.open("/fixtures/jig/edit")
        await user.should_see("join two pins at one terminal", retries=50)
        await user.should_see("VIN has a spec but no wire", retries=50)
        shown = pages[-1]
        drawn = _drawn(shown)
        assert "tk-bad" in drawn["wire v33"] and "tk-bad" in drawn["wire v09"]
        assert "relay a hi" in " ".join(drawn).replace("end ", "")  # the fixture's own
        await user.should_see("rail")  # Used by, of the picked wire
        with user:
            shown.pick("n|VIN")
        drawn = _drawn(shown)
        # a meter cannot feed an input: dimmed, with no +
        assert "tk-dimt" in drawn["end dmm b lo"] and "tk-can" not in drawn["end dmm b lo"]
        assert "tk-can" in drawn["end psu o1 hi"]
        plus = [e for e in shown.frame.list.descendants() if e.tag == "em"]
        marked = {e.parent_slot.parent.props["data-keep"] for e in plus if e.parent_slot}
        assert "tk-desk end psu o1 hi" in marked and "tk-desk end dmm b lo" not in marked
        await user.open("/fixtures/two/edit")
        await user.should_see("Sites", retries=50)
        shown = pages[-1]
        with user:
            shown._tab("s0")
        drawn = _drawn(shown)
        assert "tk-mine" in drawn["wire v33"] and "tk-shared" in drawn["wire v09"]
    ws.discard()


@pytest.mark.asyncio
async def test_a_pin_no_part_has_is_marked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _open(
        tmp_path,
        monkeypatch,
        fixtures__jig=_FILES["fixtures/jig.yaml"] + f"  odd: {_wire('NOPE', 'b')}\n",
    )
    pages: list[editor.FixtureEditorPage] = []

    async def page(fixture_id: str) -> None:
        pages.append(editor.FixtureEditorPage(fixture_id, tmp_path, "", ""))
        await open_page(pages[-1])

    async with user_simulation(root=lambda: None) as user:
        ui.page("/fixtures/{fixture_id}/edit")(page)
        await user.open("/fixtures/jig/edit")
        await user.should_see("NOPE", retries=50)
        drawn = _drawn(pages[-1])
        assert "tk-unknown" in drawn["pin NOPE"] and "tk-unknown" not in drawn["pin V33"]
