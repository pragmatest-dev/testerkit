"""Recent inputs (L8-5): the last values typed for a prompted input are offered next time.

They live in ``.testerkit/local.yaml`` (tool state, not a definition), at most three per
input, newest first, read only when a prompt is shown and written only after an operator
answers. A serial is never remembered.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from subprocess import TimeoutExpired
from typing import Any

import pytest
from pydantic import ValidationError

import testerkit.prompts.core as prompts_core
from testerkit.execution import _git as git_module
from testerkit.execution._git import (
    commit_problems,
    file_source_kinds,
    get_git_commit,
    is_git_clean,
)
from testerkit.execution.profiles import resolve_required_inputs
from testerkit.init import init_project
from testerkit.models.local_state import RECENT_LIMIT, LocalState
from testerkit.models.names_and_units import reset_project_root, set_project_root
from testerkit.models.project import ProjectConfig
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import ask, set_prompt_handler
from testerkit.prompts.core import current_suggestions
from testerkit.store import load_local_state, save_local_state
from tests.test_execution.test_run_config import saved_run
from tests.test_execution.test_sequence_run import INI

_ID = "00000000-0000-0000-0000-000000000001"

pytest_plugins = ["pytester"]


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A project root the prompts find through the run's project-root context."""
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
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

    @pytest.mark.usefixtures("prompts_may_wait")
    def test_the_operator_always_picks_an_empty_answer_takes_no_recent(
        self, project: Path, monkeypatch: pytest.MonkeyPatch, terminal: Any
    ) -> None:
        state = LocalState()
        state.remember("lot", "L1")
        save_local_state(project, state)
        monkeypatch.setattr(prompts_core, "relay_target", lambda _scope: None)  # terminal only
        terminal.type("\n")
        assert ask(PromptConfig(message="Lot", prompt_type="text"), field="lot") == ""

    def test_a_prompt_that_is_not_shown_never_opens_the_state_file(
        self, project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def spy(*_a: Any, **_k: Any) -> LocalState:
            raise AssertionError("the state file is read only when a prompt is shown")

        monkeypatch.setattr(prompts_core, "load_local_state", spy)
        monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")
        ask(PromptConfig(message="Lot", prompt_type="text"), "L9", field="lot")  # auto-confirm
        monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS")
        monkeypatch.setattr(prompts_core.sys.stdin, "isatty", lambda: False)
        monkeypatch.setattr(prompts_core, "relay_target", lambda _scope: None)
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
        monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")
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
        assert values["lot"].value == "L1"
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

        assert resolve_required_inputs(self._project(), Flagged())["lot"].value == "L7"


class TestInit:
    def test_the_scaffold_gitignores_the_state_folder(self, tmp_path: Path) -> None:
        init_project(tmp_path, git=False, tier="bench", name="proj")
        assert "\n.testerkit/\n" in (tmp_path / ".gitignore").read_text()


def _git(cwd: Path, *args: str) -> str:
    # Under pre-commit GIT_DIR / GIT_INDEX_FILE point at the repo being committed.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


@pytest.fixture(scope="module")
def committed_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A project in a git repo with its files committed, made once for the module."""
    path = tmp_path_factory.mktemp("committed_project")
    _git(path, "init", "-q")
    (path / "testerkit.yaml").write_text("name: demo\n")
    (path / "stations").mkdir()
    (path / "stations" / "a.yaml").write_text("name: a\n")
    (path / "stations" / "b.yaml").write_text("name: b\n")
    (path / "p.yaml").write_text("id: p\n")
    _git(path, "add", ".")
    _git(path, "commit", "-qm", "project")
    return path


def test_a_config_file_is_committed_modified_or_untracked_in_its_project_dir(
    committed_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Under pre-commit GIT_DIR / GIT_INDEX_FILE point at the repo being committed.
    for name in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(name)
    committed = committed_project / "stations" / "a.yaml"
    edited = committed_project / "stations" / "b.yaml"
    alone = committed_project / "p.yaml"
    untracked = committed_project / "stations" / "c.yaml"
    # Read through the file's own folder, not the process's cwd.
    elsewhere = committed_project.parent / "not-a-repo-cwd"
    elsewhere.mkdir(exist_ok=True)
    with monkeypatch.context() as m:
        m.chdir(elsewhere)
        assert file_source_kinds([alone]) == {alone: "committed"}
    assert commit_problems(committed_project, [committed, alone]) == []
    try:
        edited.write_text("name: changed\n")
        untracked.write_text("id: c\n")
        kinds = file_source_kinds([committed, edited, untracked])
        assert kinds == {committed: "committed", edited: "modified", untracked: "modified"}
        # What makes the run's code "not committed": a changed tracked file, a loaded
        # untracked one. An untracked file nothing loaded (an export, a note) does not.
        assert commit_problems(committed_project) == ["stations/b.yaml is changed"]
        assert commit_problems(committed_project, [untracked])[1:] == [
            "stations/c.yaml is not tracked by git"
        ]
        assert (get_git_commit(committed_project) or "").endswith("-dirty")
    finally:
        edited.write_text("name: b\n")
        untracked.unlink(missing_ok=True)


def test_a_file_in_a_submodule_is_compared_with_the_submodules_commit(
    committed_project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(name)
    # The layout `git submodule add` makes, copied from one repository: it starts no git here.
    project = shutil.copytree(committed_project, tmp_path / "project")
    shutil.copytree(committed_project, project / "shared", ignore=shutil.ignore_patterns(".git"))
    shutil.copytree(committed_project / ".git", project / ".git" / "modules" / "shared")
    (project / "shared" / ".git").write_text("gitdir: ../.git/modules/shared\n")
    committed = project / "shared" / "stations" / "a.yaml"
    edited = project / "shared" / "stations" / "b.yaml"
    untracked = project / "shared" / "stations" / "c.yaml"

    edited.write_text("name: changed\n")
    untracked.write_text("id: c\n")

    kinds = file_source_kinds([committed, edited, untracked])
    assert kinds == {committed: "committed", edited: "modified", untracked: "modified"}


def test_a_hidden_change_and_a_link_out_of_the_repository_are_not_committed(
    committed_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(name)
    outside = committed_project.parent / "outside.py"
    outside.write_text("LIMIT = 99\n")
    link = committed_project / "linked.py"
    link.symlink_to(outside)
    try:
        assert commit_problems(committed_project, [link]) == [
            "linked.py is a link to a file outside the repository"
        ]
    finally:
        link.unlink()

    real = git_module._run_git
    # What `git ls-files -v` prints after `update-index --skip-worktree` / `--assume-unchanged`.
    for tag in ("S", "h"):

        def marked(*args: str, cwd: Path | str | None = None, tag: str = tag):
            done = real(*args, cwd=cwd)
            done.stdout = done.stdout.replace("H stations/b.yaml", f"{tag} stations/b.yaml")
            return done

        monkeypatch.setattr(git_module, "_run_git", marked)
        assert commit_problems(committed_project) == [
            "stations/b.yaml is marked for git to ignore its changes"
        ]

    def slow(*args: str, **kwargs: object) -> None:
        raise TimeoutExpired("git", 5)

    monkeypatch.setattr(git_module, "_run_git", slow)
    assert commit_problems(committed_project) == ["git did not answer within 5 s (timed out)"]


def test_git_variables_of_the_caller_do_not_reach_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_DIR", "/another/repository/.git")
    monkeypatch.setenv("GIT_INDEX_FILE", "/another/index")
    seen: dict[str, str] = {}
    monkeypatch.setattr(git_module.subprocess, "run", lambda *a, **k: seen.update(k["env"]))
    git_module._run_git("status")
    assert "PATH" in seen and not [name for name in seen if name.startswith("GIT_")]


@pytest.mark.usefixtures("stop_scratch_project_daemons")
class TestStateFolderIgnoresItself:
    """An existing project has no ``.testerkit/`` line in its ``.gitignore``; the state folder
    must never be an untracked file, or every later production run is demoted."""

    def test_the_folder_ignores_itself_and_the_tree_stays_clean(
        self, committed_project: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        tmp_path = committed_project
        for name in [k for k in os.environ if k.startswith("GIT_")]:
            monkeypatch.delenv(name)
        assert is_git_clean(tmp_path)

        state = LocalState()
        state.remember("lot", "L1")
        save_local_state(tmp_path, state)

        assert (tmp_path / ".testerkit" / ".gitignore").read_text() == "*\n"
        assert is_git_clean(tmp_path)

        # Asking git must not write to the user's repository: ``git status`` saves its cache
        # under ``index.lock``, and a run killed there left the lock behind.
        os.utime(tmp_path / "p.yaml", (1, 1))  # git status would now save the new time
        index = tmp_path / ".git" / "index"
        before = index.read_bytes()
        assert is_git_clean(tmp_path)
        assert index.read_bytes() == before


def test_git_state_and_serial_numbers_do_not_change_the_hash(
    committed_project: Path, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.delenv("TESTERKIT_FIXTURE_SERIAL_NUMBER", raising=False)
    project = pytester.path
    shutil.copytree(
        committed_project, project, ignore=shutil.ignore_patterns(".git"), dirs_exist_ok=True
    )
    (project / "pytest.ini").write_text(INI)
    (project / "test_x.py").write_text("def test_ok(context):\n    pass\n")
    # The serial number names an asset, which is not part of the saved configuration.
    (project / "assets").mkdir()
    (project / "assets" / "a1.yaml").write_text("station: a\nserial_number: S-1\n")
    args = ["--station-definition=a"]
    *_, no_repository = saved_run(pytester, *args)
    # The same files, now as committed ones.
    shutil.copytree(committed_project / ".git", project / ".git")
    *_, committed = saved_run(pytester, *args)
    *_, serials = saved_run(
        pytester, *args, "--station-serial-number=S-1", "--fixture-serial-number=F-1"
    )
    monkeypatch.setenv("TESTERKIT_FIXTURE_SERIAL_NUMBER", "F-2")
    *_, variable = saved_run(pytester, *args)
    assert no_repository == committed == serials == variable

    (project / "stations" / "a.yaml").write_text("name: Bench A\n")
    *_, edited = saved_run(pytester, *args)
    assert edited != committed
