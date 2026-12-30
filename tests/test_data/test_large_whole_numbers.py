"""A whole number outside the signed 64-bit range is kept exactly (#343, Y342)."""

from __future__ import annotations

import csv
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import duckdb
import pyarrow.parquet as pq
import pytest

from testerkit.analysis.history import (
    ConditionedReading,
    _add_recorded,
    _entry_value,
    _groups,
    _input_set_values,
)
from testerkit.analysis.measurements_query import _eav_typed_expr
from testerkit.analysis.runs_query import RunsQuery
from testerkit.api.responses import EventsResponse
from testerkit.api.schemas import MeasurementView
from testerkit.data._event_json import read_event_json, write_event_json
from testerkit.data._json_numbers import (
    loads_numbers,
    plain_json,
    spell_non_finite,
)
from testerkit.data._sql_helpers import io_map_select
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends._row_helpers import (
    _coerce_io_map_value,
    _io_entry,
    decode_io_structs,
)
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    StepEnded,
    StepStarted,
    VectorEnded,
    VectorStarted,
)
from testerkit.data.exporters.csv_exporter import CsvSubscriber
from testerkit.data.exporters.json_exporter import JsonSubscriber
from testerkit.data.files.catalog import catalog_row
from testerkit.data.files.models import FileArtifactMetadata
from testerkit.data.measurement_projection import io_projection_select
from testerkit.data.read_models import InputSetsCatalogRow, MeasurementRow, input_set_text_expr
from testerkit.models.run_config import canonical_json
from testerkit.ui.pages.explore_model import (
    apply_selection,
    format_value,
    is_numeric,
    parse_input_set,
    value_key,
    value_options,
)

FITS = [2**63 - 1, -(2**63), 5, -7]
LARGE = [2**63, 2**64, -(2**63) - 1, 0xFFFFFFFFFFFFFFFF, 10**399 + 1]
ALL = FITS + LARGE

_SESSION = uuid4()
_AT = datetime(2026, 6, 9, 12, 0, tzinfo=UTC)


def _events() -> list[Any]:
    """One run that takes and records each number, small and large under the one name `reg`."""
    run_id = uuid4()
    common: dict[str, Any] = {"session_id": _SESSION, "run_id": run_id, "occurred_at": _AT}
    step: dict[str, Any] = {"step_name": "t", "step_index": 0, "step_path": "t"}
    measured: list[Any] = []
    for index, number in enumerate(ALL):
        vector: dict[str, Any] = {**common, **step, "vector_index": index}
        inputs: dict[str, Any] = {"inputs": {"reg": number}, "input_units": {"reg": "LSB"}}
        outputs: dict[str, Any] = {
            "outputs": {"read": number, "many": [number]},
            "output_units": {"read": "LSB"},
        }
        reading = MeasurementRecorded(
            **vector, **inputs, **outputs, measurement_name="v", value=1.0, outcome="passed"
        )
        ended = VectorEnded(**vector, **inputs, **outputs, outcome="passed")
        measured += [VectorStarted(**vector, **inputs), reading, ended]
    return [
        RunStarted(**common, uut_serial_number="SN1", station_definition="st"),
        StepStarted(**common, **step),
        *measured,
        StepEnded(**common, **step, outcome="passed"),
        RunEnded(**common, outcome="passed", inputs={"top": 2**64}, outputs={"small": 5}),
    ]


@pytest.fixture
def run_file(tmp_path: Path) -> Path:
    acc = EventAccumulator()
    for event in _events():
        acc.on_event(event)
    path = materialize_run_to_parquet(acc, tmp_path, outcome="passed", run_ended_at=_AT)
    assert path is not None
    return path


def _entries(path: Path, column: str, name: str) -> list[dict[str, Any]]:
    return [
        entry
        for row in pq.read_table(path).to_pylist()
        if row["record_type"] == "vector"
        for entry in row[column] or []
        if entry["name"] == name
    ]


@pytest.mark.parametrize(("column", "name"), [("inputs", "reg"), ("outputs", "read")])
def test_run_file_gives_each_number_back(run_file: Path, column: str, name: str) -> None:
    entries = _entries(run_file, column, name)
    read = [decode_io_structs([e])[name] for e in entries]
    assert sorted(read) == sorted(ALL)
    assert {(e["value_type"], e["unit"]) for e in entries} == {("int", "LSB")}
    for entry, number in zip(entries, read, strict=True):
        fits = number in FITS
        assert entry["value_int"] == (number if fits else None)
        assert entry["value_str"] == (None if fits else str(number))


def test_the_shared_map_and_its_reader(run_file: Path) -> None:
    source = (
        "(SELECT vector_index AS k, UNNEST(inputs, recursive := true), 0 AS ordinal "
        f"FROM read_parquet('{run_file}') WHERE record_type = 'vector')"
    )
    with duckdb.connect() as db:
        rows = db.execute(io_map_select(source, "k", "m", "true")).fetchall()
    assert sorted(m["reg"] for _, m in rows) == sorted(str(n) for n in ALL)
    for number in [2**53 + 1, -(2**53) - 1, *LARGE]:
        read = _coerce_io_map_value(str(number))
        assert (type(read), read) == (int, number)
    for text in ("5", str(2**53), "1.5", "1e+20", "-7"):
        assert (type(_coerce_io_map_value(text)), _coerce_io_map_value(text)) == (
            float,
            float(text),
        )


def test_a_text_that_only_looks_like_the_number_is_read_as_before() -> None:
    digits = "18446744073709551616"
    for text in (
        "0012345678901234567890",
        "-0012345678901234567890",
        f"+{digits}",
        f" {digits}",
        "".join(chr(0x660 + int(c)) for c in digits),
        "1e400",
    ):
        read = _coerce_io_map_value(text)
        assert (type(read), read) == (float, float(text)), text


def test_an_axis_holds_the_point() -> None:
    from testerkit.analysis.measurements_query import FieldRef

    expr = _eav_typed_expr(FieldRef.input("reg", value_type="int"), "e")
    with duckdb.connect() as db:
        db.execute("CREATE TABLE e (value_int BIGINT, value_str VARCHAR)")
        db.execute("INSERT INTO e VALUES (5, NULL), (NULL, ?)", [str(2**64)])
        assert db.execute(f"SELECT {expr} FROM e").fetchall() == [(5.0,), (float(2**64),)]


def test_projected_rows_hold_the_digits_and_fitting_numbers_are_as_before(run_file: Path) -> None:
    source = f"(SELECT *, '' AS filename FROM read_parquet('{run_file}'))"
    with duckdb.connect() as db:
        rows = db.execute(
            f"SELECT value_json, value FROM ({io_projection_select(source)}) WHERE name = 'reg'"
        ).fetchall()
    assert sorted(text for text, _ in rows) == sorted(str(n) for n in ALL)
    assert all(value == float(text) for text, value in rows if len(text) < 100)


def _input_set_row(number: int) -> InputSetsCatalogRow:
    entry = _io_entry("reg", number)
    literal = (
        "[{'name': 'reg', 'uut_pin': NULL, 'value_type': 'int', "
        f"'value_int': {entry['value_int'] if entry['value_int'] is not None else 'NULL'}::BIGINT, "
        "'value_float': NULL::DOUBLE, 'value_bool': NULL, "
        f"'value_str': {repr(entry['value_str']) if entry['value_str'] else 'NULL'}::VARCHAR, "
        "'value_datetime': CAST(NULL AS TIMESTAMPTZ), 'value_json': NULL, 'unit': NULL}]"
    )
    row = duckdb.execute(f"SELECT {input_set_text_expr(literal)}").fetchone()
    assert row is not None
    return InputSetsCatalogRow.model_construct(input_set_code=str(number), input_set=row[0])


def test_two_large_numbers_are_two_input_sets_and_a_filter_finds_each() -> None:
    numbers = [5, 2**64, 2**64 + 1, 10**399 + 1]
    sets = [parse_input_set(_input_set_row(n)) for n in numbers]
    assert [s.values["reg"] for s in sets] == numbers
    assert [format_value(n) for n in numbers] == ["5", *[str(n) for n in numbers[1:]]]
    assert format_value(1_000_000) == "1e+06"  # a number that fits reads as before
    assert list(value_options(sets[:3], "reg").values()) == [format_value(n) for n in numbers[:3]]
    assert set(value_options(sets, "reg").values()) == {format_value(n) for n in numbers}
    for number in numbers:
        kept = apply_selection(sets, {"reg": [value_key(number)]})
        assert [s.values["reg"] for s in kept] == [number]
    # A number no chart axis can hold is a category, not a crash.
    assert is_numeric(sets[:3], "reg") and not is_numeric(sets, "reg")
    for number in numbers:
        text = _input_set_row(number).input_set
        assert _input_set_values(text) == {"reg": number}


def test_history_reads_the_number(run_file: Path) -> None:
    for entry in _entries(run_file, "outputs", "read"):
        value = _entry_value(entry)
        assert type(value) is int and value in ALL
    # Grouping numbers to compare takes one that no float holds.
    values: list[Any] = [1, 2, 3, 4, 10**399]
    assert _groups(values) == values
    reading = ConditionedReading.model_construct(recorded={"r": 2**64, "s": 5})
    assert reading.model_dump(mode="json", include={"recorded"}) == {
        "recorded": {"r": str(2**64), "s": 5}
    }


def test_json_that_is_sent_has_the_digits_as_text() -> None:
    values = {"a": 2**64, "b": [-(2**63) - 1, 2**63 - 1], "c": -(2**63), "d": True}
    sent = {"a": str(2**64), "b": [str(-(2**63) - 1), 2**63 - 1], "c": -(2**63), "d": True}
    assert spell_non_finite(values) == sent
    row = MeasurementView(measurement_name="m", inputs=values, outputs=values)
    for answer in (row.model_dump(mode="json"), json.loads(row.model_dump_json())):
        assert answer["inputs"] == answer["outputs"] == sent
    assert row.model_dump()["outputs"] == values
    events = EventsResponse(events=[{"outputs": values}], count=1)
    assert events.model_dump(mode="json")["events"] == [{"outputs": sent}]


def test_text_that_testerkit_reads_back_keeps_the_number() -> None:
    values = {"a": 2**64, "b": [10**399, math.inf]}
    event = MeasurementRecorded(
        session_id=_SESSION,
        step_name="s",
        step_index=0,
        measurement_name="m",
        outputs=values,
    )
    assert read_event_json(write_event_json(event))["outputs"] == values
    assert loads_numbers(_io_entry("x", values)["value_json"]) == values
    # A stored list reads the same here as in SQL, with or without a wrapped number.
    assert plain_json(_io_entry("x", values["b"])["value_json"]) == f'[{10**399}, "Infinity"]'


def test_config_text_is_unchanged() -> None:
    assert canonical_json({"a": 2**64, "b": math.nan}) == f'{{"a":{2**64},"b":"NaN"}}'


def _export(subscriber: Any) -> None:
    subscriber.open()
    for event in _events():
        subscriber.on_event(event)
    subscriber.close()


def _tdms_channel(folder: Path) -> list[Any]:
    [tdms] = folder.rglob("*.tdms")
    return list(pytest.importorskip("nptdms").TdmsFile.read(tdms)["t"]["in_reg"][:])


def test_hdf5_keeps_the_digits(tmp_path: Path) -> None:
    h5py = pytest.importorskip("h5py")
    from testerkit.data.exporters.hdf5 import Hdf5Subscriber

    _export(Hdf5Subscriber(tmp_path))
    [hdf5] = tmp_path.rglob("*.hdf5")
    with h5py.File(hdf5, "r") as f:
        assert f.attrs["run_input_top"] == str(2**64)
        assert f.attrs["run_output_small"] == 5
        for index, number in enumerate(ALL):
            attrs = f[f"steps/t/vectors/{index}"].attrs
            assert attrs["input_reg"] == (number if number in FITS else str(number))


def test_tdms_keeps_the_digits(tmp_path: Path) -> None:
    pytest.importorskip("nptdms")
    from testerkit.data.exporters.tdms import TdmsSubscriber

    _export(TdmsSubscriber(tmp_path))
    assert _tdms_channel(tmp_path) == [str(n) for n in ALL]


def test_csv_and_json_keep_the_digits(tmp_path: Path) -> None:
    for kind in (CsvSubscriber, JsonSubscriber):
        _export(kind(tmp_path / kind.__name__))

    [table] = (tmp_path / "CsvSubscriber").rglob("*.csv")
    with table.open() as f:
        assert [row["input_reg"] for row in csv.DictReader(f)] == [str(n) for n in ALL]

    [exported] = (tmp_path / "JsonSubscriber").rglob("*.json")
    assert json.loads(exported.read_text())["run_inputs"] == {"top": str(2**64)}
    steps = json.loads(exported.read_text())["steps"]
    sent = [v["params"]["reg"] for v in steps[0]["vectors"]]
    assert sent == [n if n in FITS else str(n) for n in ALL]


def test_tdms_channel_of_fitting_numbers_stays_numbers(tmp_path: Path) -> None:
    pytest.importorskip("nptdms")
    from testerkit.data.exporters.tdms import TdmsSubscriber

    sub = TdmsSubscriber(tmp_path)
    sub.open()
    for event in _events():
        if isinstance(event, MeasurementRecorded) and event.inputs["reg"] not in FITS:
            continue
        sub.on_event(event)
    sub.close()
    assert _tdms_channel(tmp_path) == [float(n) for n in FITS]


def test_a_tdms_text_channel_shortens_only_the_large_numbers() -> None:
    pytest.importorskip("nptdms")
    from testerkit.data.exporters.tdms import _column

    values = [math.nan, math.inf, -math.inf, None, "a", 5, 2**64]
    assert list(_column(values)) == ['"NaN"', '"Infinity"', '"-Infinity"', "", "a", "5", str(2**64)]


def test_history_reads_an_observed_number_from_the_outputs_table() -> None:
    """The query has to select `value_type`, or the digits are read as text."""
    row = MeasurementRow.model_construct(
        run_id="r", step_path="t", step_retry=0, vector_index=0, vector_outer_index=None
    )
    reading = ConditionedReading.model_construct(row=row, recorded={})
    with duckdb.connect() as db:
        db.execute(
            "CREATE TABLE outputs AS SELECT 'r' AS run_id, 't' AS step_path, "
            "NULL::VARCHAR AS step_target, 0 AS step_retry, "
            "0 AS vector_index, NULL::INTEGER AS vector_outer_index, row.vector_retry AS "
            "vector_retry, 'read' AS name, 'int' AS value_type, NULL::BIGINT AS value_int, "
            "NULL::DOUBLE AS value_float, NULL::BOOLEAN AS value_bool, ? AS value_str "
            "FROM (SELECT NULL::INTEGER AS vector_retry) row",
            [str(2**64)],
        )

        class Runs:
            def _query_dicts(self, sql: str) -> list[dict[str, Any]]:
                return db.sql(sql).to_arrow_table().to_pylist()

        _add_recorded(cast(RunsQuery, Runs()), [reading], {"r": {}})
    assert reading.recorded == {"read": 2**64}


def test_explore_writes_a_number_in_full_only_beyond_2_to_the_53() -> None:
    for sign in (1, -1):
        edge = sign * 2**53
        assert format_value(edge) == f"{edge:g}"
        assert format_value(edge + sign) == str(edge + sign)


def test_the_files_catalog_keeps_the_number() -> None:
    meta = FileArtifactMetadata(
        extension="bin",
        mime="x/y",
        size_bytes=1,
        attributes={"n": 2**64, "x": math.nan},
    )
    row = catalog_row(uri="file://a", session_id="s", name="a", key="k", meta=meta, created_at=_AT)
    assert row["attributes"] == f'{{"n": {2**64}, "x": "NaN"}}'
