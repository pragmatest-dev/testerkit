"""The sequence editor: what its rows show, what each action writes, and the page itself.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.config_errors import ConfigError
from testerkit.editing import SetValue, Workspace
from testerkit.execution._state import (
    pushed_active_characteristic,
    set_active_limits,
    set_active_part_context,
)
from testerkit.execution.run_scope import _resolve_measurement_limit
from testerkit.execution.sequence import StepVectors, plan_step
from testerkit.execution.test_source import source_loader
from testerkit.models.sequence import (
    ActionStep,
    PromptStep,
    SequenceConfig,
    SequenceStepConfig,
    TestStepConfig,
)
from testerkit.models.test_config import Limit
from testerkit.parts.context import PartContext
from testerkit.store import load_part, load_sequence
from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import editor
from testerkit.ui.pages.sequences import editor_data as data

_TEST = """\
def test_rail(verify, load=1.0):
    verify("v_rail", 3.3, unit="V")


def test_two(measure, verify, load=1.0):
    verify("v_rail", 3.3, unit="V")
    measure("i_leak", 1.0, unit="uA")


def test_nothing(supply, load=1.0):
    pass
"""

# Every field of every kind of step, and comments.
_EVERY = """\
# Every field there is.
description: all of it  # said here too
parts: [board]
roles: [psu, dmm]
reserve: [psu]
params: {load: 1.0, vin: 1}
sweeps: [{vin: [1, 2]}]
limits:
  v_rail: {low: 3.0, high: 3.6, unit: V}
retry: {max_retries: 1, delay_seconds: 0.5, when: failed}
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
    retry: {max_retries: 5, delay_seconds: 1, when: errored}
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
    timeout_seconds: 60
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
      - nominal: 3.3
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
    retry: {max_retries: 2, delay_seconds: 1}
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
        (ActionStep, TestStepConfig, PromptStep, SequenceStepConfig), steps[:4], strict=True
    ):
        written = set(model.model_fields) - {"name"}
        if model is ActionStep:
            written -= {"limits"}
        assert written - set(step) == set(), model.__name__


def test_a_file_with_every_field_saves_unchanged(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _EVERY, "parts/board.yaml": "name: Board\n"})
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
    assert ws.content("sequence", "seq")["steps"][1]["retry"] == {
        "max_retries": 3,
        "delay_seconds": 1,
    }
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
    assert (none.low, none.high, none.text) == ("", "", "recorded, not judged")
    assert none.line == "i_leak: recorded, not judged"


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
        "not counted",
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
        "not counted",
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
        assert sequence.at(field) in ("check_rail", "power_on", "power_off", "ask"), field
    assert sequence.at("sweeps.vin") == ""
    assert sequence.at("") == ""


_MARKED = """\
import pytest


@pytest.mark.testerkit_limits(v_rail={"low": 3.0, "high": 3.5, "unit": "V"})
def test_marked(verify):
    verify("v_rail", 3.3, unit="V")


@pytest.mark.testerkit_characteristics("rail")
@pytest.mark.testerkit_limits(v_rail={"tolerance_pct": 10})
def test_scoped(verify):
    verify("v_rail", 3.3, unit="V")


def test_named(verify):
    verify("rail", 3.3, unit="V")


def test_three(verify):
    verify("v_rail", 3.3, unit="V")
    verify("v_low", 3.3, unit="V")
    verify("i_leak", 1.0, unit="uA")
"""

# step: the test it runs and the rest of the step
_AS_THE_RUN = {
    "by_name": ("test_named", ""),
    "one_spec_other_name": ("test_three", "characteristics: [rail]"),
    "step": ("test_marked", "limits: {v_rail: {high: 9, unit: V}}"),
    "step_null": ("test_marked", "limits: {v_rail: null}"),
    "marker": ("test_marked", ""),
    "marker_spec": ("test_scoped", ""),
    "step_spec": ("test_three", "characteristics: [rail], limits: {v_low: {tolerance_pct: 4}}"),
    "other_spec": (
        "test_three",
        "limits: {v_rail: {characteristic: rail}, v_low: {tolerance_pct: 4}}",
    ),
}


def _as_the_run(root: Path, whole: str = "") -> Workspace:
    steps = "".join(
        f"  - {{name: {name}, test: tests/test_marked.py::{test}{', ' if rest else ''}{rest}}}\n"
        for name, (test, rest) in _AS_THE_RUN.items()
    )
    return _project(
        root,
        {
            "tests/test_marked.py": _MARKED,
            "parts/b.yaml": _PART.format(name="B", pct=2),
            "sequences/seq.yaml": f"{whole}steps:\n{steps}",
        },
    )


@pytest.mark.parametrize("whole", ["", "limits: {v_rail: {low: 1, high: 2, unit: V}}\n"])
def test_a_limit_is_what_the_run_judges_by(tmp_path: Path, whole: str) -> None:
    ws = _as_the_run(tmp_path, whole)
    rows = _rows(ws)
    path = tmp_path / "sequences/seq.yaml"
    sequence, load = load_sequence(path), source_loader(tmp_path)
    part = load_part(tmp_path / "parts/b.yaml")
    for step in sequence.all_steps:
        assert isinstance(step, TestStepConfig)
        _, code = load(step)
        effective, _, _ = plan_step(sequence, step, code, {}, path, parts=[part])
        limits = effective.entry.limits
        chars = effective.entry.characteristics or code.characteristics
        for measure in rows[step.name].measures:
            limit = None
            if measure.name not in effective.removed_limits:
                set_active_limits(limits)
                set_active_part_context(PartContext(part))
                try:
                    if len(chars) == 1:
                        with pushed_active_characteristic(chars[0]):
                            limit = _resolve(measure.name)
                    else:
                        limit = _resolve(measure.name)
                except ConfigError:
                    # A tolerance under another name never takes a sibling limit's
                    # characteristic (Y393): the run errors, and the page shows no numbers.
                    assert (step.name, measure.name) == ("other_spec", "v_low")
                finally:
                    set_active_limits({})
                    set_active_part_context(None)
            run = ("", "")
            if limit is not None:
                run = tuple("" if v is None else f"{v:.10g}" for v in (limit.low, limit.high))
            assert (measure.low, measure.high) == run, (step.name, measure.name)
            removed = measure.name in effective.removed_limits
            said = ("recorded, not judged",)
            assert (measure.text in said and measure.form == "none") == removed, (
                step.name,
                measure.name,
            )


def _resolve(name: str) -> Limit | None:
    return _resolve_measurement_limit(name, False, None, None, None, None, None, None)


def test_a_line_for_each_measurement(tmp_path: Path) -> None:
    rows = _rows(_as_the_run(tmp_path))
    three = rows["step_spec"]
    assert [m.name for m in three.measures] == ["v_rail", "v_low", "i_leak"]
    assert data.summary(three) == "3 measurements, 2 without limit"
    assert data.summary(rows["by_name"]) == "3.234 to 3.366 V"
    assert data.summary(rows["step_null"]) == "recorded, not judged"
    high = data.Measure(name="v", high="9", unit="V")
    assert (high.side(high.low), high.side(high.high)) == ("none", "9")
    bare = data.Measure(name="v")
    assert (bare.side(bare.low), bare.side(bare.high)) == ("", "")


def test_skip_takes_true_and_blank_takes_it_out(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _PLAIN})
    for typed, held in (("true", True), ("  ", None), ("broken jig", "broken jig"), ("", None)):
        _editor(ws).set("first", "skip", typed)
        assert ws.content("sequence", "seq")["steps"][0].get("skip") == held, typed


_WARNED = """\
def test_scope(scope, bandwidth):
    pass


def test_judges(verify):
    pass
"""
_NOTES = """\
steps:
  - {name: ripple, test: tests/test_w.py::test_scope}
  - {name: judges, action: tests/test_w.py::test_judges}
  - {name: call, sequence: inner}
"""
_INNER = "steps: [{name: deep, test: tests/test_w.py::test_scope, params: {bandwidth: 1}}]\n"


def test_a_warning_keeps_its_line_and_is_short_in_the_panel(tmp_path: Path) -> None:
    ws = _project(
        tmp_path,
        {
            "tests/test_w.py": _WARNED,
            "sequences/seq.yaml": _NOTES,
            "sequences/inner.yaml": _INNER,
        },
    )
    found = ws.check().warnings["sequences/seq.yaml"]
    no_value = (
        "warning: step {0!r}: argument `{1}` of `tests/test_w.py::test_scope` gets no value, "
        "and no fixture with that name was found; give it one under the step's `params:` "
        "(arguments: scope, bandwidth), or give it a default in the test"
    )
    assert [w.line() for w in found] == [
        no_value.format("ripple", "scope"),
        no_value.format("ripple", "bandwidth"),
        "warning: action 'judges' takes `verify`, so it judges; the verdict counts. Use "
        "`test:` for a step that judges, or remove the judging from the code",
        no_value.format("call/deep", "scope"),
    ]
    assert [w.step for w in found] == ["ripple", "ripple", "judges", "call/deep"]
    assert data.short_warnings("ripple", found[:2]) == [
        "`scope` and `bandwidth` get no value: no fixtures with those names were found."
    ]
    assert data.short_warnings("judges", [found[2]]) == [
        "Takes `verify`, so it judges; the verdict counts. Use `test:` for a step that "
        "judges, or remove the judging from the code."
    ]
    assert data.short_warnings("call", [found[3]]) == [
        "deep: `scope` gets no value: no fixture with that name was found."
    ]


_NEEDS = ("steps", 2, "requires")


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
        await user.should_see(", so it judges")
        await user.should_see("verify")

        one.change("e", [SetValue(kind="sequence", id="seq", path=_NEEDS, value=["zz"])])
        await user.open("/sequences/seq/edit?select=s|third")
        await user.should_see("which is not a step", retries=100)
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


_CALL_LIMIT = """\
from testerkit.models.test_config import Limit

SPAN = 0.1


def test_given(verify, measure, context):
    verify("v_rail", 3.3, limit=Limit(low=3.0, high=3.6, unit="V"))
    context.verify("v_dict", 3.3, {"low": -1, "high": 1.5}, unit="V")
    verify("v_worked", 3.3, limit=Limit(low=3.3 - SPAN, high=3.4))
    measure("i_leak", 1.0, unit="uA")
    measure("i_kept", 1.0, limit=Limit(high=2.0, unit="uA"))
"""


def test_a_limit_given_in_the_call_is_the_default(tmp_path: Path) -> None:
    ws = _project(
        tmp_path,
        {
            "tests/test_call.py": _CALL_LIMIT,
            "sequences/seq.yaml": "steps:\n  - name: a\n    test: tests/test_call.py::test_given\n"
            "    limits: {v_rail: {low: 1, high: 2}, v_dict: null, i_leak: {high: 5}}\n",
        },
    )
    measures = {m.name: m for m in _rows(ws)["a"].measures}
    rail = measures["v_rail"]  # the step's own limit replaces the one in the call
    assert (rail.low, rail.high, rail.source, rail.below) == (
        "1",
        "2",
        "",
        ["test code: 3 to 3.6 V"],
    )
    assert measures["v_dict"].line == "v_dict: recorded, not judged"
    assert (measures["v_worked"].text, measures["v_worked"].line) == (
        "in the test",
        "v_worked: in the test",
    )
    assert measures["i_leak"].line == "i_leak: at most 5, recorded, not judged"
    assert measures["i_kept"].line == "i_kept: at most 2 µA, in the test, recorded, not judged"


def test_a_name_only_measure_records_is_not_judged(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _PLAIN})
    leak = _rows(ws)["second"].measures[1]
    assert leak.line == "i_leak: recorded, not judged"


def test_a_limit_with_only_a_tolerance_is_a_note_and_saves(tmp_path: Path) -> None:
    step = "steps:\n  - name: rail\n    test: tests/test_bare.py::test_rail\n"
    ws = _project(
        tmp_path,
        {
            "sequences/seq.yaml": step,
            "parts/board.yaml": "name: Board\n",
            "tests/test_bare.py": "def test_rail(verify):\n    verify('v_rail', 3.3)\n",
        },
    )
    _editor(ws).set("rail", "limits", {"v_rail": {"tolerance_pct": 3}})
    checked = ws.check()
    assert not checked.problems
    [warning] = [w for w in checked.warnings["sequences/seq.yaml"] if not w.argument]
    [said] = data.short_warnings("rail", [warning])
    assert said.startswith("The limit of `v_rail` states a tolerance but no `nominal`")
    assert ws.save()
