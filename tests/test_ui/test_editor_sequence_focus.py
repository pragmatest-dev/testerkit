"""After Delete and Duplicate the focus is sent to the row that is picked then."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nicegui import Client, ui
from nicegui.testing.user import User
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import editor
from tests.test_ui.test_editor_part_page import _fire
from tests.test_ui.test_editor_sequences import _project

_SEQ = """\
steps:
  - name: one
    test: tests/test_board.py::test_nothing
  - name: two
    test: tests/test_board.py::test_nothing
"""


def _click(user: User, said: str) -> None:
    """Click the newest button labelled, or saying, ``said``."""
    assert user.client is not None
    found = [
        e
        for e in user.client.elements.values()
        if e.tag in ("button", "q-btn")
        and (
            e.props.get("aria-label") == said
            or e.props.get("label") == said
            or any(isinstance(d, ui.label) and d.text == said for d in e.descendants())
        )
    ]
    assert found, f"no button says {said!r}"
    _fire(user, found[-1], "click")


async def test_delete_and_duplicate_focus_the_picked_row(tmp_path: Path, monkeypatch) -> None:
    ws = _project(tmp_path, {"sequences/seq.yaml": _SEQ})
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    shown: list[editor.SequenceEditorPage] = []
    built = editor.SequenceEditorPage.build

    def build(page: editor.SequenceEditorPage, files: list[str]) -> None:
        shown.append(page)
        built(page, files)

    monkeypatch.setattr(editor.SequenceEditorPage, "build", build)
    sent: list[str] = []
    run = Client.run_javascript

    def run_javascript(client: Client, code: str, **kwargs: Any) -> Any:
        sent.append(code)
        return run(client, code, **kwargs)

    monkeypatch.setattr(Client, "run_javascript", run_javascript)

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
            page.render()
        for button in ("Duplicate", "Delete"):  # of the ticked steps, then of the panel
            sent.clear()
            _click(user, button)
            assert any("tk-on" in code for code in sent), button


async def test_a_time_limit_is_a_field_of_the_sequence_and_of_a_call_step(
    tmp_path: Path, monkeypatch
) -> None:
    ws = _project(
        tmp_path,
        {
            "sequences/seq.yaml": (
                "timeout_seconds: 600\nsteps:\n  - {name: warm, sequence: other}\n"
            ),
            "sequences/other.yaml": "timeout_seconds: 90\n" + _SEQ,
        },
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)

    def root() -> None:
        ui.sub_pages({})

    async with user_simulation(root=root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|warm")
        await user.should_see("Timeout, s per pass", retries=50)
        # The call states none, so the called file's applies.
        await user.should_see("90 (from other)", retries=50)
        await user.open("/sequences/seq/edit?select=settings")
        await user.should_see("Timeout for the whole sequence, s", retries=50)
