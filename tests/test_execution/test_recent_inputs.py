"""Recent inputs (L8-5): the last values typed for a prompted input are offered next time.

They live in ``.testerkit/local.yaml`` (tool state, not a definition), at most three per
input, newest first, read only when a prompt is shown and written only after an operator
answers. A serial is never remembered.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import testerkit.prompts.core as prompts_core
from testerkit.api.dialogs import manager as dialog_manager
from testerkit.api.dialogs.manager import DialogManager
from testerkit.api.dialogs.models import DialogResponse, InputDialog
from testerkit.execution._git import is_git_clean
from testerkit.execution.profiles import resolve_required_inputs
from testerkit.init import init_project
from testerkit.models.local_state import RECENT_LIMIT, LocalState
from testerkit.models.names_and_units import reset_project_root, set_project_root
from testerkit.models.project import ProjectConfig
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import ask, set_prompt_handler
from testerkit.prompts.core import current_suggestions
from testerkit.store import load_local_state, save_local_state

_ID = "00000000-0000-0000-0000-000000000001"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A project root the prompts find through the run's project-root context."""
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
    token = set_project_root(tmp_path)
    yield tmp_path
    set_prompt_handler(None)
    reset_project_root(token)


def _answering(value: str, seen: list[list[str]] | None = None):
    def handler(_config: PromptConfig) -> str:
        if seen is not None:
            seen.append(current_suggestions())
        return value

    set_prompt_handler(handler)


class TestLocalState:
    def test_newest_first_without_duplicates_and_capped(self) -> None:
        state = LocalState()
        for lot in ("A", "B", "C", "A", "D"):
            state.remember("lot", lot)
        assert state.recent["lot"] == ["D", "A", "C"]
        assert RECENT_LIMIT == 3

    def test_no_data_dir_or_other_keys(self) -> None:
        with pytest.raises(ValidationError):
            LocalState.model_validate({"data_dir": "/x"})

    def test_blank_values_are_not_remembered(self) -> None:
        state = LocalState()
        state.remember("lot", "  ")
        assert state.recent == {}


class TestStore:
    def test_missing_file_is_empty(self, tmp_path: Path) -> None:
        assert load_local_state(tmp_path) == LocalState()

    def test_round_trips_under_dot_testerkit(self, tmp_path: Path) -> None:
        state = LocalState()
        state.remember("lot", "L1")
        save_local_state(tmp_path, state)
        assert (tmp_path / ".testerkit" / "local.yaml").is_file()
        assert load_local_state(tmp_path).recent == {"lot": ["L1"]}


class TestAsk:
    def test_the_handler_is_offered_recents_and_the_answer_is_remembered(
        self, project: Path
    ) -> None:
        state = LocalState()
        state.remember("lot", "L1")
        state.remember("lot", "L2")
        save_local_state(project, state)
        seen: list[list[str]] = []
        _answering("L3", seen)
        assert ask(PromptConfig(message="Lot", prompt_type="text"), field="lot") == "L3"
        assert seen == [["L2", "L1"]]
        assert load_local_state(project).recent["lot"] == ["L3", "L2", "L1"]

    def test_a_choice_prompt_lists_recent_values_first(self, project: Path) -> None:
        state = LocalState()
        state.remember("part_number", "PN-3")
        state.remember("part_number", "PN-2")
        save_local_state(project, state)
        offered: list[list[str]] = []

        def handler(config: PromptConfig) -> str:
            offered.append(list(config.choices or []))
            return (config.choices or [""])[0]

        set_prompt_handler(handler)
        prompt = PromptConfig(
            message="Part", prompt_type="choice", choices=["PN-1", "PN-2", "PN-3", "PN-4"]
        )
        assert ask(prompt, field="part_number") == "PN-2"
        assert offered == [["PN-2", "PN-3", "PN-1", "PN-4"]]
        assert load_local_state(project).recent["part_number"] == ["PN-2", "PN-3"]

    def test_the_operator_always_picks_an_empty_answer_takes_no_recent(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        state = LocalState()
        state.remember("lot", "L1")
        save_local_state(project, state)
        monkeypatch.setattr(prompts_core.sys.stdin, "isatty", lambda: True)
        monkeypatch.setattr("builtins.input", lambda _prompt="": "")
        assert ask(PromptConfig(message="Lot", prompt_type="text"), field="lot") == ""

    def test_a_prompt_that_is_not_shown_never_opens_the_state_file(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def spy(*_a: Any, **_k: Any) -> LocalState:
            raise AssertionError("the state file is read only when a prompt is shown")

        monkeypatch.setattr(prompts_core, "load_local_state", spy)
        monkeypatch.setenv("TESTERKIT_AUTO_CONFIRM", "1")
        ask(PromptConfig(message="Lot", prompt_type="text"), "L9", field="lot")  # auto-confirm
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM")
        monkeypatch.setattr(prompts_core.sys.stdin, "isatty", lambda: False)
        with pytest.raises(prompts_core.PromptUnavailableError):  # headless
            ask(PromptConfig(message="Lot", prompt_type="text"), field="lot")

    @pytest.mark.parametrize(
        "field", ["serial_number", "uut_serial", "fixture_serial", "board_serial", "Serial_No"]
    )
    def test_a_serial_is_never_offered_or_written(self, project: Path, field: str) -> None:
        seen: list[list[str]] = []
        _answering("SN-1", seen)
        ask(PromptConfig(message="Serial", prompt_type="text"), field=field)
        assert seen == [[]]
        assert not (project / ".testerkit").exists()

    def test_a_prompt_without_a_field_is_untouched(self, project: Path) -> None:
        _answering("x")
        ask(PromptConfig(message="Anything", prompt_type="text"))
        assert not (project / ".testerkit").exists()

    def test_a_stand_in_answer_is_not_remembered(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("TESTERKIT_AUTO_CONFIRM", "1")
        answer = ask(PromptConfig(message="Lot", prompt_type="text"), "L9", field="lot")
        assert answer == "L9"
        assert not (project / ".testerkit").exists()

    def test_no_project_means_no_recents_and_no_failure(self, monkeypatch: pytest.MonkeyPatch):
        token = set_project_root(None)
        try:
            _answering("L1")
            assert ask(PromptConfig(message="Lot", prompt_type="text"), field="lot") == "L1"
        finally:
            set_prompt_handler(None)
            reset_project_root(token)

    def test_an_unwritable_state_file_never_breaks_the_run(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(*_a: Any, **_k: Any) -> None:
            raise PermissionError("read-only checkout")

        monkeypatch.setattr(prompts_core, "save_local_state", boom)
        _answering("L1")
        assert ask(PromptConfig(message="Lot", prompt_type="text"), field="lot") == "L1"

    def test_a_corrupt_state_file_is_ignored(self, project: Path) -> None:
        (project / ".testerkit").mkdir()
        (project / ".testerkit" / "local.yaml").write_text("data_dir: /x\n")
        seen: list[list[str]] = []
        _answering("L1", seen)
        assert ask(PromptConfig(message="Lot", prompt_type="text"), field="lot") == "L1"
        assert seen == [[]]


class TestRequiredInputs:
    class _Config:
        def getoption(self, name: str, default: Any = None) -> Any:
            return default

    def _project(self) -> ProjectConfig:
        return ProjectConfig.model_validate(
            {
                "name": "demo",
                "required_inputs": {"lot": {"message": "Lot", "prompt_type": "text"}},
            }
        )

    def test_the_prompt_is_asked_for_its_input_name(self) -> None:
        asked: list[str] = []

        def asker(_prompt: PromptConfig, *, field: str) -> str:
            asked.append(field)
            return "L1"

        values = resolve_required_inputs(self._project(), self._Config(), asker=asker)
        assert values == {"lot": "L1"}
        assert asked == ["lot"]

    def test_a_flag_never_opens_the_state_file(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def spy(*_a: Any, **_k: Any) -> LocalState:
            raise AssertionError("the state file is read only when a prompt is shown")

        monkeypatch.setattr(prompts_core, "load_local_state", spy)

        class Flagged(self._Config):
            def getoption(self, name: str, default: Any = None) -> Any:
                return "L7" if name == "--lot" else default

        assert resolve_required_inputs(self._project(), Flagged()) == {"lot": "L7"}


class TestDialog:
    def test_an_input_dialog_carries_the_suggestions(self) -> None:
        dialog = InputDialog(title="t", message="m", suggestions=["L2", "L1"])
        assert dialog.suggestions == ["L2", "L1"]
        assert InputDialog(title="t", message="m").suggestions == []

    def test_the_manager_builds_the_dialog_with_them(self) -> None:
        manager = DialogManager()
        shown: list[InputDialog] = []

        async def show(dialog: InputDialog) -> DialogResponse:
            shown.append(dialog)
            return DialogResponse(dialog_id=dialog.id, value="x")

        manager.show = show  # type: ignore[method-assign]
        import asyncio

        asyncio.run(manager.input("Lot", suggestions=["L2"]))
        assert shown[0].suggestions == ["L2"]

    def test_the_bridge_passes_the_recents_to_the_dialog(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        state = LocalState()
        state.remember("lot", "L1")
        save_local_state(project, state)
        seen: list[dict[str, Any]] = []

        class Fake:
            async def input(self, message: str, title: str, **kwargs: Any) -> DialogResponse:
                seen.append(kwargs)
                return DialogResponse(dialog_id=_ID, value="L2")  # type: ignore[arg-type]

        monkeypatch.setattr(dialog_manager, "get_dialog_manager", lambda _url=None: Fake())
        set_prompt_handler(lambda config: dialog_manager._dispatch_prompt(config, None))
        assert ask(PromptConfig(message="Lot", prompt_type="text"), field="lot") == "L2"
        assert seen[0]["suggestions"] == ["L1"]
        assert load_local_state(project).recent["lot"] == ["L2", "L1"]


class TestInit:
    def test_the_scaffold_gitignores_the_state_folder(self, tmp_path: Path) -> None:
        init_project(tmp_path, git=False, tier="bench", name="proj")
        assert "\n.testerkit/\n" in (tmp_path / ".gitignore").read_text()


@pytest.mark.usefixtures("stop_scratch_project_daemons")
class TestStateFolderIgnoresItself:
    """An existing project has no ``.testerkit/`` line in its ``.gitignore``; the state folder
    must never be an untracked file, or every later production run is demoted."""

    def test_the_folder_ignores_itself_and_the_tree_stays_clean(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Under pre-commit GIT_DIR / GIT_INDEX_FILE point at the repo being committed.
        for name in [k for k in os.environ if k.startswith("GIT_")]:
            monkeypatch.delenv(name)
        env = dict(os.environ)

        def git(*args: str) -> str:
            return subprocess.run(
                ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
                cwd=tmp_path,
                env=env,
                check=True,
                capture_output=True,
                text=True,
            ).stdout

        git("init", "-q")
        (tmp_path / "testerkit.yaml").write_text("name: demo\n")
        git("add", ".")
        git("commit", "-qm", "project")
        assert is_git_clean(tmp_path)

        state = LocalState()
        state.remember("lot", "L1")
        save_local_state(tmp_path, state)

        assert (tmp_path / ".testerkit" / ".gitignore").read_text() == "*\n"
        assert git("status", "--porcelain") == ""
        assert is_git_clean(tmp_path)
