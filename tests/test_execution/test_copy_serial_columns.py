"""The run's station and fixture serial columns land in a stored run (Y61, Y64, Y67).

The inner pytest subprocess inherits our ``TESTERKIT_HOME`` (set in ``conftest.py``); the run is
scoped by a unique ``_TESTERKIT_SESSION_ID`` and read back through the public ``RunsQuery``.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.analysis.runs_query import RunRow, RunsQuery

pytest_plugins = ["pytester"]


@pytest.fixture(autouse=True)
def _remove_com9_holder():
    """The jig test takes a real lock on COM9; its holder file lands in ``TESTERKIT_HOME/locks``
    (the repo root under the suite) and is not removed on release, so remove it here."""
    yield
    holder = Path(os.environ["TESTERKIT_HOME"]) / "locks" / "COM9.holder"
    holder.unlink(missing_ok=True)


_TEST = """
def test_one(context, measure):
    measure("dummy", 1.0)
"""


def _stored_run(session_id: str, *, timeout: float = 30.0) -> RunRow:
    """The run of the session once it has ended (the end carries the folded columns)."""
    deadline = time.monotonic() + timeout
    q = RunsQuery()
    try:
        while time.monotonic() < deadline:
            runs = q.list_for_session(session_id)
            if runs and runs[0].ended_at is not None:
                return runs[0]
            time.sleep(0.2)
    finally:
        q.close()
    raise AssertionError(f"no ended run for session {session_id}")


def _write(pytester: pytest.Pytester, relative: str, text: str) -> None:
    path = pytester.path / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _run(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, *args: str):
    session_id = str(uuid4())
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
    result = pytester.runpytest_subprocess(f"--uut-serial=SN-{uuid4().hex[:8]}", "-q", *args)
    return result, session_id


def test_the_station_copy_serial_is_a_run_column(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytester.makefile(".yaml", testerkit="name: demo\n")
    _write(pytester, "stations/bench.yaml", "instruments:\n  dmm: {type: dmm, mock: true}\n")
    _write(
        pytester,
        "assets/bench_02.yaml",
        "station: bench\nserial_number: 'ST-02'\nlocation: Bay 2\n",
    )
    pytester.makepyfile(_TEST)

    result, session_id = _run(pytester, monkeypatch, "--station-serial=ST-02", "--mock-instruments")

    result.assert_outcomes(passed=1)
    run = _stored_run(session_id)
    assert run.station_definition == "bench"
    assert run.station_serial_number == "ST-02"


def test_the_fixture_copy_serial_is_a_run_column(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytester.makefile(".yaml", testerkit="name: demo\n")
    _write(pytester, "stations/bench.yaml", "instruments:\n  dmm: {type: dmm, mock: true}\n")
    _write(pytester, "fixtures/jig.yaml", "serialized: true\n")
    _write(pytester, "assets/jig_07.yaml", "fixture: jig\nserial_number: 'FX-07'\n")
    pytester.makepyfile(_TEST)

    result, session_id = _run(
        pytester, monkeypatch, "--fixture=jig", "--fixture-serial=FX-07", "--mock-instruments"
    )

    result.assert_outcomes(passed=1)
    run = _stored_run(session_id)
    assert run.fixture_definition == "jig"
    assert run.fixture_serial_number == "FX-07"


def test_an_active_fixtures_reported_serial_fills_the_column_with_no_flag(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Y61/Y67: the fixture's driver reports its serial, so nobody has to type it."""
    pytester.makefile(".yaml", testerkit="name: demo\n")
    _write(pytester, "stations/bench.yaml", "instruments:\n  dmm: {type: dmm, mock: true}\n")
    _write(
        pytester,
        "fixtures/jig.yaml",
        "model: JIG-1\ndriver: jig_driver.Jig\nresource_name: COM9\n",
    )
    _write(
        pytester,
        "jig_driver.py",
        "class Jig:\n"
        "    manufacturer = 'Acme'\n    model = 'JIG-1'\n    serial = 'REPORTED-9'\n"
        "    def __init__(self, resource_name):\n        self.resource_name = resource_name\n"
        "    def disconnect(self):\n        pass\n",
    )
    pytester.makepyfile(
        _TEST.replace("def test_one(context, measure)", "def test_one(context, measure, jig)")
    )

    result, session_id = _run(pytester, monkeypatch, "--fixture=jig")

    result.assert_outcomes(passed=1)
    run = _stored_run(session_id)
    assert run.fixture_definition == "jig"
    assert run.fixture_serial_number == "REPORTED-9"
