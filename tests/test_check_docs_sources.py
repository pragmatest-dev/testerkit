"""The commit check of ``scripts/check_docs_sources.py``, with git's answers given to it."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from subprocess import CalledProcessError

import pytest

_SCRIPT = Path(__file__).parent.parent / "scripts" / "check_docs_sources.py"
_SPEC = importlib.util.spec_from_file_location("check_docs_sources", _SCRIPT)
assert _SPEC and _SPEC.loader
check_docs_sources = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(check_docs_sources)

_CODE = "src/testerkit/limits.py"
_PAGE = "docs/limits/tolerances.md"


class _Repo:
    """A folder with one page, and the answers git gives about the commit in it."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.staged: list[str] = []

    def git(self, *args: str) -> str:
        if args[0] == "diff":
            return "\n".join(self.staged)
        return ".git/MERGE_HEAD" if "--git-path" in args else f"{self.root}\n"

    def write(self, path: str, text: str) -> Path:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        return target

    def commit(self, message: str, *paths: str, message_file: str = "COMMIT_EDITMSG") -> int:
        self.staged = list(paths)
        for path in paths:
            self.write(path, "new\n")
        return check_docs_sources.main(
            ["--commit-msg", str(self.write(f".git/{message_file}", message))]
        )


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Repo:
    repo = _Repo(tmp_path.resolve())
    monkeypatch.setattr(check_docs_sources, "_git", repo.git)
    repo.write(
        "docs/_internal/sources/limits/tolerances.md",
        f"# limits/tolerances\nChecked: abc\nCode:\n- {_CODE}\nDecisions: Y1\nRuns:\n- not/code\n",
    )
    return repo


def test_code_without_its_page_is_refused_and_named(
    repo: _Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    assert repo.commit("change", _CODE) == 1
    assert f"limits/tolerances  ({_CODE})" in capsys.readouterr().out


def test_code_with_its_page_passes(repo: _Repo) -> None:
    assert repo.commit("change", _CODE, _PAGE) == 0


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
def test_the_message_line_has_to_name_the_page(repo: _Repo, line: str, passes: bool) -> None:
    assert (repo.commit(f"change\n\n{line}", _CODE) == 0) is passes


def test_a_code_file_no_page_names_is_a_note(
    repo: _Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    assert repo.commit("new", "src/testerkit/new.py") == 0
    assert "no docs page names src/testerkit/new.py" in capsys.readouterr().out


def test_a_merge_commit_is_not_checked(repo: _Repo) -> None:
    assert repo.commit("merge", _CODE, message_file="MERGE_MSG") == 0
    repo.write(".git/MERGE_HEAD", "abc\n")  # a merge finished by hand after a conflict
    assert repo.commit("merge", _CODE) == 0


def test_each_commit_is_checked_against_its_own_sources_files(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sources = "docs/_internal/sources/limits/tolerances.md"
    changed = {"old": [_CODE], "bad": [_CODE], "good": [_CODE, _PAGE]}

    def git(*args: str) -> str:
        if args[0] == "rev-list":
            return "\n".join(changed)
        if args[0] == "rev-parse":
            return "/repo\n"
        if args[0] == "ls-tree":
            if "-r" in args:
                return f"{sources}\n"
            return "" if args[-3] == "old" else args[-1]
        if args[0] == "diff-tree":
            return "\n".join(changed[args[-1]])
        return f"Code:\n- {_CODE}\n" if args[-1].endswith(sources) else "change\n"

    monkeypatch.setattr(check_docs_sources, "_git", git)
    assert check_docs_sources.main(["--commits", "base..head"]) == 1
    out = capsys.readouterr().out
    assert "commit bad" in out and "commit old" not in out and "commit good" not in out


def test_file_names_as_arguments_print_their_pages(
    repo: _Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write(_CODE, "old\n")
    monkeypatch.chdir(repo.root / "src")
    assert check_docs_sources.main(["testerkit/limits.py"]) == 0
    assert capsys.readouterr().out == "limits/tolerances\n"


_OLD = '''"""Module."""


# a comment
def limit(value):
    """Say it."""
    return value
'''


def _review(
    repo: _Repo, monkeypatch: pytest.MonkeyPatch, files: dict[str, tuple[str, str]]
) -> None:
    """Run ``--review`` over *files*, each with its text at the checked commit and now."""
    page = f"Checked: abc\nCode:\n- {_CODE}\n"
    repo.write("docs/_internal/sources/limits/tolerances.md", page)
    repo.write("docs/_internal/sources/b.md", "Checked: abc\nCode:\n- src/testerkit (all of it)\n")

    def git(*args: str) -> str:
        if args[0] == "rev-parse":
            return f"{repo.root}\n"
        if args[0] == "merge-base":
            return ""
        if args[0] == "diff":
            entries = args[args.index("--") + 1 :]
            return "".join(f"M\t{f}\n" for f in files if f.startswith(entries))
        commit, path = args[-1].split(":", 1)
        return files[path][commit == "HEAD"]

    monkeypatch.setattr(check_docs_sources, "_git", git)
    assert check_docs_sources.main(["--review"]) == 0


def test_review_lists_the_pages_with_the_most_changed_lines_first(
    repo: _Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    other = "src/testerkit/other.py"
    files = {
        _CODE: (_OLD, _OLD.replace("return value", "return value * 2")),
        other: ("", "a = 1\nb = 2\n"),
    }
    _review(repo, monkeypatch, files)
    assert capsys.readouterr().out == (
        f"b: 4 changed lines since abc\n     2  {_CODE}\n     2  {other}\n"
        f"limits/tolerances: 2 changed lines since abc\n     2  {_CODE}\n"
    )


@pytest.mark.parametrize(
    ("path", "old", "new"),
    [
        (_CODE, _OLD, _OLD.replace("a comment", "another").replace("Say it.", "Say more.")),
        (_CODE, _OLD, _OLD.replace('"""Module."""', "").replace("    return", "\n    return")),
        ("src/testerkit/names.yaml", "a: 1\n", "# about a\n\na: 1\n"),
    ],
)
def test_review_leaves_out_a_change_of_comments_docstrings_or_blank_lines(
    repo: _Repo,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    path: str,
    old: str,
    new: str,
) -> None:
    _review(repo, monkeypatch, {path: (old, new)})
    assert capsys.readouterr().out == ""


def test_review_says_that_a_checked_commit_is_not_in_the_history(
    repo: _Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def git(*args: str) -> str:
        if args[0] == "merge-base":
            raise CalledProcessError(1, args)
        return f"{repo.root}\n"

    monkeypatch.setattr(check_docs_sources, "_git", git)
    assert check_docs_sources.main(["--review"]) == 0
    assert capsys.readouterr().out == (
        "limits/tolerances: Checked: abc is not in this branch's history\n"
    )
