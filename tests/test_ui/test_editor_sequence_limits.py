"""The sequence editor's limits: what a cell and the Limits tab show, and what they write.

The projects here are temporary and the past results are replaced, so no daemon starts.
"""

from __future__ import annotations

import threading
from itertools import permutations
from pathlib import Path
from typing import cast

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.analysis import measured_names
from testerkit.editing import Workspace
from testerkit.execution._state import set_active_limits, set_active_part_context
from testerkit.execution.run_scope import _resolve_measurement_limit
from testerkit.execution.sequence import plan_step
from testerkit.execution.test_source import source_loader
from testerkit.models.sequence import TestStepConfig
from testerkit.models.test_config import Limit
from testerkit.parts.context import PartContext
from testerkit.pytest_plugin import autouse
from testerkit.store import load_part, load_sequence
from testerkit.ui.editor import session
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.sequences import editor, limits
from testerkit.ui.pages.sequences import editor_data as data
from tests.test_ui.test_editor_part_page import _type
from tests.test_ui.test_editor_sequences import _PART, _project, _root, _sequence

_TESTS = """\
def test_rail(verify, measure, load: float = 1.0):
    verify("v_rail", 3.3, unit="V")
    verify("i_leak", 1.0, unit="uA")
    verify("ripple", 1.0, limit={"low": 0, "high": 5, "unit": "mV"})


def test_built(verify, context):
    for pin in ("a", "b"):
        verify(f"v_{pin}", 1.0)
    verify("v_out", 1.0)
"""
T = "tests/test_limits.py::"
_SEQ = f"""\
steps:
  - name: rail
    test: {T}test_rail
"""


def _limits(root: Path, sequence: str = _SEQ, **more: str) -> Workspace:
    files = {"tests/test_limits.py": _TESTS, "sequences/seq.yaml": sequence}
    files.update({name.replace("__", "/") + ".yaml": text for name, text in more.items()})
    return _project(root, files)


def _measure(ws: Workspace, name: str, step: str = "rail") -> data.Measure:
    return next(m for m in _sequence(ws).rows[step].measures if m.name == name)


def test_no_limit_is_a_note_and_save_works(tmp_path: Path) -> None:
    ws = _limits(tmp_path)
    found = _measure(ws, "v_rail")
    assert (found.low, found.high, found.typed) == ("", "", True)
    assert found.notes == [
        "No limit. Recorded, not judged; a phase that requires limits stops here."
    ]
    assert [p for p in ws.problems() if not p.existed_before] == []


def test_a_typed_limit_replaces_the_one_in_the_call(tmp_path: Path) -> None:
    ws = _limits(tmp_path)
    found = _measure(ws, "ripple")
    assert (found.low, found.high, found.typed, found.source) == ("0", "5", True, "test")
    assert "tests/test_limits.py" in found.notes[0] and "line 4" in found.notes[0]
    _editor(ws).limit_value("rail", "ripple", "high", "3")
    assert _held(ws) == {"ripple": {"low": 0, "high": 3, "unit": "mV"}}
    found = _measure(ws, "ripple")
    assert (found.high, found.below) == ("3", ["test code: 0 to 5 mV"])
    _editor(ws).limit_reset("rail", "ripple")
    assert _measure(ws, "ripple").high == "5"


def test_an_unknown_name_gets_a_note_with_a_near_one(tmp_path: Path) -> None:
    ws = _limits(tmp_path, _SEQ + "    limits: {v_rial: {low: 1, high: 2}}\n")
    [note] = _measure(ws, "v_rial").notes
    assert "v_rial" in note and "Did you mean `v_rail`?" in note
    assert [p for p in ws.problems() if not p.existed_before] == []


def _editor(ws: Workspace, unwritten: data.Unwritten | None = None) -> data.Editor:
    found = data.Sequence(ws, "seq", data.Project(ws), unwritten=unwritten)
    return data.Editor(found)


def _held(ws: Workspace, step: str = "rail") -> dict:
    steps = ws.content("sequence", "seq")["steps"]
    return next(s for s in steps if s["name"] == step).get("limits", {})


def _parts(*percents: int) -> dict[str, str]:
    return {f"parts__b{n}": _PART.format(name=f"B{n}", pct=pct) for n, pct in enumerate(percents)}


def test_from_the_part_writes_the_spec_and_no_number(tmp_path: Path) -> None:
    ws = _limits(tmp_path, **_parts(2, 5))
    _editor(ws).limit_form("rail", "v_rail", "part")
    assert _held(ws) == {"v_rail": {"characteristic": "rail"}}
    found = _measure(ws, "v_rail")
    assert (found.form, found.text) == ("part", "from the part")
    assert found.by_part == ["b0: 3.234 to 3.366 V", "b1: 3.135 to 3.465 V"]


def test_typing_over_an_inherited_limit_takes_the_other_side_along(tmp_path: Path) -> None:
    whole = "limits: {v_rail: {low: 3, high: 3.6, unit: V, spec_ref: S1}}\n"
    ws = _limits(tmp_path, whole + _SEQ)
    editing = _editor(ws)
    editing.limit_value("rail", "v_rail", "high", "3.5")
    assert _held(ws) == {"v_rail": {"low": 3, "high": 3.5, "unit": "V", "spec_ref": "S1"}}
    assert "other side" in editing.said
    assert _measure(ws, "v_rail").below == ["whole sequence: 3 to 3.6 V"]


def test_typing_over_the_part_stops_following_it(tmp_path: Path) -> None:
    ws = _limits(tmp_path, _SEQ + "    limits: {v_rail: {characteristic: rail}}\n", **_parts(2))
    with pytest.raises(Refused, match="comes from the part"):
        _editor(ws).limit_value("rail", "v_rail", "low", "")
    editing = _editor(ws)
    editing.limit_value("rail", "v_rail", "low", "3.2")
    assert _held(ws) == {"v_rail": {"low": 3.2, "high": 3.366, "unit": "V"}}
    assert "no longer follows the part" in editing.said


def test_the_way_back_removes_the_steps_own_limit(tmp_path: Path) -> None:
    whole = "limits: {v_rail: {low: 3, unit: V}}\n"
    ws = _limits(tmp_path, whole + _SEQ + "    limits: {v_rail: {low: 1}}\n")
    _editor(ws).limit_reset("rail", "v_rail")
    assert _held(ws) == {}
    assert (_measure(ws, "v_rail").low, _measure(ws, "v_rail").source) == ("3", "sequence")


def test_an_emptied_cell_is_none(tmp_path: Path) -> None:
    ws = _limits(tmp_path, _SEQ + "    limits: {v_rail: {low: 1, high: 2, unit: V}}\n")
    _editor(ws).limit_value("rail", "v_rail", "low", "")
    assert _held(ws) == {"v_rail": {"high": 2, "unit": "V"}}
    assert _measure(ws, "v_rail").side("") == "none"
    _editor(ws).limit_value("rail", "v_rail", "high", "")
    assert _held(ws) == {}


def test_emptying_both_sides_does_not_bring_back_what_is_below(tmp_path: Path) -> None:
    whole = "limits: {v_rail: {low: 3}}\n"
    ws = _limits(tmp_path, whole + _SEQ)
    with pytest.raises(Refused, match="Only record"):
        _editor(ws).limit_value("rail", "v_rail", "low", "")


def test_only_record_writes_null_and_keeps_the_part_away(tmp_path: Path) -> None:
    ws = _limits(tmp_path, **_parts(2))
    _editor(ws).limit_form("rail", "v_rail", "none")
    assert _held(ws) == {"v_rail": None}
    assert "v_rail: null" in ws.text("sequence", "seq")
    found = _measure(ws, "v_rail")
    assert (found.text, found.low, found.typed) == ("recorded, not judged", "", False)


def test_a_form_with_no_numbers_writes_nothing_yet(tmp_path: Path) -> None:
    ws = _limits(tmp_path)
    unwritten = data.Unwritten()
    _editor(ws, unwritten).limit_form("rail", "v_rail", "nom")
    _editor(ws, unwritten).limit_nominal("rail", "v_rail", "nominal", "3.3")
    assert _held(ws) == {}
    _editor(ws, unwritten).limit_nominal("rail", "v_rail", "tolerance_pct", "5")
    assert _held(ws) == {"v_rail": {"nominal": 3.3, "tolerance_pct": 5}}
    _editor(ws).limit_value("rail", "v_rail", "high", "3.4")
    assert _held(ws) == {"v_rail": {"low": 3.135, "high": 3.4}}


def test_a_written_absolute_tolerance_is_kept(tmp_path: Path) -> None:
    ws = _limits(tmp_path, _SEQ + "    limits: {v_rail: {nominal: 3.3, tolerance_abs: 0.1}}\n")
    found = _measure(ws, "v_rail")
    assert (found.text, found.typed, found.form) == ("3.3 ± 0.1", False, "nom")
    _editor(ws).limit_nominal("rail", "v_rail", "nominal", "5")
    assert _held(ws) == {"v_rail": {"nominal": 5, "tolerance_abs": 0.1}}


def test_bands_stay_to_the_byte(tmp_path: Path) -> None:
    banded = """\
    limits:
      v_rail:   # by load
        bands:
          - {when: {load: 1}, low: 3.0,  high: 3.6}
          - {when: {load: 2}, low: 3.10, high: 3.50}
"""
    ws = _limits(tmp_path, _SEQ + banded)
    assert (_measure(ws, "v_rail").text, _measure(ws, "v_rail").typed) == ("2 bands", False)
    _editor(ws).limit_value("rail", "i_leak", "high", "5")
    assert ws.text("sequence", "seq").startswith(_SEQ + banded)


def test_a_pasted_block_is_one_undo(tmp_path: Path) -> None:
    second = _SEQ + f"  - name: again\n    test: {T}test_rail\n"
    ws = _limits(tmp_path, second)
    before = ws.text("sequence", "seq")
    # v_rail, i_leak and ripple of ``rail``, then v_rail of ``again``
    said = _editor(ws).limit_paste("rail", "v_rail", "low", "1\t2\tV\n\t9\tuA\n3\t4\n5\t6\n")
    assert _held(ws) == {
        "v_rail": {"low": 1, "high": 2, "unit": "V"},
        "i_leak": {"high": 9, "unit": "uA"},
        "ripple": {"low": 3, "high": 4, "unit": "mV"},
    }
    assert _held(ws, "again") == {"v_rail": {"low": 5, "high": 6}}
    assert said == "Pasted 4 limits"
    ws.undo()
    assert ws.text("sequence", "seq") == before


@pytest.mark.parametrize(
    ("block", "named"),
    [("1\t2\n3\tabc", "rail i_leak high"), ("1\t2\n3\t4\tVx", "rail i_leak unit")],
)
def test_a_bad_block_changes_nothing(tmp_path: Path, block: str, named: str) -> None:
    ws = _limits(tmp_path)
    with pytest.raises(Refused, match=named):
        _editor(ws).limit_paste("rail", "v_rail", "low", block)
    assert _held(ws) == {}


def test_low_above_high_is_written_and_holds_save(tmp_path: Path) -> None:
    ws = _limits(tmp_path, _SEQ + "    limits: {v_rail: {high: 4}}\n")
    _editor(ws).limit_value("rail", "v_rail", "low", "30")
    found = _measure(ws, "v_rail")
    assert (found.low, found.high, found.bad, found.typed) == ("30", "4", True, True)
    said = [p.problem for p in ws.problems() if not p.existed_before]
    assert said == ["`low` (30) is above `high` (4)"]


def test_an_unknown_unit_is_refused(tmp_path: Path) -> None:
    ws = _limits(tmp_path, _SEQ + "    limits: {v_rail: {high: 4}}\n")
    with pytest.raises(Refused, match="Unknown unit 'Vx'"):
        _editor(ws).limit_value("rail", "v_rail", "unit", "Vx")
    with pytest.raises(Refused, match="not a number"):
        _editor(ws).limit_value("rail", "v_rail", "low", "abc")
    assert _held(ws) == {"v_rail": {"high": 4}}


def test_adding_renaming_and_removing_a_measurement(tmp_path: Path) -> None:
    ws = _limits(tmp_path)
    unwritten = data.Unwritten()
    _editor(ws, unwritten).add_measure("rail", "t_rise")
    assert _held(ws) == {}
    _editor(ws, unwritten).limit_value("rail", "t_rise", "high", "2")
    assert _held(ws) == {"t_rise": {"high": 2}}
    _editor(ws).rename_measure("rail", "t_rise", "t_fall")
    assert _held(ws) == {"t_fall": {"high": 2}}
    with pytest.raises(Refused, match="already"):
        _editor(ws).rename_measure("rail", "t_fall", "v_rail")
    _editor(ws).limit_reset("rail", "t_fall")
    assert _held(ws) == {}


# one step per form the file can write, with the entry of its ``v_rail``
_FORMS = {
    "none_at_all": "",
    "spec": "{characteristic: rail}",
    "spec_wider": "{characteristic: rail, tolerance_pct: 10}",
    "spec_tightened": "{characteristic: rail, guardband_pct: 10}",
    "range": "{low: 3, high: 3.6, unit: V}",
    "one_side": "{high: 3.6, unit: V}",
    "nominal": "{nominal: 3.3, tolerance_pct: 5, unit: V}",
    "absolute": "{nominal: 3.3, tolerance_abs: 0.1, unit: V}",
    "compared": "{high: 3.6, comparator: LT, unit: V}",
    "guarded": "{low: 3, high: 4, guardband_pct: 5, unit: V}",
    "guarded_amount": "{low: 3, high: 4, guardband_abs: 0.1, unit: V}",
    "one_side_guarded": "{high: 3.6, guardband_pct: 5, unit: V}",
    "spec_by_amount": "{characteristic: rail, guardband_abs: 0.01}",
    "recorded": "null",
}


@pytest.mark.parametrize("parts", [(), (2,)])
def test_the_page_shows_the_limit_the_run_judges_by(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, parts: tuple[int, ...]
) -> None:
    steps = "".join(
        f"  - {{name: {name}, test: {T}test_rail"
        + (f", limits: {{v_rail: {entry}}}" if entry else "")
        + "}\n"
        for name, entry in _FORMS.items()
        if parts or "characteristic" not in entry
    )
    ws = _limits(tmp_path, f"steps:\n{steps}", **_parts(*parts))
    path = tmp_path / "sequences/seq.yaml"
    sequence, load = load_sequence(path), source_loader(tmp_path)
    loaded = [load_part(tmp_path / f"parts/b{n}.yaml") for n in range(len(parts))]
    monkeypatch.setattr(autouse, "_extract_characteristic_marker_ids", lambda _: [])
    rows = _sequence(ws).rows
    for step in sequence.all_steps:
        assert isinstance(step, TestStepConfig)
        _, code = load(step)
        effective, _, _ = plan_step(sequence, step, code, {}, path, parts=loaded)
        limits = effective.entry.limits
        autouse._scope_characteristics(cast(pytest.Item, None), limits)
        for measure in rows[step.name].measures:
            limit = None
            if measure.name == "ripple":  # the call's own limit wins over every entry
                limit = Limit(low=0, high=5)
            elif measure.name not in effective.removed_limits:
                set_active_limits(limits)
                set_active_part_context(PartContext(loaded[0]) if loaded else None)
                try:
                    limit = _resolve_measurement_limit(
                        measure.name, False, None, None, None, None, None, None
                    )
                finally:
                    set_active_limits({})
                    set_active_part_context(None)
            run = ("", "")
            if limit is not None:
                run = tuple("" if v is None else f"{v:.10g}" for v in (limit.low, limit.high))
            assert (measure.low, measure.high) == run, (step.name, measure.name)


def test_the_unit_of_the_spec_comes_along_to_a_nominal(tmp_path: Path) -> None:
    ws = _limits(tmp_path, **_parts(2, 5))
    _editor(ws).limit_form("rail", "v_rail", "part")
    page = _editor(ws)
    page.limit_form("rail", "v_rail", "nom")
    page.limit_nominal("rail", "v_rail", "nominal", "3.3")
    page.limit_nominal("rail", "v_rail", "tolerance_pct", "2")
    assert _held(ws)["v_rail"] == {"nominal": 3.3, "tolerance_pct": 2, "unit": "V"}


@pytest.mark.parametrize("failing", [False, True])
async def test_the_page_does_not_wait_for_past_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failing: bool
) -> None:
    release = threading.Event()

    def slow(*_args: object, **_kwargs: object) -> list[str]:
        release.wait(5)
        if failing:
            raise OSError("no store")
        return ["v_past"]

    monkeypatch.setattr(measured_names, "recorded_names", slow)
    monkeypatch.chdir(tmp_path)
    ws = _limits(tmp_path, _SEQ + "    limits: {v_pest: {high: 1}}\n")
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("Limits", retries=50)
        # the results are still being read
        _type(user, "rail v_rail high", "3.6")
        await user.should_see("rail: limit of v_rail changed", retries=50)
        assert _held(ws)["v_rail"] == {"high": 3.6}
        await user.should_see("in past results")
        release.set()
        if not failing:
            await user.should_see("v_past", retries=50)


def test_a_limit_from_the_part_is_marked_so_where_the_step_names_the_spec(tmp_path: Path) -> None:
    ws = _limits(tmp_path, **_parts(2, 2))
    _editor(ws).limit_form("rail", "v_rail", "part")
    found = _measure(ws, "v_rail")
    assert (found.own, found.shade, found.low) == (True, "part", "3.234")
    _editor(ws).limit_value("rail", "v_rail", "high", "3.5")
    assert _measure(ws, "v_rail").shade == ""  # the step states these numbers


def test_no_line_below_repeats_the_steps_own_limit(tmp_path: Path) -> None:
    whole = "limits: {v_rail: {low: 3, high: 3.6}, i_leak: {low: 0, high: 2}}\n"
    step = "    limits: {v_rail: {low: 3, high: 3.6, spec_ref: S1}, i_leak: {low: 0, high: 1}}\n"
    ws = _limits(tmp_path, whole + _SEQ + step)
    same, other = _measure(ws, "v_rail"), _measure(ws, "i_leak")
    assert (same.below, other.below) == ([], ["whole sequence: 0 to 2"])
    _editor(ws).limit_reset("rail", "v_rail")  # the way back stays
    assert _measure(ws, "v_rail").source == "sequence"


def test_a_null_and_a_measure_only_name_say_the_same(tmp_path: Path) -> None:
    ws = _limits(tmp_path, _SEQ + "    limits: {v_rail: null}\n")
    found = _measure(ws, "v_rail")
    assert (found.text, found.form) == ("recorded, not judged", "none")
    assert "name: null" in " ".join(found.notes).replace("v_rail", "name")


@pytest.mark.parametrize("side", ["low", "high"])
def test_one_side_of_a_limit_from_the_part_is_not_emptied_by_typing_or_pasting(
    tmp_path: Path, side: str
) -> None:
    ws = _limits(tmp_path, **_parts(2, 2))
    _editor(ws).limit_form("rail", "v_rail", "part")
    before = ws.text("sequence", "seq")
    with pytest.raises(Refused, match="comes from the part"):
        _editor(ws).limit_value("rail", "v_rail", side, "")
    block = "\t3.5" if side == "low" else "3\t"
    with pytest.raises(Refused, match=f"rail v_rail {side}: .*comes from the part"):
        _editor(ws).limit_paste("rail", "v_rail", "low", block)
    assert ws.text("sequence", "seq") == before


def test_what_has_no_number_yet_says_it_is_not_written(tmp_path: Path) -> None:
    ws = _limits(tmp_path)
    unwritten = data.Unwritten()

    def page() -> data.Sequence:
        return data.Sequence(ws, "seq", data.Project(ws), unwritten=unwritten)

    data.Editor(page()).add_measure("rail", "v_new")
    data.Editor(page()).limit_form("rail", "v_rail", "nom")
    found = {m.name: m.waiting for m in page().rows["rail"].measures}
    assert (found["v_new"], found["v_rail"], found["i_leak"]) == (True, True, False)
    data.Editor(page()).limit_value("rail", "v_new", "high", "1")
    assert not next(m for m in page().rows["rail"].measures if m.name == "v_new").waiting


_TWO_PARTS_UNITS = """\
name: B1
pins:
  VOUT: {designator: J1}
characteristics:
  rail:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    bands: [{nominal: 3.3, accuracy: {pct_reading: 1}}]
  ripple:
    function: dc_voltage
    direction: output
    unit: mV
    pin: VOUT
    bands: [{high: 50}]
"""


@pytest.mark.parametrize(
    ("entry", "rewrite", "unit"),
    [
        ("{characteristic: ripple, low: 0, high: 80}", ("limit_form", "nom"), "mV"),
        ("{characteristic: rail, nominal: 3.3, tolerance_pct: 5}", ("limit_value", "high"), "V"),
        ("{characteristic: rail, nominal: 3.3, tolerance_pct: 5}", ("limit_form", "range"), "V"),
        (
            "{characteristic: ripple, low: 0, high: 80, guardband_abs: 1}",
            ("limit_form", "range"),
            "mV",
        ),
    ],
)
def test_a_rewritten_limit_keeps_the_unit_of_the_part(
    tmp_path: Path, entry: str, rewrite: tuple[str, str], unit: str
) -> None:
    ws = _limits(tmp_path, _SEQ + f"    limits: {{ripple: {entry}}}\n", parts__b1=_TWO_PARTS_UNITS)
    assert _measure(ws, "ripple").raw_unit == unit  # the history is judged in it
    method, argument = rewrite
    typed = ("9",) if method == "limit_value" else ()
    getattr(_editor(ws), method)("rail", "ripple", argument, *typed)
    assert _held(ws)["ripple"]["unit"] == unit


def _rail_in(unit: str) -> str:
    return f"""\
name: B_{unit}
pins:
  VOUT: {{designator: J1}}
characteristics:
  rail:
    function: dc_voltage
    direction: output
    unit: {unit}
    pin: VOUT
    bands: [{{nominal: 3.3, accuracy: {{pct_reading: 1}}}}]
"""


@pytest.mark.parametrize(
    ("entry", "rewrite"),
    [
        ("{characteristic: rail, low: 0, high: 80}", [("limit_form", "nom")]),
        ("{characteristic: rail, low: 0, high: 80, guardband_abs: 1}", [("limit_form", "range")]),
        ("{characteristic: rail, nominal: 3.3, tolerance_pct: 5}", [("limit_value", "high", "9")]),
        ("{characteristic: rail, nominal: 3.3, tolerance_pct: 5}", [("limit_form", "range")]),
        ("{characteristic: rail}", [("limit_form", "range"), ("limit_value", "low", "1")]),
    ],
)
def test_a_rewrite_waits_for_a_unit_when_the_parts_give_two(
    tmp_path: Path, entry: str, rewrite: list[tuple[str, ...]]
) -> None:
    sequence = _SEQ + f"    limits: {{v_rail: {entry}}}\n"
    ws = _limits(tmp_path, sequence, parts__a=_rail_in("V"), parts__b=_rail_in("mV"))
    before, unwritten = _held(ws), data.Unwritten()

    def editor() -> data.Editor:
        return _editor(ws, unwritten)

    def shown() -> data.Measure:
        return next(m for m in editor().sequence.rows["rail"].measures if m.name == "v_rail")

    for method, *arguments in rewrite:
        getattr(editor(), method)("rail", "v_rail", *arguments)
    said = "The parts give rail in V and in mV: choose the unit these numbers are in."
    assert _held(ws) == before
    assert (shown().unit_missing, shown().typed, shown().waiting) == (said, True, True)
    assert said in shown().notes

    editor().limit_value("rail", "v_rail", "unit", "mV")
    written = _held(ws)["v_rail"]
    assert written["unit"] == "mV" and "characteristic" not in written
    assert shown().unit_missing == ""


_TWO = {"parts__a": _rail_in("V"), "parts__b": _rail_in("mV")}
_TYPED = {
    "form": ("limit_form",),
    "unit": ("limit_value", "unit", "mV"),
    "low": ("limit_value", "low", "3.2"),
    "high": ("limit_value", "high", "3.4"),
    "nominal": ("limit_nominal", "nominal", "3.3"),
    "tolerance": ("limit_nominal", "tolerance_pct", "5"),
}
_STARTS = [
    "{characteristic: rail}",
    "{characteristic: rail, tolerance_abs: 50, unit: mV}",
    "{characteristic: rail, guardband_abs: 50, unit: mV}",
]


def _enter(ws: Workspace, unwritten: data.Unwritten, step: str, form: str) -> None:
    method, *arguments = _TYPED[step]
    getattr(_editor(ws, unwritten), method)("rail", "v_rail", *(arguments or [form]))


@pytest.mark.parametrize(
    ("form", "numbers"), [("range", ("low", "high")), ("nom", ("nominal", "tolerance"))]
)
@pytest.mark.parametrize("entry", _STARTS)
def test_no_order_of_typing_writes_numbers_without_a_unit(
    tmp_path: Path, entry: str, form: str, numbers: tuple[str, str]
) -> None:
    sequence = _SEQ + f"    limits: {{v_rail: {entry}}}\n"
    complete = (
        {"low": 3.2, "high": 3.4} if form == "range" else {"nominal": 3.3, "tolerance_pct": 5}
    )
    for turn, order in enumerate(permutations(("form", "unit", *numbers))):
        ws = _limits(tmp_path / str(turn), sequence, **_TWO)
        before, unwritten = _held(ws), data.Unwritten()
        for step in order:
            _enter(ws, unwritten, step, form)
            written = _held(ws)["v_rail"]
            assert written == before["v_rail"] or written.get("unit") == "mV", order
            assert written == before["v_rail"] or "characteristic" not in written, order
        assert _held(ws)["v_rail"] == complete | {"unit": "mV"}, order


@pytest.mark.parametrize("entry", _STARTS)
def test_a_chosen_unit_is_shown_while_it_waits_for_its_numbers(tmp_path: Path, entry: str) -> None:
    ws = _limits(tmp_path, _SEQ + f"    limits: {{v_rail: {entry}}}\n", **_TWO)
    before, unwritten = _held(ws), data.Unwritten()

    def shown() -> data.Measure:
        rows = _editor(ws, unwritten).sequence.rows
        return next(m for m in rows["rail"].measures if m.name == "v_rail")

    _enter(ws, unwritten, "form", "range")
    assert shown().unit == ""  # a tolerance's unit is not that of numbers typed here
    _enter(ws, unwritten, "unit", "range")
    assert (shown().unit, shown().shown_form, _held(ws)) == ("mV", "range", before)
    _editor(ws, unwritten).limit_value("rail", "v_rail", "unit", "")
    _enter(ws, unwritten, "low", "range")
    assert (bool(shown().unit_missing), _held(ws)) == (True, before)


@pytest.mark.parametrize("entry", _STARTS)
def test_numbers_typed_over_a_part_take_the_one_unit_of_the_parts(
    tmp_path: Path, entry: str
) -> None:
    second = _rail_in("V").replace("nominal: 3.3", "nominal: 3.4")
    parts = {"parts__a": _rail_in("V"), "parts__b": second}
    ws = _limits(tmp_path, _SEQ + f"    limits: {{v_rail: {entry}}}\n", **parts)
    unwritten = data.Unwritten()
    _enter(ws, unwritten, "form", "range")
    _enter(ws, unwritten, "low", "range")
    assert _held(ws)["v_rail"] == {"low": 3.2, "unit": "V"}


@pytest.mark.parametrize(("comparator", "shown"), [("EQ", "= 3.3 V"), ("NE", "≠ 3.3 V")])
def test_a_limit_with_only_a_nominal_says_its_comparator(
    tmp_path: Path, comparator: str, shown: str
) -> None:
    entry = f"{{v_rail: {{nominal: 3.3, unit: V, comparator: {comparator}}}}}"
    profile = f"sequence: seq\nsteps:\n  rail:\n    limits: {entry}\n"
    ws = _limits(tmp_path, _SEQ + f"    limits: {entry}\n", profiles__p=profile)
    found = _measure(ws, "v_rail")
    assert (found.text, found.line) == (shown, f"v_rail: {shown}")
    assert limits.said(found) == shown
    laid = data.Sequence(ws, "seq", data.Project(ws, "seq"), layer="p")
    assert [layer.words for layer in limits.layers_said(laid, "rail", "v_rail")] == [shown] * 2
