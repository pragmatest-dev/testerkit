"""The sequence editor's Sweep tab: what it writes, what it shows and what it refuses.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

import pytest
import yaml
from nicegui import ui
from nicegui.testing import User, user_simulation
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.editing import Workspace
from testerkit.execution.sequence import StepVectors
from testerkit.models.test_config import SweepEntry, sweep_layer_rows
from testerkit.store import load_sequence
from testerkit.ui.editor import session
from testerkit.ui.editor.sweeps import convert
from testerkit.ui.editor.values import Refused, count_text
from testerkit.ui.pages.sequences import editor, params, sweeps
from testerkit.ui.pages.sequences.sweeps import headline, passes
from tests.test_ui.test_editor_sequences import _editor, _project, _sequence

_TESTS = """\
def test_rail(verify, load, vin: float = 12.0, label="3V3"):
    verify("v_rail", 3.3, unit="V")


def test_loops(temp=25, vin=1.0, load=0.0, expected=0.0, top=2, n=0):
    pass
"""
T = "tests/test_sweep.py::"
_SEQ = f"""\
params: {{temp: 25}}
steps:
  # the rail
  - name: rail
    test: {T}test_rail
    params: {{load: 1, vin: 5}}
  - name: loops
    test: {T}test_loops
"""


def _sweeps(root: Path, sequence: str = _SEQ) -> Workspace:
    return _project(root, {"tests/test_sweep.py": _TESTS, "sequences/seq.yaml": sequence})


def _text(ws: Workspace) -> str:
    """The sequence as a save would write it."""
    return ws.text("sequence", "seq")


def _step(ws: Workspace, name: str) -> dict[str, Any]:
    steps = ws.content("sequence", "seq")["steps"]
    return next(s for s in steps if s["name"] == name)


def _needs(ws: Workspace, step: str) -> list[str]:
    return [p.name for p in params.step_params(_sequence(ws), step).lines if p.needs]


def _vin(ws: Workspace) -> Any:
    return _step(ws, "rail")["sweeps"][0]["vin"]


def _read_back(ws: Workspace, step: str = "rail") -> list[dict[str, Any]]:
    """The rows the model reads from the saved file."""
    ws.save()
    found = load_sequence(ws.root / "sequences/seq.yaml")
    held = next(s for s in found.all_steps if s.name == step)
    return sweep_layer_rows([layer.model_dump() for layer in held.sweeps])


def test_a_range_typed_by_count_and_by_step_is_what_the_model_reads(tmp_path: Path) -> None:
    ws = _sweeps(tmp_path)
    _editor(ws).sweep_add("rail", "vin")
    editing = _editor(ws)
    editing.sweep_way("rail", "vin", "linear")
    assert _vin(ws) == {"linear": {"start": 5, "count": 5}}
    assert ws.check().problems  # held until there is a stop
    _editor(ws).sweep_value("rail", "vin", "stop", "9")
    assert _vin(ws) == {"linear": {"start": 5, "stop": 9, "count": 5}}
    _editor(ws).sweep_by("rail", "vin", "step")
    assert _vin(ws) == {"linear": {"start": 5, "stop": 9, "step": 1}}
    _editor(ws).sweep_value("rail", "vin", "step", "2")
    _editor(ws).sweep_by("rail", "vin", "count")
    assert _vin(ws) == {"linear": {"start": 5, "stop": 9, "count": 3}}
    assert [row["vin"] for row in _read_back(ws)] == [5, 7, 9]


def test_a_step_that_does_not_land_offers_the_numbers_of_the_message(tmp_path: Path) -> None:
    ws = _sweeps(
        tmp_path,
        _SEQ.replace(
            "params: {load: 1, vin: 5}",
            "sweeps: [{vin: {linear: {start: 5, stop: 9, step: 1.5}}}]\n    params: {load: 1}",
        ),
    )
    [problem] = ws.check().problems
    [[vin]] = sweeps.loops(_sequence(ws), "rail")
    assert vin.problem.lower() in problem.problem.lower()
    assert vin.fixes == [("step", "1"), ("stop", "8")]
    _editor(ws).sweep_value("rail", "vin", *vin.fixes[0])
    assert not ws.check().problems


@pytest.mark.parametrize(
    ("written", "way", "now", "dropped"),
    [
        ([9, 12, 24], "linear", {"linear": {"start": 9, "stop": 24, "count": 3}}, ["the value 12"]),
        ([9, 12, 24], "repeat", {"repeat": {"value": 9, "count": 3}}, ["the values 12, 24"]),
        ([0, 5], "logarithmic", {"logarithmic": {"stop": 5, "count": 2}}, ["start 0"]),
        (
            {"linear": {"start": 1, "stop": 3, "step": 1}},
            "logarithmic",
            {"logarithmic": {"start": 1, "stop": 3, "count": 3}},
            ["step 1"],
        ),
        ({"logarithmic": {"start": 1, "stop": 100, "count": 3}}, "list", [1.0, 10.0, 100.0], []),
        (
            {"linear": {"start": 1, "stop": {"param": "top"}, "count": 3}},
            "logarithmic",
            {"logarithmic": {"start": 1, "stop": {"param": "top"}, "count": 3}},
            [],
        ),
    ],
)
def test_another_way_keeps_what_it_can_and_says_the_rest(
    written: Any, way: str, now: Any, dropped: list[str]
) -> None:
    assert convert(written, way) == (now, dropped)


def test_an_empty_list_holds_save_with_validate_s_message(tmp_path: Path) -> None:
    ws = _sweeps(tmp_path)
    _editor(ws).sweep_add("rail", "vin")
    _editor(ws).sweep_list("rail", "vin", "")
    [problem] = ws.check().problems
    assert "has no values" in problem.problem


def test_a_sweep_of_a_name_the_test_does_not_have_is_refused(tmp_path: Path) -> None:
    ws = _sweeps(tmp_path)
    _editor(ws).sweep_add("rail", "zz")
    [problem] = ws.check().problems
    assert problem.problem.startswith("no argument `zz`") or "`zz`" in problem.problem
    assert not problem.existed_before


def test_a_reference_stays_to_the_byte(tmp_path: Path) -> None:
    held = "      - {vin: [{param: temp}, 7]}   # two\n      - load: {param: temp}\n"
    ws = _sweeps(tmp_path, _SEQ.replace("params: {load: 1, vin: 5}", "sweeps:\n" + held.rstrip()))
    [[vin], [load]] = sweeps.loops(_sequence(ws), "rail")
    assert vin.text == "{param: temp}, 7" and (load.way, load.text) == ("", "{param: temp}")
    _editor(ws).sweep_list("rail", "vin", vin.text)
    assert not ws.changed()
    _editor(ws).sweep_list("rail", "vin", "{param: temp}, 8")
    assert "      - {vin: [{param: temp}, 8]}   # two\n      - load: {param: temp}\n" in _text(ws)


def test_a_pasted_column_is_one_undo(tmp_path: Path) -> None:
    ws = _sweeps(tmp_path)
    _editor(ws).sweep_add("rail", "vin")
    before = _text(ws)
    _editor(ws).sweep_list("rail", "vin", "9\r\n12\r\noff mode\t24\r\n")
    assert _vin(ws) == [9, 12, "off mode", 24]
    ws.undo()
    assert _text(ws) == before


def _two(ws: Workspace) -> None:
    _editor(ws).sweep_add("rail", "load")
    _editor(ws).sweep_add("rail", "vin")


def test_a_name_goes_into_a_loop_and_out_of_it(tmp_path: Path) -> None:
    ws = _sweeps(tmp_path)
    _two(ws)
    _editor(ws).sweep_join("rail", "vin", 0)
    assert _step(ws, "rail")["sweeps"] == [{"load": [1], "vin": [5]}]
    assert not ws.check().problems
    _editor(ws).sweep_join("rail", "load", None)
    assert _step(ws, "rail")["sweeps"] == [{"vin": [5]}, {"load": [1]}]


def test_pairs_of_different_length_are_held_with_the_model_s_message(tmp_path: Path) -> None:
    ws = _sweeps(tmp_path)
    _two(ws)
    _editor(ws).sweep_list("rail", "load", "1, 2")
    _editor(ws).sweep_join("rail", "vin", 0)
    [problem] = ws.check().problems
    said = (
        "`vin` and `load` change together, so they need the same number of values: "
        "`vin` has 1, `load` has 2"
    )
    assert problem.problem == said
    fix = "give both the same number of values, or write them as separate items under `sweeps:`"
    assert problem.fix == fix
    assert problem.field == "steps.rail.sweeps.0.vin"
    with pytest.raises(ValidationError) as refused:
        SweepEntry.model_validate({"load": [1, 2], "vin": [5]})
    error = refused.value.errors()[0].get("ctx", {})["error"]
    assert isinstance(error, ConfigError) and error.problem == said


def test_the_order_of_the_loops_is_the_order_in_the_file(tmp_path: Path) -> None:
    ws = _sweeps(tmp_path)
    _two(ws)
    _editor(ws).sweep_move("rail", 0, 1)
    assert [list(layer) for layer in _step(ws, "rail")["sweeps"]] == [["vin"], ["load"]]
    assert [list(row) for row in _read_back(ws)] == [["vin", "load"]]


def test_two_loops_put_together_keep_their_comments(tmp_path: Path) -> None:
    held = (
        "    sweeps:\n"
        "      # slow\n"
        "      - load: [1, 2]   # amps\n"
        "      # fast\n"
        "      - vin: [5, 9]   # volts\n"
    )
    ws = _sweeps(tmp_path, _SEQ.replace("    params: {load: 1, vin: 5}\n", held))
    _editor(ws).sweep_join("rail", "vin", 0)
    assert "# amps" in _text(ws) and "# slow" in _text(ws)
    assert _step(ws, "rail")["sweeps"] == [{"load": [1, 2], "vin": [5, 9]}]


def test_a_comment_that_stands_in_the_way_is_named(tmp_path: Path) -> None:
    held = (
        "    sweeps:\n"
        "      - {load: [1, 2],   # amps\n"
        "         top: [3, 4]}\n"
        "      - {vin: [5, 9],    # volts\n"
        "         n: [0, 1]}\n"
    )
    ws = _sweeps(tmp_path, _SEQ.replace("    params: {load: 1, vin: 5}\n", held))
    before = _text(ws)
    with pytest.raises(Refused) as refused:
        _editor(ws).sweep_join("rail", "vin", 0)
    assert "“volts”" in str(refused.value)
    assert _text(ws) == before


def _counted(ws: Workspace) -> dict[str, StepVectors]:
    [vectors] = [v for file, v in ws.check().vectors.items() if file.endswith("seq.yaml")]
    return {count.step: count for count in vectors}


_PASSES = f"""\
params: {{top: 2, temp: 25}}
sweeps: [{{top: [3, 5]}}]
steps:
  - name: loops
    test: {T}test_loops
    params: {{top: {{param: top}}}}
    sweeps: [{{n: {{linear: {{start: 1, stop: {{param: top}}, step: 1}}}}}}, {{load: [1, 2]}}]
  - name: same
    test: {T}test_loops
    sweeps: [{{load: [1, 2, 3]}}, {{vin: [1, 2]}}]
"""


def test_the_count_is_said_per_pass_and_in_all(tmp_path: Path) -> None:
    counts = _counted(_sweeps(tmp_path, _PASSES))
    assert headline(counts["loops"], own=2) == ("16 vectors", "= 6 (top=3) + 10 (top=5)")
    assert headline(counts["same"], own=2) == ("12 vectors", "= 2 passes × 3 × 2")
    assert passes(list(counts.values()), 1) == 2


@pytest.mark.parametrize(
    ("state", "said"),
    [
        ({"pending": True}, "counting vectors"),
        ({"broken": True}, "counted once the problem is corrected"),
    ],
)
def test_no_count_is_shown_as_current_while_a_check_runs(
    tmp_path: Path, state: dict[str, bool], said: str
) -> None:
    old = _counted(_sweeps(tmp_path, _PASSES))["same"]
    assert headline(old, own=2, **state) == (said, "")


def _examples() -> list[tuple[str, list[dict[str, Any]]]]:
    """Every ``sweeps:`` of the user docs and the examples."""
    root = Path(__file__).parents[2]
    texts = [
        (str(page.relative_to(root)), block)
        for page in sorted((root / "docs").rglob("*.md"))
        if "_internal" not in page.parts
        for block in re.findall(r"```ya?ml\n(.*?)```", page.read_text("utf-8"), re.S)
    ]
    texts += [
        (str(f.relative_to(root)), f.read_text("utf-8"))
        for f in sorted((root / "examples").rglob("*.yaml"))
    ]
    found: list[tuple[str, list[dict[str, Any]]]] = []

    def walk(source: str, node: Any) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("sweeps"), list):
                found.append((source, node["sweeps"]))
            node = list(node.values())
        if isinstance(node, list):
            for item in node:
                walk(source, item)

    for source, text in texts:
        try:
            walk(source, yaml.safe_load(text))
        except yaml.YAMLError:
            continue  # a fragment with several documents or elisions
    return found


def test_the_page_counts_every_example_sweep_as_a_run_does(tmp_path: Path) -> None:
    examples = _examples()
    # Both places still give examples, so an extraction that finds nothing fails here.
    assert {source.split("/")[0] for source, _ in examples} == {"docs", "examples"}
    tests, steps = [], []
    for at, (_, layers) in enumerate(examples):
        names = ", ".join(name for layer in layers for name in layer)
        tests.append(f"def test_{at}({names}):\n    pass\n")
        steps.append(
            f"  - name: s{at}\n    test: tests/test_docs.py::test_{at}\n"
            f"    sweeps: {json.dumps(layers)}\n"
        )
    files = {
        "tests/test_docs.py": "\n\n".join(tests),
        "sequences/seq.yaml": "steps:\n" + "".join(steps),
    }
    counts = _counted(_project(tmp_path, files))
    wrong = {
        source: (headline(counts[f"s{at}"], own=len(layers))[0], len(sweep_layer_rows(layers)))
        for at, (source, layers) in enumerate(examples)
        if headline(counts[f"s{at}"], own=len(layers))[0]
        != count_text(len(sweep_layer_rows(layers)), "vector")
    }
    assert not wrong


def test_a_swept_param_loses_its_value_and_undo_brings_it_back(tmp_path: Path) -> None:
    ws = _sweeps(tmp_path)
    before = _text(ws)
    editing = _editor(ws)
    editing.sweep_add("rail", "load")
    assert _step(ws, "rail")["sweeps"] == [{"load": [1]}]
    assert _step(ws, "rail")["params"] == {"vin": 5}
    assert editing.said == "load is swept. Its value 1 is removed"
    ws.undo()
    assert _text(ws) == before


def test_removing_the_sweep_of_a_param_without_a_default_leaves_it_wanting(tmp_path: Path) -> None:
    ws = _sweeps(tmp_path)
    _editor(ws).sweep_add("rail", "load")
    _editor(ws).sweep_add("rail", "vin")
    assert _step(ws, "rail")["sweeps"] == [{"load": [1]}, {"vin": [5]}]
    assert "params" not in _step(ws, "rail")
    _editor(ws).sweep_remove("rail", "load")
    assert _step(ws, "rail")["sweeps"] == [{"vin": [5]}]
    assert _needs(ws, "rail") == ["load"]
    _editor(ws).sweep_remove("rail", "vin")
    assert "sweeps" not in _step(ws, "rail")


def test_the_whole_sequence_keeps_the_value_of_a_param_it_declares(tmp_path: Path) -> None:
    ws = _sweeps(tmp_path)
    _editor(ws).sweep_add(None, "temp")
    content = ws.content("sequence", "seq")
    assert content["sweeps"] == [{"temp": [25]}] and content["params"] == {"temp": 25}
    assert not ws.check().problems


def test_a_param_not_declared_yet_is_declared_with_the_first_value(tmp_path: Path) -> None:
    ws = _sweeps(tmp_path)
    _editor(ws).sweep_add(None, "rate")
    assert "rate" not in ws.content("sequence", "seq")["params"]
    assert ws.check().problems  # held: an empty sweep
    _editor(ws).sweep_list(None, "rate", "50, 60")
    assert ws.content("sequence", "seq")["params"] == {"temp": 25, "rate": 50}
    assert not ws.check().problems


def _root() -> None:
    ui.label("root")


def _click(user: User, label: str) -> None:
    """Click the button that screen readers know as ``label``."""
    from tests.test_ui.test_editor_part_page import _fire

    assert user.client
    found = [e for e in user.client.elements.values() if e.props.get("aria-label") == label]
    assert found, f"no button is {label!r}"
    _fire(user, found[-1], "click")


async def test_the_sweep_tab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.test_ui.test_editor_part_page import _press, _type

    ws = _sweeps(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("sweep ›", retries=100)
        _click(user, "Sweep vin")
        await user.should_see("vin is swept. Its value 5 is removed", retries=50)
        await user.should_see("run order →", retries=100)
        check, answered = ws.check, threading.Event()

        def held() -> Any:
            answered.wait(5)
            return check()

        monkeypatch.setattr(ws, "check", held)
        _type(user, "vin: values", "9, 12, 24")
        await user.should_see("counting vectors", retries=20)  # no count as current
        answered.set()
        await user.should_see("3 vectors", retries=100)
        await user.should_see("swept ›")

        _click(user, "Sweep load")
        await user.should_see("Loop 2, fastest", retries=100)
        _type(user, "load: values", "1, 2")
        await user.should_see("= 3 × 2", retries=100)
        _press(user, "with vin")
        await user.should_see("load has 2, vin has 3", retries=100)
        await user.should_see("change together, so they need the same number of values")
        await user.should_not_see("Correct the value")
        _type(user, "load: values", "1, 2, 3")
        await user.should_see("Together: 1 with 9 · 2 with 12 · 3 with 24", retries=100)
        _press(user, "separately")
        await user.should_see("Loop 2, fastest", retries=100)
        _click(user, "Move this loop out")
        await user.should_see("Loop moved out", retries=50)
        assert [list(layer) for layer in _step(ws, "rail")["sweeps"]] == [["load"], ["vin"]]

        _press(user, "Linear")
        await user.should_see("load: linear", retries=100)
        _click(user, "load: by step")
        _type(user, "load: Step", "1.5")
        await user.should_see("does not land on stop 3", retries=100)
        await user.should_see("Finish load below")
        _click(user, "Use step 1")
        await user.should_see("3 values: 1, 2, 3", retries=100)
        for never in ("zip", "product", "linked", "own loop"):
            await user.should_not_see(never)
        _click(user, "Stop sweeping load")
        await user.should_see("load is not swept any more", retries=50)
        await user.should_see("needs a value", retries=100)
        await user.should_not_see("1 note")

        await user.open("/sequences/seq/edit?select=settings")
        await user.should_see("Every step runs once for each of its values.", retries=100)
        _click(user, "Sweep temp")
        await user.should_see("Every step runs again for each value: 1 time in all.", retries=100)
        await user.should_see("No step uses temp yet, so looping over it changes nothing.")
        _type(user, "temp: values", "25, 85")
        await user.should_see("2 times in all", retries=100)
        await user.should_see("repeats × 2", retries=100)
        await user.should_not_see("repeats over")


async def test_the_tab_shows_loops_that_are_not_typed_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = _project(
        tmp_path,
        {
            "tests/test_sweep.py": "import pytest\n\n"
            '@pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])\n'
            "def test_marked(vin):\n    pass\n\ndef test_rail(vin):\n    pass\n",
            "sequences/seq.yaml": "params: {rails: [3, 5]}\nsteps:\n"
            f"  - name: marked\n    test: {T}test_marked\n"
            f"  - name: rail\n    test: {T}test_rail\n"
            "    sweeps:\n      - {vin: {param: rails}}\n",
        },
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|marked")
        await user.should_see("These loops are the test’s own", retries=100)
        await user.should_see("2 vectors", retries=100)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("Set in the file: {param: rails}", retries=100)
        await user.should_see("2 vectors", retries=100)
        assert not ws.changed()


def test_stopping_the_last_loop_of_a_step_does_not_bring_the_loops_of_the_code_back(
    tmp_path: Path,
) -> None:
    ws = _project(
        tmp_path,
        {
            "tests/test_sweep.py": "import pytest\n\n"
            '@pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])\n'
            "def test_marked(vin=0):\n    pass\n",
            "sequences/seq.yaml": f"steps:\n  - name: marked\n    test: {T}test_marked\n"
            "    sweeps:\n      - {vin: [3, 4, 5]}\n",
        },
    )
    _editor(ws).sweep_remove("marked", "vin")
    assert _step(ws, "marked")["sweeps"] == []
    assert _counted(ws)["marked"].total == 1
