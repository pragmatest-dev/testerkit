"""The Grafana pgwire server answers from the daemons' indexes (``grafana/server.py``).

``route`` decides which store answers a statement and wraps it in the views the
bundled dashboards query (``measurement_values``, ``runs``, ``events``,
``channels`` ...).  The end-to-end test writes one run with the official writer,
tells the runs daemon about it, and reads it back through ``DaemonQueries`` --
the same path a Grafana panel takes, without any data file being read by the
Grafana server itself.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import UUT, Measurement, Outcome, TestRun, TestStep, TestVector
from testerkit.data.run_store import RunStore
from testerkit.grafana.server import _VIEW_SQL, DaemonQueries, route

_DASHBOARDS = Path(__file__).parent.parent / "src" / "testerkit" / "grafana" / "dashboards"


def test_route_wraps_the_named_tables_and_picks_the_store() -> None:
    routed = route("SELECT count(*) FROM runs WHERE outcome = 'passed'")
    assert routed is not None
    store, sql = routed
    assert store == "runs"
    assert sql.startswith("WITH runs AS (")
    assert sql.endswith("SELECT count(*) FROM runs WHERE outcome = 'passed'")
    events = route("SELECT * FROM events LIMIT 5")
    channels = route("SELECT avg(value) FROM channels")
    assert events is not None and events[0] == "events"
    assert channels is not None and channels[0] == "channels"


def test_route_leaves_session_statements_to_the_local_session() -> None:
    assert route("SET search_path='main'") is None
    assert route("SELECT 1") is None


def test_route_merges_with_an_existing_with_clause() -> None:
    routed = route("WITH x AS (SELECT 1) SELECT * FROM runs, x")
    assert routed is not None
    _, sql = routed
    assert sql.count("WITH") == 1 and ", x AS (SELECT 1)" in sql


def test_route_refuses_a_query_across_two_stores() -> None:
    with pytest.raises(ValueError, match="one store"):
        route("SELECT * FROM events e JOIN runs r ON r.run_id = e.run_id")


def test_measurement_values_defined_before_the_measurements_it_reads() -> None:
    order = list(_VIEW_SQL)
    assert order.index("measurement_values") < order.index("measurements")


def test_every_bundled_dashboard_query_routes_to_one_store() -> None:
    queries = 0
    for dash in _DASHBOARDS.glob("*.json"):
        for panel in json.loads(dash.read_text()).get("panels", []):
            for target in panel.get("targets", []):
                sql = target.get("rawSql")
                if sql:
                    route(sql)  # raises if one statement spans two stores
                    queries += 1
    assert queries > 20


def test_a_run_is_served_from_the_daemon_index() -> None:
    data_dir = resolve_data_dir()
    serial = f"GRAFANA-{uuid4().hex[:10]}"
    run = TestRun(
        uut=UUT(uut_serial_number=serial, uut_part_number="PN-1"),
        test_phase="production",
        outcome=Outcome.PASSED,
        steps=[
            TestStep(
                name="rail",
                outcome=Outcome.PASSED,
                vectors=[
                    TestVector(
                        index=0,
                        outcome=Outcome.PASSED,
                        measurements=[
                            Measurement(
                                name="vout",
                                value=3.3,
                                unit="V",
                                limit_low=3.1,
                                limit_high=3.5,
                                outcome=Outcome.PASSED,
                            )
                        ],
                    )
                ],
            )
        ],
    )
    path = ParquetBackend(data_dir=data_dir).save_test_run(run)
    store = RunStore()
    try:
        store.notify_new_run(path)
    finally:
        store.close()

    queries = DaemonQueries(data_dir)
    sql = (
        "SELECT measurement_name, value, outcome, units, limit_low, limit_high, "
        f"uut_serial_number FROM measurement_values WHERE uut_serial_number = '{serial}'"
    )
    deadline = time.monotonic() + 30
    table = queries.query(sql)
    while (table is None or table.num_rows == 0) and time.monotonic() < deadline:
        time.sleep(0.2)
        table = queries.query(sql)
    assert table is not None and table.num_rows == 1
    row = table.to_pylist()[0]
    assert row["measurement_name"] == "vout"
    assert row["value"] == 3.3
    assert row["units"] == "V"
    assert row["limit_low"] == 3.1

    runs = queries.query(
        f"SELECT run_id, phase, part_number FROM runs WHERE uut_serial_number = '{serial}'"
    )
    assert runs is not None and runs.num_rows == 1
    assert runs.to_pylist()[0]["phase"] == "production"
