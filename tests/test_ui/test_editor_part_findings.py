"""The part editor's judging of readings, saving, pasting and names.

The projects are temporary and hold no run history; the query for past readings is replaced,
so no daemon starts.
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from testerkit import editing
from testerkit.analysis.measurement_facets import (
    ColumnSchema,
    DynamicFieldDescriptor,
    FieldRole,
    ParametricRow,
)
from testerkit.data.read_models import MeasurementCombinationsCatalogRow
from testerkit.editing import FileSave, SetValue, Workspace
from testerkit.execution.limits import derive_limit
from testerkit.store import load_part
from testerkit.ui.editor import session
from testerkit.ui.pages.parts import editor, readings
from testerkit.ui.pages.parts import editor_data as data

_THREE = """\
name: Board
pins:
  VOUT: {designator: J1, net: 3V3}
characteristics:
  rail:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    bands:
      - nominal: 3.3
        accuracy: {pct_reading: 2}
        when:
          temperature: {low: 0, high: 50, unit: degC, comparator: GELT}
      - nominal: 3.3
        accuracy: {pct_reading: 10}
        when:
          temperature: {low: 50, high: 100, unit: degC}
      - nominal: 3.3
        accuracy: {pct_reading: 1}
        when:
          temperature: {low: -40, high: 0, unit: degC, comparator: GELT}
"""


def _project(root: Path, files: dict[str, str]) -> Path:
    for name, text in {"testerkit.yaml": "name: example\n", **files}.items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _board(root: Path, text: str = _THREE, **more: str) -> Workspace:
    files = {f"parts/{name}.yaml": content for name, content in {"board": text, **more}.items()}
    return Workspace(_project(root, files))


def _editor(ws: Workspace, part: str = "board") -> data.Editor:
    return data.Editor(data.Part(ws, part))


def _rows(ws: Workspace, part: str = "board") -> dict[tuple[str, int], data.SpecRow]:
    return {(r.name, r.index): r for r in data.Part(ws, part).spec_rows()}


def _spec(ws: Workspace, name: str = "rail") -> dict[str, Any]:
    return data.Part(ws, "board").entries("characteristics")[name]


def _reading(value: float, **conditions: Any) -> readings.Reading:
    return readings.Reading(value=value, conditions=conditions)


# -- 1: a reading is judged by the row that applied to it ------------------------


def test_each_reading_is_on_the_row_a_run_would_take(tmp_path: Path) -> None:
    ws = _board(tmp_path)
    taken = [
        _reading(3.31, temperature=25),
        _reading(3.5, temperature=85),
        _reading(3.35, temperature=-20),
        _reading(3.2, temperature=150),  # no row holds it
        _reading(3.1),  # says no temperature
        _reading(3.0, temperature="hot"),
    ]
    assert data.readings_by_row(_spec(ws), taken) == {0: [3.31], 1: [3.5], 2: [3.35]}
    unconditional = {"bands": [{"nominal": 1}]}
    assert data.readings_by_row(unconditional, [_reading(1.0, load=2)]) == {0: [1.0]}
    twice = {"bands": [{"nominal": 1}, {"nominal": 2}]}  # a run does not load such a part
    assert data.readings_by_row(twice, [_reading(1.0)]) == {}

    page = editor.PartEditorPage("board", tmp_path, "", "")
    page.part = data.Part(ws, "board")
    page.recorded = {"rail": ("V", taken)}
    strips = [page._strip(row) for row in _rows(ws).values()]
    none_outside = 'd="" stroke="var(--tk-fail)"'
    assert none_outside in strips[0]  # 3.31 V at 25 °C, inside its row
    assert none_outside in strips[1]  # 3.5 V passed at 85 °C
    assert none_outside not in strips[2]  # 3.35 V failed at -20 °C
    assert 'd="M70.20 ' in strips[1]  # also in sight on the row whose limits are wider


class _Query:
    """The measurement query over three readings of one step, each at its temperature."""

    taken = [(1, 25, 3.31), (2, 85.5, 3.5), (3, -20, 3.35), (4, None, 3.2), (5, 25, 3.0)]

    def __enter__(self) -> _Query:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def measurement_identities(
        self, *, uut_part_number: str
    ) -> list[MeasurementCombinationsCatalogRow]:
        return [
            MeasurementCombinationsCatalogRow(
                step_path="a", measurement_name="v", characteristic="rail"
            )
        ]

    def describe_columns(self) -> ColumnSchema:
        temperature = DynamicFieldDescriptor(
            role=FieldRole.INPUT,
            name="temperature",
            value_types=["int", "float"],
        )
        return ColumnSchema(fixed=[], fields=[temperature])

    def parametric(self, *, y, x, group_by: str, **_kwargs: object) -> list[ParametricRow]:
        found = []
        for minute, temperature, value in self.taken:
            when = datetime(2030, 1, 1, 0, minute, tzinfo=UTC)
            if x == "measured_at":
                found.append(ParametricRow(x=when, y=value, group="a"))
            elif x == "step_path":
                found.append(ParametricRow(x="a", y=value, group="V"))
            elif temperature is not None:
                if x.value_type.endswith(type(temperature).__name__):
                    found.append(ParametricRow(x=temperature, y=value, group=str(when)))
        return found


def test_past_readings_bring_the_conditions_they_were_recorded_at(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(readings, "MeasurementsQuery", _Query)
    unit, found = readings.past_readings("PN", {"temperature"})["rail"]
    assert [(r.value, r.conditions.get("temperature")) for r in found] == [
        (3.31, 25),
        (3.5, 85.5),
        (3.35, -20),
        (3.2, None),
        (3.0, 25),
    ]


# -- 2: what a save checks and writes -------------------------------------------


def test_a_save_writes_what_there_was_when_it_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = _board(tmp_path)
    _editor(ws).value("rail", 0, "nominal", "3.4")
    validate = editing.validate_project
    meanwhile = [True]

    def slow(root: Path, **options: Any) -> Any:
        if meanwhile.pop() if meanwhile else False:  # typed while the check runs
            _editor(ws).add_spec()
        return validate(root, **options)

    monkeypatch.setattr(editing, "validate_project", slow)
    ws.save()
    written = (ws.root / "parts/board.yaml").read_text(encoding="utf-8")
    assert "3.4" in written and "new_spec" not in written
    load_part(ws.root / "parts/board.yaml")
    assert [f.change for f in ws.changed()] == ["changed"]  # the new spec, not saved
    assert "new_spec" in ws.text("part", "board")


# -- 4 and 5: pasted and typed numbers ------------------------------------------


def test_pasted_lines_that_are_not_used_are_named(tmp_path: Path) -> None:
    ws = _board(tmp_path)

    def paste(text: str) -> str:
        return _editor(ws).paste("rail", 0, text)

    said = paste("Min\tTyp\tMax\n3\t3.3\t3.6\n\n\t5\t6\n3\t\t4\n7\t8\t9")
    assert said.startswith("Pasted 3 rows. No tolerance now: rail")
    assert "line 1: a header" in said
    assert "line 6: no row is left for it" in said
    rows = _rows(ws)
    assert (rows["rail", 0].low, rows["rail", 0].high) == (3.0, 3.6)
    assert (rows["rail", 1].low, rows["rail", 1].nominal, rows["rail", 1].high) == (None, 3.3, 6)
    assert (rows["rail", 2].low, rows["rail", 2].high) == (3.0, 4.0)

    with pytest.raises(data.Refused, match=r"rail \(line 1\): “4,900” has a comma"):
        paste("4,900\t5,000\t5,100")
    assert _rows(ws)["rail", 0].low == 3.0
    for text in ("1,200", "1,5"):
        with pytest.raises(data.Refused, match="has a comma"):
            _editor(ws).value("rail", 1, "nominal", text)
    with pytest.raises(data.Refused, match="has a comma"):
        data.parse_tolerance("1,5%")


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("Min\tTyp\tMax\tUnit\n-\t2\t5\tuA", "“uA” and the spec's unit is V"),
        ("-\t2\t5\tuA", "“uA” and the spec's unit is V"),
        ("1\t2\t5\t7", "more cells than low, nominal, high"),
        ("Min\tMax\n1\t5\tmV", "“mV” and the spec's unit is V"),
        ("Min (mV)\tMax (mV)\n1\t5", "“mV” and the spec's unit is V"),
        ("Min\tMax [mV]\n1\t5", "“mV” and the spec's unit is V"),
    ],
)
def test_a_pasted_cell_is_never_dropped(tmp_path: Path, text: str, reason: str) -> None:
    ws = _board(tmp_path)
    before = _rows(ws)["rail", 0]

    with pytest.raises(data.Refused, match=reason):
        _editor(ws).paste("rail", 0, text)

    assert _rows(ws)["rail", 0] == before


@pytest.mark.parametrize(
    "text",
    [
        "Min\tTyp\tMax\tUnit\n3\t3.3\t3.6\tV",
        "3\t3.3\t3.6\tV",
        "Min (V)\tTyp (25 °C)\tMax [V]\n3\t3.3\t3.6",
    ],
)
def test_the_specs_own_unit_is_accepted(tmp_path: Path, text: str) -> None:
    ws = _board(tmp_path)

    _editor(ws).paste("rail", 0, text)

    assert (_rows(ws)["rail", 0].low, _rows(ws)["rail", 0].high) == (3.0, 3.6)


@pytest.mark.parametrize(
    ("header", "named"),
    [
        ("Min mV\tMax mV", "mV"),
        ("Min, mV\tMax, mV", "mV"),
        ("Min (mV, 25°C)\tMax (mV, 25°C)", "mV"),
        ("Unit (mV)\tMin\tMax", "mV"),
        ("Parameter [mV]\tMin\tMax", "mV"),
        ("Min in mV\tMax", "in"),
    ],
)
def test_a_heading_with_another_unit_is_refused(tmp_path: Path, header: str, named: str) -> None:
    ws = _board(tmp_path)
    before = _rows(ws)["rail", 0]
    cells = "\t".join(["x"] * (header.count("\t") - 1) + ["3200", "3400"])

    with pytest.raises(data.Refused, match=f"“{named}”"):
        _editor(ws).paste("rail", 0, f"{header}\n{cells}")

    assert _rows(ws)["rail", 0] == before


@pytest.mark.parametrize(
    "header",
    [
        "Minimum V\tMaximum, V",
        "Min. value (25°C, note 1)\tMax limit (V, 25 °C)",
        "Min (@ 25°C)\tMax [V]",
    ],
)
def test_a_heading_that_only_repeats_the_unit_is_taken(tmp_path: Path, header: str) -> None:
    ws = _board(tmp_path)

    _editor(ws).paste("rail", 0, f"{header}\n3\t3.6")

    assert (_rows(ws)["rail", 0].low, _rows(ws)["rail", 0].high) == (3.0, 3.6)


@pytest.mark.parametrize("header", ["Min\tMin\tMax", "Min\tMax\tMaximum at 85"])
def test_two_columns_for_one_value_are_refused(tmp_path: Path, header: str) -> None:
    ws = _board(tmp_path)

    with pytest.raises(data.Refused, match="two columns"):
        _editor(ws).paste("rail", 0, f"{header}\n3\t3.1\t3.6")


@pytest.mark.parametrize("heading", ["Tolerance", "Accuracy", "±"])
def test_a_column_paste_cannot_take_stops_it(tmp_path: Path, heading: str) -> None:
    ws = _board(tmp_path)

    with pytest.raises(data.Refused, match=f"column “{heading}”"):
        _editor(ws).paste("rail", 0, f"Nom\t{heading}\n3.3\t1%")


# -- 6: rows that touch ---------------------------------------------------------


def _two_rows(first: str, second: str) -> str:
    return (
        "name: B\npins:\n  P: {designator: J1}\ncharacteristics:\n  rail:\n"
        "    function: dc_voltage\n    direction: output\n    unit: V\n    pin: P\n    bands:\n"
        "      - nominal: 1\n        when:\n"
        f"          temperature: {{low: 0, high: 50, unit: degC{first}}}\n"
        "      - nominal: 2\n        when:\n"
        f"          temperature: {{low: 50, high: 100, unit: degC{second}}}\n"
    )


def _edges(ws: Workspace) -> list[str]:
    return [b["when"]["temperature"].get("comparator", "GELE") for b in _spec(ws)["bands"]]


@pytest.mark.parametrize(
    "first, second, after",
    [
        ("", ", comparator: GTLE", ["GELE", "GTLE"]),  # 50 stays in the lower row
        (", comparator: GTLE", "", ["GTLT", "GELE"]),  # only the upper end changes
        (", comparator: GELT", "", ["GELT", "GELE"]),
    ],
)
def test_only_a_shared_value_moves_an_edge(
    tmp_path: Path, first: str, second: str, after: list[str]
) -> None:
    ws = _board(tmp_path, _two_rows(first, second))
    _editor(ws).condition("rail", 1, "temperature", "low", "60")
    _editor(ws).condition("rail", 1, "temperature", "low", "50")
    assert _edges(ws) == after
    assert load_part_text(ws).get_spec_at({"temperature": 50}) is not None


def load_part_text(ws: Workspace) -> Any:
    ws.save()
    return load_part(ws.root / "parts/board.yaml").characteristics["rail"]


# -- 7: pins in use --------------------------------------------------------------


def test_a_pin_named_in_a_list_or_a_child_bus_is_in_use(tmp_path: Path) -> None:
    base = (
        "name: B\npins:\n  G0: {designator: J1}\n  G1: {designator: J2}\n"
        "  D: {designator: J3}\ncharacteristics:\n  io:\n    function: dc_voltage\n"
        "    direction: output\n    unit: V\n    pins: [G0, G1]\n    bands:\n      - nominal: 1\n"
    )
    child = (
        "name: C\nbase: board\nsignal_groups:\n  b:\n    protocol: i2c\n"
        "    signals:\n      - {pin: D, role: data}\n"
    )
    ws = _board(tmp_path, base, child=child)
    project = data.Project(ws)
    with pytest.raises(data.Refused, match="G0 is used by spec io"):
        _editor(ws).rename(project, "pins", "G0", "Q")
    with pytest.raises(data.Refused, match="D is used by part child"):
        _editor(ws).rename(project, "pins", "D", "Q")


# -- 8: nothing changed, nothing said --------------------------------------------


def test_a_change_that_changes_nothing_says_nothing(tmp_path: Path) -> None:
    ws = _board(tmp_path)
    editing_ = _editor(ws)
    editing_.value("rail", 0, "tolerance", "2%")
    assert editing_.said == "" and not ws.changed() and not ws.can_undo
    assert (
        ws.change("x", [SetValue(kind="part", id="board", path=("name",), value="Board")]) is False
    )


# -- later findings --------------------------------------------------------------


def test_the_page_judges_as_a_run_does(tmp_path: Path) -> None:
    text = _THREE.replace("accuracy: {pct_reading: 2}", "accuracy: {absolute: 3, unit: mV}")
    ws = _board(tmp_path, text)
    char = load_part(ws.root / "parts/board.yaml").characteristics["rail"]
    limit = derive_limit(char, {"temperature": 25})
    assert limit is not None
    row = _rows(ws)["rail", 0]
    assert (row.low, row.high, row.unit) == (
        pytest.approx(limit.low),
        pytest.approx(limit.high),
        limit.unit,
    )


def test_the_note_says_which_comments_and_entries_go(tmp_path: Path) -> None:
    text = _THREE.replace(
        "        accuracy: {pct_reading: 2}\n",
        "        accuracy:  # table 4\n          pct_reading: 2  # max\n",
    )
    ws = _board(tmp_path, text, child="name: C\nbase: board\n")
    editing_ = _editor(ws)
    editing_.value("rail", 0, "tolerance", "0.05")
    assert editing_.said.endswith("The comment “# max” is lost with it")
    assert "# table 4" in ws.text("part", "board")
    editing_ = _editor(ws, "child")
    editing_.build_on("")
    assert editing_.said == "Stands alone now. 1 spec and 1 pin from board are gone"


@pytest.mark.parametrize(
    "head",
    ["characteristics:  # todo\n", "characteristics: {}  # todo\n", "characteristics:  # todo\n\n"],
)
def test_a_comment_after_an_empty_map_stays_there(tmp_path: Path, head: str) -> None:
    ws = _board(tmp_path, "name: B\n" + head)
    _editor(ws).add_spec()
    lines = ws.text("part", "board").splitlines()
    assert [line for line in lines if "# todo" in line][0].startswith("characteristics:")


def test_the_lines_shown_are_the_entry_s_own() -> None:
    text = _THREE.replace("  rail:", "  load:").replace("temperature:", "load:")
    text += "  other:\n    bands:\n      - nominal: 1\n        when:\n          load: {low: 1}\n"
    lines = data.entry_lines(text, "characteristics", "load")
    assert text.splitlines()[lines.start] == "  load:"


def test_a_rename_keeps_the_file_as_it_was(tmp_path: Path) -> None:
    ws = _board(tmp_path, spare="name: S\r\n")
    path = ws.root / "parts/spare.yaml"
    path.chmod(0o664)
    ws.rename("part", "spare", "moved")
    ws.save()
    moved = ws.root / "parts/moved.yaml"
    assert moved.stat().st_mode & 0o777 == 0o664 and moved.read_bytes() == b"name: S\r\n"

    kept = ws.root / "kept.yaml"
    moved.rename(kept)
    moved.symlink_to(os.path.relpath(kept, moved.parent))
    ws.discard()
    ws.rename("part", "moved", "linked")
    ws.change("x", [SetValue(kind="part", id="linked", path=("name",), value="T")])
    ws.save()
    linked = ws.root / "parts/linked.yaml"
    assert linked.is_symlink() and not moved.exists() and b"T" in kept.read_bytes()


def test_a_new_file_under_the_old_name_keeps_the_rename(tmp_path: Path) -> None:
    ws = _board(tmp_path, spare="name: S\r\n")
    ws.rename("part", "spare", "moved")
    ws.new("part", "spare", {"name": "Fresh"})
    assert [
        s.renamed_from.name for s in ws.preview() if isinstance(s, FileSave) and s.renamed_from
    ] == ["spare.yaml"]
    ws.save()
    assert (ws.root / "parts/moved.yaml").read_bytes() == b"name: S\r\n"
    assert b"Fresh" in (ws.root / "parts/spare.yaml").read_bytes()


# -- the page ------------------------------------------------------------------


def _root() -> None:
    ui.label("root")


def _fire(user: User, element: ui.element, event: str) -> None:
    assert user.client is not None
    for listener in list(element._event_listeners.values()):
        if listener.type == event:
            user.client.handle_event({"id": element.id, "listener_id": listener.id, "args": {}})


def _click(user: User, text: str = "", label: str = "") -> None:
    """Click the newest button that says ``text`` or is labelled ``label``."""
    buttons = [
        b
        for b in user.find(kind=ui.button).elements
        if (b.text == text if text else b.props.get("aria-label") == label)
    ]
    _fire(user, max(buttons, key=lambda b: b.id), "click")


def _input(user: User, label: str) -> ui.input:
    [field] = [e for e in user.find(kind=ui.input).elements if e.props.get("aria-label") == label]
    return field


async def test_save_asks_again_and_new_works_everywhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "parts").mkdir()
    _project(tmp_path, {})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(readings, "past_readings", lambda _number, _names: {})
    one = Workspace(tmp_path)  # a simulated user has a new tab at every page
    monkeypatch.setattr(session, "workspace", lambda _root: one)
    async with user_simulation(root=_root) as user:
        ui.page("/parts/{part_id}/edit")(editor.part_editor_page)

        await user.open("/parts/none/edit")  # a project with no parts
        await user.should_see("There is no part none.", retries=50)
        _click(user, "New")
        await user.should_see("Name the file, then add specs and pins", retries=100)
        (tmp_path / "parts/broken.yaml").write_text("name: x\nwrong: 1\n", encoding="utf-8")
        await user.open("/parts/broken/edit")
        await user.should_see("Correct the file in a text editor", retries=50)
        _click(user, "New")
        await user.should_see("Name the file, then add specs and pins", retries=100)
        one.discard()

        (tmp_path / "parts/board.yaml").write_text(_THREE, encoding="utf-8")
        await user.open("/parts/board/edit")
        await user.should_see("+ Add a spec", retries=50)
        field = _input(user, "rail Nominal")
        field.value = "3.4"
        _fire(user, field, "keydown.enter")
        await user.should_see("rail changed")
        _click(user, "Save")
        await user.should_see("1 file changed", retries=100)
        one.change("x", [SetValue(kind="part", id="board", path=("name",), value="Other")])
        _click(user, "Save")  # the dialog's, showing less than there is now
        await user.should_see("The changes are different now", retries=100)
        assert (tmp_path / "parts/board.yaml").read_text(encoding="utf-8") == _THREE
        _click(user, "Save")
        await user.should_see("Saved 1 file", retries=100)
        assert "Other" in (tmp_path / "parts/board.yaml").read_text(encoding="utf-8")


async def test_undo_names_the_other_file_and_a_new_part_number_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _board(tmp_path, other="name: Other\n")
    monkeypatch.chdir(tmp_path)
    asked: list[str] = []
    monkeypatch.setattr(
        readings, "past_readings", lambda number, _names: asked.append(number) or {}
    )
    one = Workspace(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: one)
    async with user_simulation(root=_root) as user:
        ui.page("/parts/{part_id}/edit")(editor.part_editor_page)
        await user.open("/parts/board/edit?select=settings")
        await user.should_see("+ Add a spec", retries=50)
        number = _input(user, "Part number")
        number.value = "PN-2"
        _fire(user, number, "keydown.enter")
        for _ in range(100):
            if "PN-2" in asked:
                break
            await asyncio.sleep(0.02)
        assert asked[-1] == "PN-2"

        await user.open("/parts/other/edit")
        await user.should_see("+ Add a spec", retries=50)
        _click(user, "", label="Undo")
        await user.should_see("Took back a change to parts/board.yaml", retries=50)


@pytest.mark.parametrize(
    ("unit", "header"),
    [
        ("%/V", "Min (%/V)\tMax (%/V)"),
        ("%/V", "Min %/V\tMax [%/V]"),
        ("ppm/degC", "Min (ppm/°C)\tMax (ppm/°C, 25°C)"),
    ],
)
def test_a_heading_takes_a_unit_with_a_slash_as_one(tmp_path: Path, unit: str, header: str) -> None:
    ws = _board(tmp_path, _THREE.replace("unit: V", f"unit: '{unit}'"))

    _editor(ws).paste("rail", 0, f"{header}\n3\t4")

    assert _rows(ws)["rail", 0]
