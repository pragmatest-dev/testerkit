"""Commit check: a change to code that a docs page describes changes the page too.

Each page has a sources file, ``docs/_internal/sources/<page>.md``, whose lines under ``Code:``
name the files the page was checked against. A commit that stages one of those files passes
when the page (``docs/<page>.md``) is staged too, or when its message has a line that names it::

    Docs: unchanged, <reason> (limits/tolerances)

``--review`` lists the pages whose code changed after the commit under ``Checked:``, the most
changed lines first. Comments, docstrings and blank lines don't count. In a file that isn't Python,
a comment is a whole line that starts like one.

A staged code file under ``src/testerkit/`` that no sources file names is printed as a note and
fails nothing. A merge commit is not checked.

    check_docs_sources.py --commit-msg <message file>    the commit-msg hook
    check_docs_sources.py --commits <revisions>          each commit of a range, for CI
    check_docs_sources.py --review                       the pages to check again
    check_docs_sources.py <file> ...                     the pages of these files, for an issue
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from difflib import SequenceMatcher
from pathlib import Path

SOURCES = "docs/_internal/sources"
#: A commit is checked in CI when it holds this file, so commits made before the check pass.
CHECKED_FROM = "scripts/check_change_parts.py"
_UNCHANGED = re.compile(r"^Docs: unchanged, (.+)$", re.MULTILINE)
_CODE = (".py", ".js", ".css")
_CHECKED = re.compile(r"^Checked:[ \t]*(\S+)", re.MULTILINE)
_COMMENT = {".ini": "#", ".js": "//", ".toml": "#", ".yaml": "#", ".yml": "#"}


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


def _code_lines(path: str, text: str) -> list[str]:
    """*text* without comments, docstrings and blank lines."""
    suffix = Path(path).suffix
    if suffix == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            pass  # compared line by line
        else:
            for node in ast.walk(tree):
                body = getattr(node, "body", None)
                if isinstance(body, list):
                    node.body = [  # type: ignore[attr-defined]
                        line
                        for line in body
                        if not (
                            isinstance(line, ast.Expr)
                            and isinstance(line.value, ast.Constant)
                            and isinstance(line.value.value, str)
                        )
                    ]
            return ast.unparse(tree).splitlines()
    comment = _COMMENT.get(suffix)
    return [
        line.rstrip()
        for line in text.splitlines()
        if line.strip() and not (comment and line.lstrip().startswith(comment))
    ]


def _changed_lines(path: str, old: str, new: str) -> int:
    """The lines of code taken out plus the lines put in."""
    before, after = _code_lines(path, old), _code_lines(path, new)
    matcher = SequenceMatcher(None, before, after, autojunk=False)
    return sum(
        (i2 - i1) + (j2 - j1) for tag, i1, i2, j1, j2 in matcher.get_opcodes() if tag != "equal"
    )


def _in_history(commit: str) -> bool:
    try:
        _git("merge-base", "--is-ancestor", commit, "HEAD")
    except subprocess.CalledProcessError:
        return False
    return True


def _print_review(root: Path) -> None:
    """The pages whose code changed since they were checked, the most changed lines first."""
    counts: dict[tuple[str, str], int] = {}
    pages: list[tuple[int, str, str, list[tuple[int, str]]]] = []
    unknown: list[str] = []
    for page, text in _sources_files(root, None):
        # A line may end with a note: ``examples/04-sequence (README.md)``.
        paths = [entry.split(" (")[0].strip("`") for entry in _code_entries(text)]
        if not paths:
            continue
        found = _CHECKED.search(text)
        if not found:
            unknown.append(f"{page}: no 'Checked:' line")
            continue
        checked = found[1]
        if not _in_history(checked):
            unknown.append(f"{page}: Checked: {checked} is not in this branch's history")
            continue
        files: list[tuple[int, str]] = []
        changed = _git("diff", "--name-status", "--no-renames", checked, "HEAD", "--", *paths)
        for line in changed.splitlines():
            status, path = line.split("\t", 1)
            if (checked, path) not in counts:
                old = "" if status == "A" else _git("show", f"{checked}:{path}")
                new = "" if status == "D" else _git("show", f"HEAD:{path}")
                counts[checked, path] = _changed_lines(path, old, new)
            if counts[checked, path]:
                files.append((counts[checked, path], path))
        if files:
            files.sort(key=lambda f: (-f[0], f[1]))
            pages.append((sum(n for n, _ in files), page, checked, files))
    for total, page, checked, files in sorted(pages, key=lambda p: (-p[0], p[1])):
        print(f"{page}: {total} changed lines since {checked}")
        for count, path in files:
            print(f"{count:6}  {path}")
    for line in unknown:
        print(line)


def main(args: list[str]) -> int:
    root = repository_root()
    if args[:1] == ["--review"]:
        _print_review(root)
        return 0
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
