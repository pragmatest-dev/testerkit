"""A marker the editor cannot read is never shown as a value it is not."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.editing import Workspace
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import profile_edit, sweeps
from tests.test_cli.test_validate_project import _validate, _write

_WHERE = "tests/test_board.py:"
_TESTS = """\
import pytest

RETRY = 2
LIMITS = {"low": 3, "high": 3.4, "unit": "V"}
pytestmark = pytest.mark.testerkit_limits(v={"low": 3, "high": 3.6, "unit": "V"})


def built():
    return pytest.mark.testerkit_retry(max_retries=1)


@pytest.mark.testerkit_retry(max_retries=RETRY)
@pytest.mark.testerkit_connections(["a"] + [])
def test_constant(verify, vin=1):
    verify("v", 3.5)


@pytest.mark.testerkit_limits(v=LIMITS)
@pytest.mark.testerkit_sweeps([{"vin": list(range(3))}])
@pytest.mark.testerkit_mocks(list())
def test_limited(verify, vin=1):
    verify("v", 3.5)


@built()
def test_built(verify, vin=1):
    verify("v", 3.5)


@pytest.mark.flaky(reruns=1)
def test_flaky(verify, vin=1):
    verify("v", 3.5)


@pytest.mark.parametrize("vin", [5, 12])
def test_parametrized(verify, vin):
    verify("v", 3.5)


@pytest.mark.parametrize("vin", list(range(3)))
def test_computed(verify, vin):
    verify("v", 3.5)


@pytest.mark.testerkit_sweeps([{"vin": [5, 12]}])
def test_marked(verify, vin):
    verify("v", 3.5)
"""
_STEPS = ("constant", "limited", "built", "flaky", "marked", "parametrized", "computed")
_SEQUENCE = "steps:\n" + "".join(
    f"  - {{name: {n}, test: tests/test_board.py::test_{n}}}\n" for n in _STEPS
)


def _ws(root: Path) -> Workspace:
    _write(root, "testerkit.yaml", "name: demo\n")
    _write(root, "tests/test_board.py", _TESTS)
    _write(root, "sequences/seq.yaml", _SEQUENCE)
    _write(root, "profiles/p.yaml", "sequence: seq\n")
    return Workspace(root)


def _shown(ws: Workspace, profile: bool = False) -> data.Sequence:
    project = data.Project(ws, "seq")
    return data.Sequence(ws, "seq", project, layer="p" if profile else "")


def _editor(ws: Workspace, profile: bool) -> data.Editor:
    shown = _shown(ws, profile)
    return profile_edit.ProfileEditor(shown) if profile else data.Editor(shown)


def _entry(ws: Workspace, profile: bool, step: str) -> dict:
    if profile:
        return ws.content("profile", "p")["steps"][step]
    return next(s for s in ws.content("sequence", "seq")["steps"] if s["name"] == step)


@pytest.mark.parametrize("profile", [False, True])
@pytest.mark.parametrize(
    ("step", "field"),
    [
        ("constant", "retry"),
        ("constant", "connections"),
        ("limited", "sweeps"),
        ("limited", "mocks"),
        ("built", "retry"),
        ("built", "connections"),
        ("built", "sweeps"),
        ("built", "prompts"),
        ("flaky", "retry"),
    ],
)
def test_a_field_an_unread_marker_may_set_says_so(tmp_path, profile, step, field):
    assert _shown(_ws(tmp_path), profile).value(step, field, "") == "in the test"


@pytest.mark.parametrize("profile", [False, True])
def test_the_dropdown_of_retry_names_the_place_and_no_is_written(tmp_path, profile):
    ws = _ws(tmp_path)
    value, offered = data.options(_shown(ws, profile), "constant", "retry")
    assert value == "" and offered[""] == "in the test", offered
    assert str(_shown(ws, profile).unread(_shown(ws).steps["constant"], "retry")).startswith(_WHERE)
    _editor(ws, profile).retry("constant", "0")
    assert _entry(ws, profile, "constant")["retry"] == {"max_retries": 0}


@pytest.mark.parametrize("profile", [False, True])
def test_none_over_an_unread_marker_is_written(tmp_path, profile):
    ws = _ws(tmp_path)
    _editor(ws, profile).listed("constant", "connections", [])
    _editor(ws, profile).sweeps_none("limited")
    assert _entry(ws, profile, "constant")["connections"] == []
    assert _entry(ws, profile, "limited")["sweeps"] == []


@pytest.mark.parametrize("profile", [False, True])
def test_the_last_loop_over_an_unread_marker_leaves_no_sweep(tmp_path, profile):
    ws = _ws(tmp_path)
    _editor(ws, profile).sweep_add("limited", "vin")
    _editor(ws, profile).sweep_remove("limited", "vin")
    assert _entry(ws, profile, "limited")["sweeps"] == []
    assert sweeps.loops(_shown(ws, profile), "limited") == []


@pytest.mark.parametrize("step", ["limited", "built"])
def test_limits_of_a_weaker_marker_are_not_shown_over_an_unread_one(tmp_path, step):
    measure = next(m for m in _shown(_ws(tmp_path)).rows[step].measures if m.name == "v")
    assert (measure.text, measure.low, measure.high, measure.bound) == ("in the test", "", "", None)


def test_a_value_over_the_sweep_of_a_marker_was_its_values(tmp_path):
    ws = _ws(tmp_path)
    _editor(ws, True).param("marked", "vin", "7")
    change = next(c for c in _shown(ws, True).changes if c.name == "vin")
    assert change.was == "5, 12"


@pytest.mark.parametrize("profile", [False, True])
@pytest.mark.parametrize(
    ("step", "none_said", "set_said"),
    [
        ("parametrized", "vin: 5, 12", "load: ; vin: 5, 12"),
        ("computed", "in the test", "load: ; in the test"),
    ],
)
def test_no_sweep_does_not_hide_a_parametrize(tmp_path, profile, step, none_said, set_said):
    ws = _ws(tmp_path)
    _editor(ws, profile).sweeps_none(step)
    assert _shown(ws, profile).value(step, "sweeps", "") == none_said
    _editor(ws, profile).sweep_add(step, "load")
    assert _shown(ws, profile).value(step, "sweeps", "") == set_said


@pytest.mark.parametrize("mark", ["[5, 12]", "list(range(3))"])
def test_a_parametrize_of_the_module_is_not_shown_as_a_sweep(tmp_path, mark):
    # a run of a sequence gives a step no vectors for it
    ws = _ws(tmp_path)
    head = f'import pytest\n\npytestmark = pytest.mark.parametrize("vin", {mark})\n'
    _write(tmp_path, "tests/test_mod.py", head + "\n\ndef test_mod(verify, vin=12):\n    pass\n")
    step = "  - {name: mod, test: tests/test_mod.py::test_mod}\n"
    _write(tmp_path, "sequences/seq.yaml", _SEQUENCE + step)
    assert _shown(ws).value("mod", "sweeps", "") == "none"


def test_validate_of_the_project_file_alone_finds_the_default_profile(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: demo\ndefault_profile: nothere\n")
    code, output = _validate(tmp_path, monkeypatch, "testerkit.yaml")
    assert code == 1 and "nothere" in output, output
