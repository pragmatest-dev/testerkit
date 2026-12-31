"""A refused reservation is a recorded step error; steps reserve in resource order."""

from __future__ import annotations

import textwrap
import time
import uuid

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_roles import ARGS, CONFTEST, ROLE_TEST, STATION
from tests.test_execution.test_sequence_run import write_project
from tests.test_execution.test_sequence_sweeps import DEFAULTS

pytest_plugins = ["pytester"]

REFUSE = textwrap.dedent(
    """
    from testerkit.instruments import pool as _pool
    from testerkit.instruments.locks import ReservationError

    # With no time limit the real path never raises ResourceInUse; the errors it does
    # raise are a served reserve that fails (server error, server gone) and the lock
    # library's deadlock refusal, all surfaced as ReservationError.
    def _refuse(self, role, timeout=0, **kw):
        if kw.get("step_index") == 0:
            raise ReservationError("instrument server went away")

    _pool.InstrumentPool.reserve = _refuse
    """
)

SEQUENCE = f"""
{DEFAULTS}
steps:
  - name: meter_a
    test: tests/test_rail.py::test_rail
    on_error: continue
  - name: meter_b
    test: tests/test_rail.py::test_rail
    roles: {{dmm: dmm_b}}
    params: {{expected: dmm_b}}
"""


def _run_rows(serial: str):
    runs = []
    for _ in range(100):
        with RunsQuery() as rq:
            runs = rq.list_recent(limit=1, uut_serial_number=serial)
        if runs and runs[0].outcome:
            break
        time.sleep(0.1)
    assert runs, "no run row"
    time.sleep(3)  # the run row settles after its steps
    with RunsQuery() as rq:
        run = rq.list_recent(limit=1, uut_serial_number=serial)[0]
    assert run.run_id is not None
    with StepsQuery() as sq:
        rows = sq.list_for_run(run.run_id)
    return run, rows


def test_refused_reservation_is_a_step_error(pytester: pytest.Pytester) -> None:
    write_project(pytester, SEQUENCE, test_src=ROLE_TEST)
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(STATION)
    pytester.makeconftest(CONFTEST + REFUSE)
    serial = uuid.uuid4().hex
    run_pytest(pytester, *ARGS, f"--uut-serial-number={serial}")
    run, rows = _run_rows(serial)
    by_name = {r.step_path: r for r in rows}
    refused = by_name["meter_a"]
    assert refused.outcome == "errored"
    assert "resource unavailable" in (refused.message or "")
    assert by_name["meter_b"].outcome == "passed"
    assert run.outcome != "passed"


RELEASES = textwrap.dedent(
    """
    import os
    from testerkit.instruments import pool as _pool
    from testerkit.pytest_plugin import hooks as _hooks

    _release = _pool.InstrumentPool.release_reservation

    def _record(self, role, **kw):
        with open(os.environ["RELEASE_FILE"], "a") as f:
            f.write(f"{role}\\n")
        return _release(self, role, **kw)

    _pool.InstrumentPool.release_reservation = _record

    def _boom(*args, **kwargs):
        raise OSError("step setup failed")

    _hooks._start_item_step = _boom
    """
)


def test_reservations_are_released_when_step_setup_raises(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    station = textwrap.dedent(
        """
        name: Release
        instruments:
          dmm:
            type: dmm
            mock: true
            resource_name: AAA::FIRST
        """
    )
    pytester.makepyfile(
        test_release="""
        def test_uses_dmm(dmm):
            assert True
        """
    )
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "release.yaml").write_text(station)
    pytester.makeconftest(RELEASES)
    release_file = pytester.path / "released.txt"
    monkeypatch.setenv("RELEASE_FILE", str(release_file))
    run_pytest(
        pytester,
        "--station-definition=release",
        "--mock-instruments",
        f"--uut-serial-number={uuid.uuid4().hex}",
    )
    assert release_file.read_text().split() == ["dmm"]


ORDER = textwrap.dedent(
    """
    import os
    from testerkit.instruments import pool as _pool

    _real = _pool.InstrumentPool.reserve

    def _record(self, role, timeout=0, **kw):
        with open(os.environ["ORDER_FILE"], "a") as f:
            f.write(f"{role} {timeout}\\n")
        return _real(self, role, timeout, **kw)

    _pool.InstrumentPool.reserve = _record
    """
)


def test_step_reserves_roles_in_resource_order(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    station = textwrap.dedent(
        """
        name: Order
        instruments:
          a_first:
            type: dmm
            mock: true
            resource_name: ZZZ::LAST
          b_second:
            type: dmm
            mock: true
            resource_name: AAA::FIRST
        """
    )
    pytester.makepyfile(
        test_order="""
        def test_both(a_first, b_second):
            assert True
        """
    )
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "order.yaml").write_text(station)
    pytester.makeconftest(ORDER)
    order_file = pytester.path / "order.txt"
    monkeypatch.setenv("ORDER_FILE", str(order_file))
    run_pytest(
        pytester,
        "--station-definition=order",
        "--mock-instruments",
        f"--uut-serial-number={uuid.uuid4().hex}",
    )
    taken = [line.split() for line in order_file.read_text().splitlines()]
    assert [role for role, _ in taken] == ["b_second", "a_first"]
    assert {timeout for _, timeout in taken} == {"0"}  # tried together without waiting


FAILS = textwrap.dedent(
    """
    import os
    from testerkit.instruments import pool as _pool
    from testerkit.instruments.locks import ReservationError

    _KINDS = {
        "reservation": ReservationError("instrument server went away"),
        "eof": EOFError("server went away"),
        "runtime": RuntimeError("server said no"),
        "silent": KeyError(),
    }

    def _refuse(self, role, timeout=0, **kw):
        raise _KINDS[os.environ["REFUSE_KIND"]]

    _pool.InstrumentPool.reserve = _refuse
    """
)
FAIL_STATION = textwrap.dedent(
    """
    name: Refuse
    instruments:
      dmm:
        type: dmm
        mock: true
        resource_name: AAA::FIRST
    """
)


@pytest.mark.parametrize("kind", ["reservation", "eof", "runtime", "silent"])
@pytest.mark.parametrize("first", [True, False], ids=["first_test", "later_test"])
def test_every_reservation_failure_is_one_errored_step(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, kind: str, first: bool
) -> None:
    """Any error while reserving, on the first test or a later one, is one setup error and one
    errored step "resource unavailable"; the run does not end early or read as done."""
    pytester.makepyfile(
        test_refuse="""
        def test_before():
            pass

        def test_needs_dmm(dmm):
            raise AssertionError("must not run")

        def test_after():
            pass
        """
        if not first
        else """
        def test_needs_dmm(dmm):
            raise AssertionError("must not run")

        def test_after():
            pass
        """
    )
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "refuse.yaml").write_text(FAIL_STATION)
    pytester.makeconftest(FAILS)
    monkeypatch.setenv("REFUSE_KIND", kind)
    serial = uuid.uuid4().hex
    result = run_pytest(
        pytester,
        "--station-definition=refuse",
        "--mock-instruments",
        f"--uut-serial-number={serial}",
        "-p",
        "no:randomly",
    )
    result.assert_outcomes(passed=2 if not first else 1, errors=1)
    output = result.stdout.str()
    assert "resource unavailable" in output
    assert "KeyError: <" not in output and "ERROR at teardown" not in output
    run, rows = _run_rows(serial)
    refused = [r for r in rows if (r.step_path or "").endswith("test_needs_dmm")]
    assert len(refused) == 1 and refused[0].outcome == "errored"
    assert "resource unavailable" in (refused[0].message or "")
    assert not any("ended before it started" in (r.message or "") for r in rows)
    assert run.outcome == "errored"


FAIL_ONCE = textwrap.dedent(
    """
    from testerkit.instruments import pool as _pool
    from testerkit.instruments.locks import ReservationError

    _reserve = _pool.InstrumentPool.reserve
    _calls = [0]

    def _once(self, role, *args, **kw):
        _calls[0] += 1
        if _calls[0] == 1:
            raise ReservationError("server hiccup")
        return _reserve(self, role, *args, **kw)

    _pool.InstrumentPool.reserve = _once
    """
)


def _failing_once(pytester: pytest.Pytester, tests: str) -> pytest.RunResult:
    pytester.makepyfile(test_once=tests)
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "refuse.yaml").write_text(FAIL_STATION)
    pytester.makeconftest(FAIL_ONCE)
    return run_pytest(
        pytester,
        "--station-definition=refuse",
        "--mock-instruments",
        f"--uut-serial-number={uuid.uuid4().hex}",
        "-p",
        "no:randomly",
    )


def test_a_failed_reservation_spares_the_other_parameter_values(pytester: pytest.Pytester) -> None:
    result = _failing_once(
        pytester,
        """
        import pytest

        @pytest.mark.parametrize("v", [1, 2, 3])
        def test_x(dmm, v):
            assert dmm is not None
        """,
    )
    result.assert_outcomes(passed=2, errors=1)


def test_a_failed_reservation_spares_the_rerun(pytester: pytest.Pytester) -> None:
    result = _failing_once(
        pytester,
        """
        import pytest

        @pytest.mark.flaky(reruns=1)
        def test_x(dmm):
            assert dmm is not None
        """,
    )
    assert "1 passed, 1 rerun" in result.stdout.str()


def test_a_malformed_skip_mark_is_pytests_own_single_error(pytester: pytest.Pytester) -> None:
    result = _failing_once(
        pytester,
        """
        import pytest

        def test_before():
            pass

        @pytest.mark.skip(True, "x", foo=1)
        def test_x(dmm):
            pass
        """,
    )
    result.assert_outcomes(passed=1, errors=1)
    assert "KeyError" not in result.stdout.str()


_WIDE_FIXTURES = """
import pytest

@pytest.fixture(scope="session")
def sess():
    print("LOG s+")
    yield
    print("LOG s-")

@pytest.fixture(scope="module")
def mod():
    print("LOG m+")
    yield
    print("LOG m-")

@pytest.fixture(scope="class")
def kls():
    print("LOG c+")
    yield
    print("LOG c-")

class TestK:
    @pytest.mark.flaky(reruns=2)
    def test_x(self, sess, mod, kls, dmm):
        assert dmm is not None
"""


def test_every_fixture_the_rerun_sets_up_is_torn_down(pytester: pytest.Pytester) -> None:
    """A reservation that fails once, then a rerun: the class, module and session fixtures
    the rerun sets up are torn down (a supply they switched on would stay on)."""
    pytester.makepyfile(test_wide=_WIDE_FIXTURES)
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "refuse.yaml").write_text(FAIL_STATION)
    pytester.makeconftest(FAIL_ONCE)
    result = run_pytest(
        pytester,
        "--station-definition=refuse",
        "--mock-instruments",
        f"--uut-serial-number={uuid.uuid4().hex}",
        "-p",
        "no:randomly",
        "-s",
    )
    assert "1 passed, 1 rerun" in result.stdout.str()
    log = [line.split()[-1] for line in result.stdout.lines if "LOG " in line]
    assert log == ["s+", "m+", "c+", "c-", "m-", "s-"], log
