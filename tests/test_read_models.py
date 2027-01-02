"""Parity tests for `testerkit.data.read_models` (cloud alignment P1).

Builds ONE real run through testerkit's own event pipeline (`EventAccumulator`
+ `materialize_run_to_parquet` — the same helper `tests/test_data/
test_vector_grained_records.py` uses to get a real per-run Parquet, never a
hand-rolled row), covering a plain step, a swept step (vectors), and a
retried step. That same run is fed to the canonical singleton runs daemon
(`RunStore().notify_new_run`, the pattern `tests/test_steps_query/
test_steps_query.py` and `tests/test_measurements_query/
test_measurements_query_sql.py` use — never a per-test daemon / `tmp_path`
daemon, per CLAUDE.md's Test Storage Convention) so the LOCAL public Query
API (`RunsQuery`, `StepsQuery`, `RunStore.get_measurements`) can be compared
field-by-field against `read_models.run_detail()` over the SAME Parquet file.

`detail.inputs`/`.outputs` are compared against the daemon's OWN ``inputs``/
``outputs`` tables directly (docs/44 §1 parity — no public Query API wraps
these tables yet), via the same raw-Flight-query pattern
`tests/test_data/test_observation_pin.py::_query_eav` uses (never a per-test
daemon).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from pydantic import JsonValue

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.data import measurement_projection as mp
from testerkit.data import read_models
from testerkit.data._runs_duckdb_daemon import (
    _create_inflight_tables,
    _create_views,
    _ensure_schema,
    _ingest_one_file,
)
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.events import (
    MeasurementRecorded,
    OutputRecorded,
    RunStarted,
    StepEnded,
    StepsDiscovered,
    StepStarted,
    VectorEnded,
    VectorStarted,
)
from testerkit.data.run_store import RunStore
from testerkit.data.schemas import RUN_ROW_SCHEMA

_T0 = datetime(2026, 9, 26, 12, 0, 0, tzinfo=UTC)

PLAIN_STEP_PATH = "power/vout"
SWEPT_STEP_PATH = "sweep/rail"
RETRY_STEP_PATH = "calib/offset"


def _run_started(run_id: Any, session_id: Any) -> RunStarted:
    return RunStarted(
        session_id=session_id,
        run_id=run_id,
        occurred_at=_T0,
        station_definition="STA-RM-1",
        station_hostname="bench-rm",
        station_name="Read Models Bench",
        uut_serial_number="SN-RM-1",
        uut_part_number="PN-RM-1",
        part_definition="PART-RM-1",
        part_name="Read Models Widget",
        fixture_definition="FIX-RM-1",
        uut_lot_number="LOT-RM-1",
        git_branch="branch-rm-1",
        test_phase="production",
    )


def _build_scenario() -> tuple[EventAccumulator, str, str]:
    """One run: a plain (unswept) step, a swept step (2 vectors, each with
    one input + one measurement), and a retried step (2 attempts).
    Event sequences mirror `tests/test_data/test_vector_grained_records.py`
    Scenarios 1, 2, and 5 (mode 1) exactly — proven-correct event shapes,
    not hand-guessed."""
    acc = EventAccumulator()
    run_id, session_id = uuid4(), uuid4()
    acc.on_event(_run_started(run_id, session_id))

    # Plain step (Scenario 1 shape): one step-scope measurement.
    acc.on_event(
        StepStarted(
            session_id=session_id,
            run_id=run_id,
            step_name="vout",
            step_index=0,
            step_path=PLAIN_STEP_PATH,
        )
    )
    acc.on_event(
        MeasurementRecorded(
            session_id=session_id,
            run_id=run_id,
            step_name="vout",
            step_index=0,
            step_path=PLAIN_STEP_PATH,
            measurement_name="v_out",
            value=5.01,
            unit="V",
            outcome="passed",
            limit_low=4.9,
            limit_high=5.1,
        )
    )
    acc.on_event(
        StepEnded(
            session_id=session_id,
            run_id=run_id,
            step_name="vout",
            step_index=0,
            step_path=PLAIN_STEP_PATH,
            outcome="passed",
        )
    )

    # Swept step (Scenario 2 shape): two variants, each its own
    # StepStarted/VectorStarted/MeasurementRecorded/VectorEnded/StepEnded —
    # the variants collapse onto ONE logical step row; each variant is its
    # own vector row carrying an input ("vin") and a measurement ("vout").
    for vi, vin in ((0, 3.3), (1, 5.0)):
        node_id = f"test_rail[{vin}]"
        acc.on_event(
            StepStarted(
                session_id=session_id,
                run_id=run_id,
                step_name="rail",
                step_index=1,
                step_path=SWEPT_STEP_PATH,
                vector_index=0,
                step_type="test",
                step_target=node_id,
            )
        )
        acc.on_event(
            VectorStarted(
                session_id=session_id,
                run_id=run_id,
                step_name="rail",
                step_index=1,
                step_path=SWEPT_STEP_PATH,
                vector_index=vi,
                inputs={"vin": vin},
            )
        )
        acc.on_event(
            MeasurementRecorded(
                session_id=session_id,
                run_id=run_id,
                step_name="rail",
                step_index=1,
                step_path=SWEPT_STEP_PATH,
                vector_index=vi,
                measurement_name="vout",
                value=round(vin * 0.98, 4),
                unit="V",
                outcome="passed",
            )
        )
        acc.on_event(
            VectorEnded(
                session_id=session_id,
                run_id=run_id,
                step_name="rail",
                step_index=1,
                step_path=SWEPT_STEP_PATH,
                vector_index=vi,
                outcome="passed",
                inputs={"vin": vin},
            )
        )
        acc.on_event(
            StepEnded(
                session_id=session_id,
                run_id=run_id,
                step_name="rail",
                step_index=1,
                step_path=SWEPT_STEP_PATH,
                vector_index=0,
                outcome="passed",
                step_type="test",
                step_target=node_id,
            )
        )

    # Retried step (Scenario 5 mode-1 shape): two distinct step-execution
    # rows sharing one step_path, step_retry 0 (fails) then 1 (passes).
    for retry, outcome, value in ((0, "failed", 0.05), (1, "passed", 0.01)):
        acc.on_event(
            StepStarted(
                session_id=session_id,
                run_id=run_id,
                step_name="offset",
                step_index=2,
                step_path=RETRY_STEP_PATH,
                step_retry=retry,
            )
        )
        acc.on_event(
            MeasurementRecorded(
                session_id=session_id,
                run_id=run_id,
                step_name="offset",
                step_index=2,
                step_path=RETRY_STEP_PATH,
                step_retry=retry,
                measurement_name="offset",
                value=value,
                unit="V",
                outcome=outcome,
                limit_low=-0.02,
                limit_high=0.02,
            )
        )
        acc.on_event(
            StepEnded(
                session_id=session_id,
                run_id=run_id,
                step_name="offset",
                step_index=2,
                step_path=RETRY_STEP_PATH,
                step_retry=retry,
                outcome=outcome,
            )
        )

    return acc, str(run_id), str(session_id)


@dataclasses.dataclass
class _Scenario:
    run_id: str
    session_id: str
    path: Path
    table: pa.Table


@pytest.fixture(scope="module")
def scenario() -> _Scenario:
    """Materializes the run into the CANONICAL singleton runs daemon's data
    dir (never `tmp_path` — see CLAUDE.md's Test Storage Convention: a
    per-test daemon is forbidden) and notifies it, so the LOCAL Query API can
    see it. One acquire/release of the canonical daemon for the whole
    module."""
    acc, run_id, session_id = _build_scenario()
    canonical_runs = resolve_data_dir() / "runs" / "test-read-models"
    path = materialize_run_to_parquet(acc, canonical_runs, outcome="passed")
    assert path is not None

    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()

    return _Scenario(run_id=run_id, session_id=session_id, path=path, table=pq.read_table(path))


def _query_io_table(table: str, run_id: str) -> list[dict]:
    """Raw Flight query of the daemon's own ``inputs``/``outputs`` table —
    same pattern as `test_observation_pin.py::_query_eav` (no public Query
    API wraps these tables yet)."""
    from testerkit.data import runs_duckdb_manager
    from testerkit.data._flight_query import FlightQueryClient

    runs_dir = resolve_data_dir() / "runs"
    location = runs_duckdb_manager.acquire(runs_dir)
    client = FlightQueryClient(location, "runs")
    return client.query(
        f"""
        SELECT file_path, run_id, step_index, step_path, step_retry,
               vector_index, vector_outer_index, vector_retry, ordinal, index,
               name, value_type, value_int, value_float, value_bool,
               value_str, value_datetime, value_json, unit, uut_pin
        FROM {table}
        WHERE run_id = '{run_id}'
        ORDER BY step_index, COALESCE(vector_index, -1), ordinal
        """
    )


def _assert_shared_fields_equal(
    local: dict[str, Any], cloud: dict[str, Any], *, ignore: frozenset[str] = frozenset()
) -> None:
    """Assert every field name common to both dicts (minus `ignore`) agrees.
    Datetimes/floats compare by value, not object identity."""
    shared = (set(local) & set(cloud)) - ignore
    assert shared, "no shared fields to compare — key sets diverged entirely"
    for key in shared:
        lv, cv = local[key], cloud[key]
        if isinstance(lv, float) and isinstance(cv, float):
            assert lv == pytest.approx(cv), f"field {key!r}: local={lv!r} cloud={cv!r}"
        else:
            assert lv == cv, f"field {key!r}: local={lv!r} cloud={cv!r}"


# --------------------------------------------------------------------------- #
# Column drift guards — every hand-declared column tuple in read_models.py   #
# (run_projection.py publishes no such tuple for the run header, and the     #
# catalog/slim tuples are new here) must match its builder's ACTUAL output.  #
# --------------------------------------------------------------------------- #


def _live_columns(sql: str) -> tuple[str, ...]:
    empty = pa.Table.from_pylist([], schema=RUN_ROW_SCHEMA)
    con = duckdb.connect()
    try:
        con.register("run_src", empty)
        rel = con.execute(sql)
        return tuple(d[0] for d in rel.description)
    finally:
        con.close()


_RAW_SOURCE = "(SELECT *, CAST(NULL AS VARCHAR) AS filename FROM run_src)"


@pytest.mark.parametrize(
    ("sql", "columns"),
    [
        (read_models.runs_select(_RAW_SOURCE), read_models.RUNS_COLUMNS),
        (read_models.runs_slim_select(_RAW_SOURCE), read_models.RUNS_SLIM_COLUMNS),
        (
            read_models.measurements_slim_select(_RAW_SOURCE),
            read_models.MEASUREMENTS_SLIM_COLUMNS,
        ),
        (read_models.steps_slim_select(_RAW_SOURCE), read_models.STEPS_SLIM_COLUMNS),
        (read_models.steps_catalog_select(_RAW_SOURCE), read_models.STEPS_CATALOG_COLUMNS),
        (
            read_models.measurements_catalog_select(_RAW_SOURCE),
            read_models.MEASUREMENTS_CATALOG_COLUMNS,
        ),
        (read_models.inputs_catalog_select(_RAW_SOURCE), read_models.INPUTS_CATALOG_COLUMNS),
        (read_models.outputs_catalog_select(_RAW_SOURCE), read_models.OUTPUTS_CATALOG_COLUMNS),
        (read_models.runs_catalog_select(_RAW_SOURCE), read_models.RUNS_CATALOG_COLUMNS),
        (mp.inputs_projection_select(_RAW_SOURCE), mp.IO_TABLE_COLUMNS),
        (mp.outputs_projection_select(_RAW_SOURCE), mp.IO_TABLE_COLUMNS),
        (read_models.runs_at_rest_select(_RAW_SOURCE), read_models.RUNS_AT_REST_COLUMNS),
        (read_models.steps_at_rest_select(_RAW_SOURCE), read_models.STEPS_AT_REST_COLUMNS),
        (
            read_models.measurements_at_rest_select(_RAW_SOURCE),
            read_models.MEASUREMENTS_AT_REST_COLUMNS,
        ),
        (
            read_models.measurements_run_summary_select(_RAW_SOURCE),
            read_models.MEASUREMENTS_RUN_SUMMARY_COLUMNS,
        ),
        (
            read_models.input_sets_catalog_select(_RAW_SOURCE),
            read_models.INPUT_SETS_CATALOG_COLUMNS,
        ),
        (
            read_models.measurement_combinations_catalog_select(_RAW_SOURCE),
            read_models.MEASUREMENT_COMBINATIONS_CATALOG_COLUMNS,
        ),
        (
            # inputs_measurements_catalog_select's two args must already be
            # projected relations (inputs_projection_select /
            # measurements_projection_select output), never the raw
            # run-shaped source — it joins on `L.name`/`M.measurement_name`,
            # which only exist post-projection.
            read_models.inputs_measurements_catalog_select(
                mp.inputs_projection_select(_RAW_SOURCE),
                mp.measurements_projection_select(_RAW_SOURCE),
            ),
            read_models.INPUTS_MEASUREMENTS_CATALOG_COLUMNS,
        ),
    ],
)
def test_declared_columns_match_live_builder_output(sql, columns) -> None:
    live = _live_columns(sql)
    assert live == tuple(name for name, _ in columns)


# --------------------------------------------------------------------------- #
# run_detail() vs the LOCAL public Query API                                 #
# --------------------------------------------------------------------------- #


def test_run_detail_run_matches_runs_query(scenario: _Scenario) -> None:
    detail = read_models.run_detail(scenario.path)
    assert detail.run.run_id == scenario.run_id

    with RunsQuery() as q:
        local_run = q.get(scenario.run_id)
    assert local_run is not None

    _assert_shared_fields_equal(
        local_run.model_dump(),
        detail.run.model_dump(),
        ignore=frozenset({"file_path", "duration_seconds"}),
    )


def test_run_detail_step_rows_cover_plain_swept_and_retried(scenario: _Scenario) -> None:
    """4 logical-step rows: plain (1) + swept-and-collapsed (1) + retried
    step's two distinct execution rows (step_retry 0, 1)."""
    detail = read_models.run_detail(scenario.path)
    with StepsQuery() as q:
        local_steps = q.list_for_run(scenario.run_id)

    assert len(local_steps) == len(detail.steps) == 4
    by_key_local = {(s.step_path, s.step_retry): s for s in local_steps}
    by_key_cloud = {(s.step_path, s.step_retry): s for s in detail.steps}
    assert set(by_key_local) == set(by_key_cloud)

    # The retried step produced two distinct rows (retry 0 failed, retry 1 passed).
    retried_local = {k: v for k, v in by_key_local.items() if k[0] == RETRY_STEP_PATH}
    assert {k[1] for k in retried_local} == {0, 1}
    assert by_key_cloud[(RETRY_STEP_PATH, 0)].outcome == "failed"
    assert by_key_cloud[(RETRY_STEP_PATH, 1)].outcome == "passed"

    for key, local_step in by_key_local.items():
        cloud_step = by_key_cloud[key]
        _assert_shared_fields_equal(
            local_step.model_dump(),
            cloud_step.model_dump(),
            ignore=frozenset({"file_path", "parent_path", "inputs", "outputs"}),
        )


def test_run_detail_vectors_match_steps_query_vectors(scenario: _Scenario) -> None:
    detail = read_models.run_detail(scenario.path)
    with StepsQuery() as q:
        local_vectors = q.list_vectors_for_run(scenario.run_id)

    assert len(local_vectors) == 2
    assert len(detail.vectors) == 2

    by_key_local = {(v.step_path, v.vector_index): v for v in local_vectors}
    by_key_cloud = {(v.step_path, v.vector_index): v for v in detail.vectors}
    assert set(by_key_local) == set(by_key_cloud) == {(SWEPT_STEP_PATH, 0), (SWEPT_STEP_PATH, 1)}

    for key, local_vector in by_key_local.items():
        cloud_vector = by_key_cloud[key]
        _assert_shared_fields_equal(
            local_vector.model_dump(),
            cloud_vector.model_dump(),
            ignore=frozenset({"file_path", "parent_path", "inputs", "outputs", "step_index"}),
        )


def test_run_detail_measurements_match_local_measurements(scenario: _Scenario) -> None:
    detail = read_models.run_detail(scenario.path)
    with RunStore() as store:
        local_facts = store.get_measurements(scenario.run_id)

    # 1 plain + 2 vector (swept) + 2 retry attempts (failed, then passed).
    assert len(local_facts) == len(detail.measurements) == 5

    def _key(row: dict[str, Any]) -> tuple:
        return (row["step_path"], row.get("step_retry", 0), row.get("vector_index"), row["ordinal"])

    by_key_local = {_key(r): r for r in local_facts}
    by_key_cloud = {_key(m.model_dump()): m.model_dump() for m in detail.measurements}
    assert set(by_key_local) == set(by_key_cloud)

    for key, local_fact in by_key_local.items():
        cloud_fact = by_key_cloud[key]
        _assert_shared_fields_equal(
            local_fact,
            cloud_fact,
            ignore=frozenset({"file_path", "inputs", "outputs"}),
        )


def test_run_detail_inputs_match_local_inputs_table(scenario: _Scenario) -> None:
    """`detail.inputs` must equal the LOCAL daemon's own ``inputs`` table rows
    for this run, byte-for-byte, including ``ordinal``/``index`` (docs/44 §1:
    no `role` column, no collapsed `value` — the honestly-named shape)."""
    detail = read_models.run_detail(scenario.path)
    assert len(detail.inputs) == 2
    assert {row.name for row in detail.inputs} == {"vin"}

    local_rows = _query_io_table("inputs", scenario.run_id)
    assert len(local_rows) == len(detail.inputs) == 2

    by_key_local = {(r["step_path"], r["ordinal"]): r for r in local_rows}
    by_key_cloud = {(r.step_path, r.ordinal): r.model_dump() for r in detail.inputs}
    assert set(by_key_local) == set(by_key_cloud)

    for key, local_row in by_key_local.items():
        _assert_shared_fields_equal(local_row, by_key_cloud[key], ignore=frozenset({"file_path"}))

    # The swept step's two inputs get distinct, 0-based ordinals — the
    # UNNEST-WITH-ORDINALITY position within their own carrier row.
    swept_inputs = {r["ordinal"] for r in local_rows if r["step_path"] == SWEPT_STEP_PATH}
    assert swept_inputs == {0}, f"expected ordinal 0 on each swept-step carrier row: {local_rows}"
    swept_indices = sorted(r["index"] for r in local_rows if r["step_path"] == SWEPT_STEP_PATH)
    assert swept_indices == [0, 1], f"expected occurrence indices 0, 1: {local_rows}"


def test_run_detail_outputs_match_local_outputs_table(scenario: _Scenario) -> None:
    """`detail.outputs` must equal the LOCAL daemon's own ``outputs`` table
    rows for this run (no fixture output rows are recorded here, but the
    shape/emptiness must still agree)."""
    detail = read_models.run_detail(scenario.path)
    local_rows = _query_io_table("outputs", scenario.run_id)
    assert len(local_rows) == len(detail.outputs)


# --------------------------------------------------------------------------- #
# derive_run()                                                                #
# --------------------------------------------------------------------------- #


def test_derive_run_header_and_slim_facts(scenario: _Scenario) -> None:
    derived = read_models.derive_run(scenario.path)
    assert derived.run.run_id == scenario.run_id
    assert derived.run.uut_serial_number == "SN-RM-1"
    assert derived.run.part_definition == "PART-RM-1"
    assert derived.run.station_definition == "STA-RM-1"

    assert len(derived.measurements) == 5
    slim_names = {name for name, _ in read_models.MEASUREMENTS_SLIM_COLUMNS}
    for fact in derived.measurements:
        assert set(fact.model_dump()) == slim_names

    # Both retry attempts' measurement occurrences are distinct rows (each
    # attempt is its own execution) — neither is dropped or fused.
    retry_facts = [f for f in derived.measurements if f.step_path == RETRY_STEP_PATH]
    assert len(retry_facts) == 2
    assert sorted(f.step_retry for f in retry_facts if f.step_retry is not None) == [0, 1]
    assert sorted(
        f.measurement_outcome for f in retry_facts if f.measurement_outcome is not None
    ) == ["failed", "passed"]


def test_derive_run_catalog_deltas(scenario: _Scenario) -> None:
    derived = read_models.derive_run(scenario.path)
    catalog = derived.catalog

    assert {s.step_path for s in catalog.steps} == {
        PLAIN_STEP_PATH,
        SWEPT_STEP_PATH,
        RETRY_STEP_PATH,
    }

    measurement_keys = {(s.step_path, s.measurement_name) for s in catalog.measurements}
    assert (PLAIN_STEP_PATH, "v_out") in measurement_keys
    assert (SWEPT_STEP_PATH, "vout") in measurement_keys
    assert (RETRY_STEP_PATH, "offset") in measurement_keys

    input_names = {row.name for row in catalog.inputs}
    assert input_names == {"vin"}
    assert catalog.outputs == []

    assert {r.part_definition for r in catalog.runs} == {"PART-RM-1"}
    assert {r.station_definition for r in catalog.runs} == {"STA-RM-1"}
    assert {r.fixture_definition for r in catalog.runs} == {"FIX-RM-1"}
    assert {r.git_branch for r in catalog.runs} == {"branch-rm-1"}
    assert {r.uut_lot_number for r in catalog.runs} == {"LOT-RM-1"}
    assert {r.uut_part_number for r in catalog.runs} == {"PN-RM-1"}
    assert {r.station_hostname for r in catalog.runs} == {"bench-rm"}

    cooc_pairs = {(p.input_name, p.measurement_name) for p in catalog.inputs_measurements}
    assert ("vin", "vout") in cooc_pairs


def test_derive_run_measurements_slim_is_column_subset() -> None:
    slim_names = {name for name, _ in read_models.MEASUREMENTS_SLIM_COLUMNS}
    full_names = {name for name, _ in mp.MEASUREMENTS_COLUMNS}
    # `inputs` (docs/48 §4b track A1) is the one declared column NOT drawn
    # from `MEASUREMENTS_COLUMNS` — it comes from the separate
    # `inputs_projection_select` builder, aggregated per carrier, so the
    # strict-subset relationship holds for every OTHER slim column.
    assert slim_names - {"inputs", "input_set_code"} <= full_names
    assert "inputs" in slim_names
    assert "org_id" not in slim_names  # a server-side concern, not in the library tuple


def test_derive_run_measurements_slim_inputs_match_local_inputs_table(scenario: _Scenario) -> None:
    """docs/44 §1 parity: every `measurements_slim` row's `inputs` must equal
    the LOCAL daemon's own `inputs` table rows for the same carrier
    (`step_path, step_retry, vector_index, vector_outer_index`), ordinal
    order included; swept rows carry a non-empty list, plain/retried rows an
    empty one."""
    derived = read_models.derive_run(scenario.path)
    local_rows = _query_io_table("inputs", scenario.run_id)

    def _carrier(row: dict[str, Any]) -> tuple:
        return (
            row["step_path"],
            row.get("step_retry", 0),
            row.get("vector_index"),
            row.get("vector_outer_index"),
        )

    local_by_carrier: dict[tuple, list[dict[str, Any]]] = {}
    for row in local_rows:
        local_by_carrier.setdefault(_carrier(row), []).append(row)
    for entries in local_by_carrier.values():
        entries.sort(key=lambda r: r["ordinal"])

    entry_field_names = {name for name, _ in read_models.MEASUREMENT_INPUT_ENTRY_COLUMNS}
    saw_swept_non_empty = False
    saw_plain_empty = False
    saw_retry_empty = False
    for fact in derived.measurements:
        carrier = (fact.step_path, fact.step_retry, fact.vector_index, fact.vector_outer_index)
        expected = local_by_carrier.get(carrier, [])
        actual = [entry.model_dump() for entry in fact.inputs]

        assert [e["ordinal"] for e in actual] == [e["ordinal"] for e in expected]
        for exp, act in zip(expected, actual, strict=True):
            assert set(act) == entry_field_names
            _assert_shared_fields_equal(exp, act)

        if fact.step_path == SWEPT_STEP_PATH:
            assert actual, f"swept carrier {carrier} must have non-empty inputs"
            saw_swept_non_empty = True
        elif fact.step_path == PLAIN_STEP_PATH:
            assert actual == [], f"plain carrier {carrier} must have empty inputs"
            saw_plain_empty = True
        elif fact.step_path == RETRY_STEP_PATH:
            assert actual == [], f"retried carrier {carrier} must have empty inputs"
            saw_retry_empty = True

    assert saw_swept_non_empty and saw_plain_empty and saw_retry_empty


# --------------------------------------------------------------------------- #
# runs_slim / steps_slim (docs/48 D19) vs the LOCAL public Query API         #
# --------------------------------------------------------------------------- #


def test_runs_slim_is_column_subset() -> None:
    slim_names = {name for name, _ in read_models.RUNS_SLIM_COLUMNS}
    full_names = {name for name, _ in read_models.RUNS_COLUMNS}
    assert slim_names <= full_names
    assert "org_id" not in slim_names  # a server-side concern, not in the library tuple


def test_steps_slim_is_column_subset() -> None:
    slim_names = {name for name, _ in read_models.STEPS_SLIM_COLUMNS}
    full_names = {name for name, _ in mp.STEPS_COLUMNS}
    assert slim_names <= full_names
    assert "org_id" not in slim_names


def test_derive_run_runs_slim_matches_runs_query(scenario: _Scenario) -> None:
    """`runs_slim` is one row per run — served (non-empty) and equal, field
    by field, to `RunsQuery`'s row for the same run."""
    derived = read_models.derive_run(scenario.path)
    assert len(derived.runs) == 1
    slim = derived.runs[0]
    assert slim.run_id == scenario.run_id

    with RunsQuery() as q:
        local_run = q.get(scenario.run_id)
    assert local_run is not None

    _assert_shared_fields_equal(local_run.model_dump(), slim.model_dump())


def test_derive_run_steps_slim_matches_steps_query(scenario: _Scenario) -> None:
    """`steps_slim` must carry every logical step this run produced — plain,
    the swept step (collapsed to one row, matching `StepsQuery`), and BOTH
    the retried step's attempts (failed then passed) — with `steps_slim`'s
    own fields equal to `StepsQuery`'s. Rows are keyed by
    `(step_path, step_retry)`, the step-execution grain."""
    derived = read_models.derive_run(scenario.path)
    with StepsQuery() as q:
        local_steps = q.list_for_run(scenario.run_id)

    assert len(local_steps) == len(derived.steps) == 4

    def _key(row: dict[str, Any]) -> tuple:
        return (row["step_path"], row["step_retry"])

    by_key_local = {_key(s.model_dump()): s.model_dump() for s in local_steps}
    by_key_slim = {_key(s.model_dump()): s.model_dump() for s in derived.steps}
    assert set(by_key_local) == set(by_key_slim)

    for key, local_row in by_key_local.items():
        _assert_shared_fields_equal(local_row, by_key_slim[key])

    assert by_key_slim[(RETRY_STEP_PATH, 0)]["outcome"] == "failed"
    assert by_key_slim[(RETRY_STEP_PATH, 1)]["outcome"] == "passed"
    for row in by_key_slim.values():
        assert row["part_definition"] == "PART-RM-1"
        assert row["station_definition"] == "STA-RM-1"
        assert row["test_phase"] == "production"


@pytest.mark.parametrize("sequence_id", [None, "burn-in"], ids=["no-sequence", "sequence"])
def test_slim_rows_say_which_test_a_step_is(sequence_id: str | None, tmp_path: Path) -> None:
    """Both slim shapes carry `step_target` as recorded and the run's `sequence_id`, so a
    reader can tell two files' `test_voltage` apart, and keep a sequence's step as one (Y310)."""
    acc = EventAccumulator()
    run_id, session_id = uuid4(), uuid4()
    acc.on_event(_run_started(run_id, session_id).model_copy(update={"sequence_id": sequence_id}))
    targets = [f"tests/test_{board}.py::test_voltage" for board in ("aux", "main")]
    collected: list[dict[str, JsonValue]] = [
        {"step_path": "test_voltage", "step_target": target} for target in targets
    ]
    acc.on_event(StepsDiscovered(session_id=session_id, run_id=run_id, items=collected))
    for index, target in enumerate(targets):
        step: dict[str, Any] = {
            "session_id": session_id,
            "run_id": run_id,
            "step_name": "voltage",
            "step_index": index,
            "step_path": "test_voltage",
        }
        acc.on_event(StepStarted(**step, step_target=target))
        acc.on_event(
            MeasurementRecorded(**step, measurement_name="v", value=5.0, unit="V", outcome="passed")
        )
        acc.on_event(StepEnded(**step, step_target=target, outcome="passed"))
    path = materialize_run_to_parquet(acc, tmp_path, outcome="passed")
    assert path is not None

    derived = read_models.derive_run(path)

    for rows in (derived.steps, derived.measurements):
        found = sorted((row.step_path, row.step_target, row.sequence_id) for row in rows)
        assert found == [("test_voltage", target, sequence_id) for target in targets]


# --------------------------------------------------------------------------- #
# Fingerprints                                                                #
# --------------------------------------------------------------------------- #


def test_fingerprint_stable_across_calls() -> None:
    for name in read_models.READ_MODELS:
        first = read_models.read_model_fingerprint(name)
        second = read_models.read_model_fingerprint(name)
        assert first == second
        assert len(first) == 64  # sha256 hex digest


def test_fingerprints_differ_across_models() -> None:
    values = {name: read_models.read_model_fingerprint(name) for name in read_models.READ_MODELS}
    assert len(set(values.values())) == len(values)


def test_fingerprint_changes_when_builder_sql_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    before = read_models.read_model_fingerprint("steps_catalog")
    original_spec = read_models.READ_MODELS["steps_catalog"]
    changed_spec = dataclasses.replace(
        original_spec,
        builder=lambda source_sql: "SELECT DISTINCT 'x' AS step_path, 'y' AS step_name",
    )
    monkeypatch.setitem(read_models.READ_MODELS, "steps_catalog", changed_spec)

    after = read_models.read_model_fingerprint("steps_catalog")
    assert before != after


def test_fingerprint_changes_when_columns_change(monkeypatch: pytest.MonkeyPatch) -> None:
    before = read_models.read_model_fingerprint("runs_catalog")
    original_spec = read_models.READ_MODELS["runs_catalog"]
    changed_spec = dataclasses.replace(
        original_spec, columns=(*original_spec.columns, ("extra_col", "STRING"))
    )
    monkeypatch.setitem(read_models.READ_MODELS, "runs_catalog", changed_spec)

    after = read_models.read_model_fingerprint("runs_catalog")
    assert before != after


# --------------------------------------------------------------------------- #
# At-rest models (docs/48 D27)                                                #
# --------------------------------------------------------------------------- #

# Fingerprints of every pre-existing model, pinned in full. The Firestore
# `runs` collection is keyed by the full `runs` model's fingerprint and the live
# BigQuery tables by the slim models', so none of these may move when at-rest
# models are added (a change forks the collection / orphans the tables).
_PINNED_FINGERPRINTS: dict[str, str] = {
    "runs": "920ee06bbf0a2f66da322f262541e86488cfff727b75fa0c491fec3a49462aac",
    "steps": "64bd7d05e783b23300f24bb39675139b3944fd954b9d278972a7370815989fa2",
    "vectors": "2adc388616f7350ded9aba2b7b27f9f48c72d80781d9a98d855b42800de0f528",
    "measurements": "e99407c58563f088bb26c4b57b316620311d41dd11f2110254d30734f6bf7201",
    "inputs": "8f909ff7e7eb780ae7e5c8ae6f2ed439421bd8dfaf6f0bd3b157b8bd10bec6f6",
    "outputs": "0aeed44a3f0af63cb9416f71d937aa44eb18bd3c5e4fb39cdced7bc273a03851",
    "measurements_slim": "5cd7557f863141f23ab2356afe1eadac8cf6c2163ea408ea3c8c2eea940a43de",
    "runs_slim": "f3a4245e3b9bcccdeabe7bed87a3b68b0d59c0f4957441ab0104610a6220f73e",
    "steps_slim": "887ea3f90430f9e7192c5b972ad40f0c4daecb5aa55a3de3414f113e9bf4ea87",
    "steps_catalog": "eba83a46eb151997253ae517521534c487bb3c8791ff6366a7d4cf114a4e15c8",
    "inputs_catalog": "983a0a3dfd649f2f9afd4a8f9c28a9ff2f2b37dcb162f916df09078bbd7985b8",
    "outputs_catalog": "59a0665b2c45e02f15bc44e3b8d261cc556a198fcc0569039bf226f682b101e0",
    "runs_catalog": "5c59b6e9f4d74401ebe4ae7d0d510c42139d80c873d88cdeb969cceb655010fe",
}
# D28 P1b: the two run fields `station_utc_offset_minutes` and `station_timezone` joined the
# run projection and the shared run-context columns (owner ruling, docs/48 2026-11-21), so these
# models' SQL and columns moved on purpose; the pins above were updated with them (before:
# runs c232ac22..., steps bfd8f86e..., vectors 5d7c0777..., measurements 7234e02e...,
# measurements_slim af777c5f..., runs_slim d0b22fd7..., steps_slim 94f5d398..., steps_catalog
# d6fbe233...). Fifteen models moved in all: those eight, `measurements_catalog`, the three D28
# models below that read run context, and the three at-rest models (not pinned). Each forks its
# server store (`X__{fp8}`), so the cloud re-derives at the P3a rollout; the local index
# rebuilds once.

# Run config provenance: the run's `config_hash` (the SHA-256 of its config manifest) joined
# the `runs` model alone (docs/48 2026-12-13), so `runs` moved on purpose (before: runs
# 053cf0a4...). `runs_slim` and `station_days_catalog` build on `runs_select(config_hash=False)`
# and did not move. It forks the `runs` server store (`X__{fp8}`); `runs_at_rest` (not pinned)
# moves with it.

# Y407: the run's `run_config_uri` joined beside `config_hash`, so again only `runs` moved on
# purpose (before: runs 0ed70cd8...). It forks the `runs` server store.

# L3c-1 (Y176): a record's `message` joined the runs, steps and vectors projections, so
# `runs`, `runs_slim`, `steps`, `steps_slim`, `steps_catalog`, `vectors` and
# `measurements_run_summary` moved on purpose; the pins above were updated with them (before:
# runs 4f92a5f4..., runs_slim 5093c60e..., steps 19b6f63f..., steps_slim f6934efd...,
# steps_catalog 5538917a..., vectors b726e9b7..., measurements_run_summary f880bb3d...).
# Each forks its server store (`X__{fp8}`).

# Step section (Y218 (195)): a step's `step_section` (`setup`, `steps` or `cleanup`) joined the
# steps and measurements projections, so `steps`, `steps_slim`, `steps_catalog`, `measurements`,
# `measurements_slim`, `measurements_catalog`, `input_sets_catalog`,
# `measurement_combinations_catalog` and `measurements_run_summary` moved on purpose; the pins
# above were updated with them (before: steps 1d2f3938..., steps_slim 997b6596..., steps_catalog
# c0ff06e8..., measurements 761d732f..., measurements_slim bd8ed5c6..., measurements_catalog
# f4e93916..., input_sets_catalog 16f09102..., measurement_combinations_catalog 799997f8...,
# measurements_run_summary 3ee3a124..., each as printed by `read_model_fingerprint(...)[:12]`).
# Each forks its server store (`X__{fp8}`); `steps_at_rest` and `measurements_at_rest` (not
# pinned) move with them.

# L3c-12 (Y175): the at-rest input / output entry struct gained `source_method`, a column of the
# `inputs` / `outputs` tables, so every model that selects those entries moved on purpose; the
# pins above and below were updated with it (before: inputs 7bb61e6e..., outputs 2825c677...,
# measurements_slim f2919152..., inputs_catalog 7376b7d7..., outputs_catalog bc79cbeb...,
# input_sets_catalog 23819abb..., measurements_run_summary 7fbe4cd4...). Each forks its server
# store (`X__{fp8}`).

# The shared SELECT of the input / output entries reads the source `stand_in` of older run files as
# `auto_answer` (Y272), so every model that selects those entries moved on purpose; the pins above
# and below were updated with it (before: inputs d0559d3e..., outputs fb03a4d5...,
# measurements_slim 666910b3..., inputs_catalog 18ef2d8c..., outputs_catalog dc76fc27...,
# input_sets_catalog de642649..., measurements_run_summary a7407c09...). Each forks its server
# store (`X__{fp8}`). Only `inputs` and `outputs` can hold other rows than before.

# Phase D (data epoch): the run columns were renamed and nine added (`*_definition`,
# `*_serial_number`, ...), so every model that reads run context moved on purpose; the pins
# above and below were updated with it. Each forks its server store (`X__{fp8}`). The epoch
# bump (runs stamp `0.2`) moved every model again, including those that read no run column.

# Rehearsals (Y292): the run column `run_rehearsal` joined every projection that carries
# `test_phase` and the summary key, so those models moved on purpose; the pins above and below
# were updated
# with it (before: runs e1fbef64..., steps 2e633313..., vectors 00cf9116..., measurements
# 8bd4a891..., measurements_slim 3eb42ba6..., runs_slim 247c472e..., steps_slim 91511aca...,
# steps_catalog 5ad37150..., measurements_catalog b6ff988c..., measurements_run_summary
# e264baf0..., measurements_day_summary 8062d40b..., input_sets_catalog f9b87a44...,
# measurement_combinations_catalog 10085637..., station_days_catalog 1232c644...).
# Each forks its server store (`X__{fp8}`).

# The names of saved data (Y357, Y358, Y368, Y369): the measurement time, the duration and value
# columns and the `value_type` words were renamed and the runs stamp is `0.3`, so every model moved.
# Each forks its server store (`X__{fp8}`).

# A test of a run without a sequence is identified by its name and its file (Y310): `step_target`
# joined the step, vector, measurement, input and output shapes, and the identity of the catalogs
# and summaries, so every model but `runs`, `runs_slim`, `runs_catalog` and `station_days_catalog`
# moved on purpose. Each forks its server store (`X__{fp8}`).

# The slim shapes say which test a step is (Y310): `steps_slim` gained `step_target` and
# `sequence_id`, and `measurements_slim` gained `sequence_id`, so both moved on purpose (before:
# steps_slim c384ef03..., measurements_slim 64b5a28d...). Each forks its server store.

# The slim shapes carry what the server needs to count like TesterKit: `station_utc_offset_minutes`
# on all three and `input_set_code` on `measurements_slim`. `measurements_slim` and
# `inputs_measurements_catalog` also pair a measurement with the inputs of its own retry attempt
# only. Each forks its server store.

# D28 P1: these two catalogs' identity grew `characteristic` and `uut_pin` (the
# four-field measurement identity: step + name + characteristic ID + pin), so their
# fingerprints moved on purpose. Before: measurements_catalog
# fbc00ed9c65c34c7b9c9b04997ebeb9291f3fdd54c879206b67cf49b983828fa, inputs_measurements_catalog
# fcd721687d49fc08b379ff5cc4a649854634af5510e2a3782c39569db700e1dc. Each forks its Firestore
# collection (`X__{fp8}`), so the server backfills and flips a pointer.
_MOVED_FINGERPRINTS: dict[str, str] = {
    "measurements_catalog": "b2637e7e1a5417e2e54b6d881efa8d79bb4a021c26b8f13ca0aa5ae3de02e3e7",
    "inputs_measurements_catalog": (
        "fcff11092477d27cfd751762d0cce64914ee25f0fe0b9a41fc39bcfafaa46ee6"
    ),
}

# D28 summary key: `sequence_id` joined the key, in the scope group right after `test_phase`
# (owner ruling, docs/48 2026-12-11), so `measurements_run_summary` and
# `measurements_day_summary` moved on purpose (before: run summary f7dacb71..., day summary
# bf4f9c73...). Each forks its server store (`X__{fp8}`).
# The summaries moved a second time in 0.7.1: the input-set text and the fold SQL spell their
# lambdas `lambda e: ...` instead of `e -> ...`, so their SQL text, and with it
# `input_sets_catalog` (before: 338ce895..., which only the lambda spelling moved), changed.
# 0.7.1's pins were b11a824b... / efaebd20... / 16f09102...; the summaries here carry both changes.
# `input_sets_catalog` and `measurements_run_summary` moved again with Y243: the input-set text
# writes NaN and infinity as words, so that it is strict JSON. The text of finite values, and so
# their `input_set_code`, is unchanged.
# `input_sets_catalog` and `measurements_run_summary` also carry the input-set code, which is
# hashed with the field names of 0.7, so codes are the same as before the rename.
# The summaries, the measurement combinations and the station days moved with Y408:
# `station_definition` joined their columns beside `station_hostname`.
# D28 P1's new models, pinned in full.
_D28_MODELS: dict[str, str] = {
    "measurements_run_summary": "296193429c6f562e119fd583085898079887c27ebf9d469a532c2243c7ad2e12",
    "measurements_day_summary": "052c4793baa1a8dd7ec63b2456ffd77da36413048cba9237157608979196647e",
    "input_sets_catalog": "543c20abc1995242f9ee48a47c646b2b27cb70c31df39a37c35a6df841e00f41",
    "measurement_combinations_catalog": (
        "7ac4de58bc5659bea2f8396c31ccef71309b92daff9c9b43024f083346cde2e6"
    ),
    # D28 P3a reopen (docs/48 2026-12-12): the station-day catalog behind the day-axis label.
    "station_days_catalog": "3bb9ccb9340427a063a4088504926617e6acb3f7bc62c70245512a3fcaf0c35f",
}

_AT_REST_MODELS = (
    "runs_at_rest",
    "steps_at_rest",
    "measurements_at_rest",
)


@pytest.mark.parametrize("name", sorted(_PINNED_FINGERPRINTS))
def test_existing_read_model_fingerprints_are_pinned(name: str) -> None:
    assert read_models.read_model_fingerprint(name) == _PINNED_FINGERPRINTS[name]


@pytest.mark.parametrize("name", sorted(_MOVED_FINGERPRINTS))
def test_moved_read_model_fingerprints_are_pinned(name: str) -> None:
    assert read_models.read_model_fingerprint(name) == _MOVED_FINGERPRINTS[name]


@pytest.mark.parametrize("name", sorted(_D28_MODELS))
def test_d28_read_model_fingerprints_are_pinned(name: str) -> None:
    assert read_models.read_model_fingerprint(name) == _D28_MODELS[name]


def test_registry_holds_pinned_models_plus_the_three_at_rest_models() -> None:
    assert set(read_models.READ_MODELS) == (
        set(_PINNED_FINGERPRINTS)
        | set(_AT_REST_MODELS)
        | set(_MOVED_FINGERPRINTS)
        | set(_D28_MODELS)
    )


def test_at_rest_fingerprints_are_distinct_from_every_existing_model() -> None:
    at_rest = {name: read_models.read_model_fingerprint(name) for name in _AT_REST_MODELS}
    assert len(set(at_rest.values())) == len(_AT_REST_MODELS)
    assert not set(at_rest.values()) & set(_PINNED_FINGERPRINTS.values())


def test_at_rest_columns_are_local_columns_minus_file_path() -> None:
    def _names(columns: Any) -> list[str]:
        return [name for name, _ in columns]

    def _minus_file_path(names: list[str]) -> list[str]:
        return [name for name in names if name != "file_path"]

    assert _names(read_models.RUNS_AT_REST_COLUMNS) == _minus_file_path(
        _names(read_models.RUNS_COLUMNS)
    )
    assert _names(read_models.STEPS_AT_REST_COLUMNS) == [
        *_minus_file_path(_names(mp.STEPS_COLUMNS)),
        "run_started_at",
    ]
    assert _names(read_models.MEASUREMENTS_AT_REST_COLUMNS) == [
        *_minus_file_path(_names(mp.MEASUREMENTS_COLUMNS)),
        "inputs",
    ]
    for columns in (
        read_models.RUNS_AT_REST_COLUMNS,
        read_models.STEPS_AT_REST_COLUMNS,
        read_models.MEASUREMENTS_AT_REST_COLUMNS,
    ):
        assert "file_path" not in _names(columns)

    # Types carry over unchanged from the local tuples.
    runs_types = dict(read_models.RUNS_COLUMNS)
    for name, kind in read_models.RUNS_AT_REST_COLUMNS:
        assert kind == runs_types[name]
    measurement_types = dict(mp.MEASUREMENTS_COLUMNS)
    for name, kind in read_models.MEASUREMENTS_AT_REST_COLUMNS:
        if name != "inputs":
            assert kind == measurement_types[name]
    assert dict(read_models.MEASUREMENTS_AT_REST_COLUMNS)["inputs"] == (
        read_models.MEASUREMENT_INPUT_ENTRY_COLUMNS
    )
    assert dict(read_models.STEPS_AT_REST_COLUMNS)["run_started_at"] == "TIMESTAMP"


def test_at_rest_row_models_match_their_column_tuples() -> None:
    pairs = (
        (read_models.RunAtRestRow, read_models.RUNS_AT_REST_COLUMNS),
        (read_models.StepAtRestRow, read_models.STEPS_AT_REST_COLUMNS),
        (read_models.MeasurementAtRestRow, read_models.MEASUREMENTS_AT_REST_COLUMNS),
    )
    for model, columns in pairs:
        assert list(model.model_fields) == [name for name, _ in columns]


def _dump_without_file_path(row: Any) -> dict[str, Any]:
    dumped = row.model_dump()
    dumped.pop("file_path", None)
    return dumped


def _sorted_by(rows: list[dict[str, Any]], key: Any) -> list[dict[str, Any]]:
    return sorted(rows, key=lambda row: tuple(-1 if v is None else v for v in key(row)))


def _grain_key(row: dict[str, Any]) -> tuple:
    return (
        row["step_path"],
        row.get("step_retry"),
        row.get("vector_index"),
        row.get("ordinal", 0),
    )


def _assert_rows_equal(actual: list[dict[str, Any]], expected: list[dict[str, Any]], key: Any):
    assert len(actual) == len(expected)
    for got, want in zip(_sorted_by(actual, key), _sorted_by(expected, key), strict=True):
        assert got.keys() == want.keys()
        _assert_shared_fields_equal(want, got)


def test_at_rest_runs_match_run_detail_and_runs_query(scenario: _Scenario) -> None:
    derived = read_models.derive_run(scenario.path)
    detail = read_models.run_detail(scenario.path)
    assert len(derived.runs_at_rest) == 1
    assert _dump_without_file_path(derived.runs_at_rest[0]) == _dump_without_file_path(detail.run)

    with RunsQuery() as q:
        local_run = q.get(scenario.run_id)
    assert local_run is not None
    _assert_shared_fields_equal(
        local_run.model_dump(),
        derived.runs_at_rest[0].model_dump(),
        ignore=frozenset({"duration_seconds"}),
    )


def test_at_rest_steps_match_run_detail_and_steps_query(scenario: _Scenario) -> None:
    derived = read_models.derive_run(scenario.path)
    detail = read_models.run_detail(scenario.path)
    expected = [
        {**_dump_without_file_path(step), "run_started_at": detail.run.started_at}
        for step in detail.steps
    ]
    actual = [row.model_dump() for row in derived.steps_at_rest]
    assert len(actual) == 4
    _assert_rows_equal(actual, expected, lambda r: (r["step_path"], r["step_retry"]))

    with StepsQuery() as q:
        local_steps = q.list_for_run(scenario.run_id)
    by_key = {(r["step_path"], r["step_retry"]): r for r in actual}
    assert set(by_key) == {(s.step_path, s.step_retry) for s in local_steps}
    for local_step in local_steps:
        _assert_shared_fields_equal(
            local_step.model_dump(),
            by_key[(local_step.step_path, local_step.step_retry)],
            ignore=frozenset({"parent_path", "inputs", "outputs"}),
        )


def test_at_rest_measurements_match_run_detail_with_inputs_nested(scenario: _Scenario) -> None:
    derived = read_models.derive_run(scenario.path)
    detail = read_models.run_detail(scenario.path)
    entry_names = [name for name, _ in read_models.MEASUREMENT_INPUT_ENTRY_COLUMNS]

    def _carrier(row: Any) -> tuple:
        return (row.step_path, row.step_retry, row.vector_index, row.vector_outer_index)

    inputs_by_carrier: dict[tuple, list[dict[str, Any]]] = {}
    for input_row in sorted(detail.inputs, key=lambda r: r.ordinal or 0):
        entry = {name: getattr(input_row, name) for name in entry_names}
        inputs_by_carrier.setdefault(_carrier(input_row), []).append(entry)

    expected = [
        {**_dump_without_file_path(m), "inputs": inputs_by_carrier.get(_carrier(m), [])}
        for m in detail.measurements
    ]
    actual = [row.model_dump() for row in derived.measurements_at_rest]
    assert len(actual) == 5
    _assert_rows_equal(actual, expected, _grain_key)
    assert sum(1 for row in actual if row["inputs"]) == 2  # the swept step's two vectors


def test_at_rest_measurements_match_local_measurements_and_inputs(scenario: _Scenario) -> None:
    derived = read_models.derive_run(scenario.path)
    with RunStore() as store:
        local_facts = store.get_measurements(scenario.run_id)
    local_inputs = _query_io_table("inputs", scenario.run_id)

    by_key = {_grain_key(m.model_dump()): m.model_dump() for m in derived.measurements_at_rest}
    assert set(by_key) == {_grain_key({"step_retry": 0, **fact}) for fact in local_facts}
    for fact in local_facts:
        row = by_key[_grain_key({"step_retry": 0, **fact})]
        _assert_shared_fields_equal(fact, row, ignore=frozenset({"inputs", "outputs"}))
        carrier = (fact["step_path"], fact.get("vector_index"))
        want = sorted(
            (r for r in local_inputs if (r["step_path"], r["vector_index"]) == carrier),
            key=lambda r: r["ordinal"],
        )
        assert [e["ordinal"] for e in row["inputs"]] == [r["ordinal"] for r in want]
        for entry, local_row in zip(row["inputs"], want, strict=True):
            _assert_shared_fields_equal(local_row, entry)


def test_at_rest_run_started_at_is_the_runs_own_value_on_every_table(
    scenario: _Scenario,
) -> None:
    derived = read_models.derive_run(scenario.path)
    started_at = derived.runs_at_rest[0].started_at
    assert started_at is not None
    for rows in (
        derived.steps_at_rest,
        derived.measurements_at_rest,
    ):
        assert rows
        assert {row.run_started_at for row in rows} == {started_at}


def test_at_rest_rows_carry_session_id_where_the_local_model_has_it(
    scenario: _Scenario,
) -> None:
    """`session_id` is on the local runs/steps/measurements models (and so on
    their at-rest rows, never null)."""
    derived = read_models.derive_run(scenario.path)
    for rows in (
        derived.runs_at_rest,
        derived.steps_at_rest,
        derived.measurements_at_rest,
    ):
        assert rows
        assert {row.session_id for row in rows} == {scenario.session_id}


@pytest.fixture(scope="module")
def vector_retry_scenario() -> _Scenario:
    """A run with one in-body retried vector (`vector_index` 0, `retry` 0 then
    1) whose attempts EACH record a measurement and carry DIFFERENT inputs
    (vin 3.3 then 5.0) — the case where a key without `vector_retry` fans both
    attempts' inputs onto both measurements."""
    acc = EventAccumulator()
    run_id, session_id = uuid4(), uuid4()
    acc.on_event(_run_started(run_id, session_id))
    step = {
        "session_id": session_id,
        "run_id": run_id,
        "step_name": "settle",
        "step_index": 0,
        "step_path": "retry/settle",
    }
    acc.on_event(StepStarted(**step))
    for retry, vin, outcome, value in ((0, 3.3, "failed", 0.9), (1, 5.0, "passed", 0.1)):
        acc.on_event(VectorStarted(**step, vector_index=0, vector_retry=retry, inputs={"vin": vin}))
        acc.on_event(
            MeasurementRecorded(
                **step,
                vector_index=0,
                vector_retry=retry,
                measurement_name="ripple",
                value=value,
                unit="V",
                outcome=outcome,
            )
        )
        acc.on_event(
            VectorEnded(
                **step, vector_index=0, vector_retry=retry, outcome=outcome, inputs={"vin": vin}
            )
        )
    acc.on_event(StepEnded(**step, outcome="passed"))
    path = materialize_run_to_parquet(
        acc, resolve_data_dir() / "runs" / "test-read-models", outcome="passed"
    )
    assert path is not None
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()
    return _Scenario(
        run_id=str(run_id), session_id=str(session_id), path=path, table=pq.read_table(path)
    )


def test_at_rest_measurements_carry_only_their_own_retry_attempts_inputs(
    vector_retry_scenario: _Scenario,
) -> None:
    """Each retried attempt's measurement row nests only that attempt's inputs,
    and equals what the local `inputs` table holds for the same vector key
    (`run_id, step_index, step_path, step_retry, vector_index,
    vector_outer_index, vector_retry`) — the key local `MeasurementsQuery`
    joins on."""
    scenario = vector_retry_scenario
    derived = read_models.derive_run(scenario.path)
    rows = sorted(derived.measurements_at_rest, key=lambda r: r.vector_retry or 0)
    assert [r.vector_retry for r in rows] == [0, 1]

    local_inputs = _query_io_table("inputs", scenario.run_id)
    assert {r["vector_retry"] for r in local_inputs} == {0, 1}
    for row in rows:
        want = [
            r
            for r in local_inputs
            if r["step_index"] == row.step_index
            and r["step_path"] == row.step_path
            and r["step_retry"] == row.step_retry
            and r["vector_index"] == row.vector_index
            and r["vector_outer_index"] == row.vector_outer_index
            and r["vector_retry"] == row.vector_retry
        ]
        assert len(row.inputs) == len(want) == 1
        _assert_shared_fields_equal(want[0], row.inputs[0].model_dump())
    assert [r.inputs[0].value_float for r in rows] == [3.3, 5.0]


def test_slim_measurements_carry_only_their_own_retry_attempts_inputs(tmp_path: Path) -> None:
    """A vector retried with another answer (`vin` 1.0, then 2.0): each attempt's row lists its
    own input, not both."""
    attempts = [_Meas(vector_retry=retry, inputs={"vin": 1.0 + retry}) for retry in (0, 1)]
    path, _ = _synthetic_run(tmp_path, attempts)

    rows = read_models.derive_run(path).measurements

    assert {
        row.vector_retry: [(entry.name, entry.value_float) for entry in row.inputs] for row in rows
    } == {0: [("vin", 1.0)], 1: [("vin", 2.0)]}


def test_an_input_pairs_only_with_the_measurements_of_its_own_retry_attempt(
    tmp_path: Path,
) -> None:
    attempts = [
        _Meas(name="first", vector_retry=0, inputs={"vin": 1.0}),
        _Meas(name="second", vector_retry=1, inputs={"load": 2.0}),
    ]
    path, _ = _synthetic_run(tmp_path, attempts)

    pairs = read_models.derive_run(path).catalog.inputs_measurements

    assert {(p.input_name, p.measurement_name) for p in pairs} == {
        ("vin", "first"),
        ("load", "second"),
    }


def test_local_measurements_show_each_retry_attempts_own_inputs(
    vector_retry_scenario: _Scenario,
) -> None:
    store = RunStore()
    try:
        rows = store.get_measurements(vector_retry_scenario.run_id)
    finally:
        store.close()

    assert {row["vector_retry"]: row["inputs"] for row in rows} == {
        0: {"vin": 3.3},
        1: {"vin": 5.0},
    }


# --------------------------------------------------------------------------- #
# D28 P1 — input-set catalog, per-run summary, day fold, cell query        #
# --------------------------------------------------------------------------- #


@dataclasses.dataclass
class _Meas:
    """One recorded measurement of a synthetic run: its carrier (step, vector,
    retry counters), its inputs, and its own fields."""

    name: str = "v_out"
    value: float | None = 1.0
    step_path: str = "sum/step"
    step_index: int = 0
    step_retry: int = 0
    vector_index: int | None = 0
    vector_retry: int = 0
    inputs: dict[str, Any] = dataclasses.field(default_factory=dict)
    outputs: dict[str, Any] = dataclasses.field(default_factory=dict)
    outcome: str = "passed"
    unit: str | None = "V"
    pin: str | None = None
    characteristic: str | None = None
    low: float | None = None
    high: float | None = None
    comparator: str | None = None
    # False: the carrier's vector runs (VectorStarted/VectorEnded) but records no measurement,
    # like an attempt that errored before measuring.
    records: bool = True
    at: datetime | None = None


def _synthetic_run_table(tmp_path: Path, measurements: list[_Meas], **run: Any) -> pa.Table:
    return _synthetic_run(tmp_path, measurements, **run)[1]


def _synthetic_run(
    tmp_path: Path,
    measurements: list[_Meas],
    *,
    started: datetime = _T0,
    part: str = "PN-SUM",
    station: str = "bench-sum",
    phase: str = "production",
    output_dir: Path | None = None,
    outcome: str | None = None,
    lot: str | None = None,
    offset: int | None = None,
    zone: str | None = None,
    serial: str | None = None,
    sequence_id: str | None = None,
    bench: str | None = "STA-RM-1",
    observed: dict[str, Any] | None = None,
    profile: str | None = None,
    run_rehearsal: bool | None = None,
    project_name: str | None = None,
    git_remote: str | None = None,
) -> tuple[Path, pa.Table]:
    """One real run Parquet (event pipeline, ``ParquetBackend`` on ``tmp_path`` — no daemon)
    holding exactly `measurements`: its path and the Arrow table read back from it. `outcome`
    sets the run, step and vector outcomes (default: passed, or errored for a vector that
    recorded nothing)."""
    acc = EventAccumulator()
    run_id, session_id = uuid4(), uuid4()
    started_event = _run_started(run_id, session_id).model_copy(
        update={
            "occurred_at": started,
            "uut_part_number": part,
            "station_hostname": station,
            "test_phase": phase,
            "run_rehearsal": run_rehearsal,
            **({"uut_lot_number": lot} if lot else {}),
            **({"profile_id": profile} if profile else {}),
            **({"uut_serial_number": serial} if serial is not None else {}),
            **({"project_name": project_name} if project_name is not None else {}),
            **({"git_remote": git_remote} if git_remote is not None else {}),
            "station_definition": bench,
            "sequence_id": sequence_id,
            "station_utc_offset_minutes": offset,
            "station_timezone": zone,
        }
    )
    acc.on_event(started_event)
    for name, value in (observed or {}).items():
        acc.on_event(
            OutputRecorded(
                session_id=session_id,
                run_id=run_id,
                name=name,
                value=value,
                level="run",
            )
        )
    carriers: dict[tuple[str, int, int], list[_Meas]] = {}
    for m in measurements:
        carriers.setdefault((m.step_path, m.step_index, m.step_retry), []).append(m)
    for (step_path, step_index, step_retry), group in carriers.items():
        step: dict[str, Any] = {
            "session_id": session_id,
            "run_id": run_id,
            "step_name": step_path.rsplit("/", 1)[-1],
            "step_index": step_index,
            "step_path": step_path,
        }
        acc.on_event(StepStarted(**step, step_retry=step_retry))
        vectors: dict[tuple[int, int], list[_Meas]] = {}
        for m in group:
            if m.vector_index is not None:
                vectors.setdefault((m.vector_index, m.vector_retry), []).append(m)
        for m in group:
            if m.vector_index is None:
                acc.on_event(_recorded(step, m, vector_index=None, retry=0, step_retry=step_retry))
        for (vector_index, retry), vgroup in vectors.items():
            inputs = vgroup[0].inputs
            vec: dict[str, Any] = {
                "vector_index": vector_index,
                "vector_retry": retry,
                "step_retry": step_retry,
            }
            acc.on_event(VectorStarted(**step, **vec, inputs=inputs))
            for m in vgroup:
                if m.records:
                    acc.on_event(
                        _recorded(
                            step, m, vector_index=vector_index, retry=retry, step_retry=step_retry
                        )
                    )
            vector_outcome = outcome or ("passed" if any(m.records for m in vgroup) else "errored")
            acc.on_event(
                VectorEnded(
                    **step,
                    **vec,
                    outcome=vector_outcome,
                    inputs=inputs,
                    outputs=vgroup[0].outputs,
                )
            )
        acc.on_event(StepEnded(**step, step_retry=step_retry, outcome=outcome or "passed"))
    path = materialize_run_to_parquet(
        acc, output_dir or tmp_path / "runs", outcome=outcome or "passed"
    )
    assert path is not None
    return path, pq.read_table(path)


def _recorded(
    step: dict[str, Any], m: _Meas, *, vector_index: int | None, retry: int, step_retry: int
) -> MeasurementRecorded:
    return MeasurementRecorded(
        **step,
        vector_index=vector_index,
        vector_retry=retry,
        step_retry=step_retry,
        measurement_name=m.name,
        value=m.value,
        unit=m.unit,
        outcome=m.outcome,
        uut_pin=m.pin,
        characteristic=m.characteristic,
        limit_low=m.low,
        limit_high=m.high,
        limit_comparator=m.comparator,
        measured_at=m.at,
    )


def _summary(
    tmp_path: Path, measurements: list[_Meas], **run: Any
) -> list[read_models.MeasurementRunSummaryRow]:
    return read_models.derive_run(
        _synthetic_run_table(tmp_path, measurements, **run)
    ).measurements_run_summary


_ARROW_TYPES = {
    "STRING": pa.string(),
    "DATE": pa.date32(),
    "FLOAT64": pa.float64(),
    "INTEGER": pa.int64(),
    "BOOL": pa.bool_(),
}


def _rows_table(rows: list[Any], columns: tuple[tuple[str, Any], ...]) -> pa.Table:
    schema = pa.schema([(name, _ARROW_TYPES[kind]) for name, kind in columns])
    return pa.Table.from_pylist([row.model_dump() for row in rows], schema=schema)


def _duck_select(table: pa.Table, build: Callable[[str], str]) -> list[dict[str, Any]]:
    """Run `build(relation)` in a fresh in-memory DuckDB (session time zone NOT UTC, so any
    accidental session-time-zone dependence shows) over `table`."""
    con = duckdb.connect()
    try:
        con.execute("SET TimeZone='America/Denver'")
        con.register("src_rows", table)
        return con.sql(build("src_rows")).to_arrow_table().to_pylist()
    finally:
        con.close()


def _fold_days(rows: list[read_models.MeasurementRunSummaryRow]) -> list[dict[str, Any]]:
    table = _rows_table(rows, read_models.MEASUREMENTS_RUN_SUMMARY_COLUMNS)
    return _duck_select(table, read_models.measurements_day_summary_select)


def test_run_summary_in_body_retry_keeps_each_attempts_own_set(
    vector_retry_scenario: _Scenario,
) -> None:
    derived = read_models.derive_run(vector_retry_scenario.table)
    rows = {r.attempt: r for r in derived.measurements_run_summary}
    assert set(rows) == {"retried", "final"}
    assert rows["retried"].input_set_code != rows["final"].input_set_code
    # The catalog holds the full set behind each code: attempt 0 carried vin 3.3, attempt 1 vin 5.0.
    sets = {s.input_set_code: s.input_set for s in derived.catalog.input_sets}
    assert '"value_float":3.3' in sets[rows["retried"].input_set_code]
    assert '"value_float":5.0' in sets[rows["final"].input_set_code]
    assert rows["retried"].measurement_outcome == "failed"
    assert rows["final"].measurement_outcome == "passed"


def test_run_summary_pytest_rerun_marks_earlier_attempt_retried(tmp_path: Path) -> None:
    # Three vectors; vector 1 is rerun (step and vector counters both increment). The other
    # vectors of attempt 0 stay final.
    ms = [
        _Meas(value=1.0, vector_index=0, inputs={"vin": 1.0}),
        _Meas(value=2.0, vector_index=1, inputs={"vin": 2.0}, outcome="failed"),
        _Meas(value=3.0, vector_index=2, inputs={"vin": 3.0}),
        _Meas(value=2.1, vector_index=1, step_retry=1, vector_retry=1, inputs={"vin": 2.0}),
    ]
    rows = _summary(tmp_path, ms)
    by_value = {r.vmin: r.attempt for r in rows}
    assert by_value == {1.0: "final", 2.0: "retried", 3.0: "final", 2.1: "final"}


def test_run_summary_step_scope_rows_have_no_vector_to_rank_and_are_final(
    tmp_path: Path,
) -> None:
    # Step-scope measurements (no vector) run twice with no retry counter between: there is no
    # vector record to rank them against, so neither is superseded.
    ms = [
        _Meas(value=1.0, step_index=0, vector_index=None, inputs={"vin": 5.0}),
        _Meas(value=2.0, step_index=1, vector_index=None, inputs={"vin": 5.0}),
    ]
    rows = _summary(tmp_path, ms)
    assert len(rows) == 1
    assert rows[0].attempt == "final"
    assert rows[0].n == 2


def test_run_summary_retry_that_errored_before_measuring_still_supersedes(
    tmp_path: Path,
) -> None:
    # Attempt 0 of the point recorded a failed value; the retry has a vector record but no
    # measurement. Ranked over vector records, attempt 0 is `retried` (the web does the same).
    ms = [
        _Meas(value=2.0, outcome="failed", inputs={"vin": 2.0}),
        _Meas(value=None, step_retry=1, vector_retry=1, inputs={"vin": 2.0}, records=False),
    ]
    rows = _summary(tmp_path, ms)
    assert [(r.vmin, r.attempt) for r in rows] == [(2.0, "retried")]


def test_run_summary_infinite_values_are_excluded_like_nan(tmp_path: Path) -> None:
    inf = float("inf")
    ms = [
        _Meas(value=1.0, step_index=0, inputs={"vin": 5.0}),
        _Meas(value=inf, step_index=1, inputs={"vin": 5.0}),
        _Meas(value=-inf, step_index=2, inputs={"vin": 5.0}),
        _Meas(value=3.0, step_index=3, inputs={"vin": 5.0}),
    ]
    (row,) = _summary(tmp_path, ms)
    assert (row.row_count, row.n, row.mean, row.vmin, row.vmax) == (4, 2, 2.0, 1.0, 3.0)
    assert row.m2 == pytest.approx(2.0)


def test_run_summary_variance_overflow_is_infinity_not_an_error(tmp_path: Path) -> None:
    # A spread beyond ~1e154 overflows the squared deviation; DuckDB's `var_pop` raised
    # "VARPOP is out of range". The sum of squared deviations is +inf instead.
    ms = [
        _Meas(value=1e200, step_index=0, inputs={"vin": 5.0}),
        _Meas(value=-1e200, step_index=1, inputs={"vin": 5.0}),
    ]
    (row,) = _summary(tmp_path, ms)
    assert (row.row_count, row.n, row.mean, row.vmin, row.vmax) == (2, 2, 0.0, -1e200, 1e200)
    assert row.m2 == float("inf")


@pytest.mark.parametrize("value", [float("inf"), float("-inf")])
def test_run_summary_values_that_are_all_infinite_have_no_statistics(
    tmp_path: Path, value: float
) -> None:
    # `[1.0, inf]` used to raise VARPOP out of range; a run of only infinities is a key with
    # rows but no values.
    (row,) = _summary(
        tmp_path,
        [
            _Meas(value=1.0, step_index=0, inputs={"vin": 5.0}),
            _Meas(value=value, step_index=1, inputs={"vin": 5.0}),
        ],
    )
    assert (row.row_count, row.n, row.mean, row.m2) == (2, 1, 1.0, 0.0)
    (only,) = _summary(tmp_path, [_Meas(value=value, inputs={"vin": 5.0})])
    assert (only.row_count, only.n, only.mean, only.m2, only.vmin, only.vmax) == (
        1,
        0,
        None,
        None,
        None,
        None,
    )


def test_infinite_values_fold_and_merge_like_missing_ones(tmp_path: Path) -> None:
    # Only the per-run builder reads raw values; the fold (either dialect) and `merge_stats`
    # take statistics, which an infinity never reaches, so every merged number stays finite.
    inf = float("inf")
    ms = [
        _Meas(value=1.0, step_index=0, inputs={"vin": 5.0}),
        _Meas(value=inf, step_index=1, inputs={"vin": 5.0}),
    ]
    rows = _summary(tmp_path, ms) + _summary(tmp_path, _single_set(value=3.0))
    (cell,) = _fold_days(rows)
    assert (cell["row_count"], cell["n"], cell["mean"]) == (3, 2, 2.0)
    assert cell["m2"] == pytest.approx(2.0)
    merged = read_models.merge_stats(
        [
            read_models.StatsPart(**{k: getattr(r, k) for k in read_models.StatsPart.model_fields})
            for r in rows
        ]
    )
    assert (merged.row_count, merged.n, merged.mean) == (3, 2, 2.0)


def test_sql_fold_of_a_key_with_empty_and_valued_parts(tmp_path: Path) -> None:
    # One run's key holds only a missing value (n = 0), another's holds values: the fold adds the
    # first only to `row_count`, and its NULL mean and m2 do not poison the sums.
    empty = _summary(tmp_path, _single_set(value=None))
    valued = _summary(tmp_path, [_Meas(value=2.0, step_index=0, inputs={"vin": 5.0})]) + _summary(
        tmp_path, [_Meas(value=4.0, step_index=0, inputs={"vin": 5.0})]
    )
    assert [r.n for r in empty] == [0]
    (cell,) = _fold_days(empty + valued)
    assert (cell["row_count"], cell["n"], cell["mean"], cell["vmin"], cell["vmax"]) == (
        3,
        2,
        3.0,
        2.0,
        4.0,
    )
    assert cell["m2"] == pytest.approx(2.0)


def _single_set(**kw: Any) -> list[_Meas]:
    return [_Meas(inputs={"vin": 5.0}, **kw)]


def test_run_summary_key_keeps_pins_apart(tmp_path: Path) -> None:
    ms = [_Meas(pin="OUT1", vector_index=0), _Meas(pin="OUT2", vector_index=1)]
    assert sorted(r.uut_pin or "" for r in _summary(tmp_path, ms)) == ["OUT1", "OUT2"]


def test_run_summary_key_keeps_characteristics_apart(tmp_path: Path) -> None:
    ms = [
        _Meas(characteristic="CH-A", vector_index=0),
        _Meas(characteristic="CH-B", vector_index=1),
    ]
    assert sorted(r.characteristic or "" for r in _summary(tmp_path, ms)) == ["CH-A", "CH-B"]


def test_run_summary_key_keeps_phases_apart(tmp_path: Path) -> None:
    rows = _summary(tmp_path, _single_set(), phase="production") + _summary(
        tmp_path, _single_set(), phase="validation"
    )
    cells = _fold_days(rows)
    assert sorted(c["test_phase"] for c in cells) == ["production", "validation"]
    assert all(c["n"] == 1 for c in cells)


def test_run_summary_key_keeps_sequences_apart(tmp_path: Path) -> None:
    rows = (
        _summary(tmp_path, _single_set(), sequence_id="seq-a")
        + _summary(tmp_path, _single_set(), sequence_id="seq-b")
        + _summary(tmp_path, _single_set())
    )
    assert sorted(r.sequence_id or "" for r in rows) == ["", "seq-a", "seq-b"]
    cells = _fold_days(rows)
    assert sorted(c["sequence_id"] or "" for c in cells) == ["", "seq-a", "seq-b"]
    assert all(c["n"] == 1 for c in cells)
    # a run without a sequence keys on NULL
    assert [c["sequence_id"] for c in cells if not c["sequence_id"]] == [None]


def test_run_summary_key_keeps_limit_sets_apart(tmp_path: Path) -> None:
    ms = [
        _Meas(low=4.9, high=5.1, comparator="GELE", vector_index=0),
        _Meas(low=4.8, high=5.2, comparator="GELE", vector_index=1),
        # 0.1 + 0.2 and 0.3 differ in the last bit: grouping is lossless, never a rounded key.
        _Meas(low=0.1 + 0.2, high=1.0, comparator="GELE", vector_index=2),
        _Meas(low=0.3, high=1.0, comparator="GELE", vector_index=3),
    ]
    rows = _summary(tmp_path, ms)
    assert len(rows) == 4
    assert len(_fold_days(rows)) == 4


def test_run_summary_key_keeps_outcomes_apart(tmp_path: Path) -> None:
    ms = [
        _Meas(outcome="passed", vector_index=0, inputs={"vin": 5.0}),
        _Meas(outcome="failed", vector_index=1, inputs={"vin": 5.0}),
    ]
    rows = _summary(tmp_path, ms)
    assert sorted(r.measurement_outcome or "" for r in rows) == ["failed", "passed"]


def test_run_summary_carries_unit(tmp_path: Path) -> None:
    rows = _summary(tmp_path, _single_set(unit="mV"))
    assert [r.measurement_unit for r in rows] == ["mV"]
    assert [c["measurement_unit"] for c in _fold_days(rows)] == ["mV"]


def test_run_summary_n1_has_m2_zero(tmp_path: Path) -> None:
    (row,) = _summary(tmp_path, _single_set(value=4.25))
    assert (row.row_count, row.n, row.mean, row.m2, row.vmin, row.vmax) == (
        1,
        1,
        4.25,
        0.0,
        4.25,
        4.25,
    )


def test_run_summary_null_and_nan_excluded_and_rows_counted(tmp_path: Path) -> None:
    ms = [
        _Meas(value=2.0, step_index=0, inputs={"vin": 5.0}),
        _Meas(value=4.0, step_index=1, inputs={"vin": 5.0}),
        _Meas(value=None, step_index=2, inputs={"vin": 5.0}, outcome="failed"),
        _Meas(value=float("nan"), step_index=3, inputs={"vin": 5.0}),
    ]
    rows = _summary(tmp_path, ms)
    by_outcome = {r.measurement_outcome: r for r in rows}
    ok = by_outcome["passed"]  # the passed row holds 2.0, 4.0 and the NaN
    assert (ok.row_count, ok.n, ok.mean, ok.vmin, ok.vmax) == (3, 2, 3.0, 2.0, 4.0)
    assert ok.m2 == pytest.approx(2.0)
    bad = by_outcome["failed"]  # a failed check with no value still counts, with no statistics
    assert (bad.row_count, bad.n, bad.mean, bad.m2, bad.vmin, bad.vmax) == (
        1,
        0,
        None,
        None,
        None,
        None,
    )
    (cell,) = [c for c in _fold_days(rows) if c["measurement_outcome"] == "failed"]
    assert (cell["row_count"], cell["n"], cell["mean"], cell["m2"]) == (1, 0, None, None)


def test_run_summary_negative_zero_equals_zero(tmp_path: Path) -> None:
    ms = [
        _Meas(vector_index=0, inputs={"offset": -0.0}),
        _Meas(vector_index=1, inputs={"offset": 0.0}),
    ]
    rows = _summary(tmp_path, ms)
    assert len({r.input_set_code for r in rows}) == 1
    assert rows[0].n == 2


def test_run_summary_nan_inputs_are_one_set(tmp_path: Path) -> None:
    ms = [
        _Meas(vector_index=0, inputs={"x": float("nan")}),
        _Meas(vector_index=1, inputs={"x": -float("nan")}),
    ]
    assert len({r.input_set_code for r in _summary(tmp_path, ms)}) == 1


def test_run_summary_day_is_the_utc_day_whatever_the_session_time_zone(tmp_path: Path) -> None:
    late = datetime(2026, 9, 26, 23, 30, tzinfo=UTC)
    (row,) = _summary(tmp_path, _single_set(), started=late)
    assert row.day.isoformat() == "2026-09-26"
    table = _synthetic_run_table(tmp_path, _single_set(), started=late)
    con = duckdb.connect()
    try:
        con.execute("SET TimeZone='Asia/Tokyo'")  # +9: local day would be 09-27
        con.register("run_src", table)
        src = "(SELECT *, '' AS filename FROM run_src)"
        day = con.sql(read_models.measurements_run_summary_select(src)).to_arrow_table()
        assert day.column("day").to_pylist()[0].isoformat() == "2026-09-26"
    finally:
        con.close()


def test_run_summary_input_set_code_is_pinned() -> None:
    """The short code is a hash of the canonical set text; pin one so a DuckDB change to
    `to_json` or a rule change shows up here, not as silently split cells."""
    con = duckdb.connect()
    try:
        entries = (
            "[{'ordinal': 0, 'index': 0, 'name': 'vin', 'value_type': 'double', 'value_int': NULL,"
            " 'value_float': 5.0, 'value_bool': NULL, 'value_str': NULL,"
            " 'value_datetime': NULL::TIMESTAMPTZ, 'value_json': NULL, 'unit': 'V',"
            " 'uut_pin': NULL}]"
        )
        con.execute(f"CREATE TABLE s AS SELECT {entries} AS inputs")
        text, code = con.execute(
            "SELECT "
            f"{read_models.input_set_text_expr('inputs')}, "
            f"{read_models.input_set_code_expr(read_models.input_set_text_expr('inputs'))}"
            " FROM s"
        ).fetchone()  # type: ignore[misc]
    finally:
        con.close()
    assert text == (
        '[{"name":"vin","uut_pin":null,"value_type":"double","value_int":null,'
        '"value_float":5.0,"value_bool":null,"value_str":null,"value_datetime":null,'
        '"value_json":null,"unit":"V"}]'
    )
    assert code == "6c1e4d58287efd8b"


def test_run_summary_continuous_input_behaviour_is_not_stated() -> None:
    pytest.skip("D28 §3.3 open item O8: the behaviour for a continuous input is not stated yet.")


def _random_runs(tmp_path: Path, n_runs: int) -> list[list[read_models.MeasurementRunSummaryRow]]:
    import random

    rng = random.Random(7)
    out = []
    for r in range(n_runs):
        ms = [
            _Meas(
                value=1000.0 + rng.gauss(0, 0.001) * (1 + k),
                vector_index=k,
                inputs={"vin": 5.0},
                step_index=0,
            )
            for k in range(7)
        ]
        # every vector shares one set (vin 5.0) so all fold into one cell
        out.append(_summary(tmp_path, ms, started=_T0.replace(hour=1 + (r % 3))))
    return out


def _direct_stats(values: list[float]) -> tuple[int, float, float, float, float]:
    import statistics

    mean = statistics.fmean(values)
    return (
        len(values),
        mean,
        sum((v - mean) ** 2 for v in values),
        min(values),
        max(values),
    )


def test_day_fold_equals_direct_stats(tmp_path: Path) -> None:
    runs = _random_runs(tmp_path, 6)
    flat = [row for run in runs for row in run]
    (cell,) = _fold_days(flat)
    # Rebuild the raw values by re-deriving them from each run (rows carry n/mean/m2 only, so
    # recompute the direct stats from the same synthetic inputs).
    import random

    rng = random.Random(7)
    values = [1000.0 + rng.gauss(0, 0.001) * (1 + k) for _ in range(6) for k in range(7)]
    n, mean, m2, vmin, vmax = _direct_stats(values)
    assert cell["n"] == n
    assert cell["vmin"] == vmin
    assert cell["vmax"] == vmax
    assert cell["mean"] == pytest.approx(mean, rel=1e-15)
    assert cell["m2"] == pytest.approx(m2, rel=1e-9)
    assert cell["row_count"] == n


def test_merge_days_equals_whole_window(tmp_path: Path) -> None:
    runs = _random_runs(tmp_path, 6)  # three UTC hours, one day: split across days below
    flat = [row for run in runs for row in run]
    shifted = [
        row.model_copy(update={"day": row.day.replace(day=row.day.day + (i % 3))})
        for i, row in enumerate(flat)
    ]
    day_cells = _fold_days(shifted)
    assert len(day_cells) == 3
    parts = [
        read_models.StatsPart.model_validate({k: c[k] for k in read_models.StatsPart.model_fields})
        for c in day_cells
    ]
    merged = read_models.merge_stats(parts)
    table = _rows_table(
        [read_models.MeasurementDaySummaryRow.model_validate(c) for c in day_cells],
        read_models.MEASUREMENTS_DAY_SUMMARY_COLUMNS,
    )
    (whole,) = _duck_select(
        table,
        lambda rel: read_models.measurements_cells_fold_select(rel),
    )
    assert merged.n == whole["n"]
    assert merged.row_count == whole["row_count"]
    assert merged.vmin == whole["vmin"] and merged.vmax == whole["vmax"]
    assert merged.mean == pytest.approx(whole["mean"], rel=1e-15)
    assert merged.m2 == pytest.approx(whole["m2"], rel=1e-12)


def test_merge_stats_skips_parts_without_values() -> None:
    empty = read_models.StatsPart(row_count=2, n=0, mean=None, m2=None, vmin=None, vmax=None)
    one = read_models.StatsPart(row_count=1, n=1, mean=3.0, m2=0.0, vmin=3.0, vmax=3.0)
    merged = read_models.merge_stats([empty, one])
    assert (merged.row_count, merged.n, merged.mean, merged.m2) == (3, 1, 3.0, 0.0)
    assert read_models.merge_stats([empty]).n == 0


def test_input_sets_catalog_is_count_free_set_union(tmp_path: Path) -> None:
    ms = [
        _Meas(vector_index=0, inputs={"vin": 3.3}),
        _Meas(vector_index=1, inputs={"vin": 3.3}, step_index=1),  # same set again
        _Meas(vector_index=2, inputs={"vin": 5.0}),
    ]
    derived = read_models.derive_run(_synthetic_run_table(tmp_path, ms))
    sets = derived.catalog.input_sets
    assert len(sets) == 2
    assert set(read_models.InputSetsCatalogRow.model_fields) == {
        name for name, _ in read_models.INPUT_SETS_CATALOG_COLUMNS
    }
    assert "count" not in read_models.InputSetsCatalogRow.model_fields


def test_measurements_catalog_identity_includes_characteristic_and_pin(tmp_path: Path) -> None:
    ms = [
        _Meas(pin="OUT1", characteristic="CH-A", vector_index=0),
        _Meas(pin="OUT2", characteristic="CH-A", vector_index=1),
    ]
    derived = read_models.derive_run(_synthetic_run_table(tmp_path, ms))
    keys = {(m.measurement_name, m.characteristic, m.uut_pin) for m in derived.catalog.measurements}
    assert keys == {("v_out", "CH-A", "OUT1"), ("v_out", "CH-A", "OUT2")}


def test_inputs_measurements_catalog_identity_includes_characteristic_and_pin(
    tmp_path: Path,
) -> None:
    ms = [
        _Meas(pin="OUT1", characteristic="CH-A", vector_index=0, inputs={"vin": 5.0}),
        _Meas(pin="OUT2", characteristic="CH-B", vector_index=1, inputs={"vin": 5.0}),
    ]
    derived = read_models.derive_run(_synthetic_run_table(tmp_path, ms))
    keys = {
        (p.input_name, p.step_path, p.measurement_name, p.characteristic, p.uut_pin)
        for p in derived.catalog.inputs_measurements
    }
    assert keys == {
        ("vin", "sum/step", "v_out", "CH-A", "OUT1"),
        ("vin", "sum/step", "v_out", "CH-B", "OUT2"),
    }


def test_measurement_part_station_combination_catalog(tmp_path: Path) -> None:
    ms = [_Meas(pin="OUT1", characteristic="CH-A")]
    derived = read_models.derive_run(
        _synthetic_run_table(tmp_path, ms, part="PN-X", station="bench-x")
    )
    (row,) = derived.catalog.measurement_combinations
    assert (row.step_path, row.measurement_name, row.characteristic, row.uut_pin) == (
        "sum/step",
        "v_out",
        "CH-A",
        "OUT1",
    )
    assert (row.uut_part_number, row.station_hostname) == ("PN-X", "bench-x")


# -- BigQuery fold -------------------------------------------------------------------------


def test_bigquery_fold_has_no_float_partition_and_no_rounded_key() -> None:
    sql = read_models.measurements_day_summary_select("`t`", dialect="bigquery")
    assert "OVER" not in sql.upper()
    assert "ROUND(" not in sql.upper()
    assert "FORMAT(" not in sql.upper()
    assert "ARRAY_AGG" in sql and "UNNEST" in sql
    assert "row_count" in sql


def test_cells_select_filters_by_identity_window_and_attempt() -> None:
    request = read_models.InputSetCellsRequest(
        step_path="sum/step",
        measurement_name="v_out",
        since=datetime(2026, 9, 1, tzinfo=UTC).date(),
        until=datetime(2026, 9, 30, tzinfo=UTC).date(),
        uut_part_number="PN-X",
        include_retried=False,
    )
    for dialect in ("duckdb", "bigquery"):
        sql = read_models.input_set_cells_select(request, "day_rows", dialect=dialect)
        assert "attempt = 'final'" in sql
        assert "DATE '2026-09-01'" in sql and "DATE '2026-09-30'" in sql
        assert "uut_part_number = 'PN-X'" in sql
        assert "IS NOT DISTINCT FROM" in sql
    with_retried = read_models.input_set_cells_select(
        request.model_copy(update={"include_retried": True}), "day_rows"
    )
    assert "attempt = 'final'" not in with_retried


def _cells_request(**kw: object) -> read_models.InputSetCellsRequest:
    return read_models.InputSetCellsRequest(
        step_path="sum/step",
        measurement_name="v_out",
        since=datetime(2026, 9, 1, tzinfo=UTC).date(),
        **kw,  # type: ignore[arg-type]
    )


def test_cells_and_days_select_org_id_is_optional_and_sql_unchanged_without_it() -> None:
    request = _cells_request()
    for dialect in ("duckdb", "bigquery"):
        for builder in (read_models.input_set_cells_select, read_models.input_set_days_select):
            assert builder(request, "t", dialect=dialect) == builder(
                request, "t", dialect=dialect, org_id=None
            )
            assert "org_id" not in builder(request, "t", dialect=dialect)


def test_cells_and_days_select_filter_by_org_id_when_given() -> None:
    request = _cells_request()
    for dialect in ("duckdb", "bigquery"):
        for builder in (read_models.input_set_cells_select, read_models.input_set_days_select):
            sql = builder(request, "t", dialect=dialect, org_id="org-1")
            assert "org_id = 'org-1'" in sql
    quoted = read_models.input_set_cells_select(request, "t", org_id="o'rg")
    assert "org_id = 'o''rg'" in quoted or "org_id = 'o\\'rg'" in quoted


def test_cells_and_days_select_narrow_to_input_set_codes() -> None:
    request = _cells_request(input_set_codes=["aaaa", "bbbb"])
    for dialect in ("duckdb", "bigquery"):
        for builder in (read_models.input_set_cells_select, read_models.input_set_days_select):
            assert "input_set_code IN ('aaaa', 'bbbb')" in builder(request, "t", dialect=dialect)
    for unnarrowed in (_cells_request(), _cells_request(input_set_codes=None)):
        assert "input_set_code IN" not in read_models.input_set_days_select(unnarrowed, "t")


def test_d28_row_models_match_their_column_tuples() -> None:
    pairs = (
        (read_models.MeasurementsCatalogRow, read_models.MEASUREMENTS_CATALOG_COLUMNS),
        (read_models.InputsMeasurementsCatalogRow, read_models.INPUTS_MEASUREMENTS_CATALOG_COLUMNS),
        (read_models.InputSetsCatalogRow, read_models.INPUT_SETS_CATALOG_COLUMNS),
        (
            read_models.MeasurementCombinationsCatalogRow,
            read_models.MEASUREMENT_COMBINATIONS_CATALOG_COLUMNS,
        ),
        (read_models.StationDaysCatalogRow, read_models.STATION_DAYS_CATALOG_COLUMNS),
        (read_models.MeasurementRunSummaryRow, read_models.MEASUREMENTS_RUN_SUMMARY_COLUMNS),
        (read_models.MeasurementDaySummaryRow, read_models.MEASUREMENTS_DAY_SUMMARY_COLUMNS),
    )
    for model, columns in pairs:
        assert list(model.model_fields) == [name for name, _ in columns]


def test_day_summary_columns_are_run_summary_columns_minus_run_id() -> None:
    assert [n for n, _ in read_models.MEASUREMENTS_DAY_SUMMARY_COLUMNS] == [
        n for n, _ in read_models.MEASUREMENTS_RUN_SUMMARY_COLUMNS if n != "run_id"
    ]


@pytest.mark.parametrize("dialect", ["duckdb"])
def test_day_summary_and_cells_selects_output_their_declared_columns(dialect: str) -> None:
    empty_runs = _rows_table([], read_models.MEASUREMENTS_RUN_SUMMARY_COLUMNS)
    (con,) = (duckdb.connect(),)
    try:
        con.register("src_rows", empty_runs)
        day = con.execute(read_models.measurements_day_summary_select("src_rows"))
        assert tuple(d[0] for d in day.description) == tuple(
            n for n, _ in read_models.MEASUREMENTS_DAY_SUMMARY_COLUMNS
        )
        empty_days = _rows_table([], read_models.MEASUREMENTS_DAY_SUMMARY_COLUMNS)
        con.register("day_rows", empty_days)
        cells = con.execute(read_models.measurements_cells_fold_select("day_rows"))
        assert tuple(d[0] for d in cells.description) == tuple(
            n for n, _ in read_models.MEASUREMENTS_CELLS_COLUMNS
        )
    finally:
        con.close()


# -- D28 P3a reopen: chart limits, station-day catalog ---------------------------------------


def test_cell_and_trend_limits_have_documented_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TESTERKIT_MEASUREMENTS_CELL_LIMIT", raising=False)
    monkeypatch.delenv("TESTERKIT_MEASUREMENTS_TREND_LIMIT", raising=False)
    assert read_models.CELL_LIMIT_DEFAULT == 5000
    assert read_models.TREND_LIMIT_DEFAULT == 10
    assert read_models.cell_limit() == 5000
    assert read_models.trend_limit() == 10


def test_batch_limit_has_a_measured_default_and_reads_its_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TESTERKIT_MEASUREMENTS_BATCH_LIMIT", raising=False)
    assert read_models.BATCH_LIMIT_DEFAULT == 150
    assert read_models.batch_limit() == 150
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_BATCH_LIMIT", " 12 ")
    assert read_models.batch_limit() == 12
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_BATCH_LIMIT", "0")
    with pytest.raises(ValueError, match="TESTERKIT_MEASUREMENTS_BATCH_LIMIT"):
        read_models.batch_limit()


def test_cell_and_trend_limits_read_their_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_CELL_LIMIT", "7")
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_TREND_LIMIT", " 3 ")
    assert read_models.cell_limit() == 7
    assert read_models.trend_limit() == 3
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_CELL_LIMIT", "")
    assert read_models.cell_limit() == 5000


@pytest.mark.parametrize("bad", ["abc", "0", "-4"])
def test_a_bad_limit_setting_is_an_error(monkeypatch: pytest.MonkeyPatch, bad: str) -> None:
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_CELL_LIMIT", bad)
    with pytest.raises(ValueError, match="TESTERKIT_MEASUREMENTS_CELL_LIMIT"):
        read_models.cell_limit()


def test_values_request_rejects_input_set_codes() -> None:
    base = {
        "step_path": "sum/step",
        "measurement_name": "v_out",
        "since": "2026-09-01",
        "input_set_code": "aaaa",
    }
    read_models.InputSetValuesRequest.model_validate(base)
    with pytest.raises(ValueError, match="input_set_codes"):
        read_models.InputSetValuesRequest.model_validate({**base, "input_set_codes": ["aaaa"]})
    with pytest.raises(ValueError, match="input_set_codes"):
        read_models.InputSetValuesRequest.model_validate({**base, "input_set_codes": []})
    # a null is no input set named: a cells request's dump still turns into a values request
    read_models.InputSetValuesRequest.model_validate({**base, "input_set_codes": None})


def test_cells_batch_request_wraps_cells_requests() -> None:
    one = {"step_path": "s", "measurement_name": "m", "since": "2026-09-01"}
    batch = read_models.InputSetCellsBatchRequest.model_validate(
        {"requests": [one, {**one, "input_set_codes": ["a"]}]}
    )
    assert [r.input_set_codes for r in batch.requests] == [None, ["a"]]
    with pytest.raises(ValueError):
        read_models.InputSetCellsBatchRequest.model_validate({"requests": [one], "x": 1})


def _station_days_table(
    tmp_path: Path, **kw: Any
) -> tuple[list[read_models.StationDaysCatalogRow], pa.Table]:
    path, table = _synthetic_run(tmp_path, [_Meas(vector_index=0)], **kw)
    derived = read_models.derive_run(table)
    return derived.catalog.station_days, table


def test_station_days_catalog_row_is_one_distinct_station_day(tmp_path: Path) -> None:
    started = datetime(2026, 9, 26, 20, 0, tzinfo=UTC)  # 05:00 on 09-27 in Tokyo
    rows, _ = _station_days_table(
        tmp_path, part="PN-X", station="bench-t", started=started, offset=540, zone="Asia/Tokyo"
    )
    assert rows == [
        read_models.StationDaysCatalogRow(
            uut_part_number="PN-X",
            station_hostname="bench-t",
            station_definition="STA-RM-1",
            day=datetime(2026, 9, 27, tzinfo=UTC).date(),
            station_utc_offset_minutes=540,
            station_timezone="Asia/Tokyo",
        )
    ]
    assert list(read_models.StationDaysCatalogRow.model_fields) == [
        name for name, _ in read_models.STATION_DAYS_CATALOG_COLUMNS
    ]


def test_station_days_catalog_run_without_an_offset_sits_on_its_utc_day(tmp_path: Path) -> None:
    rows, _ = _station_days_table(tmp_path, started=datetime(2026, 9, 26, 23, 0, tzinfo=UTC))
    (row,) = rows
    assert row.day == datetime(2026, 9, 26, tzinfo=UTC).date()
    assert row.station_utc_offset_minutes is None and row.station_timezone is None


def test_station_days_catalog_select_declares_its_columns(tmp_path: Path) -> None:
    _, table = _station_days_table(tmp_path)
    con = duckdb.connect()
    try:
        con.register("run_src", table)
        cursor = con.execute(read_models.station_days_catalog_select(_RAW_SOURCE))
        assert [d[0] for d in cursor.description] == [
            n for n, _ in read_models.STATION_DAYS_CATALOG_COLUMNS
        ]
    finally:
        con.close()


def _day_rows(*specs: tuple[str, str, str, int | None, str | None]) -> list[Any]:
    return [
        read_models.StationDaysCatalogRow(
            uut_part_number=part,
            station_hostname=station,
            day=date.fromisoformat(day),
            station_utc_offset_minutes=offset,
            station_timezone=zone,
        )
        for part, station, day, offset, zone in specs
    ]


def test_station_day_label_for_view_narrows_like_the_local_read() -> None:
    days = _day_rows(
        ("P1", "la", "2026-09-26", -420, "America/Los_Angeles"),
        ("P1", "la", "2026-09-27", -420, "America/Los_Angeles"),
        ("P1", "tokyo", "2026-09-27", 540, "Asia/Tokyo"),
        ("P2", "old", "2026-08-01", None, None),
    )
    label = read_models.station_day_label_for_view
    assert label(days).label == "Day (each station's local time; older runs in UTC)"
    assert label(days, part=["P1"], station=["la"]).label == (
        "Day (station time, America/Los_Angeles)"
    )
    assert label(days, part="P1").label == "Day (each station's local time)"
    assert label(days, part="P2").label == "UTC day"
    # window: the August run is outside, so no "older runs in UTC" suffix
    assert label(days, since="2026-09-01").label == "Day (each station's local time)"
    assert label(days, until="2026-09-26", part="P1").label == (
        "Day (station time, America/Los_Angeles)"
    )
    assert label([]).label == "UTC day"


def test_station_day_label_for_view_equals_the_local_read(tmp_path: Path) -> None:
    """The cloud's rows (the catalog) and the local read (the runs relation) give one label."""
    cases = [
        [(-420, "America/Los_Angeles", "la")],
        [(-420, "America/Los_Angeles", "la"), (540, "Asia/Tokyo", "tokyo")],
        [(-420, None, "la")],
        [(-420, None, "la"), (-480, None, "la")],  # one station across a DST change
        [(-420, "America/Los_Angeles", "la"), (None, None, "la")],  # older runs in UTC
        [(None, None, "la")],
    ]
    for case in cases:
        catalog: list[read_models.StationDaysCatalogRow] = []
        con = duckdb.connect()
        try:
            run_tables = []
            for offset, zone, host in case:
                _, table = _synthetic_run(
                    tmp_path,
                    [_Meas(vector_index=0)],
                    part="PN-L",
                    station=host,
                    started=datetime(2026, 9, 26, 12, 0, tzinfo=UTC),
                    offset=offset,
                    zone=zone,
                )
                catalog += read_models.derive_run(table).catalog.station_days
                con.register("run_src", table)
                run_tables.append(con.sql(read_models.runs_select(_RAW_SOURCE)).to_arrow_table())
            con.register("runs_rel", pa.concat_tables(run_tables))
            local = read_models.station_day_label(
                [
                    read_models.StationTimeRow.model_validate(
                        dict(
                            zip(
                                (
                                    "station_hostname",
                                    "station_utc_offset_minutes",
                                    "station_timezone",
                                ),
                                r,
                                strict=True,
                            )
                        )
                    )
                    for r in con.execute(
                        read_models.local_station_time_select(
                            part=None, station=None, runs="runs_rel"
                        )
                    ).fetchall()
                ]
            )
        finally:
            con.close()
        assert read_models.station_day_label_for_view(catalog) == local, case


def test_station_days_catalog_is_in_the_registry_and_the_delta() -> None:
    assert "station_days_catalog" in read_models.READ_MODELS
    assert "station_days" in read_models.CatalogDelta.model_fields


# --------------------------------------------------------------------------- #
# What the server needs to count like TesterKit: the input-set code and the    #
# station's UTC offset on the slim shapes                                     #
# --------------------------------------------------------------------------- #

_CODE_KEY = (
    "step_path",
    "step_target",
    "step_retry",
    "vector_index",
    "vector_outer_index",
    "vector_retry",
    "index",
    "measurement_name",
)


def _index_codes(path: Path) -> dict[tuple[Any, ...], str]:
    """The input-set code the local index gives each measurement of the run file at *path*."""
    conn = duckdb.connect(":memory:")
    try:
        _ensure_schema(conn)
        _create_inflight_tables(conn)
        _create_views(conn)
        _ingest_one_file(conn, path, path.stat())
        columns = ", ".join(f'"{name}"' for name in _CODE_KEY)
        rows = conn.execute(
            f"SELECT {columns}, input_set_code FROM measurements_materialized"
        ).fetchall()
    finally:
        conn.close()
    return {tuple(row[:-1]): row[-1] for row in rows}


def _slim_codes(path: Path) -> dict[tuple[Any, ...], str]:
    return {
        tuple(getattr(row, name) for name in _CODE_KEY): row.input_set_code
        for row in read_models.derive_run(path).measurements
    }


def test_slim_input_set_code_is_the_index_code(tmp_path: Path) -> None:
    measurements = [
        _Meas(name="bare", vector_index=None, step_path="bare", step_index=1),
        _Meas(name="none", vector_index=0),
        _Meas(name="scalars", vector_index=1, inputs={"vin": 3.3, "n": 2, "on": True, "m": "a"}),
        _Meas(name="list", vector_index=2, inputs={"steps": [1.0, 2.5]}),
        _Meas(name="dict", vector_index=3, inputs={"cfg": {"gain": 2, "value_float": 1}}),
        # Two attempts of one vector, under different inputs: each keeps its own code.
        _Meas(name="retried", vector_index=4, vector_retry=0, inputs={"vin": 1.0}),
        _Meas(name="retried", vector_index=4, vector_retry=1, inputs={"vin": 2.0}),
    ]
    path, _ = _synthetic_run(tmp_path, measurements)

    codes = _slim_codes(path)

    assert codes == _index_codes(path)
    assert len(codes) == len(measurements)
    # "bare" and "none" share the empty set; every other row has its own.
    assert len(set(codes.values())) == len(measurements) - 1


def test_slim_input_set_code_of_a_0_7_file_is_the_index_code() -> None:
    runs = sorted(
        (Path(__file__).parent / "fixtures" / "data_074" / "data").rglob("runs/**/*.parquet")
    )
    codes: set[str] = set()
    for path in runs:
        slim = _slim_codes(path)
        assert slim == _index_codes(path), path.name
        codes.update(slim.values())
    empty = duckdb.execute("SELECT substr(md5('[]'), 1, 16)").fetchone()
    assert empty is not None and codes - {empty[0]}, "no 0.7 file with inputs was compared"


@pytest.mark.parametrize("offset", [None, -420], ids=["no-offset", "offset"])
def test_slim_rows_carry_the_station_utc_offset(tmp_path: Path, offset: int | None) -> None:
    path, _ = _synthetic_run(tmp_path, [_Meas()], offset=offset)

    derived = read_models.derive_run(path)

    for rows in (derived.runs, derived.measurements, derived.steps):
        assert [row.station_utc_offset_minutes for row in rows] == [offset] * len(rows)
        assert rows
