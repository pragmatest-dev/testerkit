"""The sequence editor: what its rows show, what each action writes, and the page itself.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.editing import Workspace
from testerkit.execution.sequence import StepVectors
from testerkit.models.sequence import (
    ActionStep,
    CallStep,
    PromptStep,
    SequenceConfig,
    SequenceStep,
)
from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import editor
from testerkit.ui.pages.sequences import editor_data as data

_TEST = """\
def test_rail(verify, load=1.0):
    verify("v_rail", 3.3, unit="V")


def test_two(measure, verify, load=1.0):
    verify("v_rail", 3.3, unit="V")
    measure("i_leak", 1.0, unit="uA")


def test_nothing(load=1.0):
    pass
"""

# Every field of every kind of step, and comments.
_EVERY = """\
# Every field there is.
description: all of it  # said here too
roles: [psu, dmm]
reserve: [psu]
params: {load: 1.0, vin: 1}
sweeps: [{vin: [1, 2]}]
limits:
  v_rail: {low: 3.0, high: 3.6, unit: V}
retry: {max_retries: 1, delay: 0.5, when: failed}
prompts:
  ready: {message: "Ready?", prompt_type: confirm}
mocks:
  - {target: dmm.measure_dc_voltage, return_value: 3.3}
marks: [{slow: []}]
auto_answers: {ready: true}
on_fail: continue
on_error: stop
timeout_seconds: 30
setup:
  - name: power_on
    action: tests/test_board.py::test_nothing
    sweeps: [{load: [1]}]
    mocks: [{target: psu.set_voltage, return_value: 1}]
    retry: {max_retries: 2}
    prompts: {}
    characteristics: []
    connections: [vout]
    roles: {supply: psu}
    description: switch on
    auto_answers: {}
    marks: [{slow: []}]
    skip: false
    on_fail: stop
    on_error: stop
    timeout_seconds: null
    params: {}
    requires: []
main:
  # the measurement
  - name: check_rail
    test: tests/test_board.py::test_rail  # the rail
    limits:
      v_rail: {characteristic: rail}
    params: {load: 0.5}
    sweeps: []
    mocks: []
    retry: {max_retries: 5, delay: 1, when: errored}
    prompts: {}
    characteristics: [rail]
    connections: {dmm: ["1"]}
    requires: [power_on]
    roles: {}
    description: null
    auto_answers: {}
    marks: []
    skip: not today
    on_fail: continue
    on_error: continue
    timeout_seconds: 5
  - name: ask
    prompt: {message: "Fitted?", prompt_type: confirm, timeout_seconds: 9}
    params: {}
    sweeps: []
    requires: []
    on_fail: stop
    on_error: stop
    description: a question
    level: run
    auto_answer: true
    skip: false
  - name: again
    sequence: other
    params: {}
    sweeps: []
    requires: [check_rail]
    roles: {}
    description: the other one
    on_fail: continue
    on_error: stop
    skip: false
cleanup:
  - name: power_off
    action: tests/test_board.py::test_nothing
"""

_PART = """\
name: {name}
pins:
  VOUT: {{designator: J1}}
characteristics:
  rail:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    bands:
      - value: 3.3
        accuracy: {{pct_reading: {pct}}}
"""
_PLAIN = """\
steps:
  # first
  - name: first
    test: tests/test_board.py::test_rail
  - name: second
    test: tests/test_board.py::test_two
    on_fail: stop
    retry: {max_retries: 2, delay: 1}
    timeout_seconds: 5
"""
_FIXTURE = """\
name: Jig
connections:
  vout: {instrument_role: dmm}
"""


def _project(root: Path, files: dict[str, str]) -> Workspace:
    base = {
        "testerkit.yaml": "name: example\n",
        "tests/test_board.py": _TEST,
        "fixtures/jig.yaml": _FIXTURE,
        "sequences/other.yaml": "steps: [{name: one, test: tests/test_board.py::test_nothing}]\n",
    }
    for name, text in (base | files).items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return Workspace(root)


def _sequence(ws: Workspace, id: str = "seq") -> data.Sequence:
    return data.Sequence(ws, id, data.Project(ws))


def _editor(ws: Workspace, id: str = "seq") -> data.Editor:
    return data.Editor(_sequence(ws, id))


def _rows(ws: Workspace, id: str = "seq") -> dict[str, data.Row]:
    return {row.name: row for row in _sequence(ws, id).rows.values()}


def _file(ws: Workspace, id: str = "seq") -> str:
    return (ws.root / f"sequences/{id}.yaml").read_text(encoding="utf-8")


def test_the_fixture_uses_every_field() -> None:
    from testerkit.store import parse_definition_text

    stated = parse_definition_text(_EVERY, Path("every.yaml"))
    steps = stated["setup"] + stated["main"] + stated["cleanup"]
    assert set(SequenceConfig.model_fields) - {"id"} - set(stated) == set()  # the file's name
    for model, step in zip(
        (ActionStep, SequenceStep, PromptStep, CallStep), steps[:4], strict=True
    ):
        written = set(model.model_fields) - {"name"}
        if model is ActionStep:
            written -= {"limits"}
        assert written - set(step) == set(), model.__name__


def test_a_file_with_every_field_saves_unchanged(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _EVERY})
    assert not ws.check().problems
    editing = _editor(ws)
    editing.set(None, "description", "all of it")  # what is there already
    editing.set("check_rail", "skip", "not today")
    editing.retry("check_rail", "5")
    editing.listed("check_rail", "requires", ["power_on"])
    assert not ws.changed()

    editing.set("check_rail", "description", "new")
    _editor(ws).set("check_rail", "description", None)
    ws.undo()
    ws.undo()
    assert ws.text("sequence", "seq") == _EVERY


@pytest.mark.parametrize("word", ["steps", "main"])
def test_the_file_keeps_its_word_and_comments(tmp_path: Path, word: str) -> None:
    text = _PLAIN.replace("steps:", f"{word}:")
    ws = _project(tmp_path, {"sequences/seq.yaml": text})
    _editor(ws).set("first", "description", "the first")
    ws.save()
    saved = _file(ws)
    assert saved.startswith(f"{word}:\n  # first\n")
    assert "description: the first" in saved


def test_default_removes_the_key_and_names_what_is_in_force(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": "on_error: continue\n" + _PLAIN})
    sequence = _sequence(ws)
    assert data.options(sequence, "second", "on_fail") == (
        "stop",
        {"": "continue (default)", "continue": "continue", "stop": "stop"},
    )
    assert data.options(sequence, "first", "on_error")[1][""] == "continue (default)"
    _editor(ws).set("second", "on_fail", "")
    assert "on_fail" not in ws.content("sequence", "seq")["steps"][1]

    value, retries = data.options(_sequence(ws), "second", "retry")
    assert value == "2" and retries == {"": "no (default)", "0": "no", "1": "1", "2": "2", "3": "3"}
    _editor(ws).retry("second", "3")
    assert ws.content("sequence", "seq")["steps"][1]["retry"] == {"max_retries": 3, "delay": 1}
    _editor(ws).retry("second", "")
    assert "retry" not in ws.content("sequence", "seq")["steps"][1]


def test_needs_offers_earlier_steps_only(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _EVERY})
    sequence = _sequence(ws)
    assert sequence.earlier("power_on") == []
    assert sequence.earlier("check_rail") == ["power_on"]
    assert sequence.earlier("again") == ["power_on", "check_rail", "ask"]


def _boards(root: Path, *percents: int) -> Workspace:
    files = {
        f"parts/b{n}.yaml": _PART.format(name=f"B{n}", pct=pct) for n, pct in enumerate(percents)
    }
    files["sequences/seq.yaml"] = _PLAIN
    return _project(root, files)


def test_numbers_from_the_part_when_all_parts_agree(tmp_path: Path) -> None:
    ws = _boards(tmp_path, 2, 2)
    _editor(ws)  # a limit the step names, and one a measured name matches
    ws.new(
        "sequence",
        "named",
        {
            "steps": [
                {
                    "name": "a",
                    "test": "tests/test_board.py::test_two",
                    "limits": {"v_rail": {"characteristic": "rail"}},
                }
            ]
        },
    )
    row = _rows(ws, "named")["a"]
    assert [m.name for m in row.measures] == ["v_rail", "i_leak"]
    limit = row.measures[0]
    assert (limit.low, limit.high, limit.unit, limit.source) == ("3.234", "3.366", "V", "part")
    assert limit.by_part == []
    assert limit.line == "v_rail: 3.234 to 3.366 V, from the part"
    none = row.measures[1]
    assert (none.low, none.high, none.text) == ("", "", "")
    assert none.line == (
        "i_leak: No limit. Recorded, not judged; a phase that requires limits stops here."
    )


def test_from_the_part_when_parts_differ(tmp_path: Path) -> None:
    ws = _boards(tmp_path, 2, 5)
    ws.new(
        "sequence",
        "named",
        {
            "steps": [
                {
                    "name": "a",
                    "test": "tests/test_board.py::test_rail",
                    "limits": {"v_rail": {"characteristic": "rail"}},
                }
            ]
        },
    )
    [limit] = _rows(ws, "named")["a"].measures
    assert (limit.low, limit.high, limit.text) == ("", "", "from the part")
    assert limit.by_part == ["b0: 3.234 to 3.366 V", "b1: 3.135 to 3.465 V"]


def test_a_limit_of_the_test_or_the_whole_sequence_is_said(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _EVERY})
    ws.new(
        "sequence",
        "whole",
        {
            "limits": {"v_rail": {"high": 3.6, "unit": "V"}},
            "steps": [{"name": "a", "test": "tests/test_board.py::test_rail"}],
        },
    )
    [limit] = _rows(ws, "whole")["a"].measures
    assert (limit.low, limit.high, limit.source) == ("", "3.6", "sequence")
    assert limit.line == "v_rail: at most 3.6 V, whole sequence"


def test_an_unknown_count_is_not_zero() -> None:
    known = StepVectors(step="a", total=6)
    unknown = StepVectors(step="a", total=None)
    assert data.count_chip(known, loops=True, pending=False, broken=False) == ("6 vectors", "act")
    assert data.count_chip(known, loops=True, pending=True, broken=False) == ("6 vectors", "stale")
    assert data.count_chip(unknown, loops=True, pending=False, broken=False) == (
        "vector count not known",
        "",
    )
    assert data.count_chip(None, loops=True, pending=True, broken=False) == (
        "counting vectors",
        "stale",
    )
    assert data.count_chip(None, loops=True, pending=False, broken=True) == (
        "counted once the problem is corrected",
        "",
    )
    assert data.count_chip(None, loops=False, pending=False, broken=False) is None
    # a loop that only the unread part of the code declares
    assert data.count_chip(unknown, loops=False, pending=False, broken=False) == (
        "vector count not known",
        "",
    )


def test_where_a_problem_is(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _EVERY})
    sequence = _sequence(ws)
    for field in (
        "main.check_rail.params.load",
        "steps.check_rail",
        "setup.power_on.skip",
        "cleanup.power_off.action",
        "steps.0.steps.ask.prompt.choices",
    ):
        assert sequence.at(field, "") in ("check_rail", "power_on", "power_off", "ask"), field
    assert sequence.at("sweeps.vin", "") == ""
    assert sequence.at("sweeps.load", "step 'again': no") == "again"


def _root() -> None:
    ui.label("root")


async def test_the_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.test_ui.test_editor_part_page import _save, _type

    steps = _PLAIN.replace("on_fail: stop", "on_fail: stop\n    params: {load: 2}") + (
        "  - name: third\n    action: tests/test_board.py::test_rail\n"
        "    sweeps: [{load: [1, 2, 3]}]\n"
    )
    one = _project(
        tmp_path, {"sequences/seq.yaml": steps, "sequences/broken.yaml": "wrong_key: 1\n"}
    )
    monkeypatch.chdir(tmp_path)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/nothing/edit")
        await user.should_see("There is no sequence nothing.", retries=50)
        await user.open("/sequences/broken/edit")
        await user.should_see("Correct the file in a text editor", retries=50)

        monkeypatch.setattr(session, "workspace", lambda _root: one)
        await user.open("/sequences/seq/edit?select=s|third")
        await user.should_see("3 vectors", retries=100)
        await user.should_see("1 note", retries=50)  # an action that judges
        await user.should_see("takes `verify`, so it judges")

        _type(user, "Skip reason", "   ")
        await user.should_see("`skip:` has an empty reason", retries=100)
        one.undo()
        await user.open("/sequences/seq/edit?select=s|third")
        await user.should_see("3 vectors", retries=100)
        _type(user, "Description", "judges")
        await user.should_see("third: description changed", retries=50)
        _save(user)  # a warning does not stop a save
        await user.should_see("1 file changed", retries=100)
        _save(user)
        await user.should_see("Saved 1 file", retries=100)
        assert "description: judges" in _file(one)
