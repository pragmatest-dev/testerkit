"""The tests a commit runs: all for a merge into main, otherwise the tests of what it changes.

Run by the ``pytest`` pre-commit hook, and with ``--merge`` by the merge hook (git writes
``MERGE_HEAD`` only after that hook). A merge into ``main`` runs everything, so a branch cannot
land without the full suite; that includes a merge finished by ``git commit`` after conflicts,
which ``MERGE_HEAD`` shows. For such a merge pre-commit passes on only the files that had
conflicts, so the hook is ``always_run`` and this script reads the whole change itself. Any other
commit, a merge on another branch included, runs:

* the test files it changes;
* every test file that tests changed code in ``src/testerkit``: it names the module
  (``testerkit.data.run_store``) and a function, method, class or constant in it that changed. A
  changed private one counts as the public ones of its module that use it. When no test names
  one of them, the test files named after the module run (``test_run_store_*.py``), or without any,
  every test file that names the module;
* every test file that names a changed test helper or another changed Python file, such as a
  script;
* the docs tests, when it changes a docs page, a skill or an agent brief;
* the naming tests, when it changes what they read: the code, the docs, an example or an editor.

It never runs everything, also when it changes a ``conftest.py``, ``pyproject.toml`` or
``uv.lock``. A test that reaches a changed module only through another module is not chosen
either. The full suite at the merge into ``main`` catches both. To run everything by hand:
``uv run python scripts/commit_tests.py --all``.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

PYTEST = ["uv", "run", "pytest", "-q", "--benchmark-disable", "-n", "4", "--dist", "loadgroup"]
SHARED = {"pyproject.toml", "uv.lock"}
DOCS_TESTS = {"tests/test_docs_accuracy.py", "tests/test_docs_heading_ids.py"}
# What DOCS_TESTS read besides Python files.
DOCS_READ = (
    "docs/",
    "src/testerkit/skills/",
    ".claude/agents/",
    "tests/docs_known_drift.toml",
    "tests/dead_names.py",
)

# What NAMES_TESTS read: a word that is no longer used can come back in any of these.
NAMES_TESTS = {"tests/test_naming.py"}
NAMES_READ = ("src/", "docs/", "examples/", "editors/", "README.md", "CONTRIBUTING.md")

# Where code decides whether a run counts (Y292): any change there runs the scan for readers that
# decide it without the one helper.
COUNTS_TESTS = {"tests/test_run_counts.py"}
COUNTS_READ = (
    "src/testerkit/analysis/",
    "src/testerkit/data/read_models.py",
    "src/testerkit/data/_sql_helpers.py",
    "src/testerkit/data/run_counts.py",
    "src/testerkit/data/exporters/",
    "src/testerkit/mcp/",
    "src/testerkit/ui/pages/",
    "src/testerkit/grafana/dashboards/",
)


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
    """Whether *path* is one of our test files. A project under ``tests/fixtures`` has tests of
    its own: in our run, its drivers and settings would be those of the tests after it."""
    name = Path(path).name
    ours = path.startswith("tests/") and not path.startswith("tests/fixtures/")
    return ours and name.startswith("test_") and name.endswith(".py")


def _names(module: str, is_package: bool, text: str) -> bool:
    """Whether *text* names *module*: by its dotted name, or ``from <package> import <name>``
    (matched loosely, so a test that might use the module is run rather than skipped).

    A changed package is its ``__init__.py`` only: naming a module inside it does not count.
    """
    inside = r"(?!\.\w)" if is_package else ""
    if re.search(rf"\b{re.escape(module)}\b{inside}", text):
        return True
    package, _, name = module.rpartition(".")
    return (
        bool(package)
        and f"from {package} import" in text
        and re.search(rf"\b{name}\b", text) is not None
    )


def _definitions(source: str) -> list[tuple[int, int, str, set[str]]]:
    """Each function, method, class field and module constant in *source*: first line, last line,
    name, and the names it uses. Lines of a class outside its methods and fields count as the class.
    """
    found: list[tuple[int, int, str, set[str]]] = []

    def add(node: ast.stmt, name: str) -> None:
        used = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
        used |= {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}
        first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
        found.append((first, node.end_lineno or node.lineno, name, used))

    def walk(body: list[ast.stmt], owner: str | None) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                walk(node.body, node.name)
                add(node, node.name)
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                special = node.name.startswith("__") and owner is not None
                add(node, owner if special and owner else node.name)
            elif isinstance(node, ast.Assign | ast.AnnAssign):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name):
                        add(node, target.id)

    walk(ast.parse(source).body, None)
    return found


def changed_names(source: str, lines: set[int]) -> set[str]:
    """The names in *source* that a change of *lines* touches.

    A private name is replaced by the public ones of the module that use it, directly or not.
    """
    definitions = _definitions(source)
    names: set[str] = set()
    for line in lines:
        around = [d for d in definitions if d[0] <= line <= d[1]]
        if around:
            names.add(min(around, key=lambda d: d[1] - d[0])[2])
    reached = set(names)
    todo = [name for name in names if name.startswith("_")]
    while todo:
        private = todo.pop()
        for _, _, name, used in definitions:
            if private in used and name not in reached:
                reached.add(name)
                if name.startswith("_"):
                    todo.append(name)
    return reached


def _changed_names_of(path: str) -> set[str]:
    """The changed names of the staged file *path*, from the code before and after."""
    old: set[int] = set()
    new: set[int] = set()
    for hunk in re.finditer(
        r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@",
        _git("diff", "--cached", "-U0", "HEAD", "--", path),
        re.MULTILINE,
    ):
        for lines, start, count in ((old, hunk[1], hunk[2]), (new, hunk[3], hunk[4])):
            lines.update(range(int(start), int(start) + int(count or 1)))
    try:
        return changed_names(_git("show", f"HEAD:{path}"), old) | changed_names(
            _git("show", f":{path}"), new
        )
    except SyntaxError:
        return set()


def chosen_tests(
    changed: list[str],
    test_files: dict[str, str],
    names_of: Callable[[str], set[str]] = _changed_names_of,
) -> list[str]:
    """The test files to run for *changed* paths.

    *test_files* maps each test file path to its text; *names_of* gives the changed names of a
    path.
    """
    chosen: set[str] = set()
    helpers: set[str] = set()
    other_files: set[str] = set()
    for path in changed:
        name = Path(path)
        if _is_test_file(path):
            chosen.add(path)
        elif path.startswith("tests/") and name.suffix == ".py":
            if name.stem not in ("conftest", "__init__"):
                helpers.add(name.stem)
        if path.startswith(DOCS_READ):
            chosen |= DOCS_TESTS
        if path.startswith(COUNTS_READ):
            chosen |= COUNTS_TESTS
        if path.startswith(NAMES_READ):
            chosen |= NAMES_TESTS
        module = _module_of(path)
        if module is not None:
            package = name.name == "__init__.py"
            naming = {t for t, text in test_files.items() if _names(module, package, text)}
            changed_here = names_of(path)
            testing = {
                t
                for t in naming
                if any(re.search(rf"\b{re.escape(n)}\b", test_files[t]) for n in changed_here)
            }
            own = re.compile(rf"(^|_){re.escape(module.rpartition('.')[2])}(_|$)")
            chosen |= testing or {t for t in naming if own.search(Path(t).stem)} or naming
        elif name.suffix == ".py" and not path.startswith("tests/"):
            other_files.add(name.name)
    for test, text in test_files.items():
        if any(file in text for file in other_files) or any(
            re.search(rf"\b{helper}\b", text) for helper in helpers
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
    found = [p for p in Path("tests").rglob("test_*.py") if _is_test_file(p.as_posix())]
    test_files = {p.as_posix(): p.read_text(errors="replace") for p in found}
    tests = chosen_tests(changed, test_files)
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
