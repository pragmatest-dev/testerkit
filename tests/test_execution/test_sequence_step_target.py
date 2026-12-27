"""A step's ``test:`` names a test: a function, or a method of a class."""

from __future__ import annotations

import pytest

from testerkit.cli.validate import _test_loader
from testerkit.config_errors import ConfigError
from testerkit.execution.sequence import check_sequence
from testerkit.execution.test_source import source_loader
from testerkit.pytest_plugin.step_code import code_layers, import_step_test
from testerkit.store import load_sequence
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import write_project

pytest_plugins = ["pytester"]

CLASS_SRC = """
class TestGroup:
    def test_bad(self):
        raise AssertionError("never ran")
"""


def test_a_step_that_names_a_class_stops_before_the_first_test(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        "steps:\n  - name: group\n    test: tests/test_rail.py::TestGroup\n",
        test_src=CLASS_SRC,
    )
    result = run_pytest(pytester, "--sequence", "buck")
    assert result.ret != 0
    out = result.stdout.str() + result.stderr.str()
    assert "steps.group.test" in out
    assert "is a class, not a test" in out
    assert "tests/test_rail.py::TestGroup::test_bad" in out
    assert "passed" not in out


NESTED_AND_INHERITED = """
class Checks:
    def test_from_base(self):
        pass


class TestDerived(Checks):
    pass


class TestOuter:
    class TestInner:
        def test_x(self):
            pass


class Supply:
    def __init__(self):
        pass
"""


@pytest.mark.parametrize(
    ("target", "advice"),
    [
        ("TestDerived", "tests/test_rail.py::TestDerived::test_from_base"),
        ("TestOuter::TestInner", "move `TestInner` to the top level of the file"),
    ],
)
def test_the_advice_for_a_class_names_only_what_can_be_named(
    pytester: pytest.Pytester, target: str, advice: str
) -> None:
    write_project(
        pytester,
        f"steps:\n  - name: group\n    test: tests/test_rail.py::{target}\n",
        test_src=NESTED_AND_INHERITED,
    )
    result = run_pytest(pytester, "--sequence", "buck")
    out = result.stdout.str() + result.stderr.str()
    assert advice in out, out
    path = pytester.path / "sequences" / "buck.yaml"
    with pytest.raises(ConfigError) as refused:
        check_sequence(load_sequence(path), path, source_loader(pytester.path))
    assert "is a class, not a test" in str(refused.value)
    assert "test_name" not in str(refused.value)


def test_an_action_may_name_a_class(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        "steps:\n  - name: power\n    action: tests/test_rail.py::Supply\n",
        test_src=NESTED_AND_INHERITED,
    )
    result = run_pytest(pytester, "--sequence", "buck")
    result.assert_outcomes(passed=1)
    path = pytester.path / "sequences" / "buck.yaml"
    for load in (
        source_loader(pytester.path),
        _test_loader(pytester.path, import_step_test, code_layers),
    ):
        check_sequence(load_sequence(path), path, load)
