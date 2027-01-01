"""The batch writer's run row carries the run's message and run-level IO, like the event path
(results API parity, L3c review M3)."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pyarrow.parquet as pq
import pytest

from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data.backends._row_helpers import decode_io_structs
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.models import UUT, TestRun, TestStep


def _run() -> TestRun:
    return TestRun(
        uut=UUT(uut_serial_number="SN-BATCH-RUN-ROW"),
        message="operator pressed Stop",
        inputs={"shift": "day"},
        outputs={"lab_temp": 21.5},
    )


def test_the_run_row_carries_message_and_run_io(tmp_path: Path) -> None:
    row = ParquetBackend(data_dir=tmp_path)._build_run_row(_run())
    assert row["run_message"] == "operator pressed Stop"
    assert decode_io_structs(row["inputs"]) == {"shift": "day"}
    assert decode_io_structs(row["outputs"]) == {"lab_temp": 21.5}


def test_every_row_of_a_saved_run_carries_the_message(tmp_path: Path) -> None:
    run = _run()
    run.steps.append(TestStep(name="s"))
    path = ParquetBackend(data_dir=tmp_path).save_test_run(run)
    rows = pq.read_table(path).to_pylist()
    assert {r["record_type"] for r in rows} >= {"run", "step"}
    assert {r["run_message"] for r in rows} == {"operator pressed Stop"}


@pytest.mark.parametrize("batch", [False, True])
def test_runs_index_preserves_input_and_output_names(tmp_path: Path, batch: bool) -> None:
    run = TestRun(
        uut=UUT(uut_serial_number="SN-IO"),
        inputs={"vin": 3.3, "switch_channel": 2, "heater_resource": "load"},
        outputs={
            "reference_instrument": "meter",
            "sense_uut_pin": "A1",
            "supply_fixture_connection": "J4",
        },
    )
    path = str(ParquetBackend(data_dir=tmp_path).save_test_run(run))
    with duckdb.connect(":memory:") as conn:
        daemon._ensure_schema(conn)
        if batch:
            daemon._batch_index_io_and_refs(conn, [path])
        else:
            daemon._index_io_and_refs(conn, path)
        names = conn.execute("SELECT role, name FROM measurement_io_schema_materialized").fetchall()

    assert set(names) == {("input", name) for name in run.inputs} | {
        ("output", name) for name in run.outputs
    }
