"""The part editor: what each action writes, what it refuses, and the page itself.

The projects here are temporary and hold no run history; the query for past readings is
replaced, so no daemon starts.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from testerkit.analysis.measurement_facets import ParametricRow
from testerkit.data.read_models import MeasurementCombinationsCatalogRow
from testerkit.editing import Workspace
from testerkit.ui.editor import session
from testerkit.ui.editor.dialogs import yaml_html
from testerkit.ui.editor.marks import Window, condition_chart_svg, limit_strip_svg
from testerkit.ui.editor.page import open_page
from testerkit.ui.editor.readings import converted
from testerkit.ui.pages.parts import editor, readings
from testerkit.ui.pages.parts import editor_data as data

# Fields the editor never offers (resolution, typical, a list of values, attributes), numbers
# written in their own way, and comments.
_BOARD = """\
# Example board.
name: Board  # the name
pins:
  VOUT: {designator: J1.1, net: 3V3}
  GND: {designator: J1.2, type: ground}
  SPARE: {designator: J1.3}
characteristics:
  # The rail.
  rail:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    datasheet_ref: "Table 4"
    bands:
      # warm
      - nominal: 3.30
        accuracy: {pct_reading: 2}
        resolution: {value: 0.001, unit: V}
        typical: 3.31
        when:
          load: {values: [0.1, 0.5], unit: A}
  leak:
    function: dc_current
    direction: input
    unit: uA
    pin: VOUT
    bands:
      - nominal: 0.000002
  resistance:
    function: resistance
    direction: output
    unit: ohm
    pin: VOUT
    bands:
      - nominal: 1200000
"""
_FIXTURE = """\
name: Jig
parts: [board]
connections:
  measure: {uut_pin: VOUT, instrument_role: dmm}
"""
_SEQUENCE = """\
name: rail
steps:
  - name: check_rail
    test: tests/test_rail.py::test_rail
    limits:
      v_rail: {characteristic: rail, tolerance_pct: 2}
"""


def _project(root: Path, files: dict[str, str]) -> Path:
    for name, text in {"testerkit.yaml": "name: example\n", **files}.items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _board(root: Path) -> Workspace:
    files = {"parts/board.yaml": _BOARD, "fixtures/jig.yaml": _FIXTURE}
    return Workspace(_project(root, files | {"sequences/rail.yaml": _SEQUENCE}))


def _editor(workspace: Workspace, part: str = "board") -> data.Editor:
    return data.Editor(data.Part(workspace, part))


def _rows(workspace: Workspace, part: str = "board") -> dict[tuple[str, int], data.SpecRow]:
    return {(r.name, r.index): r for r in data.Part(workspace, part).spec_rows()}


def _file(workspace: Workspace) -> str:
    return (workspace.root / "parts/board.yaml").read_text(encoding="utf-8")


def test_typed_numbers_and_tolerances(tmp_path: Path) -> None:
    ws = _board(tmp_path)
    rows = _rows(ws)
    assert (rows["rail", 0].low, rows["rail", 0].high) == (3.234, 3.366)
    assert rows["rail", 0].tolerance == "2%"
    assert data.plain(rows["leak", 0].nominal) == "2e-06"
    assert data.plain(rows["resistance", 0].nominal) == "1200000"
    assert data.unit_text("uA") == "µA" and data.unit_text("ohm") == "Ω"
    assert rows["rail", 0].when == "load 0.1, 0.5 A"

    _editor(ws).value("leak", 0, "tolerance", "1% + 1e-9")
    _editor(ws).value("resistance", 0, "low", "1199999.5")
    assert _rows(ws)["resistance", 0].low == 1199999.5
    _editor(ws).value("leak", 0, "nominal", "1e-6")
    ws.save()
    text = _file(ws)
    assert "3.30" in text  # a number that was not changed keeps the way it is written
    assert "# warm" in text and "# the name" in text and "# The rail." in text
    assert "1.0e-06" in text  # a small number is written so it reads back as a number
    assert data.Part(Workspace(tmp_path), "board").entries("characteristics")["leak"]

    assert data.parse_tolerance("") is None
    assert data.parse_tolerance("±0.06") == {"absolute": 0.06}
    assert data.parse_tolerance("5% of range") == {"pct_range": 5.0}
    assert str(data.parse_tolerance("3% + 0.10")) == "{'pct_reading': 3, 'absolute': 0.1}"
    for text in ("abc", "-1", "0", "1 +", "2%%"):
        with pytest.raises(data.Refused, match="A tolerance is a number above 0"):
            data.parse_tolerance(text)
    with pytest.raises(data.Refused, match="not a number"):
        data.number("nan")


def test_refusals_leave_the_part_alone(tmp_path: Path) -> None:
    ws = _board(tmp_path)
    project = data.Project(ws)
    refused = [
        (lambda e: e.value("rail", 0, "nominal", ""), "A tolerance needs a nominal value"),
        (lambda e: e.value("rail", 0, "high", "3"), "not both"),
        (lambda e: e.value("resistance", 0, "nominal", ""), "needs a low, nominal or high value"),
        (lambda e: e.paste("rail", 0, "9\t1"), "low is above high"),
        (
            lambda e: e.paste("rail", 0, "a\tb"),
            r"Nothing pasted. Left out rail \(line 1\): “a” is not a number",
        ),
        (lambda e: e.rename(project, "characteristics", "rail", "vout"), "check_rail"),
        (lambda e: e.delete(project, "characteristics", "rail"), "Take it out there first"),
        (lambda e: e.delete(project, "pins", "VOUT"), "used by spec rail and spec leak"),
        (lambda e: e.rename(project, "pins", "SPARE", "GND"), "GND is taken"),
    ]
    for change, reason in refused:
        with pytest.raises(data.Refused, match=reason):
            change(_editor(ws))
    assert not ws.changed()
    assert [str(u) for u in project.wires("board", "VOUT", "3V3")] == ["jig › measure"]
    assert [str(u) for u in project.spec_steps("rail")] == ["rail › check_rail"]


def test_editing_keeps_what_it_does_not_offer(tmp_path: Path) -> None:
    ws = _board(tmp_path)
    project = data.Project(ws)
    kept = ("resolution", "typical: 3.31", "values: [0.1, 0.5]", 'datasheet_ref: "Table 4"')

    _editor(ws).value("rail", 0, "nominal", "3.31")
    _editor(ws).value("rail", 0, "tolerance", "0.1")
    _editor(ws).field("characteristics", "rail", "direction", "bidir")
    number = _editor(ws).add_row("rail")
    _editor(ws).condition("rail", number, "temperature", "low", "-20")
    _editor(ws).condition("rail", number, "", "name", "vin")
    _editor(ws).condition("rail", number, "vin", "name", "")
    _editor(ws).delete_row("rail", number)
    assert _editor(ws).rename(project, "pins", "SPARE", "test point 2") == "test_point_2"
    _editor(ws).delete(project, "pins", "test_point_2")
    _editor(ws).setting("revision", "B")
    _editor(ws).add_pin()
    bus = _editor(ws).add_bus()
    _editor(ws).add_signal(bus)
    _editor(ws).add_signal(bus)
    _editor(ws).signal(bus, 1, "role", "clock")
    _editor(ws).frequency(bus, 400000)
    _editor(ws).remove_signal(bus, 0)
    text = ws.text("part", "board")
    for part in (*kept, "# warm", "# The rail.", "frequency: 400000", "role: clock"):
        assert part in text
    group = data.Part(ws, "board").entries("signal_groups")[bus]
    assert group["signals"] == [{"pin": "GND", "role": "clock"}]

    while ws.undo():
        pass
    assert not ws.changed() and ws.text("part", "board") == _BOARD


def test_rows_that_touch_and_pasted_rows(tmp_path: Path) -> None:
    ws = Workspace(
        _project(
            tmp_path,
            {
                "parts/board.yaml": "name: B\npins:\n  P: {designator: J1}\ncharacteristics:\n"
                "  rail:\n    function: dc_voltage\n    direction: output\n    unit: V\n"
                "    pin: P\n    bands:\n      - nominal: 3.3\n"
            },
        )
    )
    cold = _editor(ws).add_row("rail")
    warm = _editor(ws).add_row("rail")
    rows = _rows(ws)
    assert rows["rail", cold].when == "temperature -40 to below 0 °C"
    assert rows["rail", warm].when == "temperature 0 to 20 °C"
    _editor(ws).condition("rail", warm, "temperature", "high", "60")
    _editor(ws).condition("rail", warm, "temperature", "low", "25")
    assert _rows(ws)["rail", cold].when == "temperature -40 to 0 °C"
    with pytest.raises(data.Refused, match="below its start"):
        _editor(ws).condition("rail", warm, "temperature", "high", "10")

    said = _editor(ws).paste("rail", 0, "3\t3.3\t3.6\n4\t6\nx\ty")
    assert said.startswith("Pasted 2 rows. No header, so the middle column was taken as nominal")
    assert "rail row 3 (line 3): “x” is not a number" in said
    rows = _rows(ws)
    assert (rows["rail", 0].low, rows["rail", 0].high) == (3.0, 3.6)
    cold_row = rows["rail", cold]
    assert (cold_row.low, cold_row.nominal, cold_row.high) == (4, None, 6)


def test_a_part_that_builds_on_another(tmp_path: Path) -> None:
    ws = _board(tmp_path)
    ws.new("part", "small", {"name": "Small", "base": "board"})
    assert _rows(ws, "small")["rail", 0].inherited
    _editor(ws, "small").value("rail", 0, "tolerance", "1%")
    assert not _rows(ws, "small")["rail", 0].inherited
    assert _rows(ws)["rail", 0].tolerance == "2%"  # the base is left as it is

    project = data.Project(ws)
    for name, reason in (("rail", "also exists in board"), ("leak", "comes from board")):
        with pytest.raises(data.Refused, match=reason):
            _editor(ws, "small").rename(project, "characteristics", name, "other")
    with pytest.raises(data.Refused, match="part small"):
        _editor(ws).delete(project, "characteristics", "rail")

    _editor(ws, "small").delete(project, "characteristics", "leak")
    assert ("leak", 0) not in _rows(ws, "small")
    assert data.Part(ws, "small").left_out() == [("characteristics", "leak")]
    _editor(ws, "small").restore("characteristics", "leak")
    assert _rows(ws, "small")["leak", 0].inherited
    _editor(ws, "small").build_on("")
    assert [name for name, _ in _rows(ws, "small")] == ["rail"]


def test_leaving_out_an_entry_this_part_states_itself(tmp_path: Path) -> None:
    ws = _board(tmp_path)
    ws.new("part", "small", {"name": "Small", "base": "board"})
    _editor(ws, "small").value("leak", 0, "tolerance", "1%")  # now its own lines
    _editor(ws, "small").delete(data.Project(ws), "characteristics", "leak")
    assert data.Part(ws, "small").left_out() == [("characteristics", "leak")]


def test_what_the_panel_shows(tmp_path: Path) -> None:
    text = _board(tmp_path).text("part", "board")
    lines = data.entry_lines(text, "characteristics", "leak")
    shown = text.splitlines()[lines.start : lines.stop]
    assert shown[0] == "  leak:" and shown[-1] == "      - nominal: 0.000002"
    assert yaml_html(text, lines).count("tk-hi") == len(shown)
    assert data.entry_lines(text, "pins", "nothing") == range(0)
    chart = condition_chart_svg(
        [Window(start=0, end=10, low=1, high=2), Window(low=0, high=3)],
        unit="V",
        axis_unit="°C",
        label="Allowed range",
    )
    assert chart.count("<rect") == 3 and ">10 °C<" in chart
    assert condition_chart_svg([Window(low=0, high=1)], unit="V", axis_unit="", label="") == ""


def test_a_row_without_a_tolerance_judges_nothing(tmp_path: Path) -> None:
    ws = _board(tmp_path)
    page = editor.PartEditorPage("board", tmp_path, "", "")
    load: dict[str, float | str | bool] = {"load": 0.1}
    page.recorded = {
        "leak": ("uA", [readings.Reading(value=v) for v in (2e-06, 5.0)]),
        "rail": ("V", [readings.Reading(value=v, conditions=load) for v in (3.31, 9.0)]),
    }
    page.part = data.Part(ws, "board")

    drawing = page._strip(_rows(ws)["leak", 0])
    assert "var(--rail)" not in drawing and "<rect" not in drawing
    assert 'stroke="var(--faint)"' in drawing
    assert 'd="" stroke="var(--fail)"' in drawing and "2 readings, no limits" in drawing
    assert "var(--faint)" in limit_strip_svg(None, None, middle=3.3)  # also without readings

    drawing = page._strip(_rows(ws)["rail", 0])
    assert "var(--rail)" in drawing and 'd="" stroke="var(--fail)"' not in drawing
    assert "var(--faint)" not in drawing


def test_rows_with_comments_change_together(tmp_path: Path) -> None:
    text = (
        "name: B\npins:\n  P: {designator: J1}\n  S: {designator: J2}  # spare\n"
        "characteristics:\n  # the rail\n  rail:\n    function: dc_voltage\n    direction: output\n"
        "    unit: V\n    pin: P  # out\n    bands:\n"
        "      # cold\n      - nominal: 3.3  # c\n        when:\n"
        "          temperature: {low: -40, high: 0, unit: degC}\n"
        "      # warm\n      - nominal: 3.3  # w\n        when:\n"
        "          temperature: {low: 25, high: 85, unit: degC}\n"
        "  other:\n    function: dc_voltage\n    direction: output\n    unit: V\n"
        "    pin: P\n    bands:\n      - nominal: 1\n"
    )
    ws = Workspace(_project(tmp_path, {"parts/board.yaml": text}))
    comments = ("# spare", "# the rail", "# out", "# cold", "# c\n", "# warm", "# w\n")

    assert (
        _editor(ws)
        .paste("rail", 0, "3\t3.3\t3.6\n3.2\t3.3\t3.4")
        .startswith("Pasted 2 rows. No header")
    )
    _editor(ws).condition("rail", 1, "temperature", "low", "0")  # both rows change
    _editor(ws).add_row("rail")
    _editor(ws).delete_row("rail", 2)
    assert all(comment in ws.text("part", "board") for comment in comments)

    project = data.Project(ws)
    assert _editor(ws).rename(project, "characteristics", "rail", "rail 5") == "rail_5"
    assert _editor(ws).rename(project, "pins", "S", "S2") == "S2"
    now = ws.text("part", "board")
    assert all(comment in now for comment in comments)
    assert list(data.Part(ws, "board").entries("characteristics")) == ["rail_5", "other"]
    while ws.undo():
        pass
    assert ws.text("part", "board") == text


def test_steps_hold_a_spec_only_when_no_other_part_has_its_name(tmp_path: Path) -> None:
    ws = _board(tmp_path)
    ws.new("part", "small", {"name": "Small", "base": "board"})
    editing = _editor(ws, "small")
    editing.delete(data.Project(ws), "characteristics", "rail")  # board keeps it
    assert editing.said == "Deleted rail. Steps that name it: rail › check_rail"
    assert data.Part(ws, "small").left_out() == [("characteristics", "rail")]
    with pytest.raises(data.Refused, match="Take it out there first"):
        _editor(ws).delete(data.Project(ws), "characteristics", "rail")

    ws.discard()  # without "small", whose own lines would hold the rename
    ws.new("part", "apart", {"name": "Apart", "characteristics": {"rail": {}}})
    editing = _editor(ws)
    assert editing.rename(data.Project(ws), "characteristics", "rail", "r2") == "r2"
    assert editing.said == "Renamed to r2. Steps that name it: rail › check_rail"


def test_what_the_user_reads(tmp_path: Path) -> None:
    files = {
        "parts/a.yaml": "name: A\npart_number: N1\n",
        "parts/b.yaml": "name: B\npart_number: N1\n",
    }
    ws = Workspace(_project(tmp_path, files))
    ws.new("part", "c", {"name": "C", "characteristics": {"x": {"function": "dc_voltage"}}})
    said = [f"{p.problem} {p.fix or ''}" for p in ws.problems()]
    assert len(said) >= 2
    assert not [s for s in said if s.startswith("Value error") or str(tmp_path) in s]
    assert any("parts/b.yaml" in s for s in said)


def test_who_names_a_part(tmp_path: Path) -> None:
    ws = _board(tmp_path)
    ws.new("part", "small", {"name": "Small", "base": "board"})
    with pytest.raises(data.Refused, match="board is named by part small and fixture jig"):
        _editor(ws).rename_file("other", data.Project(ws).names_part("board"))
    for text, reason in (("", "needs a name"), ("jig", None)):
        if reason:
            with pytest.raises(data.Refused, match=reason):
                _editor(ws, "small").rename_file(text, data.Project(ws).names_part("small"))
    assert _editor(ws, "small").rename_file("tiny board-2", []) == "tiny_board-2"


class _Query:
    """The measurement query, answering from rows given here."""

    # measurement name -> (step path, spec, unit, minute, value)
    rows = {
        "v_rail": [
            ("a/one", "rail", "V", 2, 3.31),
            ("a/one", "rail", "V", 1, 3.29),
            ("a/two", "rail", "V", 3, 3.0),  # this step has meant two specs
            ("a/two", "other", "V", 4, 3.0),
            ("a/three", None, "V", 5, 9.0),  # a reading of no spec
        ],
        "i_leak": [("a/one", "leak", "uA", 1, 2.0), ("a/four", "leak", "nA", 2, 2000.0)],
    }

    def __enter__(self) -> _Query:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def measurement_identities(self, *, part: str) -> list[MeasurementCombinationsCatalogRow]:
        return [
            MeasurementCombinationsCatalogRow(
                step_path=step, measurement_name=name, characteristic=spec
            )
            for name, rows in self.rows.items()
            for step, spec, *_ in rows
        ]

    def parametric(self, *, y, x: str, group_by: str, **_kwargs: object) -> list[ParametricRow]:
        found = []
        for step, _, unit, minute, value in self.rows[y.name]:
            when = datetime(2030, 1, 1, 0, minute, tzinfo=UTC)
            at = when if x == "measurement_timestamp" else step
            found.append(
                ParametricRow(x=at, y=value, group=step if group_by == "step_path" else unit)
            )
        return found


def test_past_readings_are_used_only_when_their_spec_is_certain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(readings, "MeasurementsQuery", _Query)
    # "rail" from the one step that only ever meant it; "leak" has two units, so none
    found = readings.past_readings("PN")
    assert {k: (u, [r.value for r in v]) for k, (u, v) in found.items()} == {
        "rail": ("V", [3.29, 3.31])
    }
    assert converted([2000.0], "mV", "V") == [2.0]
    assert converted([1.0], "A", "V") == []
    assert converted([1.0], "widgets", "V") == []


# -- the page ------------------------------------------------------------------


def _root() -> None:
    ui.label("root")


def _spec_row(user: User, label: str) -> ui.input:
    fields = [e for e in user.find(kind=ui.input).elements if e.props.get("aria-label") == label]
    assert len(fields) == 1, label
    return fields[0]


def _fire(user: User, element: ui.element, event: str) -> None:
    assert user.client is not None
    for listener in list(element._event_listeners.values()):
        if listener.type == event:
            user.client.handle_event({"id": element.id, "listener_id": listener.id, "args": {}})


def _type(user: User, label: str, text: str) -> None:
    field = _spec_row(user, label)
    field.value = text
    _fire(user, field, "keydown.enter")


def _press(user: User, text: str) -> None:
    """Click a plain ``<button>`` of the editor by the text in it."""
    for label in user.find(text).elements:
        button = label.parent_slot.parent if label.parent_slot else None
        if button is not None and button.tag == "button":
            _fire(user, button, "click")
            return
    raise AssertionError(f"no button says {text!r}")


def _save(user: User, text: str = "Save") -> None:
    """Click the newest Save (or ``text``): the top bar's, or the one of the dialog it opened."""
    buttons = [b for b in user.find(kind=ui.button).elements if b.text == text]
    _fire(user, max(buttons, key=lambda b: b.id), "click")


def _top(user: User, label: str) -> None:
    """Click a button of the top bar, which shows an icon."""
    buttons = user.find(kind=ui.button).elements
    [button] = [b for b in buttons if b.props.get("aria-label") == label]
    _fire(user, button, "click")


async def test_the_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    files = {"parts/board.yaml": _BOARD, "parts/broken.yaml": "name: x\nwrong_key: 1\n"}
    _project(tmp_path, files)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(readings, "past_readings", lambda _part_number, _names: {})
    async with user_simulation(root=_root) as user:
        ui.page("/parts/{part_id}/edit")(editor.part_editor_page)

        await user.open("/parts/nothing/edit")
        await user.should_see("There is no part nothing.", retries=50)
        await user.open("/parts/broken/edit")
        await user.should_see("Correct the file in a text editor", retries=50)

        await user.open("/parts/board/edit")
        await user.should_see("+ Add a spec", retries=50)
        _type(user, "rail Nominal", "3.4")
        await user.should_see("rail changed")
        assert _spec_row(user, "rail Low").value == "3.332"
        _type(user, "rail High", "1")
        await user.should_see("not both")
        assert _spec_row(user, "rail High").value == "3.468"

        _press(user, "+ Add a spec")
        await user.should_see("Added a spec")
        await user.should_see("left", retries=100)  # it has no pin and no value yet
        _press(user, "Undo")
        await user.should_not_see("new_spec", retries=50)

        _save(user)
        await user.should_see("1 file changed", retries=100)
        (tmp_path / "parts/board.yaml").write_text(_BOARD + "# someone else\n", encoding="utf-8")
        _save(user)  # the dialog's Save
        await user.should_see("Saving is refused", retries=100)
        assert _file(Workspace(tmp_path)).endswith("# someone else\n")
        user.find("Drop its changes and read again").click()
        await user.open("/parts/board/edit")
        await user.should_see("+ Add a spec", retries=50)
        await user.should_not_see("Saving is refused")
        _type(user, "rail Nominal", "3.4")
        await user.should_see("rail changed")
        _save(user)
        await user.should_see("1 file changed", retries=100)
        _save(user)
        await user.should_see("Saved 1 file", retries=100)
        assert "nominal: 3.4" in _file(Workspace(tmp_path))

        # A simulated user has a new tab at every page, so hand it one workspace.
        one = Workspace(tmp_path)
        monkeypatch.setattr(session, "workspace", lambda _root: one)
        await user.open("/parts/board/edit")
        await user.should_see("+ Add a spec", retries=50)
        _save(user, "New")
        await user.should_see("New part.", retries=50)
        inputs = user.find(kind=ui.input).elements
        [title] = [e for e in inputs if "tk-tn" in e.classes]  # the file's name
        title.value = "first one"
        _fire(user, title, "keydown.enter")
        await user.should_see("first_one", retries=100)
        _top(user, "Undo")
        await user.should_not_see("first_one", retries=100)
        _top(user, "Redo")
        await user.should_see("first_one", retries=100)


async def test_undo_of_a_renamed_spec_keeps_it_picked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(tmp_path, {"parts/board.yaml": _BOARD})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(readings, "past_readings", lambda _part_number, _names: {})
    pages: list[editor.PartEditorPage] = []

    async def page() -> None:
        pages.append(editor.PartEditorPage("board", Path.cwd(), "", "c|leak|0"))
        await open_page(pages[-1])

    async with user_simulation(root=lambda: None) as user:
        ui.page("/parts/board/edit")(page)
        await user.open("/parts/board/edit")
        await user.should_see("+ Add a spec", retries=50)
        shown = pages[-1]
        with user:
            shown._rename("characteristics", "c", "leak", "spare", "|0")
        assert shown.selected == "c|spare|0"
        with user:
            shown.undo()
        assert shown.selected == "c|leak|0"
        assert "tk-on" in shown.rows["c|leak|0"].classes
        with user:
            shown.redo()
        assert shown.selected == "c|spare|0"


def test_a_pasted_header_decides_the_columns(tmp_path: Path) -> None:
    ws = _board(tmp_path)

    said = _editor(ws).paste("rail", 0, "Parameter\tMin\tTyp\tMax\tUnit\nVout\t3\t3.4\t3.6\tV")

    row = _rows(ws)["rail", 0]
    assert (row.low, row.nominal, row.typical, row.high) == (3.0, 3.3, 3.4, 3.6)
    assert "No tolerance now: rail" in said and "middle column" not in said
    with pytest.raises(data.Refused, match="needs a low, nominal or high value"):
        _editor(ws).value("leak", 0, "nominal", "")
    with pytest.raises(data.Refused, match="not both"):
        _editor(ws).value("rail", 0, "tolerance", "1%")
