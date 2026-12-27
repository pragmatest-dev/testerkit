"""Which tests a commit runs (``scripts/commit_tests.py``)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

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


def test_a_changed_module_runs_the_tests_that_name_it_either_way() -> None:
    chosen = commit_tests.chosen_tests(["src/testerkit/data/run_store.py"], _TESTS)
    assert chosen == ["tests/test_pkg.py", "tests/test_store.py"]


def test_a_changed_test_file_runs_itself() -> None:
    assert commit_tests.chosen_tests(["tests/test_other.py"], _TESTS) == ["tests/test_other.py"]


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
    tests = {**_TESTS, commit_tests.DOCS_TEST: "the docs test\n"}
    for path in (
        "docs/limits/limits.md",
        "src/testerkit/skills/testerkit-profiles/SKILL.md",
        ".claude/agents/docs-writer.md",
    ):
        assert commit_tests.chosen_tests([path], tests) == [commit_tests.DOCS_TEST]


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
