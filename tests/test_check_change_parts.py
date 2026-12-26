"""The commit check of ``scripts/check_change_parts.py``, with git's answers given to it."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from tests.test_check_docs_sources import _Repo, check_docs_sources

# The script imports its neighbour by name; give it the module the fake git is put into.
sys.modules["check_docs_sources"] = check_docs_sources
_SCRIPT = Path(__file__).parent.parent / "scripts" / "check_change_parts.py"
_SPEC = importlib.util.spec_from_file_location("check_change_parts", _SCRIPT)
assert _SPEC and _SPEC.loader
check_change_parts = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(check_change_parts)

_CODE = "src/testerkit/limits.py"
_ALL = (_CODE, "tests/test_limits.py", "examples/01-vanilla/test_it.py", "CHANGELOG.md")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Repo:
    repo = _Repo(tmp_path.resolve())
    monkeypatch.setattr(check_docs_sources, "_git", repo.git)
    return repo


def _commit(repo: _Repo, message: str, *paths: str, message_file: str = "COMMIT_EDITMSG") -> int:
    repo.staged = list(paths)
    file = repo.write(f".git/{message_file}", message)
    return check_change_parts.main(["--commit-msg", str(file)])


def test_code_alone_is_refused_with_the_line_to_write(
    repo: _Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _commit(repo, "change", _CODE) == 1
    assert "  Tests, examples, changelog: unchanged, <reason>\n" in capsys.readouterr().out


def test_the_line_names_only_what_is_missing(
    repo: _Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _commit(repo, "change", _CODE, "tests/test_limits.py") == 1
    assert "  Examples, changelog: unchanged, <reason>\n" in capsys.readouterr().out


@pytest.mark.parametrize("paths", [_ALL, ("docs/a.md", "tests/test_a.py")])
def test_code_with_all_parts_and_no_code_pass(repo: _Repo, paths: tuple[str, ...]) -> None:
    assert _commit(repo, "change", *paths) == 0


@pytest.mark.parametrize(
    ("lines", "passes"),
    [
        ("Tests, examples, changelog: unchanged, comment only", True),
        ("Tests: unchanged, covered already\nExamples, changelog: unchanged, internal", True),
        ("Examples, changelog: unchanged, internal", False),
        ("Tests, examples, changelog: unchanged, ", False),
        ("Tests, examples, changelog: unchanged", False),
        ("Docs: unchanged, comment only (limits/tolerances)", False),
    ],
)
def test_the_message_lines(repo: _Repo, lines: str, passes: bool) -> None:
    assert (_commit(repo, f"change\n\n{lines}\n", _CODE) == 0) is passes


def test_a_merge_commit_is_not_checked(repo: _Repo) -> None:
    assert _commit(repo, "merge", _CODE, message_file="MERGE_MSG") == 0


def test_each_commit_that_has_the_check_is_checked(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    commits = {
        "old": (False, "change", [_CODE]),
        "good": (True, "change", list(_ALL)),
        "bad": (True, "change", [_CODE]),
    }

    def git(*args: str) -> str:
        if args[0] == "rev-list":
            assert "--no-merges" in args and args[-1] == "base..head"
            return "\n".join(commits)
        if args[0] == "ls-tree":
            return "scripts/check_change_parts.py\n" if commits[args[-3]][0] else ""
        if args[0] == "rev-parse":
            return "/repo\n"
        commit = args[-1]
        return commits[commit][1] if args[0] == "show" else "\n".join(commits[commit][2])

    monkeypatch.setattr(check_docs_sources, "_git", git)
    assert check_change_parts.main(["--commits", "base..head"]) == 1
    out = capsys.readouterr().out
    assert "commit bad" in out and "commit old" not in out and "commit good" not in out
