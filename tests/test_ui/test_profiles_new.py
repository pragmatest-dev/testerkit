"""`New` on the Profiles page: which sequence, then the profile on that sequence's page."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User, user_simulation

from testerkit.editing import Workspace
from testerkit.ui.editor import session
from testerkit.ui.pages.profiles import list as profiles
from testerkit.ui.pages.sequences import editor
from tests.test_ui.test_editor_profile_page import _fire, _inputs
from tests.test_ui.test_editor_sequence_profile_layer import _project, _root

SEQUENCE = "steps:\n  - name: ask\n    prompt: Fit the board.\n"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    held: list[Workspace] = []

    def make(*sequences: str) -> list[Workspace]:
        _project(tmp_path, {f"sequences/{name}.yaml": SEQUENCE for name in sequences})
        monkeypatch.chdir(tmp_path)
        # one browser tab keeps its changes across pages; the simulation gives each a new one
        held.append(Workspace(tmp_path))
        monkeypatch.setattr(session, "workspace", lambda root: held[0])
        return held

    return make


async def _open(user: User) -> None:
    ui.page("/profiles")(profiles.profiles_page)
    ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
    await user.open("/profiles")


def _new(user: User) -> ui.button:
    (found,) = [b for b in user.find(kind=ui.button).elements if b.text == "New"]
    return found


def _picker(user: User) -> tuple[ui.select, ui.button]:
    (select,) = user.find(kind=ui.select).elements
    (create,) = [b for b in user.find(kind=ui.button).elements if b.text == "Create"]
    return select, create


async def test_new_asks_for_the_sequence_and_opens_the_profile(project, tmp_path: Path) -> None:
    held = project("board", "burn_in")
    async with user_simulation(root=_root) as user:
        await _open(user)
        _fire(user, _new(user))
        select, create = _picker(user)
        assert (list(select.options), select.value, create.enabled) == (
            ["board", "burn_in"],
            None,
            False,
        )
        select.value = "burn_in"
        assert create.enabled
        _fire(user, create)
        await user.should_see("New profile: new_profile")
        assert held[0].content("profile", "new_profile") == {
            "sequence": "burn_in",
            "test_phase": "development",
        }
        (name,) = _inputs(user, "Name")
        assert name.value == "new_profile"
        assert not (tmp_path / "profiles/new_profile.yaml").exists()


async def test_with_one_sequence_it_is_chosen(project) -> None:
    project("board")
    async with user_simulation(root=_root) as user:
        await _open(user)
        _fire(user, _new(user))
        select, create = _picker(user)
        assert (select.value, create.enabled) == ("board", True)


async def test_without_a_sequence_new_says_why(project) -> None:
    project()
    async with user_simulation(root=_root) as user:
        await _open(user)
        assert not _new(user).enabled
        await user.should_see("A profile changes a sequence, and the project has none.")
        await user.should_see("Make one on the Sequences page.")
