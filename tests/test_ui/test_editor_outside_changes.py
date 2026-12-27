"""A file changed outside the editor: read again where nothing here is unsaved, and said
where something is.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import Client, ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.editing import SetValue, Workspace
from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import editor
from testerkit.ui.pages.sequences import editor_data as data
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


_STEPS = """\
steps:
  - name: rail
    test: tests/test_board.py::test_nothing
    limits: {v: {low: 1, high: 2, unit: V}}
  - name: other
    test: tests/test_board.py::test_nothing
"""
_PROFILE = """\
sequence: seq
steps:
  rail:
    limits: {v: {low: 1.2, high: 1.8, unit: V}}
"""


@pytest.mark.parametrize(
    ("change", "also"),
    [
        (lambda editing: editing.delete(["rail"]), ["profiles/dev.yaml"]),
        (lambda editing: editing.rename("rail", "rail2"), ["profiles/dev.yaml"]),
        (lambda editing: editing.duplicate(["rail"]), []),  # a copy has no profile entry
    ],
    ids=["delete", "rename", "duplicate"],
)
def test_reading_again_takes_back_the_whole_of_a_change(tmp_path: Path, change, also) -> None:
    files = {"sequences/seq.yaml": _STEPS, "profiles/dev.yaml": _PROFILE}
    ws = _project(tmp_path, {**files, "testerkit.yaml": "name: t\ndefault_profile: dev\n"})
    sequence = data.Sequence(ws, "seq", data.Project(ws), unwritten=data.Unwritten())
    change(data.Editor(sequence))
    (tmp_path / "sequences/seq.yaml").write_text(_STEPS + "# theirs\n")

    assert ws.dropped_with(tmp_path / "sequences/seq.yaml") == [tmp_path / name for name in also]
    ws.drop(tmp_path / "sequences/seq.yaml")

    assert not ws.changed() and not ws.can_undo
    assert ws.text("profile", "dev") == _PROFILE


def _describe(ws: Workspace, label: str, *ids: str) -> None:
    edits = [SetValue(kind="sequence", id=i, path=("description",), value=label) for i in ids]
    ws.change(label, edits)


def test_changes_that_share_files_go_together_and_the_others_stay(tmp_path: Path) -> None:
    names = ("one", "two", "three", "four")
    ws = _project(tmp_path, {f"sequences/{n}.yaml": _SEQ for n in names})
    _describe(ws, "first", "one", "two")
    _describe(ws, "second", "two", "three")
    _describe(ws, "apart", "four")
    ws.new("sequence", "made", {"steps": []})

    ws.drop(tmp_path / "sequences/one.yaml")

    assert [f.id for f in ws.changed()] == ["four", "made"]
    assert ws.undo() == "New sequence made" and ws.undo() == "apart" and not ws.can_undo


def test_what_a_save_wrote_does_not_take_another_file_along(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _SEQ, "sequences/two.yaml": _SEQ})
    _describe(ws, "both", "seq", "two")
    ws.save()
    _describe(ws, "mine", "seq")
    _describe(ws, "kept", "two")
    ws.drop(tmp_path / "sequences/seq.yaml")
    assert ws.content("sequence", "two")["description"] == "kept"

    ws.undo()  # the description of two
    _describe(ws, "both again", "seq", "two")
    ws.save()
    ws.undo()  # taken back after the save: unsaved again, in both files
    assert ws.dropped_with(tmp_path / "sequences/seq.yaml") == [tmp_path / "sequences/two.yaml"]
    ws.drop(tmp_path / "sequences/seq.yaml")
    assert not ws.changed()


def test_a_new_file_that_somebody_else_made_is_dropped(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"sequences/two.yaml": _SEQ})
    ws.new("sequence", "seq", {"steps": []})
    _describe(ws, "kept", "two")
    (tmp_path / "sequences/seq.yaml").write_text(_SEQ)
    ws.drop(tmp_path / "sequences/seq.yaml")
    assert [f.id for f in ws.changed()] == ["two"]
    assert ws.content("sequence", "seq")["steps"]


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


async def test_a_file_changed_on_disk_refuses_the_first_save(tmp_path: Path, monkeypatch) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _SEQ})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)

    def root() -> None:
        ui.sub_pages({})

    async with user_simulation(root=root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit")
        await user.should_see("test_nothing", retries=50)
        _set(ws, "seq", "mine")
        _outside(ws, "seq", "theirs")
        user.find("Save").click()
        await user.should_see("Saving is refused")
        await user.should_not_see("1 file changed")
    assert (tmp_path / "sequences/seq.yaml").read_text().endswith("theirs\n")


async def test_the_note_of_a_file_read_again_on_opening_has_no_undo(
    tmp_path: Path, monkeypatch
) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _SEQ, "sequences/two.yaml": _SEQ})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    _set(ws, "seq", "mine")  # unsaved in another file
    ws.open("sequence", "two")
    _outside(ws, "two", "theirs")

    def root() -> None:
        ui.sub_pages({})

    async with user_simulation(root=root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/two/edit")
        await user.should_see("sequences/two.yaml changed outside and was read again", retries=50)
        await user.should_not_see("Undo")
