"""A test reserves what it takes before its fixtures set up, under the nodes pytest collects.

A sequence whose steps come from several files and classes still reserves each step's roles
(its function arguments and its class's ``usefixtures``) before any of the step's fixtures
run, and a plain run of the same files still groups the tests of one class under one class
step.

Pytester subprocess runs write to the project data dir; runs are found by a unique ``--uut-serial``.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_roles import ARGS, STATION
from tests.test_execution.test_sequence_run import read_back, run_sequence, write_project
from tests.test_execution.test_sequence_sweeps import DEFAULTS

pytest_plugins = ["pytester"]

TEST_A = textwrap.dedent(
    """
    import pytest

    @pytest.mark.usefixtures("dmm")
    class TestHolds:
        def test_one(self, context):
            pass

        def test_two(self, context, dmm_b):
            pass
    """
)

TEST_B = textwrap.dedent(
    """
    class TestOther:
        def test_x(self, context, dmm_b):
            pass

    def test_plain(context, dmm):
        pass
    """
)

# Logs, for each test, whether its reservation (its own, its class's or its step's) was already
# held when its first setup fixture ran.
CONFTEST = textwrap.dedent(
    """
    import os
    import pytest
    from testerkit.pytest_plugin import hooks

    @pytest.fixture(autouse=True)
    def _log_reservation(request):
        item = request.node
        held = (
            item.stash.get(hooks._ITEM_HOLD, None) is not None
            or item.stash.get(hooks._CLASS_HOLD, None) is not None
            or item.session.stash.get(hooks._STEP_HOLD, None) is not None
        )
        with open(os.environ["HOLD_LOG"], "a") as log:
            log.write(f"{item.name}:{held}\\n")
        yield
    """
)


def _project(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, sequence: str) -> Path:
    write_project(pytester, sequence, test_src=TEST_A)
    (pytester.path / "tests" / "test_b.py").write_text(TEST_B)
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(STATION)
    pytester.makeconftest(CONFTEST)
    log = pytester.path / "holds.log"
    monkeypatch.setenv("HOLD_LOG", str(log))
    return log


def test_every_step_of_a_sequence_over_several_files_and_classes_reserves_before_setup(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = _project(
        pytester,
        monkeypatch,
        f"""
{DEFAULTS}
steps:
  - {{name: one, test: "tests/test_rail.py::TestHolds::test_one"}}
  - {{name: two, test: "tests/test_rail.py::TestHolds::test_two"}}
  - {{name: other, test: "tests/test_b.py::TestOther::test_x"}}
  - {{name: plain, test: "tests/test_b.py::test_plain"}}
""",
    )
    result, _, rows = run_sequence(pytester, *ARGS, want=4)
    result.assert_outcomes(passed=4)
    assert [r.step_name for r in rows] == ["one", "two", "other", "plain"]
    assert sorted(log.read_text().split()) == [
        "one:True",
        "other:True",
        "plain:True",
        "two:True",
    ]


def test_tests_of_one_class_are_still_one_class_step(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = _project(pytester, monkeypatch, DEFAULTS)
    serial = "class-grouping-" + pytester.path.name
    result = run_pytest(
        pytester,
        "--station=bench",
        "--mock-instruments",
        f"--uut-serial={serial}",
        "tests/test_rail.py",
        "tests/test_b.py",
    )
    result.assert_outcomes(passed=4)
    _, rows = read_back(serial, want=6)
    paths = sorted(r.step_path or "" for r in rows)
    assert paths == [
        "TestHolds",
        "TestHolds/test_one",
        "TestHolds/test_two",
        "TestOther",
        "TestOther/test_x",
        "test_plain",
    ]
    assert sorted(log.read_text().split()) == [
        "test_one:True",
        "test_plain:True",
        "test_two:True",
        "test_x:True",
    ]
