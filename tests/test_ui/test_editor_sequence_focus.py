"""After Delete and Duplicate the focus is sent to the row that is picked then."""

from __future__ import annotations

from pathlib import Path

from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import editor
from tests.test_ui.test_editor_sequences import _project

_SEQ = """\
steps:
  - name: one
    test: tests/test_board.py::test_nothing
  - name: two
    test: tests/test_board.py::test_nothing
"""


async def test_delete_and_duplicate_focus_the_picked_row(tmp_path: Path, monkeypatch) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _SEQ})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    focused: list[str] = []
    monkeypatch.setattr(
        editor.SequenceEditorPage, "focus_row", lambda page: focused.append(page.selected)
    )
    shown: list[editor.SequenceEditorPage] = []
    built = editor.SequenceEditorPage.build

    def build(page: editor.SequenceEditorPage, files: list[str]) -> None:
        shown.append(page)
        built(page, files)

    monkeypatch.setattr(editor.SequenceEditorPage, "build", build)

    def root() -> None:
        ui.sub_pages({})

    async with user_simulation(root=root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|one")
        await user.should_see("test_nothing", retries=50)
        page = shown[-1]
        assert user.client is not None
        with user.client:
            page.ticked = {"one"}
            page._duplicate()
            page._delete(["one"])
    assert focused == ["s|one_2", "s|one_2"]
