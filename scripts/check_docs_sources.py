"""Commit check: a change to code that a docs page describes changes the page too.

Each page has a sources file, ``docs/_internal/sources/<page>.md``, whose lines under ``Code:``
name the files the page was checked against. A commit that stages one of those files passes
when the page (``docs/<page>.md``) is staged too, or when its message has a line that names it::

    Docs: unchanged, <reason> (limits/tolerances)

A staged code file under ``src/testerkit/`` that no sources file names is printed as a note and
fails nothing. A merge commit is not checked.

    check_docs_sources.py --commit-msg <message file>    the commit-msg hook
    check_docs_sources.py <file> ...                     the pages of these files, for an issue
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

SOURCES = "docs/_internal/sources"
_UNCHANGED = re.compile(r"^Docs: unchanged, (.+)$", re.MULTILINE)
_CODE = (".py", ".js", ".css")


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", "-c", "core.quotepath=off", *args], capture_output=True, text=True, check=True
    ).stdout


def pages_by_code_file(root: Path) -> dict[str, list[str]]:
    """Each file the sources files name under ``Code:``, and the pages that name it."""
    pages: dict[str, list[str]] = {}
    sources = root / SOURCES
    for path in sorted(sources.rglob("*.md")):
        page = path.relative_to(sources).with_suffix("").as_posix()
        in_code = False
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.startswith("- "):
                in_code = line.strip() == "Code:"
            elif in_code:
                pages.setdefault(line[2:].strip().strip("`"), []).append(page)
    return pages


def _names(line: str, page: str) -> bool:
    """Whether *line* names *page*, with or without ``docs/`` and ``.md``."""
    return (
        re.search(rf"(?<![\w/-])(?:docs/)?{re.escape(page)}(?:\.md)?(?![\w/-])", line) is not None
    )


def _unnamed(files: list[str], pages: dict[str, list[str]]) -> list[str]:
    return [
        f for f in files if f.startswith("src/testerkit/") and f.endswith(_CODE) and f not in pages
    ]


def check(root: Path, message: str, staged: list[str]) -> tuple[list[str], list[str]]:
    """The pages that should have changed, each with its code files, and the files no page
    names."""
    pages = pages_by_code_file(root)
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


def main(args: list[str]) -> int:
    root = Path(_git("rev-parse", "--show-toplevel").strip()).resolve()
    if args[:1] != ["--commit-msg"]:
        _print_pages(root, args)
        return 0
    message_file = Path(args[1])
    merge_head = root / _git("rev-parse", "--git-path", "MERGE_HEAD").strip()
    # A merge without conflicts hands over MERGE_MSG; one finished by hand has MERGE_HEAD.
    if message_file.name == "MERGE_MSG" or merge_head.exists():
        return 0
    staged = _git("diff", "--cached", "--name-only", "--no-renames").splitlines()
    failing, unnamed = check(root, message_file.read_text(encoding="utf-8"), staged)
    for path in unnamed:
        if (root / path).exists():
            print(f"note: no docs page names {path}")
    if not failing:
        return 0
    print("These pages name code that changed, and the pages did not change:")
    for line in failing:
        print(f"  {line}")
    print("Update and stage each page, or add a line to the commit message that names it:")
    print("  Docs: unchanged, <reason> (<page>)")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
