"""What the sequence editor writes into a profile for its limits and sweeps."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User, user_simulation

from testerkit.editing import Workspace
from testerkit.ui.editor import session
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import limits, profile_edit, readings, sweeps
from tests.test_ui.test_editor_profile_page import _inputs, _open, _press, _type
from tests.test_ui.test_editor_sequence_profile_layer import _project, _root, _texts

TESTS = """\
def test_rail(verify, measure, vin=12, load=1):
    verify("v", 3.3)
    verify("i", 0.1)
    measure("t", 30)


def test_ref(verify):
    verify("ref", 1.2, limit={"low": 1.1, "high": 1.3})
"""
PART = """\
part_number: B
name: Buck
pins:
  TP: {designator: TP1, net: VOUT, type: signal}
characteristics:
  rail_3v3: {function: dc_voltage, direction: output, unit: V, pin: TP, bands: [{value: 3.3}]}
"""
_RAIL = "tests/test_board.py::test_rail"
SEQUENCE = f"""\
params: {{load: 1}}
steps:
  - name: rail
    test: {_RAIL}
    limits:
      v: {{low: 3, high: 4, unit: V}}
      i: {{high: 0.2, unit: A}}
  - name: spec
    test: {_RAIL}
    limits:
      v: {{characteristic: rail_3v3, tolerance_pct: 2}}
  - name: guarded
    test: {_RAIL}
    limits:
      v: {{characteristic: rail_3v3, tolerance_pct: 3, guardband_pct: 10}}
  - name: banded
    test: {_RAIL}
    sweeps: [{{vin: [9, 24]}}]
    limits:
      v:
        unit: V
        bands:
          - {{when: {{vin: {{high: 12, comparator: GELE}}}}, low: 3.2, high: 3.4}}
          - {{when: {{vin: {{low: 12, high: 36, comparator: GTLE}}}}, low: 3.1, high: 3.5}}
  - name: ref
    test: tests/test_board.py::test_ref
  - name: swept
    test: {_RAIL}
    sweeps: [{{vin: [9, 12], load: [1, 2]}}]
"""
MINE = "# mine\nsequence: seq  # which\n"


def board(root: Path, profile: str = MINE, sequence: str = SEQUENCE) -> Workspace:
    return _project(
        root,
        {
            "tests/test_board.py": TESTS,
            "parts/buck.yaml": PART,
            "sequences/seq.yaml": sequence,
            "profiles/p.yaml": profile,
        },
    )


def _layer(ws: Workspace) -> data.Sequence:
    return data.Sequence(ws, "seq", data.Project(ws, "seq"), layer="p")


def _edit(ws: Workspace) -> profile_edit.ProfileEditor:
    return profile_edit.ProfileEditor(_layer(ws))


def _text(ws: Workspace) -> str:
    return ws.text("profile", "p")


def _limits(ws: Workspace, step: str) -> dict:
    return ws.content("profile", "p")["steps"][step]["limits"]


def _measure(ws: Workspace, step: str, name: str = "v") -> limits.Measure:
    return next(m for m in _layer(ws).rows[step].measures if m.name == name)


def _vectors(ws: Workspace, step: str) -> int | None:
    found = ws.check().vectors["profiles/p.yaml"]
    return next(c.total for c in found if c.step == step)


def test_typing_low_keeps_high_and_unit(tmp_path: Path) -> None:
    ws = board(tmp_path)
    _edit(ws).limit_value("rail", "v", "low", "3.2")
    assert _limits(ws, "rail") == {"v": {"low": 3.2, "high": 4, "unit": "V"}}
    assert ws.undo() and not ws.can_undo and _text(ws) == MINE


def test_only_record_writes_null(tmp_path: Path) -> None:
    ws = board(tmp_path)
    _edit(ws).limit_form("rail", "v", "none")
    assert _limits(ws, "rail") == {"v": None}
    assert _measure(ws, "rail").form == "none"


def test_a_one_sided_limit_stays_one_sided(tmp_path: Path) -> None:
    ws = board(tmp_path)
    _edit(ws).limit_value("rail", "i", "high", "0.15")
    assert _limits(ws, "rail") == {"i": {"high": 0.15, "unit": "A"}}


def test_typing_the_sequence_value_takes_the_limit_out(tmp_path: Path) -> None:
    ws = board(tmp_path)
    _edit(ws).limit_value("rail", "v", "low", "3.2")
    _edit(ws).limit_value("rail", "v", "low", "3")
    assert _text(ws) == MINE


def test_taking_back_one_limit_leaves_the_others_and_the_comments(tmp_path: Path) -> None:
    written = MINE + "steps:\n  rail:\n    limits:\n      v: {low: 3.1, high: 4}  # ours\n"
    ws = board(tmp_path, written)
    _edit(ws).limit_value("rail", "i", "high", "0.1")
    _edit(ws).limit_reset("rail", "i")
    assert _text(ws) == written
    _edit(ws).limit_reset("rail", "v")
    assert _text(ws) == MINE


def test_a_limit_from_the_part_gets_its_own_numbers_and_follows_it_again(tmp_path: Path) -> None:
    ws = board(tmp_path)
    before = _measure(ws, "spec")
    assert (before.form, before.typed) == ("part", True)
    _edit(ws).limit_value("spec", "v", "low", "3.25")
    held = _limits(ws, "spec")["v"]
    assert held["low"] == 3.25 and held["high"] == float(before.high)
    assert "characteristic" not in held
    _edit(ws).limit_form("spec", "v", "part")
    assert _limits(ws, "spec") == {"v": {"characteristic": "rail_3v3"}}
    _edit(ws).limit_reset("spec", "v")
    assert _text(ws) == MINE


def test_a_guardband_is_shown_locked_and_kept(tmp_path: Path) -> None:
    ws = board(tmp_path)
    m = _measure(ws, "guarded")
    assert not m.typed and "guardband_pct: 10" in m.beside
    with pytest.raises(Refused, match="Nothing pasted"):
        _edit(ws).limit_paste("guarded", "v", "low", "3\t4")
    assert _text(ws) == MINE


def test_bands_over_a_plain_limit_and_a_plain_limit_over_bands(tmp_path: Path) -> None:
    written = MINE + (
        "steps:\n"
        "  rail:\n    limits:\n      v:\n        bands:\n"
        "          - {when: {vin: 12}, low: 3, high: 4}\n"
        "  banded:\n    limits:\n      v: {low: 3, high: 3.6, unit: V}\n"
    )
    ws = board(tmp_path, written)
    assert _measure(ws, "rail").text == "1 band"
    assert [s.words for s in limits.layers_said(_layer(ws), "rail", "v")][0] == "1 band"
    assert _measure(ws, "banded").typed
    said = limits.layers_said(_layer(ws), "banded", "v")
    assert [(s.who, s.words) for s in said] == [("p", "3 to 3.6 V"), ("this step", "2 bands")]
    _edit(ws).limit_value("banded", "v", "high", "3.7")
    assert _limits(ws, "banded")["v"] == {"low": 3, "high": 3.7, "unit": "V"}
    _edit(ws).limit_reset("rail", "v")
    assert "rail" not in ws.content("profile", "p")["steps"]


def test_a_limit_in_the_call_is_in_force_and_the_profile_has_no_effect(tmp_path: Path) -> None:
    ws = board(tmp_path, MINE + "steps:\n  ref:\n    limits:\n      ref: {low: 0, high: 9}\n")
    m = _measure(ws, "ref", "ref")
    assert (m.low, m.high, m.form) == ("1.1", "1.3", "call")
    (change,) = _layer(ws).changes
    assert change.note == "no effect: set in the call"
    said = limits.layers_said(_layer(ws), "ref", "ref")
    assert [(s.who, s.words, s.dead) for s in said][0] == ("the call", "1.1 to 1.3", "")
    assert (said[1].who, said[1].words, said[1].dead) == ("p", "0 to 9", "set in the call")


def test_a_paste_over_several_steps_is_one_step_and_leaves_the_call_rows(tmp_path: Path) -> None:
    ws = board(tmp_path)
    rows = [(n, m.name) for n, r in _layer(ws).rows.items() for m in r.measures]
    text = "\n".join("3.1\t3.9" for _ in rows)
    said = _edit(ws).limit_paste("rail", "v", "low", text)
    assert "ref ref: set in the call" in said
    assert "t: recorded, not judged" in said
    steps = ws.content("profile", "p")["steps"]
    assert steps["rail"]["limits"]["v"] == {"low": 3.1, "high": 3.9, "unit": "V"}
    assert "ref" not in steps
    assert ws.undo() and not ws.can_undo and _text(ws) == MINE


def test_a_limit_that_a_run_refuses_is_not_written(tmp_path: Path) -> None:
    ws = board(tmp_path)
    with pytest.raises(Refused, match="above"):
        _edit(ws).limit_value("rail", "v", "low", "5")
    assert _text(ws) == MINE and not ws.can_undo


def test_one_of_two_swept_names_changed_writes_both(tmp_path: Path) -> None:
    ws = board(tmp_path)
    _edit(ws).sweep_list("swept", "vin", "9, 15")
    held = ws.content("profile", "p")["steps"]["swept"]["sweeps"]
    assert held == [{"vin": [9, 15], "load": [1, 2]}]


def test_a_sweep_equal_to_the_sequence_is_taken_out(tmp_path: Path) -> None:
    ws = board(tmp_path)
    _edit(ws).sweep_list("swept", "vin", "9, 15")
    _edit(ws).sweep_list("swept", "vin", "9, 12")
    assert _text(ws) == MINE


def test_a_value_over_a_sweep_removes_the_sweep_and_the_count_follows(tmp_path: Path) -> None:
    ws = board(tmp_path, MINE + "steps:\n  banded:\n    sweeps: [{vin: [9, 12, 15]}]\n")
    assert _vectors(ws, "banded") == 3
    _edit(ws).param("banded", "vin", "10")
    assert ws.content("profile", "p")["steps"]["banded"] == {"params": {"vin": 10}}
    assert _vectors(ws, "banded") == 1
    assert not sweeps.loops(_layer(ws), "banded")


def test_stopping_the_only_sweep_ends_it_in_the_profile(tmp_path: Path) -> None:
    ws = board(tmp_path)
    _edit(ws).sweep_remove("swept", "load")
    _edit(ws).sweep_remove("swept", "vin")
    assert ws.content("profile", "p")["steps"]["swept"]["sweeps"] == []
    assert _vectors(ws, "swept") == 1
    _edit(ws).take_back("swept", "sweeps")
    assert _text(ws) == MINE and _vectors(ws, "swept") == 2


def test_a_value_of_the_profile_stays_out_of_the_loops_an_edit_writes(tmp_path: Path) -> None:
    ws = board(tmp_path, MINE + "steps:\n  swept: {params: {vin: 9}}\n")
    _edit(ws).sweep_list("swept", "load", "1, 2, 3")
    entry = ws.content("profile", "p")["steps"]["swept"]
    assert entry == {"params": {"vin": 9}, "sweeps": [{"load": [1, 2, 3]}]}


def test_a_new_sweep_takes_the_profile_value_of_the_name(tmp_path: Path) -> None:
    ws = board(tmp_path, MINE + "steps:\n  rail: {params: {vin: 9}}\n")
    _edit(ws).sweep_add("rail", "vin")
    assert ws.content("profile", "p")["steps"]["rail"] == {"sweeps": [{"vin": [9]}]}


@pytest.fixture
def page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def made(profile: str = MINE, past: tuple[float, ...] = ()) -> Workspace:
        ws = board(tmp_path, profile)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(session, "workspace", lambda _root: ws)
        runs = [
            readings.Reading(
                time=datetime(2030, 1, 1, tzinfo=UTC),
                value=value,
                unit="V",
                run=f"r{at}",
                serial=f"SN{at}",
            )
            for at, value in enumerate(past)
        ]
        found = {"v": readings.History(readings=runs)} if past else {}
        monkeypatch.setattr(readings, "past_readings", lambda *_: found)
        return ws

    return made


def _marked(user: User, marker: str) -> ui.element:
    (element,) = user.find(marker=marker).elements
    return element


def _struck(element: ui.element) -> list[str]:
    found = (e for e in element.descendants() if e.tag == "s")
    return [t for e in found for t in [getattr(e, "text", ""), *_texts(e)] if t]


def _value(user: User, label: str) -> str:
    (field,) = _inputs(user, label)
    return field.value


async def _opened(user: User, query: str, seen: str) -> None:
    _open(user)
    await user.open(f"/sequences/seq/edit?profile=p{query}")
    await user.should_see(seen, retries=50)


async def test_a_limit_is_typed_in_the_cells_of_a_profile(page) -> None:
    ws = page()
    before = ws.text("sequence", "seq")
    async with user_simulation(root=_root) as user:
        await _opened(user, "", "What p changes")
        assert _value(user, "rail v low") == "3"
        _type(user, "rail v low", "3.2")
        assert _limits(ws, "rail") == {"v": {"low": 3.2, "high": 4, "unit": "V"}}
        assert _value(user, "rail v low") == "3.2"
        assert _struck(_marked(user, "rail v low")) == ["3"]
        assert _struck(_marked(user, "rail v high")) == []
        assert ws.text("sequence", "seq") == before
        _type(user, "rail v low", "3")
        assert _text(ws) == MINE
        assert _struck(_marked(user, "rail v low")) == []


async def test_a_refused_limit_keeps_the_file_and_the_field(page) -> None:
    ws = page()
    async with user_simulation(root=_root) as user:
        await _opened(user, "", "What p changes")
        _type(user, "rail v low", "5")
        await user.should_see("above")
        assert _text(ws) == MINE


async def test_rows_are_pasted_into_a_profile(page) -> None:
    ws = page()
    async with user_simulation(root=_root) as user:
        await _opened(user, "", "What p changes")
        (field,) = _inputs(user, "rail v low")
        assert user.client is not None
        for listener in list(field._event_listeners.values()):
            if listener.type == "paste":
                user.client.handle_event(
                    {
                        "id": field.id,
                        "listener_id": listener.id,
                        "args": [json.dumps("3.1\t3.9\n\t0.1")],
                    }
                )
        assert _limits(ws, "rail")["v"] == {"low": 3.1, "high": 3.9, "unit": "V"}
        assert _limits(ws, "rail")["i"] == {"high": 0.1, "unit": "A"}


async def test_the_limits_tab_lists_the_layers_and_takes_a_limit_back(page) -> None:
    ws = page(MINE + "steps:\n  rail: {limits: {v: {low: 3.2, high: 3.4, unit: V}}}\n")
    async with user_simulation(root=_root) as user:
        await _opened(user, "&select=s|rail", "Add a measurement")
        layers = _marked(user, "v layers")
        assert _texts(layers) == ["p", "3.2 to 3.4 V", "used", "this step", "3 to 4 V"]
        assert _struck(layers) == ["3 to 4 V"]
        assert _struck(_marked(user, "v name")) == ["3 to 4 V"]
        _press(user, "v: back to the sequence")
        assert _text(ws) == MINE
        assert _texts(_marked(user, "v layers")) == ["this step", "3 to 4 V", "used"]


async def test_the_limits_tab_strikes_a_profile_limit_under_one_in_the_call(page) -> None:
    page(MINE + "steps:\n  ref: {limits: {ref: {low: 0, high: 9}}}\n")
    async with user_simulation(root=_root) as user:
        await _opened(user, "&select=s|ref", "Add a measurement")
        layers = _marked(user, "ref layers")
        assert _texts(layers)[:3] == ["the call", "1.1 to 1.3", "used"]
        assert _struck(layers) == ["0 to 9"]
        assert "no effect: set in the call" in _texts(layers)


async def test_past_readings_are_judged_by_the_profile_and_by_the_sequence(page) -> None:
    page(past=(3.3, 3.6, 3.9))
    async with user_simulation(root=_root) as user:
        await _opened(user, "&select=s|rail", "Would pass all of the last 3 units")
        _type(user, "v: High", "3.5")
        await user.should_see(", none with the sequence's limit")
        assert _texts(_marked(user, "v past")) == [
            "Would fail 2 of the last 3 units",
            ", none with the sequence's limit",
        ]
        await user.should_see("the sequence's limit: 0")
        await user.should_see("passes the sequence")


@pytest.mark.parametrize(
    "past, high, line",
    [
        ((3.3, 3.6, 3.9), "3.95", ", also with the sequence's limit"),
        ((3.3, 3.6, 4.2), "4.5", "; 1 would fail the sequence's limit"),
    ],
)
async def test_readings_that_all_pass_say_what_the_sequence_would_do(
    page, past: tuple[float, ...], high: str, line: str
) -> None:
    page(past=past)
    async with user_simulation(root=_root) as user:
        await _opened(user, "&select=s|rail", "of the last 3 units")
        _type(user, "v: High", high)
        await user.should_see(line)
        assert _texts(_marked(user, "v past")) == ["Would pass all of the last 3 units", line]


async def test_the_sweep_tab_of_a_profile_changes_the_loops_and_says_what_was(page) -> None:
    ws = page()
    async with user_simulation(root=_root) as user:
        await _opened(user, "&select=s|banded", "Add a loop")
        _type(user, "vin: values", "9, 12, 24")
        assert ws.content("profile", "p")["steps"]["banded"] == {"sweeps": [{"vin": [9, 12, 24]}]}
        await user.should_see("3 vectors")
        assert _struck(_marked(user, "sweep-was")) == ["2 vectors"]
        chips = [e for e in user.find(kind=ui.element).elements if "tk-chip" in e.classes]
        # the chip of the row strikes the number only, so that it fits its column
        assert [t for chip in chips for t in _struck(chip)] == ["2"]
        _press(user, "sweeps back to the sequence")
        assert _text(ws) == MINE
        await user.should_see("2 vectors")
        await user.should_not_see(marker="sweep-was")


async def test_a_param_of_a_profile_is_swept_from_its_line(page) -> None:
    ws = page()
    async with user_simulation(root=_root) as user:
        await _opened(user, "&select=s|rail", "Add a measurement")
        _press(user, "Sweep vin")
        assert ws.content("profile", "p")["steps"]["rail"] == {"sweeps": [{"vin": [12]}]}


async def test_the_whole_run_says_that_a_profile_cannot_sweep_it(page) -> None:
    page()
    async with user_simulation(root=_root) as user:
        await _opened(user, "&select=settings", "What p changes")
        await user.should_see("A profile cannot change the sweeps of the whole sequence.")
