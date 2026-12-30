"""What the sequence editor changes in a profile's file."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.editing import Workspace
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import profile_edit
from tests.test_ui.test_editor_sequence_profile_layer import ASKS, BOARD, _project

_SEQUENCE = "params: {load: 1}\nroles: [dmm]\n" + ASKS + "  - {name: inner, sequence: warm}\n"
_WARM = "steps:\n  - {name: soak, test: tests/test_board.py::test_rail}\n"


def _board(root: Path, profile: str, sequence: str = _SEQUENCE, project: str = "") -> Workspace:
    return _project(
        root,
        {
            "testerkit.yaml": f"name: demo\n{project}",
            "tests/test_board.py": BOARD,
            "sequences/seq.yaml": sequence,
            "sequences/warm.yaml": _WARM,
            "profiles/p.yaml": profile,
        },
    )


def _layer(ws: Workspace, id: str = "p") -> data.Sequence:
    return data.Sequence(ws, "seq", data.Project(ws, "seq"), layer=id)


def _edit(ws: Workspace, id: str = "p") -> profile_edit.ProfileEditor:
    return profile_edit.ProfileEditor(_layer(ws, id))


def _text(ws: Workspace, id: str = "p") -> str:
    return ws.text("profile", id)


_EMPTY = "# the line\nsequence: seq  # which\n"


def test_the_first_change_makes_the_steps_in_one_undo_step(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EMPTY)
    _edit(ws).set("rail", "limits", {"low": 3, "high": 4}, "w")
    assert "steps:\n  rail:\n    limits:\n      w: {low: 3, high: 4}" in _text(ws)
    assert ws.undo() and not ws.can_undo
    assert _text(ws) == _EMPTY


def test_taking_back_the_last_entry_leaves_the_file_as_it_was(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EMPTY)
    _edit(ws).set("rail", "description", "the rail")
    _edit(ws).set("rail", "on_fail", "stop")
    _edit(ws).set("", "on_error", "continue")
    _edit(ws).take_back("rail", "description")
    _edit(ws).take_back("rail", "on_fail")
    _edit(ws).take_back("", "on_error")
    assert _text(ws) == _EMPTY


def test_a_value_equal_to_the_sequence_writes_nothing(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EMPTY)
    editor = _edit(ws)
    editor.set("rail", "on_fail", "continue")
    editor.set("", "on_error", "stop")
    editor.param("other", "load", "1")
    editor.retry("rail", "0")
    editor.set("rail", "description", "")
    assert _text(ws) == _EMPTY and not ws.can_undo
    _edit(ws).set("rail", "on_fail", "stop")
    _edit(ws).set("rail", "on_fail", "continue")
    assert _text(ws) == _EMPTY


def test_a_step_value_equal_to_the_sequence_stays_over_a_setting_of_the_whole_run(
    tmp_path: Path,
) -> None:
    ws = _board(tmp_path, "sequence: seq\non_fail: stop\n")
    _edit(ws).set("rail", "on_fail", "continue")
    assert "on_fail: continue" in _text(ws)


_EVERY = """\
# every field
description: all of it
test_phase: development
sequence: seq
params: {load: 2}
roles: {dmm: meter}
stations: [bench]
fixture: fix
mock_instruments: true
use_auto_answers: true
on_fail: stop
on_error: continue
timeout_seconds: 30
steps:
  rail:
    limits: {v: {low: 1, high: 2}, w: null}
    params: {load: 3}
    sweeps: [{load: [1, 2]}]
    mocks: [{target: dmm.read, return_value: 1}]
    retry: {max_retries: 2, delay_seconds: 1}
    prompts: {ready: {message: "Ready?", prompt_type: confirm}}
    characteristics: [v_out]
    connections: [a]
    requires: [ask]
    roles: {dmm: meter}
    description: rail
    auto_answers: {ready: true}
    marks: [{slow: []}]
    on_fail: continue
    on_error: stop
    timeout_seconds: 5
    skip: not now  # why
  ask:
    prompt: Fit it.
    auto_answer: true
  inner/soak: {on_fail: stop}
"""


def test_a_profile_with_every_field_opens_and_saves_unchanged(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EVERY)
    shown = _layer(ws)
    assert not shown.error and shown.changes
    editor = profile_edit.ProfileEditor(shown)
    for change in shown.changes:  # each value set to what the file states
        written = ws.content("profile", "p")
        held = written if not change.step else written["steps"][change.key]
        value = held[change.field][change.name] if change.name else held[change.field]
        editor.set(change.key, change.field, value, change.name)
    assert _text(ws) == _EVERY and not ws.changed()


def test_the_arrow_takes_back_a_value_and_a_step(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EVERY)
    _edit(ws).take_back("rail", "limits", "w")
    assert "w: null" not in _text(ws) and "v: {low: 1, high: 2}" in _text(ws)
    _edit(ws).take_back("rail", "retry")
    assert "retry" not in _text(ws)
    _edit(ws).take_back("", "fixture")
    assert "fixture:" not in _text(ws)
    _edit(ws).take_back("", "params", "load")
    assert "params: {load: 2}" not in _text(ws)
    _edit(ws).take_back("rail")
    content = ws.content("profile", "p")
    assert list(content["steps"]) == ["ask", "inner/soak"]
    assert "# every field" in _text(ws)


def test_taking_back_a_call_step_keeps_what_it_changes_inside(tmp_path: Path) -> None:
    written = "steps:\n  inner: {on_fail: stop}\n  inner/soak: {on_fail: stop}\n"
    ws = _board(tmp_path, f"sequence: seq\n{written}")
    _edit(ws).set("inner", "description", "x")
    _edit(ws).take_back("inner")
    assert ws.content("profile", "p")["steps"] == {"inner/soak": {"on_fail": "stop"}}


def test_the_retry_of_a_step_keeps_its_delay(tmp_path: Path) -> None:
    retried = "    retry: {max_retries: 1, delay_seconds: 2}\n    limits:"
    sequence = _SEQUENCE.replace("    limits:", retried)
    ws = _board(tmp_path, _EMPTY, sequence)
    _edit(ws).retry("rail", "3")
    assert ws.content("profile", "p")["steps"]["rail"]["retry"] == {
        "max_retries": 3,
        "delay_seconds": 2,
    }


def test_a_change_in_a_profile_while_the_sequence_has_unsaved_changes(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EMPTY)
    data.Editor(data.Sequence(ws, "seq", data.Project(ws, "seq"))).set("rail", "on_fail", "stop")
    _edit(ws).set("rail", "on_fail", "stop")  # what the unsaved sequence has
    assert _text(ws) == _EMPTY
    _edit(ws).set("rail", "on_fail", "continue")
    assert "on_fail: continue" in _text(ws)
    assert "on_fail: stop" in ws.text("sequence", "seq")


def test_a_new_profile_names_the_sequence_and_takes_a_free_name(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EMPTY)
    name = profile_edit.new_profile(ws, "seq")
    assert name == "new_profile"
    assert ws.content("profile", name) == {"sequence": "seq", "test_phase": "development"}
    assert profile_edit.new_profile(ws, "seq") == "new_profile_2"
    assert ws.undo() and ws.undo() and not ws.changed()


def test_a_copy_of_a_profile_keeps_its_text(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EVERY)
    name = profile_edit.duplicate_profile(ws, "p")
    assert name == "p_copy" and _text(ws, name) == _EVERY
    assert profile_edit.duplicate_profile(ws, "p") == "p_copy_2"


def test_the_default_profile_is_neither_renamed_nor_deleted(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EMPTY, project="default_profile: p\n")
    with pytest.raises(Refused, match="default_profile"):
        profile_edit.rename_profile(ws, "p", "q")
    with pytest.raises(Refused, match="default_profile"):
        profile_edit.delete_profile(ws, "p")
    assert not ws.changed()


def test_rename_and_delete_of_a_profile_are_one_undo_step_each(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EMPTY)
    assert profile_edit.rename_profile(ws, "p", "line two!") == "line_two"
    assert _text(ws, "line_two") == _EMPTY and ws.current_id("profile", "p") == "line_two"
    profile_edit.delete_profile(ws, "line_two")
    assert ws.current_id("profile", "p") is None
    assert ws.undo() and ws.undo() and not ws.changed()


def test_a_value_the_run_refuses_is_not_written(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EMPTY)
    with pytest.raises(Refused, match="must be a positive number"):
        _edit(ws).set("rail", "timeout_seconds", -3)
    assert _text(ws) == _EMPTY


_LINKED = """\
params: {load: 1}
steps:
  - name: rail
    test: tests/test_board.py::test_rail
    params: {load: {param: load}}
"""


def test_a_param_that_stood_for_another_says_so(tmp_path: Path) -> None:
    ws = _board(tmp_path, "sequence: seq\nsteps:\n  rail: {params: {load: 3}}\n", _LINKED)
    (change,) = _layer(ws).changes
    assert (change.was, change.now) == ("= load", "3")


def test_all_takes_back_the_steps_and_the_settings_of_the_sequence(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EVERY)
    _edit(ws).take_back_all()
    assert set(ws.content("profile", "p")) == {
        "description",
        "test_phase",
        "sequence",
        "stations",
        "fixture",
        "mock_instruments",
        "use_auto_answers",
    }
    assert "# every field" in _text(ws)
    assert ws.undo() and not ws.can_undo
    assert _text(ws) == _EVERY


def test_all_with_nothing_to_take_back_changes_nothing(tmp_path: Path) -> None:
    ws = _board(tmp_path, _EMPTY)
    _edit(ws).take_back_all()
    assert _text(ws) == _EMPTY and not ws.can_undo
