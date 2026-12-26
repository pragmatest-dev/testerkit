"""Commit check: a change to code that a docs page describes changes the page too.

Each page has a sources file, ``docs/_internal/sources/<page>.md``, whose lines under ``Code:``
name the files the page was checked against. A commit that stages one of those files passes
when the page (``docs/<page>.md``) is staged too, or when its message has a line that names it::

    Docs: unchanged, <reason> (limits/tolerances)

A staged code file under ``src/testerkit/`` that no sources file names is printed as a note and
fails nothing. A merge commit is not checked.

    check_docs_sources.py --commit-msg <message file>    the commit-msg hook
    check_docs_sources.py --commits <revisions>          each commit of a range, for CI
    check_docs_sources.py <file> ...                     the pages of these files, for an issue
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

SOURCES = "docs/_internal/sources"
#: A commit is checked in CI when it holds this file, so commits made before the check pass.
CHECKED_FROM = "scripts/check_change_parts.py"
_UNCHANGED = re.compile(r"^Docs: unchanged, (.+)$", re.MULTILINE)
_CODE = (".py", ".js", ".css")


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", "-c", "core.quotepath=off", *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout


def repository_root() -> Path:
    return Path(_git("rev-parse", "--show-toplevel").strip()).resolve()


def is_merge(root: Path, message_file: Path) -> bool:
    """Whether the commit being made is a merge."""
    merge_head = root / _git("rev-parse", "--git-path", "MERGE_HEAD").strip()
    # A merge without conflicts hands over MERGE_MSG; one finished by hand has MERGE_HEAD.
    return message_file.name == "MERGE_MSG" or merge_head.exists()


def is_code(path: str) -> bool:
    return path.startswith("src/testerkit/") and path.endswith(_CODE)


def staged_files() -> list[str]:
    return _git("diff", "--cached", "--name-only", "--no-renames").splitlines()


def commits_to_check(revisions: str) -> list[str]:
    """The commits of *revisions*, oldest first, without merges and commits older than the check."""
    commits = _git("rev-list", "--reverse", "--no-merges", revisions).split()
    return [c for c in commits if _git("ls-tree", "--name-only", c, "--", CHECKED_FROM).strip()]


def commit_message(commit: str) -> str:
    return _git("show", "--no-patch", "--format=%B", commit)


def commit_files(commit: str) -> list[str]:
    return _git(
        "diff-tree", "--root", "--no-commit-id", "--name-only", "--no-renames", "-r", commit
    ).splitlines()


def _sources_files(root: Path, commit: str | None) -> Iterator[tuple[str, str]]:
    """Each page and the text of its sources file, on disk or as *commit* has it."""
    if commit is None:
        folder = root / SOURCES
        for path in sorted(folder.rglob("*.md")):
            page = path.relative_to(folder).with_suffix("").as_posix()
            yield page, path.read_text(encoding="utf-8")
        return
    for name in _git("ls-tree", "-r", "--name-only", commit, "--", SOURCES).splitlines():
        if name.endswith(".md"):
            page = name.removeprefix(f"{SOURCES}/").removesuffix(".md")
            yield page, _git("show", f"{commit}:{name}")


def _code_entries(text: str) -> list[str]:
    """The lines of a sources file under ``Code:``."""
    entries: list[str] = []
    in_code = False
    for line in text.splitlines():
        if not line.startswith("- "):
            in_code = line.strip() == "Code:"
        elif in_code:
            entries.append(line[2:].strip().strip("`"))
    return entries


def pages_by_code_file(root: Path, commit: str | None = None) -> dict[str, list[str]]:
    """Each file the sources files name under ``Code:``, and the pages that name it."""
    pages: dict[str, list[str]] = {}
    for page, text in _sources_files(root, commit):
        for entry in _code_entries(text):
            pages.setdefault(entry, []).append(page)
    return pages


def _names(line: str, page: str) -> bool:
    """Whether *line* names *page*, with or without ``docs/`` and ``.md``."""
    return (
        re.search(rf"(?<![\w/-])(?:docs/)?{re.escape(page)}(?:\.md)?(?![\w/-])", line) is not None
    )


def _unnamed(files: list[str], pages: dict[str, list[str]]) -> list[str]:
    return [f for f in files if is_code(f) and f not in pages]


def check(
    root: Path, message: str, staged: list[str], commit: str | None = None
) -> tuple[list[str], list[str]]:
    """The pages that should have changed, each with its code files, and the files no page
    names."""
    pages = pages_by_code_file(root, commit)
    stale: dict[str, list[str]] = {}
    for path in staged:
        for page in pages.get(path, []):
            stale.setdefault(page, []).append(path)
    excused = _UNCHANGED.findall(message)
    failing = [
        f"{page}  ({', '.join(files)})"
        for page, files in sorted(stale.items())
        if f"docs/{page}.md" not in staged and not any(_names(line, page) for line in excused)
    ]
    return failing, _unnamed(staged, pages)


def _print_pages(root: Path, files: list[str]) -> None:
    pages = pages_by_code_file(root)
    relative = [Path(os.path.relpath(Path(f).resolve(), root)).as_posix() for f in files]
    for page in sorted({page for f in relative for page in pages.get(f, [])}):
        print(page)
    for path in _unnamed(relative, pages):
        print(f"note: no docs page names {path}", file=sys.stderr)


def _report(failing: list[str]) -> None:
    print("These pages name code that changed, and the pages did not change:")
    for line in failing:
        print(f"  {line}")
    print("Update and stage each page, or add a line to the commit message that names it:")
    print("  Docs: unchanged, <reason> (<page>)")


def _check_commits(root: Path, revisions: str) -> int:
    failed = 0
    for commit in commits_to_check(revisions):
        failing, _ = check(root, commit_message(commit), commit_files(commit), commit)
        if failing:
            failed = 1
            print(f"commit {commit}")
            _report(failing)
    return failed


def main(args: list[str]) -> int:
    root = repository_root()
    if args[:1] == ["--commits"]:
        return _check_commits(root, args[1])
    if args[:1] != ["--commit-msg"]:
        _print_pages(root, args)
        return 0
    message_file = Path(args[1])
    if is_merge(root, message_file):
        return 0
    staged = staged_files()
    failing, unnamed = check(root, message_file.read_text(encoding="utf-8"), staged)
    for path in unnamed:
        if (root / path).exists():
            print(f"note: no docs page names {path}")
    if not failing:
        return 0
    _report(failing)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
