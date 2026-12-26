"""Commit check: code, tests, examples and changelog change together.

A commit that changes code under ``src/testerkit/`` also changes something under ``tests/``,
something under ``examples/`` and ``CHANGELOG.md``, or its message says why not. One line can
name several::

    Tests: unchanged, <reason>
    Examples, changelog: unchanged, <reason>

A merge commit is not checked. The docs pages have a check of their own, ``check_docs_sources.py``.

    check_change_parts.py --commit-msg <message file>    the commit-msg hook
    check_change_parts.py --commits <revisions>          each commit of a range, for CI
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import check_docs_sources as sources

_PARTS = {"tests": "tests/", "examples": "examples/", "changelog": "CHANGELOG.md"}
_UNCHANGED = re.compile(r"^([A-Za-z, ]+): unchanged,[ \t]*\S", re.MULTILINE)


def missing_parts(message: str, changed: list[str]) -> list[str]:
    """The parts that a change of code neither touches nor names in its message."""
    if not any(sources.is_code(path) for path in changed):
        return []
    excused = {
        name.strip().lower() for names in _UNCHANGED.findall(message) for name in names.split(",")
    }
    return [
        part
        for part, place in _PARTS.items()
        if part not in excused
        and not any(
            path == place or (place[-1] == "/" and path.startswith(place)) for path in changed
        )
    ]


def _report(missing: list[str]) -> None:
    print(f"Code changed, and these did not: {', '.join(missing)}.")
    print("Change and stage them, or add this line to the commit message with your reason:")
    print(f"  {', '.join(missing).capitalize()}: unchanged, <reason>")


def main(args: list[str]) -> int:
    root = sources.repository_root()
    if args[:1] == ["--commits"]:
        failed = 0
        for commit in sources.commits_to_check(args[1]):
            missing = missing_parts(sources.commit_message(commit), sources.commit_files(commit))
            if missing:
                failed = 1
                print(f"commit {commit}")
                _report(missing)
        return failed
    message_file = Path(args[1])
    if sources.is_merge(root, message_file):
        return 0
    missing = missing_parts(message_file.read_text(encoding="utf-8"), sources.staged_files())
    if not missing:
        return 0
    _report(missing)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
