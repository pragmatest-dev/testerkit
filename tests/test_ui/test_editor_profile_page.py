"""The page on a profile's tab, where the profile is changed."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User, user_simulation

from testerkit.editing import SetValue, Workspace
from testerkit.schema_export import FileType
from testerkit.ui.pages.profiles import detail
from testerkit.ui.pages.sequences import editor, readings
from tests.test_ui.test_editor_sequence_profile_layer import (
    _click_tab,
    _root,
    _texts,
    page,  # noqa: F401 - a fixture
)


def _fire(user: User, element: ui.element, event: str = "click") -> None:
    assert user.client is not None
    for listener in list(element._event_listeners.values()):
        if listener.type == event:
            user.client.handle_event({"id": element.id, "listener_id": listener.id, "args": {}})


def _open(user: User) -> None:
    ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)


def _inputs(user: User, label: str) -> list[ui.input]:
    assert user.client is not None
    return [
        e
        for e in user.client.elements.values()
        if isinstance(e, ui.input) and e.props.get("aria-label") == label
    ]


def _type(user: User, label: str, text: str) -> None:
    (field,) = _inputs(user, label)
    field.value = text  # what the browser sends while typing
    _fire(user, field, "keydown.enter")


def _press(user: User, label: str) -> None:
    for element in list(user.find(kind=ui.element).elements):
        names = (element.props.get("aria-label"), element.props.get("label"), *_texts(element))
        said = label in names
        if element.tag in ("button", "q-btn", "nicegui-button") and said:
            _fire(user, element)
            return
    raise AssertionError(f"no button {label}")


def _profile(ws: Workspace, id: str = "p") -> dict:
    return ws.content("profile", id)


_P = "sequence: seq\n"  # what the fixture writes first


async def test_a_new_profile_is_made_and_filled_on_the_page(page) -> None:  # noqa: F811
    ws = page("")
    async with user_simulation(root=_root) as user:
        _open(user)
        await user.open("/sequences/seq/edit")
        await user.should_see("Whole sequence", retries=50)
        _click_tab(user, "+ Profile")
        await user.should_see("New profile: new_profile")
        await user.should_see("Mock instruments")
        assert _profile(ws, "new_profile") == {"sequence": "seq", "test_phase": "development"}
        _type(user, "Description", "second line")
        assert _profile(ws, "new_profile")["description"] == "second line"
        _type(user, "Timeout for the whole sequence, s", "12")
        assert _profile(ws, "new_profile")["timeout_seconds"] == 12


async def test_a_step_is_changed_in_the_profile_and_taken_back(page) -> None:  # noqa: F811
    ws = page("")
    before = ws.text("sequence", "seq")
    async with user_simulation(root=_root) as user:
        _open(user)
        await user.open("/sequences/seq/edit?profile=p&select=s|rail")
        await user.should_see("Skip reason", retries=50)
        _type(user, "Description", "the rail")
        assert _profile(ws)["steps"] == {"rail": {"description": "the rail"}}
        _press(user, "description back to the sequence")
        assert ws.text("profile", "p") == _P
        assert ws.text("sequence", "seq") == before


async def test_mocks_in_a_phase_that_allows_them_give_no_note(page) -> None:  # noqa: F811
    ws = page(
        "test_phase: production\nmock_instruments: true\nuse_auto_answers: true\n",
        **{"testerkit.yaml": "name: demo\nphases:\n  production: {}\n"},
    )
    async with user_simulation(root=_root) as user:
        _open(user)
        await user.open("/sequences/seq/edit?profile=p&select=settings")
        await user.should_see("does not run with mock instruments, auto answers", retries=50)
        assert _profile(ws)["mock_instruments"] is True
        _press(user, "phase back to the sequence")
        await user.should_not_see("does not run with mock instruments")
        assert "test_phase" not in _profile(ws)


async def test_the_phase_list_offers_the_phases_of_saved_runs(
    page,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page("test_phase: production\n")
    monkeypatch.setattr(readings, "past_phases", lambda: ["burn_in"])
    async with user_simulation(root=_root) as user:
        _open(user)
        await user.open("/sequences/seq/edit?profile=p&select=settings")

        def offered() -> list[str]:
            assert user.client is not None
            return [
                option
                for e in user.client.elements.values()
                if isinstance(e, ui.select) and e.props.get("aria-label") == "Phase"
                for option in e.options
            ]

        for _ in range(250):
            if "burn_in" in offered():
                break
            await asyncio.sleep(0.02)
        assert {"development", "production", "burn_in"} <= set(offered())


async def test_the_default_profile_says_why_it_is_not_deleted(page) -> None:  # noqa: F811
    ws = page("", **{"testerkit.yaml": "name: demo\ndefault_profile: p\n"})
    async with user_simulation(root=_root) as user:
        _open(user)
        await user.open("/sequences/seq/edit?profile=p&select=settings")
        await user.should_see("Delete profile", retries=50)
        _press(user, "Delete profile")
        await user.should_see("as default_profile")
        assert not ws.changed()


async def test_a_skipped_step_runs_in_the_profile(page) -> None:  # noqa: F811
    skipped = (
        "steps:\n  - name: rail\n    test: tests/test_board.py::test_rail\n    skip: not yet\n"
    )
    ws = page("", **{"sequences/seq.yaml": skipped})
    async with user_simulation(root=_root) as user:
        _open(user)
        await user.open("/sequences/seq/edit?profile=p&select=s|rail")
        await user.should_see("Run it in this profile", retries=50)
        _press(user, "Run it in this profile")
        assert _profile(ws)["steps"]["rail"]["skip"] is False


async def test_read_it_again_with_the_profile_and_the_sequence_changed_on_disk(
    page,  # noqa: F811
    tmp_path: Path,
) -> None:
    ws = page("")
    shown: list[editor.SequenceEditorPage] = []

    async def held(sequence_id: str, profile: str = "") -> None:
        shown.append(editor.SequenceEditorPage(sequence_id, tmp_path, "", "", profile))
        await editor.open_page(shown[-1], created=False)

    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(held)
        await user.open("/sequences/seq/edit?profile=p")
        await user.should_see("What p changes", retries=50)
        files: tuple[tuple[FileType, str], ...] = (("profile", "p"), ("sequence", "seq"))
        for kind, id in files:  # unsaved here
            ws.change("mine", [SetValue(kind=kind, id=id, path=("description",), value="mine")])
        for kind, id in files:
            path = tmp_path / f"{kind}s/{id}.yaml"
            path.write_text(path.read_text() + "description: theirs\n", encoding="utf-8")
        assert user.client is not None
        with user.client:
            shown[-1].focused()
        await user.should_see("changed on disk. Your unsaved changes are kept.")
        for _ in files:
            _press(user, "Read it again")
            await user.should_see("again?")
            _press(user, "Drop its changes")
            await user.should_see("Add to the sequence", retries=50)  # the page loads again
        assert _profile(ws)["description"] == "theirs"
        assert ws.content("sequence", "seq")["description"] == "theirs"
        assert not ws.changed()


async def test_edit_on_a_profile_leads_to_its_tab_of_the_sequence(page) -> None:  # noqa: F811
    page("")
    async with user_simulation(root=_root) as user:
        ui.page("/profiles/{name}")(detail.profile_detail_page)
        ui.page("/profiles/{name}/edit")(detail.profile_edit_page)
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/profiles/p")
        await user.should_see("Edit", retries=50)
        await user.open("/profiles/p/edit")
        await user.should_see("What p changes", retries=100)


async def test_the_arrow_in_the_heading_takes_back_all_of_it(page) -> None:  # noqa: F811
    ws = page("on_fail: stop\nsteps:\n  rail: {description: x}\n")
    async with user_simulation(root=_root) as user:
        _open(user)
        await user.open("/sequences/seq/edit?profile=p")
        await user.should_see("What p changes", retries=50)
        _press(user, "All changes of p back to the sequence")
        assert _profile(ws) == {"sequence": "seq"}


async def test_the_arrow_of_a_param_stands_on_the_line_of_its_name(page) -> None:  # noqa: F811
    page("steps:\n  rail: {params: {load: 3}}\n")
    async with user_simulation(root=_root) as user:
        _open(user)
        await user.open("/sequences/seq/edit?profile=p&select=s|rail")
        await user.should_see("load", retries=50)
        (arrow,) = [
            e
            for e in user.find(kind=ui.element).elements
            if e.props.get("aria-label") == "load back to the sequence"
        ]
        above = []
        element: ui.element | None = arrow
        while element is not None:
            above += element.classes
            element = element.parent_slot.parent if element.parent_slot else None
        assert "tk-argname" in above
