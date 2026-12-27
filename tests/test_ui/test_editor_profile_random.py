"""Many random changes to the profiles of an example, then undo back to the exact text."""

from __future__ import annotations

import random
import shutil
from pathlib import Path

import pytest

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Workspace
from testerkit.execution.profile_steps import Layer
from testerkit.models.test_config import MeasurementLimitConfig
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import profile_edit, sweeps
from tests.test_ui.test_editor_sequence_profile_layer import _project

_EXAMPLE = Path(__file__).parents[2] / "examples" / "07-profiles"

_STEP_VALUES = {
    "description": ["", "one", "two words"],
    "on_fail": ["continue", "stop"],
    "on_error": ["continue", "stop"],
    "timeout_seconds": [None, 5, 30],
    "requires": [[], ["within_spec"]],
    "skip": ["", "later", False],
}
_RUN_VALUES = {
    "description": ["", "a run"],
    "test_phase": ["", "development", "production"],
    "mock_instruments": [None, True, False],
    "use_auto_answers": [None, True, False],
    "on_fail": ["", "stop", "continue"],
    "fixture": ["", "buck_3v3_bench"],
    "stations": [None, ["bench_01"]],
    "timeout_seconds": [None, 60],
}


def test_random_changes_undo_to_the_exact_text(tmp_path: Path) -> None:
    root = tmp_path / "project"
    shutil.copytree(_EXAMPLE, root, ignore=shutil.ignore_patterns("data", "__pycache__"))
    ws = Workspace(root)
    profiles = sorted(p.stem for p in (root / "profiles").glob("*.yaml"))
    before = {name: ws.text("profile", name) for name in profiles}
    pick = random.Random(7)
    project = data.Project(ws, "rail")
    made = 0
    for _ in range(300):
        name = pick.choice(profiles)
        shown = data.Sequence(ws, "rail", project, layer=name)
        assert not shown.error, (name, shown.error, ws.text("profile", name))
        editor = profile_edit.ProfileEditor(shown)
        step = pick.choice(list(shown.steps))
        field = pick.choice([*_STEP_VALUES, "retry", "params", "back", "run", "run"])
        try:
            if field == "run":
                key = pick.choice(list(_RUN_VALUES))
                editor.set("", key, pick.choice(_RUN_VALUES[key]))
            elif field == "retry":
                editor.retry(step, pick.choice(["", "0", "2"]))
            elif field == "params":
                editor.param(step, "vin", pick.choice(["", "3.3", "5"]))
            elif field == "back":
                entry = shown.laid.written.get("steps", {}).get(step, {})
                editor.take_back(step, pick.choice(["", *entry]))
            else:
                editor.set(step, field, pick.choice(_STEP_VALUES[field]))
        except (Refused, ConfigError):
            continue
        made += bool(editor.said)
    assert made > 100
    while ws.can_undo:
        assert ws.undo()
    assert {name: ws.text("profile", name) for name in profiles} == before
    assert not ws.changed()


_KINDS_TESTS = """\
import pytest


def test_rail(verify, measure, vin=12, load=1, temperature=25):
    verify("v", 3.3)
    verify("i", 0.1)
    measure("t", 30)


def test_ref(verify):
    verify("ref", 1.2, limit={"low": 1.1, "high": 1.3})


@pytest.mark.testerkit_sweeps([{"vin": [5, 12]}])
@pytest.mark.testerkit_limits(v={"low": 3, "high": 3.6, "unit": "V"})
def test_marked(verify, vin):
    verify("v", 3.3)
"""
_KINDS = """\
params: {load: 1}
limits:
  i: {high: 0.3, unit: A}
steps:
  - name: plain
    test: tests/test_board.py::test_rail
    limits:
      v: {low: 3, high: 4, unit: V}
  - name: spec
    test: tests/test_board.py::test_rail
    limits:
      v: {characteristic: rail_3v3, tolerance_pct: 2}
  - name: nominal
    test: tests/test_board.py::test_rail
    limits:
      v: {nominal: 3.3, tolerance_abs: 0.1, unit: V}
      i: {high: 100, unit: mA}
  - name: guarded
    test: tests/test_board.py::test_rail
    limits:
      v: {low: 3, high: 4, guardband_pct: 10}
  - name: banded
    test: tests/test_board.py::test_rail
    sweeps: [{vin: [9, 24]}]
    limits:
      v:
        unit: V
        bands:
          - {when: {vin: {high: 12, comparator: GELE}}, low: 3.2, high: 3.4}
          - {when: {vin: {low: 12, high: 36, comparator: GTLE}}, low: 3.1, high: 3.5}
  - name: generated
    test: tests/test_board.py::test_rail
    params: {load: {param: load}}
    sweeps:
      - {vin: {linear: {start: 9, stop: 24, count: 4}}}
      - {temperature: [25, 50]}
  - name: powers
    test: tests/test_board.py::test_rail
    sweeps:
      - load: {logarithmic: {start: 1, stop: 100, count: 3}}
        vin: {repeat: {value: 5, count: 3}}
  - name: ref
    test: tests/test_board.py::test_ref
  - name: marked
    test: tests/test_board.py::test_marked
"""
_PART = """\
part_number: B
name: Buck
pins:
  TP: {designator: TP1, net: VOUT, type: signal}
characteristics:
  rail_3v3: {function: dc_voltage, direction: output, unit: V, pin: TP, bands: [{nominal: 3.3}]}
"""


def _example(root: Path) -> Workspace:
    shutil.copytree(_EXAMPLE, root, ignore=shutil.ignore_patterns("data", "__pycache__"))
    return Workspace(root)


def _every_kind(root: Path) -> Workspace:
    root.mkdir()
    return _project(
        root,
        {
            "tests/test_board.py": _KINDS_TESTS,
            "parts/buck.yaml": _PART,
            "sequences/rail.yaml": _KINDS,
            "profiles/p.yaml": (
                "# mine\nsequence: rail\nsteps:\n  plain: {description: x}  # it\n"
                "  generated: {params: {vin: 9}}\n"
            ),
        },
    )


def _limit_or_sweep(
    pick: random.Random, editor: profile_edit.ProfileEditor, shown: data.Sequence, step: str
) -> None:
    names = [m.name for m in shown.rows[step].measures]
    swept = [n for layer in sweeps.place(shown, step).layers for n in layer]
    name = pick.choice(names) if names else "v"
    number = pick.choice(["", "1", "3", "3.3", "4", "0.2"])
    op = pick.choice(
        ["value", "value", "form", "spec", "nominal", "reset", "paste", "add", "remove", "list"]
        + ["way", "move", "join", "sweeps back", "param"]
    )
    if op == "value":
        side = pick.choice(["low", "high", "unit"])
        text = pick.choice(["V", "mV", ""]) if side == "unit" else number
        editor.limit_value(step, name, side, text)
    elif op == "form":
        editor.limit_form(step, name, pick.choice(["range", "nom", "part", "none", ""]))
    elif op == "spec":
        editor.limit_spec(step, name, "rail_3v3")
    elif op == "nominal":
        editor.limit_nominal(step, name, pick.choice(["nominal", "tolerance_pct"]), number)
    elif op == "reset":
        editor.limit_reset(step, name)
    elif op == "paste":
        editor.limit_paste(step, name, "low", f"{number}\t4\n3\t{number}\n\t5")
    elif op == "add":
        editor.sweep_add(step, pick.choice(["vin", "load", "temperature"]))
    elif op == "sweeps back":
        editor.take_back_sweeps(step)
    elif op == "param":
        editor.param(step, "vin", number)
    elif swept:
        which = pick.choice(swept)
        if op == "remove":
            editor.sweep_remove(step, which)
        elif op == "list":
            editor.sweep_list(step, which, pick.choice(["9", "9, 12", "1, 2, 3"]))
        elif op == "way":
            editor.sweep_way(step, which, pick.choice(["list", "linear", "repeat"]))
        elif op == "move":
            editor.sweep_move(step, 0, 1)
        else:
            editor.sweep_join(step, which, pick.choice([None, 0]))


def _dumped(raw: object) -> object:
    if isinstance(raw, MeasurementLimitConfig):
        return raw.model_dump(mode="json", exclude_unset=True)
    return raw


def _same_as_layer(ws: Workspace, shown: data.Sequence, profile: str) -> None:
    """The limits and loops of the page are those a run makes of the files."""
    with ws.reading():
        path = store.definition_path("profile", profile, ws.root)[0]
        written = store.load_sequence(store.definition_path("sequence", "rail", ws.root)[0])
        top = Layer(store.load_profile(path), profile).top(written).sequence
    for step, entry in (ws.content("profile", profile).get("steps") or {}).items():
        swept = {name for layer in entry.get("sweeps") or [] for name in layer}
        both = swept & set(entry.get("params") or {})
        assert not both, f"{step}: {both} is a value and swept\n{ws.text('profile', profile)}"
    for step in top.all_steps:
        given = {**top.limits, **getattr(step, "limits", {})}
        for name, layers in shown.layers_of.get(step.name, {}).items():
            said = f"{step.name}.{name}\n{ws.text('profile', profile)}"
            if name in given:
                assert _dumped(layers[-1][1]) == _dumped(given[name]), said
            else:
                assert layers[-1][0] in ("test", "call"), said
        if "sweeps" in step.model_fields_set:
            page = [list(layer) for layer in sweeps.place(shown, step.name).layers]
            assert page == [list(layer.root) for layer in step.sweeps], ws.text("profile", profile)


@pytest.mark.parametrize("make", [_example, _every_kind])
def test_random_limits_and_sweeps(tmp_path: Path, make) -> None:
    ws = make(tmp_path / "project")
    profiles = sorted(p.stem for p in (ws.root / "profiles").glob("*.yaml"))
    before = {name: ws.text("profile", name) for name in profiles}
    pick = random.Random(11)
    project = data.Project(ws, "rail")
    unwritten = {name: data.Unwritten() for name in profiles}
    made = 0
    for _ in range(100):
        name = pick.choice(profiles)

        def now() -> data.Sequence:
            return data.Sequence(ws, "rail", project, layer=name, unwritten=unwritten[name])

        shown = now()
        assert not shown.error, (name, shown.error, ws.text("profile", name))
        editor = profile_edit.ProfileEditor(shown)
        step = pick.choice([n for n, row in shown.rows.items() if row.kind == "test"])
        try:
            _limit_or_sweep(pick, editor, shown, step)
        except (Refused, ConfigError):
            continue
        if editor.said:
            made += 1
            after = now()
            assert not after.error, (name, after.error, ws.text("profile", name))
            _same_as_layer(ws, after, name)
    assert made > 25, made
    while ws.can_undo:
        assert ws.undo()
    assert {name: ws.text("profile", name) for name in profiles} == before
    assert not ws.changed()
