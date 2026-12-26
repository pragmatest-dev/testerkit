"""A file changed outside the editor: read again where nothing here is unsaved, and said
where something is.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path

from nicegui import Client, ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.editing import SetValue, Workspace
from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import editor
from tests.test_ui.test_editor_sequences import _project

_SEQ = "steps:\n  - name: one\n    test: tests/test_board.py::test_nothing\n"


def _here(client: Client | None) -> Client:
    assert client is not None
    return client


def _set(ws: Workspace, id: str, text: str) -> None:
    edit = SetValue(kind="sequence", id=id, path=("description",), value=text)
    ws.change("describe", [edit])


def _outside(ws: Workspace, id: str, text: str) -> None:
    (ws.root / f"sequences/{id}.yaml").write_text(_SEQ + f"description: {text}\n")


def test_an_unchanged_file_is_read_again_and_its_history_goes(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _SEQ, "sequences/two.yaml": _SEQ})
    _set(ws, "seq", "mine")
    ws.undo()
    _set(ws, "two", "kept")
    _outside(ws, "seq", "theirs")
    assert ws.reread() == [tmp_path / "sequences/seq.yaml"]
    assert ws.content("sequence", "seq")["description"] == "theirs"
    assert not ws.can_redo  # it would have put the old text back
    assert ws.undo() is not None and not ws.changed()  # the other file's step is there


def test_dropping_one_file_keeps_the_others(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _SEQ, "sequences/two.yaml": _SEQ})
    _set(ws, "seq", "mine")
    _set(ws, "two", "kept")
    _outside(ws, "seq", "theirs")
    assert not ws.reread()  # unsaved changes stay
    ws.drop(tmp_path / "sequences/seq.yaml")
    assert ws.content("sequence", "seq")["description"] == "theirs"
    assert [f.id for f in ws.changed()] == ["two"]


async def test_the_page_reads_again_and_says_so(tmp_path: Path, monkeypatch) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _SEQ})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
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
        await user.open("/sequences/seq/edit")
        await user.should_see("test_nothing", retries=50)

        _outside(ws, "seq", "theirs")
        with _here(user.client):
            shown[-1].focused()
        await user.should_see("sequences/seq.yaml changed outside and was read again")

        _outside(ws, "seq", "again")
        with _here(user.client):  # before an edit
            shown[-1].apply(lambda editing: editing.set(None, "description", "mine"))
        await user.should_see("changed outside and was read again. ")
        assert ws.content("sequence", "seq")["description"] == "mine"

        _outside(ws, "seq", "once more")
        with _here(user.client):
            shown[-1].focused()
        await user.should_see("changed on disk. Your unsaved changes are kept.")
        assert ws.content("sequence", "seq")["description"] == "mine"
        user.find("Read it again").click()
        await user.should_see("Read sequences/seq.yaml again?")
        user.find("Drop its changes").click()
        await user.open("/sequences/seq/edit")
        await user.should_see("test_nothing", retries=50)
        await user.should_not_see("changed on disk")
        assert ws.content("sequence", "seq")["description"] == "once more"
