"""VS Code shows a test's final attempt (Y221): runs against a real copy of its pytest plugin."""

from __future__ import annotations

import json
import re
import sys
import textwrap
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.test_execution.test_sequence_run import write_project

pytest_plugins = ["pytester"]

Shown = Callable[..., dict[str, tuple[str, str]]]
ADAPTER = Path(__file__).parents[1] / "fixtures" / "vscode_python"

TESTS = textwrap.dedent(
    """
    import pytest

    n = {}

    def attempt(name):
        n[name] = n.get(name, 0) + 1
        return n[name]

    retry = pytest.mark.testerkit_retry(max_retries=2)

    @retry
    def test_assert_then_pass():
        assert attempt("a") > 1

    @retry
    def test_raise_then_pass():
        if attempt("b") == 1:
            raise OSError("timeout")

    @pytest.fixture
    def shaky():
        if attempt("s") == 1:
            raise OSError("setup")

    @retry
    def test_setup_then_pass(shaky):
        pass

    @retry
    def test_always_fails():
        assert not attempt("c"), f"attempt {n['c']}"

    @retry
    def test_always_raises():
        raise OSError(f"attempt {attempt('d')}")

    @pytest.fixture
    def shaky_after():
        yield
        if attempt("t") < 3:
            raise OSError("teardown")

    @pytest.mark.flaky(reruns=3, condition="'teardown' in str(error)")
    def test_an_attempt_that_is_never_logged(shaky_after):
        assert attempt("u") > 1

    @pytest.fixture
    def broken():
        raise OSError("setup")

    def test_setup_error(broken):
        pass

    def test_plain_fail():
        assert False

    def test_plain_error():
        raise OSError("once")

    def test_plain_pass():
        pass

    @pytest.mark.skip
    def test_skipped():
        pass
    """
)

SEQUENCE = """
steps:
  - {name: glitch, test: "tests/test_rail.py::test_assert_then_pass", retry: {max_retries: 2}}
  - {name: fine, test: "tests/test_rail.py::test_plain_pass"}
  - {name: dead, test: "tests/test_rail.py::test_always_raises", retry: {max_retries: 1}}
"""


@pytest.fixture
def shown(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> Shown:
    """Runs pytest with VS Code's plugin; what VS Code gets: test name -> (outcome, text)."""
    pipe = pytester.path / "vscode.pipe"
    monkeypatch.setenv("TEST_RUN_PIPE", str(pipe))

    class Close:
        """The extension's plugin keeps its state in its module and its file open."""

        def pytest_unconfigure(self, config: pytest.Config) -> None:
            vars(config.pluginmanager.get_plugin("vscode_pytest"))["__writer"].close()

    def run(*args: str) -> dict[str, tuple[str, str]]:
        monkeypatch.delitem(sys.modules, "vscode_pytest", raising=False)
        pytester.syspathinsert(ADAPTER)
        pytester.runpytest("-p", "vscode_pytest", *args, plugins=[Close()])
        results: dict[str, tuple[str, str]] = {}
        header = r"content-length: \d+\s+content-type: application/json\s+"
        for body in re.split(header, pipe.read_text())[1:]:
            for test, result in (json.loads(body)["params"].get("result") or {}).items():
                name = test.rpartition("::")[2]
                assert name not in results, f"two results for {name}"
                results[name] = (result["outcome"], f"{result['message']} {result['traceback']}")
        return results

    return run


def test_vscode_gets_each_tests_final_attempt(pytester: pytest.Pytester, shown: Shown) -> None:
    write_project(pytester, SEQUENCE, test_src=TESTS)
    results = shown("tests")
    assert {name: outcome for name, (outcome, _) in results.items()} == {
        "test_assert_then_pass": "success",
        "test_raise_then_pass": "success",
        "test_setup_then_pass": "success",
        "test_always_fails": "failure",
        "test_always_raises": "error",
        "test_an_attempt_that_is_never_logged": "success",
        "test_setup_error": "error",
        "test_plain_fail": "failure",
        "test_plain_error": "failure",
        "test_plain_pass": "success",
        "test_skipped": "skipped",
    }
    assert "attempt 3" in results["test_always_fails"][1]
    assert "attempt 3" in results["test_always_raises"][1]


def test_vscode_gets_a_steps_final_attempt(pytester: pytest.Pytester, shown: Shown) -> None:
    write_project(pytester, SEQUENCE, test_src=TESTS)
    results = shown("--sequence", "buck")
    assert {name: outcome for name, (outcome, _) in results.items()} == {
        "glitch": "success",
        "fine": "success",
        "dead": "error",
    }
    assert "attempt 2" in results["dead"][1]


def test_an_extension_without_those_functions_is_left_alone(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delitem(sys.modules, "vscode_pytest", raising=False)
    write_project(pytester, SEQUENCE, test_src=TESTS)
    pytester.makepyfile(vscode_pytest="def pytest_exception_interact(node, call, report): pass")
    pytester.syspathinsert()
    result = pytester.runpytest("-p", "vscode_pytest", "--sequence", "buck")
    outcomes = result.parseoutcomes()
    assert (outcomes["passed"], outcomes["failed"], outcomes["rerun"]) == (2, 1, 2)
