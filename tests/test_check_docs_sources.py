"""The commit check of ``scripts/check_docs_sources.py``, run as git runs a commit-msg hook."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).parent.parent / "scripts" / "check_docs_sources.py"
_CODE = "src/testerkit/limits.py"


def _env() -> dict[str, str]:
    """Without GIT_*: under a commit hook they point every git command at this repository."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return env | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def _run(repo: Path, *command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=repo, env=_env(), capture_output=True, text=True)


def _write(repo: Path, path: str, text: str) -> None:
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(text)


def _commit(repo: Path, message: str, *paths: str) -> subprocess.CompletedProcess[str]:
    for path in paths:
        _write(repo, path, f"{message}\n")
    _run(repo, "git", "add", *paths)
    return _run(repo, "git", "commit", "-m", message)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for command in (
        ["init", "-q", "-b", "main"],
        ["config", "user.name", "test"],
        ["config", "user.email", "test@example.invalid"],
    ):
        _run(tmp_path, "git", *command)
    _write(
        tmp_path,
        "docs/_internal/sources/limits/tolerances.md",
        f"# limits/tolerances\nChecked: abc\nCode:\n- {_CODE}\nDecisions: Y1\nRuns:\n- not/code\n",
    )
    _write(tmp_path, "docs/limits/tolerances.md", "# Tolerances\n")
    _write(tmp_path, _CODE, "old\n")
    _run(tmp_path, "git", "add", ".")
    _run(tmp_path, "git", "commit", "-qm", "start")
    hook = tmp_path / ".git" / "hooks" / "commit-msg"
    hook.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{_SCRIPT}" --commit-msg "$1"\n')
    hook.chmod(0o755)
    return tmp_path


def test_code_without_its_page_is_refused_and_named(repo: Path) -> None:
    result = _commit(repo, "change", _CODE)
    assert result.returncode != 0
    assert f"limits/tolerances  ({_CODE})" in result.stdout + result.stderr


def test_code_with_its_page_passes(repo: Path) -> None:
    assert _commit(repo, "change", _CODE, "docs/limits/tolerances.md").returncode == 0


@pytest.mark.parametrize(
    ("line", "passes"),
    [
        ("Docs: unchanged, comment only (limits/tolerances)", True),
        ("Docs: unchanged, docs/limits/tolerances.md shows nothing of this", True),
        ("Docs: unchanged, comment only", False),
        ("Docs: unchanged, comment only (limits/tolerances-old)", False),
        ("limits/tolerances is fine", False),
    ],
)
def test_the_message_line_has_to_name_the_page(repo: Path, line: str, passes: bool) -> None:
    assert (_commit(repo, f"change\n\n{line}", _CODE).returncode == 0) is passes


def test_a_code_file_no_page_names_is_a_note(repo: Path) -> None:
    result = _commit(repo, "new", "src/testerkit/new.py")
    assert result.returncode == 0
    assert "no docs page names src/testerkit/new.py" in result.stdout + result.stderr


@pytest.mark.parametrize("conflict", [False, True])
def test_a_merge_commit_is_not_checked(repo: Path, conflict: bool) -> None:
    _run(repo, "git", "switch", "-qc", "side")
    _commit(repo, "side\n\nDocs: unchanged, x (limits/tolerances)", _CODE)
    _run(repo, "git", "switch", "-q", "main")
    other = _CODE if conflict else "other.txt"
    _commit(repo, "main\n\nDocs: unchanged, x (limits/tolerances)", other)
    merge = _run(repo, "git", "merge", "--no-ff", "-m", "merge", "side")
    if conflict:
        assert merge.returncode != 0
        _write(repo, _CODE, "both\n")
        _run(repo, "git", "add", _CODE)
        merge = _run(repo, "git", "commit", "--no-edit")
    assert merge.returncode == 0, merge.stdout + merge.stderr
    assert len(_run(repo, "git", "rev-list", "--parents", "-1", "HEAD").stdout.split()) == 3


def test_file_names_as_arguments_print_their_pages(repo: Path) -> None:
    result = _run(repo / "src", sys.executable, str(_SCRIPT), "testerkit/limits.py")
    assert (result.returncode, result.stdout) == (0, "limits/tolerances\n")
