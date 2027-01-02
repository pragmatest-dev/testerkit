"""The git branch in the header, unsaved changes that meet another branch, and lists that follow
the files. The projects are temporary and hold no run history, so no daemon starts."""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit import ui as testerkit_ui
from testerkit.editing import SetValue, Workspace
from testerkit.execution import _git
from testerkit.ui.editor import page as editor_page
from testerkit.ui.editor import session
from testerkit.ui.editor.dialogs import FileDiff
from testerkit.ui.shared import branch, live_files
from testerkit.ui.shared.components import page_layout


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "testerkit.yaml").write_text("name: t\n")
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations/one.yaml").write_text("id: one\nname: One\n")
    monkeypatch.setattr(live_files, "served_project_root", lambda: tmp_path)
    return tmp_path


@pytest.fixture
def git(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """In place of git: ``git.on`` is what is checked out, ``None`` when git gives no answer."""
    answer = SimpleNamespace(on="main")
    monkeypatch.setattr(branch, "checked_out", lambda: answer.on)
    monkeypatch.setattr(branch.BranchLabel, "_last", None)
    return answer


@pytest.mark.parametrize(
    ("answers", "said"),
    [
        ([(0, "main\n")], "main"),
        ([(1, ""), (0, "1a2b3c4\n")], "commit 1a2b3c4"),  # no branch is checked out
        ([(128, ""), (128, "")], None),  # no repository
    ],
)
def test_what_is_checked_out(
    monkeypatch: pytest.MonkeyPatch, answers: list[tuple[int, str]], said: str | None
) -> None:
    left = iter(answers)

    def run(*args: str, **_kw: Any) -> subprocess.CompletedProcess[str]:
        code, text = next(left)
        return subprocess.CompletedProcess(args, code, text, "")

    monkeypatch.setattr(_git, "_run_git", run)
    assert _git.get_git_checkout(Path()) == said


async def test_unsaved_changes_remember_the_branch_the_page_showed(git: SimpleNamespace) -> None:
    told: list[str | None] = []
    async with user_simulation(root=lambda: None) as user:

        @ui.page("/branch")
        def page() -> None:
            label = branch.BranchLabel()
            label.on_change.append(lambda: told.append(label.now))

        client = await user.open("/branch")
        with client:
            label = branch.label()
            assert label is not None

            def amber() -> bool:
                return "testerkit-branch-moved" in label.element.classes

            git.on = None
            await label.look()
            assert not label.element.visible  # a project without git
            session.mark_unsaved(True)  # started before the branch is known
            git.on = "main"
            await label.look()
            assert label.element.visible and told == ["main"] and not amber()
            git.on = "new-bench"
            await label.look()
            assert label.moved() == ("main", "new-bench") and amber()
            session.mark_unsaved(False)  # saved, or taken back
            assert label.moved() is None and not amber()

            git.on = "other"
            session.mark_unsaved(True)  # the page still shows new-bench
            assert label.moved() is None and not amber()
            await label.look()
            session.mark_unsaved(True)  # a further change does not move the start
            assert label.moved() == ("new-bench", "other") and amber()
            git.on = None  # no answer once: nothing is forgotten
            await label.look()
            assert label.moved() == ("new-bench", "other") and amber()
            git.on = "new-bench"
            await label.look()
            assert label.moved() is None and not amber()


async def test_a_page_that_was_left_raises_nothing(
    git: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with user_simulation(root=lambda: None) as user:
        ui.page("/left")(lambda: branch.BranchLabel())
        client = await user.open("/left")
        with client:
            label = branch.label()
            assert label is not None
            monkeypatch.setattr(client, "tab_id", None)  # as NiceGUI leaves it for a while
            monkeypatch.setattr(type(client), "has_socket_connection", False)
            await label.look()
            session.mark_unsaved(False)


def _editor(ws: Workspace, root: Path) -> editor_page.EditorPage:
    editor = editor_page.EditorPage("one", root, "", "")
    editor.ws, editor.opened = ws, True
    frame = SimpleNamespace(element=ui.element(), moved=ui.element())
    editor.frame = frame  # type: ignore[assignment]
    return editor


async def test_the_editor_names_both_branches_and_asks_with_the_save(
    project: Path, git: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with user_simulation(root=lambda: None) as user:
        ui.page("/save")(lambda: branch.BranchLabel())
        client = await user.open("/save")
        with client:
            label = branch.label()
            assert label is not None
            await label.look()
            ws = session.workspace(project)
            ws.open("station", "one")
            ws.change("n", [SetValue(kind="station", id="one", path=("name",), value="Mine")])
            session.mark_unsaved(True)
            editor = _editor(ws, project)
            monkeypatch.setattr(editor, "file_notes", lambda: [])
            files = [FileDiff(path="stations/one.yaml", diff="")]
            monkeypatch.setattr(editor, "_diffs", lambda: files)
            label.on_change.append(editor.focused)

            git.on = "new-bench"  # the save window was opened on main, and is still open
            await editor._write(files, None)
        await user.should_see(
            "The branch changed from main to new-bench. Your unsaved changes are kept."
        )
        await user.should_see("You started this on main. You are now on new-bench. Save it there?")
        await user.should_see("Save on new-bench")
        assert "Mine" not in (project / "stations/one.yaml").read_text()


def test_every_list_of_files_follows_them() -> None:
    pages = Path(testerkit_ui.__file__).parent / "pages"
    for name in "stations parts fixtures instruments tests sequences profiles".split():
        tree = ast.parse((pages / name / "list.py").read_text(encoding="utf-8"))
        [page] = [
            n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == f"{name}_page"
        ]
        assert "follow_files" in {n.id for n in ast.walk(page) if isinstance(n, ast.Name)}, name


async def test_a_list_is_drawn_again_as_it_was_when_a_file_changes(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    looks: list[Any] = []
    drawn: list[str] = []
    state = {"asked": True, "search": "?filter=Configured", "scrolled": []}

    class Answer:
        """As NiceGUI's: it can be waited for, and left alone."""

        def __init__(self, *_args: Any, **_kw: Any) -> None:
            pass

        def __await__(self) -> Any:
            yield from ()
            return state

    def draw(filter: str = "All") -> None:
        drawn.append(filter)
        rows = [{"id": p.stem} for p in sorted((project / "stations").glob("*.yaml"))]
        if not rows:
            return  # as a list that says there are none
        with ui.tabs() as tabs:
            ui.tab("First")
            ui.tab("Second")
        tabs.set_value("First")
        table = ui.table(rows=rows, row_key="id", pagination={"page": 1, "rowsPerPage": 1})
        table.props('data-testid="t"')

    monkeypatch.setattr(live_files, "PageTimer", lambda _seconds, look: looks.append(look))
    async with user_simulation(root=lambda: None) as user:
        ui.page("/list")(lambda: live_files.follow_files(page_layout(), draw, filter="All"))
        client = await user.open("/list")
        monkeypatch.setattr(live_files.ui, "run_javascript", Answer)
        [look] = looks

        def only(kind: type) -> Any:
            [found] = [e for e in client.elements.values() if isinstance(e, kind)]
            return found

        with client:
            await look()
            assert drawn == ["All"]  # nothing changed
            (project / "stations/two.yaml").write_text("id: two\nname: Two\n")
            await look()
            await look()
            assert drawn == ["All"]  # a question is open
            state["asked"] = False
            only(ui.tabs).set_value("Second")
            only(ui.table).pagination = {
                "page": 2,
                "rowsPerPage": 1,
                "sortBy": "id",
                "descending": True,
            }
            await look()
            assert drawn == ["All", "Configured"]
            assert [r["id"] for r in only(ui.table).rows] == ["one", "two"]
            assert only(ui.table).pagination["page"] == 2
            assert only(ui.tabs).value == "Second"

            for file in ("one", "two"):
                (project / f"stations/{file}.yaml").unlink()
            await look()
            assert len(drawn) == 2  # the files may still be changing
            await look()
            assert len(drawn) == 3 and not any(
                isinstance(e, ui.table) for e in client.elements.values()
            )
            (project / "stations/one.yaml").write_text("id: one\nname: One\n")
            await look()
            await look()
            assert only(ui.tabs).value == "Second"  # as it was before the list was empty
            assert only(ui.table).pagination["descending"]
            assert only(ui.table).pagination["page"] == 1  # the second page is gone
