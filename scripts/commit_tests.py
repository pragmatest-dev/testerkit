"""The tests a commit runs: all for a merge into main, otherwise the tests of what it changes.

Run by the ``pytest`` pre-commit hook, and with ``--merge`` by the merge hook (git writes
``MERGE_HEAD`` only after that hook). A merge into ``main`` runs everything, so a branch cannot
land without the full suite; that includes a merge finished by ``git commit`` after conflicts,
which ``MERGE_HEAD`` shows. For such a merge pre-commit passes on only the files that had
conflicts, so the hook is ``always_run`` and this script reads the whole change itself. Any other
commit, a merge on another branch included, runs:

* the test files it changes;
* every test file that names a changed ``src/testerkit`` module (``testerkit.data.run_store``);
* every test file that names another changed Python file, such as a script, by its file name;
* ``tests/test_docs_accuracy.py``, when it changes a docs page, a skill or an agent brief;
* everything, when it changes what all tests share: ``tests/conftest.py``, a test helper that
  is not itself a test file, ``pyproject.toml`` or ``uv.lock``.

A test that reaches a changed module only through another module is not chosen; the full suite
at the merge into ``main`` catches it. To run everything by hand, as before asking for such a
merge: ``uv run python scripts/commit_tests.py --all``.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PYTEST = ["uv", "run", "pytest", "-q", "--benchmark-disable", "-n", "4", "--dist", "loadgroup"]
SHARED = {"pyproject.toml", "uv.lock"}
DOCS_TEST = "tests/test_docs_accuracy.py"
# What DOCS_TEST reads besides Python files.
DOCS_READ = ("docs/", "src/testerkit/skills/", ".claude/agents/")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False).stdout


def _merging() -> bool:
    return bool(_git("rev-parse", "-q", "--verify", "MERGE_HEAD").strip())


def runs_everything(args: list[str], branch: str, merging: bool) -> bool:
    """Whether to run the full suite: asked for by hand, or for a merge into ``main``."""
    return "--all" in args or (branch == "main" and ("--merge" in args or merging))


def _module_of(path: str) -> str | None:
    """``src/testerkit/data/run_store.py`` → ``testerkit.data.run_store``."""
    if not path.startswith("src/") or not path.endswith(".py"):
        return None
    parts = Path(path[len("src/") : -len(".py")]).parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _is_test_file(path: str) -> bool:
    name = Path(path).name
    return path.startswith("tests/") and name.startswith("test_") and name.endswith(".py")


def _names(module: str, text: str) -> bool:
    """Whether *text* names *module*: by its dotted name, or ``from <package> import <name>``
    (matched loosely, so a test that might use the module is run rather than skipped)."""
    if module in text:
        return True
    package, _, name = module.rpartition(".")
    return (
        bool(package)
        and f"from {package} import" in text
        and re.search(rf"\b{name}\b", text) is not None
    )


def chosen_tests(changed: list[str], test_files: dict[str, str]) -> list[str] | None:
    """The test files to run for *changed* paths; ``None`` means the full suite.

    *test_files* maps each test file path to its text.
    """
    chosen: set[str] = set()
    modules: set[str] = set()
    other_files: set[str] = set()
    for path in changed:
        if path in SHARED or (
            path.startswith("tests/") and path.endswith(".py") and not _is_test_file(path)
        ):
            return None
        if _is_test_file(path):
            chosen.add(path)
        if path.endswith(".md") and path.startswith(DOCS_READ):
            chosen.add(DOCS_TEST)
        module = _module_of(path)
        if module is not None:
            modules.add(module)
        elif path.endswith(".py") and not path.startswith("tests/"):
            other_files.add(Path(path).name)
    for test, text in test_files.items():
        if any(_names(module, text) for module in modules) or any(
            name in text for name in other_files
        ):
            chosen.add(test)
    return sorted(p for p in chosen if p in test_files)


def main() -> int:
    changed = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR").split()
    # Deleted files too: a merge that only deletes code still runs everything.
    touched = _git("diff", "--cached", "--name-only").split()
    code = any(path.endswith(".py") or path in SHARED for path in touched)
    branch = _git("symbolic-ref", "--short", "-q", "HEAD").strip()
    if runs_everything(sys.argv[1:], branch, code and _merging()):
        print("Running the full suite.")
        return subprocess.call([*PYTEST, "--durations=10"])
    test_files = {str(p): p.read_text(errors="replace") for p in Path("tests").rglob("test_*.py")}
    tests = chosen_tests(changed, test_files)
    if tests is None:
        print("Shared test setup or dependencies changed: running the full suite.")
        return subprocess.call([*PYTEST, "--durations=10"])
    if not tests:
        print("No test file covers the changed files; the full suite runs at the merge into main.")
        return 0
    print(
        f"Running the {len(tests)} test file(s) for this change; "
        "the full suite runs at the merge into main."
    )
    return subprocess.call([*PYTEST, "--durations=5", *tests])


if __name__ == "__main__":
    sys.exit(main())
