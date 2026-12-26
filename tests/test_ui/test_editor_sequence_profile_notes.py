"""Deleting or renaming a step says which profile changed with it.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path

from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.editing import Workspace
from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import editor
from tests.test_ui.test_editor_part_page import _top
from tests.test_ui.test_editor_sequences import _editor, _project

_SEQ = """\
steps:
  - name: one
    test: tests/test_board.py::test_nothing
  - name: two
    test: tests/test_board.py::test_nothing
"""
_PROFILE = """\
sequence: seq
steps:
  one:
    timeout_seconds: 5  # slow bench
  # first note
  # second note
  two:
    retry: {max_retries: 1}  # third note
"""


def _made(root: Path) -> Workspace:
    return _project(root, {"sequences/seq.yaml": _SEQ, "profiles/dev.yaml": _PROFILE})


def test_a_delete_names_the_profile_and_every_comment_it_loses(tmp_path: Path) -> None:
    editing = _editor(_made(tmp_path))
    editing.delete(["two"])
    assert "Profile dev changed too, and lost " in editing.said
    for comment in ("first note", "second note", "third note"):
        assert comment in editing.said


def test_a_rename_names_the_profile(tmp_path: Path) -> None:
    editing = _editor(_made(tmp_path))
    editing.rename("one", "first one")
    assert editing.said.endswith("Profile dev changed too")
    assert editing.said.startswith("Renamed to first_one. A name uses")


async def test_undo_says_that_the_step_came_back(tmp_path: Path, monkeypatch) -> None:
    ws = _made(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    _editor(ws).delete(["two"])

    def root() -> None:
        ui.sub_pages({})

    async with user_simulation(root=root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit")
        await user.should_see("test_nothing", retries=50)
        _top(user, "Undo")
        await user.should_see("two came back. Profile dev is as before too")
