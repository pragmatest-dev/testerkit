"""The committed test: what makes a run's code "not committed" (phases design rule 4)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from testerkit.execution._git import commit_problems, get_git_commit


def _git(root: Path, *args: str) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, env=env)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(name)
    _git(tmp_path, "init", "-q")
    (tmp_path / "test_a.py").write_text("x = 1\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "one")
    return tmp_path


def test_untracked_files_nothing_loaded_do_not_matter(repo: Path) -> None:
    (repo / "exports").mkdir()
    (repo / "exports" / "run.csv").write_text("1\n")
    os.utime(repo / "test_a.py")  # touched, same content
    assert commit_problems(repo, [repo / "test_a.py"]) == []
    assert not (get_git_commit(repo) or "").endswith("-dirty")


def test_a_changed_tracked_file(repo: Path) -> None:
    (repo / "test_a.py").write_text("x = 2\n")
    assert commit_problems(repo) == ["test_a.py is changed"]
    assert (get_git_commit(repo) or "").endswith("-dirty")


def test_a_loaded_untracked_file(repo: Path) -> None:
    (repo / "helper.py").write_text("y = 1\n")
    assert commit_problems(repo, [repo / "helper.py"]) == ["helper.py is not tracked by git"]


def test_no_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    assert commit_problems(tmp_path) == ["not in a git repository with a commit"]
