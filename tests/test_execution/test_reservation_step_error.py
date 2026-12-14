"""A refused reservation is a recorded step error; steps reserve in resource order."""

from __future__ import annotations

import textwrap
import time
import uuid

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from tests.test_execution.test_sequence_roles import ARGS, CONFTEST, ROLE_TEST, STATION
from tests.test_execution.test_sequence_run import write_project
from tests.test_execution.test_sequence_sweeps import DEFAULTS

pytest_plugins = ["pytester"]

REFUSE = textwrap.dedent(
    """
    from testerkit.instruments import pool as _pool
    from testerkit.instruments.locks import ResourceInUse

    def _refuse(self, role, timeout=0, **kw):
        if kw.get("step_index") == 0:
            raise ResourceInUse("FAKE::A")

    _pool.InstrumentPool.reserve = _refuse
    """
)

SEQUENCE = f"""
{DEFAULTS}
steps:
  - name: meter_a
    test: tests/test_rail.py::test_rail
  - name: meter_b
    test: tests/test_rail.py::test_rail
    roles: {{dmm: dmm_b}}
    params: {{expected: dmm_b}}
"""


def _run_rows(serial: str):
    runs = []
    for _ in range(100):
        with RunsQuery() as rq:
            runs = rq.list_recent(limit=1, serial=serial)
        if runs and runs[0].outcome:
            break
        time.sleep(0.1)
    assert runs, "no run row"
    time.sleep(3)  # the run row settles after its steps
    with RunsQuery() as rq:
        run = rq.list_recent(limit=1, serial=serial)[0]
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
    pytester.runpytest_subprocess(*ARGS, f"--uut-serial={serial}")
    run, rows = _run_rows(serial)
    by_name = {r.step_path: r for r in rows}
    refused = by_name["meter_a"]
    assert refused.outcome == "errored"
    assert "resource unavailable" in (refused.message or "")
    assert by_name["meter_b"].outcome == "passed"
    assert run.outcome != "passed"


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
    pytester.runpytest_subprocess(
        "--station=order", "--mock-instruments", f"--uut-serial={uuid.uuid4().hex}"
    )
    taken = [line.split() for line in order_file.read_text().splitlines()]
    assert [role for role, _ in taken] == ["b_second", "a_first"]
    assert {timeout for _, timeout in taken} == {"-1"}  # no limit
