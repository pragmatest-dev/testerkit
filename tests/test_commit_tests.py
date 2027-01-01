"""Which tests a commit runs (``scripts/commit_tests.py``)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "commit_tests", Path(__file__).parents[1] / "scripts" / "commit_tests.py"
)
assert _spec is not None and _spec.loader is not None
commit_tests = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(commit_tests)

_TESTS = {
    "tests/test_store.py": "from testerkit.data.run_store import RunStore\n",
    "tests/test_pkg.py": "from testerkit.data import run_store, events\n",
    "tests/test_other.py": "from testerkit.models.test_config import Limit\n",
}


_MODULE: str = '''"""Runs."""

LIMIT = 3


def save(run):
    return _write(run)


def load(run):
    return run


def _write(run):
    return _path(run)


def _path(run):
    return run


class RunStore:
    """All runs."""

    root: str

    def __init__(self):
        self.root = "x"

    def close(self):
        return None
'''


def _line(text: str) -> int:
    return _MODULE.splitlines().index(text) + 1


@pytest.mark.parametrize(
    ("line", "names"),
    [
        ("LIMIT = 3", {"LIMIT"}),
        ("def load(run):", {"load"}),
        ("    return _path(run)", {"_write", "save"}),  # private: also what uses it
        ("def _path(run):", {"_path", "_write", "save"}),
        ("        return None", {"close"}),
        ("    root: str", {"root"}),
        ('        self.root = "x"', {"RunStore"}),
        ('    """All runs."""', {"RunStore"}),
        ('"""Runs."""', set()),
    ],
)
def test_changed_names_are_the_code_the_lines_belong_to(line: str, names: set[str]) -> None:
    assert commit_tests.changed_names(_MODULE, {_line(line)}) == names


def _chosen(changed: list[str], tests: dict[str, str], names: set[str]) -> list[str]:
    return commit_tests.chosen_tests(changed, tests, lambda _path: names)


def test_changed_code_runs_the_tests_that_name_it() -> None:
    tests = {
        "tests/test_a.py": "from testerkit.data.run_store import RunStore\nRunStore().close()\n",
        "tests/test_b.py": "from testerkit.data.run_store import RunStore\nRunStore().load()\n",
        "tests/test_c.py": "def close(): ...\n",
    }
    path = "src/testerkit/data/run_store.py"
    assert _chosen([path], tests, {"close"}) == ["tests/test_a.py"]


def test_code_no_test_names_runs_the_tests_named_after_the_module() -> None:
    named = "from testerkit.data.run_store import RunStore\n"
    tests = {"tests/test_run_store_close.py": named, "tests/test_other.py": named}
    path = "src/testerkit/data/run_store.py"
    assert _chosen([path], tests, {"_hidden"}) == ["tests/test_run_store_close.py"]


def test_code_no_test_names_in_a_module_without_its_own_tests_runs_all_that_name_the_module() -> (
    None
):
    assert _chosen(["src/testerkit/data/run_store.py"], _TESTS, set()) == [
        "tests/test_pkg.py",
        "tests/test_store.py",
    ]


def test_the_changed_names_come_from_the_staged_change(monkeypatch: pytest.MonkeyPatch) -> None:
    """A deleted function counts as well as a new one."""
    path = "src/testerkit/runs.py"
    answers = {
        ("show", f"HEAD:{path}"): "def gone():\n    return 1\n\n\ndef kept():\n    return 3\n",
        ("show", f":{path}"): "def kept():\n    return 3\n\n\ndef added():\n    return 2\n",
        ("diff", "--cached", "-U0", "HEAD", "--", path): (
            "--- a/src/testerkit/runs.py\n+++ b/src/testerkit/runs.py\n"
            "@@ -1,4 +0,0 @@\n-def gone():\n-    return 1\n-\n-\n"
            "@@ -6,0 +3,4 @@ def kept():\n+\n+\n+def added():\n+    return 2\n"
        ),
    }
    monkeypatch.setattr(commit_tests, "_git", lambda *args: answers[args])
    tests = {
        f"tests/test_{name}.py": f"from testerkit.runs import {name}\n"
        for name in ("gone", "kept", "added")
    }
    chosen = commit_tests.chosen_tests([path], tests)
    assert chosen == ["tests/test_added.py", "tests/test_gone.py"]


def test_a_changed_test_file_runs_itself() -> None:
    assert commit_tests.chosen_tests(["tests/test_other.py"], _TESTS) == ["tests/test_other.py"]


def test_the_tests_of_an_example_project_are_not_ours() -> None:
    path = "tests/fixtures/project_070/tests/test_rail.py"
    assert not commit_tests._is_test_file(path)
    assert commit_tests.chosen_tests([path], _TESTS) == []


def test_a_changed_package_runs_only_the_tests_that_name_the_package_itself() -> None:
    chosen = commit_tests.chosen_tests(["src/testerkit/data/__init__.py"], _TESTS)
    assert chosen == ["tests/test_pkg.py"]


def test_a_changed_test_helper_runs_the_tests_that_name_it() -> None:
    tests = {**_TESTS, "tests/test_live.py": "from tests.test_data.live_streams import a_stream\n"}
    changed = ["tests/test_data/live_streams.py"]
    assert commit_tests.chosen_tests(changed, tests) == ["tests/test_live.py"]


def test_shared_test_setup_or_dependencies_never_run_everything() -> None:
    """Only the merge into main runs the full suite."""
    shared = ["tests/conftest.py", "tests/test_ui/conftest.py", "pyproject.toml", "uv.lock"]
    assert commit_tests.chosen_tests(shared, _TESTS) == []


def test_a_changed_script_runs_the_tests_that_name_its_file() -> None:
    tests = {**_TESTS, "tests/test_gen.py": 'SCRIPT = ROOT / "scripts" / "gen_docs.py"\n'}
    assert commit_tests.chosen_tests(["scripts/gen_docs.py"], tests) == ["tests/test_gen.py"]


def test_a_changed_page_skill_or_agent_brief_runs_the_docs_test() -> None:
    tests = {**_TESTS, **dict.fromkeys(commit_tests.DOCS_TESTS, "a docs test\n")}
    for path in (
        "docs/limits/limits.md",
        "src/testerkit/skills/testerkit-profiles/SKILL.md",
        ".claude/agents/docs-writer.md",
        "tests/dead_names.py",
    ):
        assert commit_tests.chosen_tests([path], tests) == sorted(commit_tests.DOCS_TESTS)


def test_a_changed_reader_runs_the_counts_scan() -> None:
    tests = {**_TESTS, **dict.fromkeys(commit_tests.COUNTS_TESTS, "a counts test\n")}
    for path in (
        "src/testerkit/analysis/metrics.py",
        "src/testerkit/data/exporters/stdf.py",
        "src/testerkit/ui/pages/explore_model.py",
        "src/testerkit/grafana/dashboards/station_comparison.json",
    ):
        assert commit_tests.chosen_tests([path], tests) == sorted(commit_tests.COUNTS_TESTS)


def test_a_changed_page_or_code_runs_the_naming_tests() -> None:
    tests = {**_TESTS, **dict.fromkeys(commit_tests.NAMES_TESTS, "the naming tests\n")}
    for path in (
        "src/testerkit/ui/app.py",
        "docs/_internal/naming.md",
        "editors/vscode/extension.js",
    ):
        assert set(commit_tests.NAMES_TESTS) <= set(commit_tests.chosen_tests([path], tests))


def test_a_change_no_test_names_runs_nothing() -> None:
    assert commit_tests.chosen_tests(["README.md", "src/testerkit/ui/app.py"], _TESTS) == []


def test_the_full_suite_runs_for_a_merge_into_main_or_when_asked() -> None:
    full = commit_tests.runs_everything
    assert full(["--merge"], "main", False)
    assert full([], "main", True)  # finished by `git commit` after conflicts
    assert full(["--all"], "docs/x", False)
    assert not full([], "main", False)
    assert not full(["--merge"], "integrate/x", False)
    assert not full([], "integrate/x", True)
    assert not full(["--merge"], "", False)  # a detached HEAD
