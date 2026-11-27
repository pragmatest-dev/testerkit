"""A measurement taken through a fixture connection records ``instrument_role``.

The measurement carries the role name only; the resource lives on the run's
``instruments[]`` entry for that role. The inner pytest subprocess inherits our
``TESTERKIT_HOME`` (set in ``conftest.py``); the run is scoped by a unique
``_TESTERKIT_SESSION_ID`` and read back through the public stores.
"""

from __future__ import annotations

import textwrap
import time
from uuid import uuid4

import pyarrow.parquet as pq
import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from tests.test_execution.profile_support import write_default_profile

# Resolved once at import, from the repo's own cwd; the pytester run changes cwd.
_CANONICAL = resolve_data_dir()

pytest_plugins = ["pytester"]


def _ended_run_id(session_id: str, *, timeout: float = 15.0) -> str | None:
    deadline = time.monotonic() + timeout
    q = RunsQuery()
    try:
        while time.monotonic() < deadline:
            runs = q.list_for_session(session_id)
            if runs and runs[0].ended_at is not None:
                return runs[0].run_id
            time.sleep(0.2)
    finally:
        q.close()
    return None


def test_fixture_connection_measurement_reads_back_instrument_role(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytester.makefile(".yaml", testerkit="name: demo\n")
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "mini.yaml").write_text(
        textwrap.dedent(
            """
            name: Mini Part
            revision: A
            characteristics:
              rail_3v3:
                function: dc_voltage
                direction: output
                unit: V
                pin: TP_VOUT
                bands:
                  - value: 3.3
            pins:
              TP_VOUT:
                designator: TP2
                net: VOUT_3V3
            """
        )
    )
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "mini.yaml").write_text(
        textwrap.dedent(
            """
            name: Mini Fixture
            part_id: mini
            connections:
              vout_measure:
                name: vout_measure
                uut_pin: TP_VOUT
                net: VOUT_3V3
                instrument: dmm
                instrument_channel: '2'
                instrument_terminal: hi
            """
        )
    )
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "station.yaml").write_text(
        textwrap.dedent(
            """
            name: Test Station
            instruments:
              dmm:
                type: dmm
                driver: builtins.object
                resource_name: "FAKE::ADDR"
            """
        )
    )
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rail(verify, context, dmm):
                for conn in context.connections:
                    verify("v_rail", 3.30)
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            tests:
              test_rail:
                characteristics: [rail_3v3]
                limits:
                  v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
            """
        ),
    )
    session_id = str(uuid4())
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
    result = pytester.runpytest_subprocess(
        f"--uut-serial=SN-{uuid4().hex[:8]}",
        "--fixture=fixtures/mini.yaml",
        "--station=station",
        "--mock-instruments",
        "-q",
    )
    result.assert_outcomes(passed=1)

    run_id = _ended_run_id(session_id)
    assert run_id is not None, f"no run materialized for session {session_id}"

    store = RunStore()
    try:
        deadline = time.monotonic() + 15.0
        rows: list = []
        run_file = None
        while time.monotonic() < deadline:
            rows = [m for m in store.get_measurements(run_id) if m["measurement_name"] == "v_rail"]
            run_file = next((_CANONICAL / "runs").rglob(f"*_{run_id[:8]}*.parquet"), None)
            if rows and run_file is not None:
                break
            time.sleep(0.2)
    finally:
        store.close()
    assert len(rows) == 1
    assert rows[0]["instrument_role"] == "dmm"
    assert rows[0]["characteristic"] == "rail_3v3"
    assert "instrument_resource" not in rows[0]
    assert "instrument_name" not in rows[0]
    assert run_file is not None
    entries = [
        e
        for row in pq.read_table(run_file, columns=["instruments"]).to_pylist()
        for e in (row["instruments"] or [])
    ]
    dmm = [e for e in entries if e["role"] == "dmm"]
    assert dmm, f"no instruments[] entry for role dmm in {entries}"
    assert dmm[0]["resource_name"] == "FAKE::ADDR"
