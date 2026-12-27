"""A limit in the ``verify`` call lies between the marker and the files, so a profile's tab
keeps an entry that only the marker states alike."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.editing import Workspace
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import profile_edit, profile_layer
from tests.test_ui.test_editor_sequence_profile_layer import _project

TESTS = """\
import pytest


@pytest.mark.testerkit_limits(vout={"low": 3.2, "high": 3.4})
def test_call(verify):
    verify("vout", 3.3, limit={"low": 0, "high": 10})


@pytest.mark.testerkit_limits(vout=None)
def test_nulled(verify):
    verify("vout", 3.3, limit={"low": 0, "high": 10})


@pytest.mark.testerkit_limits(vout={"low": 3.2, "high": 3.4})
def test_worked_out(verify, spread=1):
    verify("vout", 3.3, limit={"low": 3.3 - spread, "high": 3.3 + spread})
"""
SAME_AS_MARKER = "vout: {low: 3.2, high: 3.4}"


def _ws(root: Path, test: str, entry: str) -> Workspace:
    return _project(
        root,
        {
            "tests/test_board.py": TESTS,
            "sequences/seq.yaml": f"steps:\n  - name: s\n    test: tests/test_board.py::{test}\n",
            "profiles/p.yaml": f"sequence: seq\nsteps:\n  s:\n    limits: {{{entry}}}\n",
        },
    )


@pytest.mark.parametrize(
    ("test", "entry"),
    [
        ("test_call", SAME_AS_MARKER),
        ("test_nulled", "vout: null"),
        ("test_worked_out", SAME_AS_MARKER),
    ],
)
def test_an_entry_the_call_would_replace_is_a_change(tmp_path: Path, test: str, entry: str) -> None:
    ws = _ws(tmp_path, test, entry)
    (tab,) = profile_layer.profile_tabs(ws, "seq")
    assert tab.count == 1
    laid = data.Sequence(ws, "seq", data.Project(ws, "seq"), layer="p")
    assert [c.note for c in laid.changes] == [""]


def test_setting_what_the_marker_states_is_written(tmp_path: Path) -> None:
    ws = _ws(tmp_path, "test_call", "vout: {low: 1, high: 2}")
    editor = profile_edit.ProfileEditor(
        data.Sequence(ws, "seq", data.Project(ws, "seq"), layer="p")
    )
    editor.set("s", "limits", {"low": 3.2, "high": 3.4}, "vout")
    held = ws.content("profile", "p")["steps"]["s"]["limits"]
    assert held == {"vout": {"low": 3.2, "high": 3.4}}


def test_what_the_call_states_is_the_same(tmp_path: Path) -> None:
    ws = _ws(tmp_path, "test_call", "vout: {low: 0, high: 10}")
    (tab,) = profile_layer.profile_tabs(ws, "seq")
    assert tab.count == 0
