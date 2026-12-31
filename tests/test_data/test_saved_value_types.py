"""An input or output read back from a saved result has the type it was recorded with."""

from __future__ import annotations

import csv
import math
import threading
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import duckdb
import pyarrow as pa
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.analysis.measurements_query import FieldRef, MeasurementsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.api.app import create_api_router
from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data._input_sets import format_value
from testerkit.data._sql_helpers import io_map_select
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends._row_helpers import _decode_io_map
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.events import RunStarted, StepStarted, VectorStarted
from testerkit.data.measurement_text import conditions_text
from testerkit.data.models import (
    UUT,
    Measurement,
    Outcome,
    TestRun,
    TestStep,
    TestVector,
)
from testerkit.data.old_names import upgrade_run_table
from testerkit.data.read_models import InputSetValuesRequest, MeasurementIdentity
from testerkit.data.run_store import RunStore
from testerkit.reports.core import ReportData, _write_csv
from testerkit.ui.shared.components import format_values

_VALUES: dict[str, Any] = {
    "serial": "0012",
    "word": "true",
    "version": "3.3",
    "count": 5,
    "level": 5.0,
    "on": True,
    "off": False,
    "zero": 0,
    "empty": "",
    "big": 2**53 + 1,
    "huge": 2**64,
    "many": [1, 2],
    "table": {"a": True, "b": None},
}


# The shared store keeps other runs, so this name picks the run of this module.
_MEASURED = f"v_{uuid4().hex[:8]}"


def _typed(values: dict[str, Any]) -> dict[str, tuple[type, Any]]:
    return {name: (type(value), value) for name, value in values.items()}


@pytest.fixture(scope="module")
def saved_run() -> str:
    """A finished run in the shared store that takes and records every value."""
    return _save(_VALUES)


def _save(values: dict[str, Any], observed: dict[str, Any] | None = None) -> str:
    """Save a finished run that takes *values* and records *observed* (or the same), and give
    its id."""
    now = datetime.now(UTC)
    vector = TestVector(
        params=dict(values),
        observations=dict(values if observed is None else observed),
        outcome=Outcome.PASSED,
        measurements=[Measurement(name=_MEASURED, value=1.0, outcome=Outcome.PASSED)],
    )
    step = TestStep(
        name="types",
        step_path="types",
        started_at=now,
        ended_at=now,
        outcome=Outcome.PASSED,
        vectors=[vector],
    )
    run = TestRun(
        run_id=uuid4(),
        session_id=uuid4(),
        uut=UUT(uut_serial_number=f"SN-{uuid4().hex[:8]}"),
        station_definition="st",
        started_at=now,
        ended_at=now,
        outcome=Outcome.PASSED,
        steps=[step],
    )
    path = ParquetBackend(data_dir=resolve_data_dir()).save_test_run(run)
    with RunStore() as store:
        store.notify_new_run(path)
    return str(run.run_id)


def test_run_store_gives_each_type_back(saved_run: str) -> None:
    with RunStore() as store:
        (row,) = store.get_measurements(saved_run)
    assert _typed(row["inputs"]) == _typed(_VALUES)
    assert _typed(row["outputs"]) == _typed(_VALUES)


def test_steps_query_gives_each_type_back(saved_run: str) -> None:
    with StepsQuery() as query:
        (vector,) = query.list_vectors_for_run(saved_run)
    assert _typed(vector.inputs) == _typed(_VALUES)
    assert _typed(vector.outputs) == _typed(_VALUES)


def test_the_measurements_route_gives_each_type_back(saved_run: str) -> None:
    app = FastAPI()
    app.include_router(create_api_router())
    (row,) = TestClient(app).get(f"/api/runs/{saved_run}/measurements").json()["measurements"]
    # A whole number outside 64 bits is sent as its digits.
    assert _typed(row["inputs"]) == _typed({**_VALUES, "huge": str(2**64)})


def test_input_set_values_gives_a_list_and_a_dict_back(saved_run: str) -> None:
    identity = MeasurementIdentity(step_path="types", measurement_name=_MEASURED)
    include = [FieldRef.input("many"), FieldRef.input("table"), FieldRef.input("count")]
    with MeasurementsQuery() as query:
        (input_set,) = query.input_sets(identity)
        (row,) = query.input_set_values(
            InputSetValuesRequest(
                **identity.model_dump(),
                input_set_code=input_set.input_set_code,
                since=date(2000, 1, 1),
                include=include,
            ),
            with_run_id=saved_run,
        )
    assert _typed(row.inputs) == _typed({n: _VALUES[n] for n in ("many", "table", "count")})


def test_a_finished_run_keeps_a_date_nan_infinity_and_none() -> None:
    when = datetime(2026, 1, 2, 3, 4, 5, 6, tzinfo=UTC)
    taken = {"when": when, "nan": math.nan, "low": -math.inf, "nothing": None}
    run_id = _save(taken, observed={})
    with RunStore() as store:
        (row,) = store.get_measurements(run_id)
    read = dict(row["inputs"])
    assert math.isnan(read.pop("nan"))
    # A ``None`` is saved as the text "None", as a running run gives it too.
    assert _typed(read) == _typed({"when": when, "low": -math.inf, "nothing": "None"})


def test_lists_and_dicts_print_as_json_and_their_file_links_stay_hidden() -> None:
    inputs = {
        "many": [1.5, math.nan, -math.inf],
        "table": {"a": True, "b": None},
        "files": ["file://a.png"],
        "refs": {"wave": "channel://ch1?session=x"},
        "path": "file://b.png",
    }
    printed = 'many=[1.5, "NaN", "-Infinity"], table={"a": true, "b": null}'
    assert conditions_text(inputs) == printed
    assert format_values({"table": inputs["table"]}) == 'table={"a": true, "b": null}'
    assert format_value(inputs["many"]) == '[1.5, "NaN", "-Infinity"]'


def test_the_csv_report_writes_lists_and_dicts_as_json(tmp_path: Path) -> None:
    data = ReportData(measurements=[{"inputs": {"table": {"a": True, "b": None}}}])
    _write_csv(data, tmp_path / "r.csv")
    (line,) = csv.DictReader((tmp_path / "r.csv").read_text().splitlines())
    assert line["input_table"] == '{"a": true, "b": null}'


@pytest.fixture
def live_index() -> Iterator[duckdb.DuckDBPyConnection]:
    conn = duckdb.connect(":memory:")
    daemon._ensure_schema(conn)
    daemon._create_inflight_tables(conn)
    daemon._create_views(conn)
    yield conn
    conn.close()


def test_a_running_run_gives_each_type_back(live_index: duckdb.DuckDBPyConnection) -> None:
    taken = {
        **_VALUES,
        "nan": math.nan,
        "low": -math.inf,
        "nothing": None,
        "when": datetime(2026, 1, 2, 3, 4, 5, 6, tzinfo=UTC),
    }
    common: dict[str, Any] = {"session_id": uuid4(), "run_id": uuid4()}
    step: dict[str, Any] = {"step_name": "t", "step_index": 0, "step_path": "t"}
    acc = EventAccumulator()
    acc.on_event(RunStarted(**common, uut_serial_number="SN1", station_definition="st"))
    acc.on_event(StepStarted(**common, **step))
    acc.on_event(VectorStarted(**common, **step, vector_index=0, inputs=taken))
    daemon.insert_live_rows(
        live_index.cursor(), runs=[], steps=acc.snapshot_step_rows(), measurements=[]
    )
    (pairs,) = live_index.execute("SELECT inputs_map FROM vectors").fetchone() or (None,)
    read = _decode_io_map(pairs)
    assert math.isnan(read.pop("nan"))
    taken.pop("nan")
    assert _typed(read) == _typed({**taken, "nothing": "None"})


def test_whole_numbers_and_booleans_saved_under_07_names_keep_their_type() -> None:
    """A 0.7 run file says ``scalar:int`` and ``value_double``; it is upgraded as it is read."""
    none: dict[str, Any] = dict.fromkeys(
        ("value_int", "value_double", "value_bool", "value_text", "value_timestamp", "value_json")
    )
    saved = [
        {**none, "name": "count", "value_type": "scalar:int", "value_int": 5},
        {**none, "name": "level", "value_type": "scalar:float", "value_double": 5.0},
        {**none, "name": "on", "value_type": "scalar:bool", "value_bool": True},
        {**none, "name": "serial", "value_type": "scalar:str", "value_text": "0012"},
    ]
    old = pa.struct(
        [
            ("name", pa.string()),
            ("value_type", pa.string()),
            ("value_int", pa.int64()),
            ("value_double", pa.float64()),
            ("value_bool", pa.bool_()),
            ("value_text", pa.string()),
            ("value_timestamp", pa.timestamp("us", tz="UTC")),
            ("value_json", pa.string()),
        ]
    )
    upgraded = upgrade_run_table(pa.table({"inputs": pa.array([saved], pa.list_(old))}))
    with duckdb.connect() as db:
        db.register("run", upgraded)
        source = "(SELECT 1 AS k, 0 AS ordinal, UNNEST(inputs, recursive := true) FROM run)"
        ((_, pairs),) = db.execute(io_map_select(source, "k", "m", "true")).fetchall()
    read = _decode_io_map(pairs)
    assert _typed(read) == _typed({"count": 5, "level": 5.0, "on": True, "serial": "0012"})


def test_results_saved_by_074_give_their_types_back() -> None:
    """The saved files of 0.7.4, read through the index the runs service builds."""
    folder = Path(__file__).parents[1] / "fixtures" / "data_074" / "data" / "runs"
    conn = duckdb.connect(":memory:")
    try:
        daemon._ensure_schema(conn)
        daemon._create_inflight_tables(conn)
        daemon._create_views(conn)
        daemon._ingest_parquet_files(conn, folder, threading.Lock(), every_folder=True)
        seen: set[str] = set()
        for table in ("inputs", "outputs"):
            keys = "run_id, step_path, step_retry, vector_index, vector_outer_index, vector_retry"
            for row in conn.execute(io_map_select(table, keys, "m", "true")).fetchall():
                for name, value in _decode_io_map(row[-1]).items():
                    found = conn.execute(
                        f"SELECT DISTINCT value_type FROM {table} WHERE name = ?", [name]
                    ).fetchone()
                    assert found is not None, name
                    kind = str(found[0])
                    held = "str" if kind == "uri" else kind.split("[")[0]
                    assert type(value).__name__ == held, (name, kind, value)
                    seen.add(kind)
        assert seen
    finally:
        conn.close()
