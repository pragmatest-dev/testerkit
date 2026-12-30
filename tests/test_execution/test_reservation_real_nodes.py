"""A test reserves what it takes before its fixtures set up, under the nodes pytest collects.

A sequence whose steps come from several files and classes still reserves each step's roles
(its function arguments and its class's ``usefixtures``) before any of the step's fixtures
run, and a plain run of the same files still groups the tests of one class under one class
step.

Pytester subprocess runs write to the project data dir;
runs are found by a unique ``--uut-serial-number``.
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

    def test_bare(context):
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
            or any(h.taken for h in item.stash.get(hooks._CLASS_HOLD, []))
            or item.session.stash.get(hooks._STEP_HOLD, None) is not None
        )
        with open(os.environ["HOLD_LOG"], "a") as log:
            log.write(f"{item.name}:{held}\\n")
        # Which of the roles the sequences reserve are held, by the step's path.
        pool = hooks._run_pool(item.config)
        path = hooks._step_key(item)
        with open(os.environ["RESERVE_LOG"], "a") as log:
            log.write(
                f"{path}:dmm_b={pool.holds_reservation('dmm_b')}"
                f":dmm={pool.holds_reservation('dmm')}\\n"
            )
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
    monkeypatch.setenv("RESERVE_LOG", str(pytester.path / "reserved.log"))
    return log


def test_every_step_of_a_sequence_over_several_files_and_classes_reserves_before_setup(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also: what the launched sequence's `reserve:` names is kept for every step, and what a
    called sequence's names is kept for its steps only (mapped through the call's `roles:`)."""
    log = _project(
        pytester,
        monkeypatch,
        f"""
{DEFAULTS}
reserve: [dmm_b]
steps:
  - {{name: one, test: "tests/test_rail.py::TestHolds::test_one"}}
  - {{name: two, test: "tests/test_rail.py::TestHolds::test_two"}}
  - {{name: other, test: "tests/test_b.py::TestOther::test_x"}}
  - {{name: plain, test: "tests/test_b.py::test_plain"}}
  - {{name: before, test: "tests/test_b.py::test_bare"}}
  - {{name: inner, sequence: inner, roles: {{meter: dmm}}}}
  - {{name: after, test: "tests/test_b.py::test_bare"}}
""",
    )
    (pytester.path / "sequences" / "inner.yaml").write_text(
        "reserve: [meter]\nsteps:\n  - {name: bare, test: 'tests/test_b.py::test_bare'}\n"
        "  - {name: bare2, test: 'tests/test_b.py::test_bare'}\n"
    )
    result, _, rows = run_sequence(pytester, *ARGS, want=9)
    result.assert_outcomes(passed=8)
    assert [r.step_name for r in rows if "/" not in (r.step_path or "")][:4] == [
        "one",
        "two",
        "other",
        "plain",
    ]
    assert sorted(log.read_text().split()) == [
        "after:False",
        "before:False",
        "inner/bare2:False",
        "inner/bare:True",
        "one:True",
        "other:True",
        "plain:True",
        "two:True",
    ]
    reserved = dict(
        line.split(":", 1) for line in (pytester.path / "reserved.log").read_text().split()
    )
    # dmm_b is held through the whole run; dmm is held only by the call's steps, and by the
    # steps that take it themselves.
    assert all("dmm_b=True" in value for value in reserved.values()), reserved
    assert reserved["inner/bare"].endswith("dmm=True"), reserved
    assert reserved["inner/bare2"].endswith("dmm=True"), reserved
    assert reserved["before"].endswith("dmm=False"), reserved
    assert reserved["after"].endswith("dmm=False"), reserved


def test_tests_of_one_class_are_still_one_class_step(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = _project(pytester, monkeypatch, DEFAULTS)
    serial = "class-grouping-" + pytester.path.name
    result = run_pytest(
        pytester,
        "--station-definition=bench",
        "--mock-instruments",
        f"--uut-serial-number={serial}",
        "tests/test_rail.py",
        "tests/test_b.py",
    )
    result.assert_outcomes(passed=5)
    _, rows = read_back(serial, want=7)
    paths = sorted(r.step_path or "" for r in rows)
    assert paths == [
        "TestHolds",
        "TestHolds/test_one",
        "TestHolds/test_two",
        "TestOther",
        "TestOther/test_x",
        "test_bare",
        "test_plain",
    ]
    assert sorted(log.read_text().split()) == [
        "test_bare:False",
        "test_one:True",
        "test_plain:True",
        "test_two:True",
        "test_x:True",
    ]


OPPOSITE = textwrap.dedent(
    """
    import pytest

    @pytest.mark.usefixtures("dmm")
    class TestDmmThenB:
        def test_x(self, context, dmm_b):
            pass

    @pytest.mark.usefixtures("dmm_b")
    class TestBThenDmm:
        def test_y(self, context, dmm):
            pass
    """
)


def test_two_classes_that_keep_and_take_in_opposite_orders_are_refused_before_anything_runs(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(pytester, monkeypatch, DEFAULTS)
    (pytester.path / "tests" / "test_opposite.py").write_text(OPPOSITE)
    result = run_pytest(
        pytester,
        "--station-definition=bench",
        "--mock-instruments",
        f"--uut-serial-number=opposite-{pytester.path.name}",
        "tests/test_opposite.py",
    )
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    out = result.stdout.str()
    assert "opposite orders" in out
    assert "the class `TestDmmThenB` keeps" in out and "the class `TestBThenDmm` keeps" in out
    assert "test_x` takes" in out and "test_y` takes" in out
    assert not (pytester.path / "holds.log").exists()


ACROSS_SITES = textwrap.dedent(
    """
    import pytest

    @pytest.mark.usefixtures("dmm")
    class TestKeepsDmm:
        def test_x(self, context, pins):
            pass

    @pytest.mark.usefixtures("dmm_b")
    class TestKeepsB:
        def test_y(self, context, pins):
            pass
    """
)

TWO_SITES = """\
connections: {}
sites:
  - name: left
    connections:
      v: {instrument_role: dmm, instrument_channel: "1", uut_pin: TP1}
  - name: right
    connections:
      v: {instrument_role: dmm_b, instrument_channel: "1", uut_pin: TP1}
"""


def test_a_loop_that_only_appears_across_sites_is_refused_before_the_run(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each site alone keeps and takes in one order; together the orders are opposite."""
    _project(pytester, monkeypatch, DEFAULTS)
    (pytester.path / "tests" / "test_across.py").write_text(ACROSS_SITES)
    (pytester.path / "fixtures").mkdir(exist_ok=True)
    (pytester.path / "fixtures" / "two.yaml").write_text(TWO_SITES)
    result = run_pytest(
        pytester,
        "--station-definition=bench",
        "--fixture-definition=two",
        "--mock-instruments",
        f"--uut-serial-numbers=a-{pytester.path.name},b-{pytester.path.name}",
        "tests/test_across.py",
    )
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    out = result.stdout.str()
    assert "opposite orders" in out
    assert "TestKeepsDmm" in out and "TestKeepsB" in out
