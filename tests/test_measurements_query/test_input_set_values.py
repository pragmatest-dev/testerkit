"""The raw-values call of one input set over the local measurements view (D28 P2).

Same fixture shape as ``test_input_set_cells.py``: the canonical singleton runs daemon, isolated
by a unique ``uut_part_number`` per module.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit.analysis.measurement_facets import FieldRef
from testerkit.analysis.measurements_query import IncludeFieldTypeError, MeasurementsQuery
from testerkit.data import read_models
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.read_models import InputSetValueRow, InputSetValuesRequest, MeasurementRow
from testerkit.data.run_store import RunStore
from tests.test_read_models import _Meas, _synthetic_run

_DAY1 = datetime(2026, 9, 26, 10, 0, tzinfo=UTC)
_DAY2 = _DAY1 + timedelta(days=1)


def _ingest(ms: list[_Meas], part: str, started: datetime) -> None:
    runs_dir = resolve_data_dir() / "runs" / "test-input-set-values"
    path, _ = _synthetic_run(Path("."), ms, part=part, started=started, output_dir=runs_dir)
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()


@pytest.fixture(scope="module")
def values_part() -> str:
    part = f"PN-VALUES-{uuid4().hex[:8]}"
    ms = [
        _Meas(value=1.0, vector_index=0, inputs={"vin": 3.3}),
        _Meas(value=3.0, vector_index=1, inputs={"vin": 5.0}, outputs={"v_read": 2.9}),
        # in-body retry of vector 2: the first attempt is superseded
        _Meas(value=9.0, vector_index=2, vector_retry=0, inputs={"vin": 7.0}),
        _Meas(value=9.5, vector_index=2, vector_retry=1, inputs={"vin": 7.0}),
    ]
    _ingest(ms, part, _DAY1)
    _ingest(ms, part, _DAY2)
    return part


def _cells_request(part: str) -> read_models.InputSetCellsRequest:
    return read_models.InputSetCellsRequest(
        step_path="sum/step",
        measurement_name="v_out",
        since=_DAY1.date(),
        uut_part_number=part,
    )


def _code_of_mean(part: str, mean: float) -> str:
    """The input-set code of the cell whose mean is `mean` (the cells call names the sets)."""
    with MeasurementsQuery() as q:
        cells = q.input_set_cells(_cells_request(part))
    (cell,) = [c for c in cells if c.mean == mean]
    return cell.input_set_code


def _request(part: str, code: str, **kw: object) -> InputSetValuesRequest:
    fields = {
        **_cells_request(part).model_dump(exclude={"input_set_codes"}),
        "input_set_code": code,
        **kw,
    }
    return InputSetValuesRequest.model_validate(fields)


def test_values_of_one_set_over_the_window(values_part: str) -> None:
    code = _code_of_mean(values_part, 3.0)
    with MeasurementsQuery() as q:
        rows = q.input_set_values(_request(values_part, code))
    assert all(isinstance(r, MeasurementRow) for r in rows)
    assert all(r.inputs == {} and r.outputs == {} for r in rows)  # nothing included
    assert [r.measurement_value for r in rows] == [3.0, 3.0]  # one per day, this set only
    assert {r.vector_index for r in rows} == {1}


def test_values_of_one_day(values_part: str) -> None:
    code = _code_of_mean(values_part, 3.0)
    with MeasurementsQuery() as q:
        rows = q.input_set_values(_request(values_part, code, day=_DAY2.date()))
    assert len(rows) == 1
    assert rows[0].run_started_at is not None
    assert rows[0].run_started_at.date() == _DAY2.date()


def test_values_final_attempts_only_unless_retried_requested(values_part: str) -> None:
    code = _code_of_mean(values_part, 9.5)
    with MeasurementsQuery() as q:
        final_only = q.input_set_values(_request(values_part, code))
        every = q.input_set_values(_request(values_part, code, include_retried=True))
    assert sorted(r.measurement_value for r in final_only if r.measurement_value) == [9.5, 9.5]
    assert sorted(r.measurement_value for r in every if r.measurement_value) == [9.0, 9.0, 9.5, 9.5]


def test_values_include_output_readback_beside_the_measurement(values_part: str) -> None:
    code = _code_of_mean(values_part, 3.0)
    include = [FieldRef.output("v_read"), FieldRef.input("vin")]
    with MeasurementsQuery() as q:
        rows = q.input_set_values(_request(values_part, code, include=include))
    assert len(rows) == 2
    for row in rows:
        assert isinstance(row, InputSetValueRow)
        assert row.measurement_value == 3.0
        assert row.outputs == {"v_read": 2.9}  # the vector's output read-back, only what's named
        assert row.inputs == {"vin": 5.0}


def test_include_rejects_a_measurement_field(values_part: str) -> None:
    with pytest.raises(ValueError, match="input and output"):
        _request(values_part, "x", include=[FieldRef.measurement("v_out")])


@pytest.fixture(scope="module")
def phased_part() -> str:
    """One part with the same measurement (one input set) in three phases, one run each."""
    part = f"PN-PHASED-{uuid4().hex[:8]}"
    for phase in ("production", "validation", "development"):
        path, _ = _synthetic_run(
            Path("."),
            [_Meas(value=3.0, vector_index=0, inputs={"vin": 5.0})],
            part=part,
            started=_DAY1,
            phase=phase,
            output_dir=resolve_data_dir() / "runs" / "test-input-set-values",
        )
        notifier = RunStore()
        try:
            notifier.notify_new_run(path)
        finally:
            notifier.close()
    return part


def test_cells_and_values_take_a_list_of_phases(phased_part: str) -> None:
    """A cell folded across phases drills down to exactly those phases' rows."""
    with MeasurementsQuery() as q:
        by_phase = {c.test_phase: c for c in q.input_set_cells(_cells_request(phased_part))}
        assert set(by_phase) == {"production", "validation", "development"}
        code = by_phase["production"].input_set_code
        for phases, expected in [
            (None, {"production", "validation", "development"}),
            (["production", "validation"], {"production", "validation"}),
            (["development"], {"development"}),
        ]:
            cells = q.input_set_cells(
                read_models.InputSetCellsRequest.model_validate(
                    {
                        **_cells_request(phased_part).model_dump(exclude={"input_set_codes"}),
                        "test_phase": phases,
                    }
                )
            )
            assert {c.test_phase for c in cells} == expected
            rows = q.input_set_values(_request(phased_part, code, test_phase=phases))
            assert {r.test_phase for r in rows} == expected
            assert len(rows) == len(expected)


@pytest.fixture(scope="module")
def sequenced_part() -> str:
    """One part with the same measurement (one input set, one step path) in sequence A,
    sequence B and no sequence, one run each."""
    part = f"PN-SEQUENCED-{uuid4().hex[:8]}"
    for sequence_id in ("seq-a", "seq-b", None):
        path, _ = _synthetic_run(
            Path("."),
            [_Meas(value=3.0, vector_index=0, inputs={"vin": 5.0})],
            part=part,
            started=_DAY1,
            sequence_id=sequence_id,
            output_dir=resolve_data_dir() / "runs" / "test-input-set-values",
        )
        notifier = RunStore()
        try:
            notifier.notify_new_run(path)
        finally:
            notifier.close()
    return part


def test_sequences_land_in_separate_cells(sequenced_part: str) -> None:
    with MeasurementsQuery() as q:
        cells = q.input_set_cells(_cells_request(sequenced_part))
        days = q.input_set_days(_cells_request(sequenced_part))
    assert sorted(c.sequence_id or "" for c in cells) == ["", "seq-a", "seq-b"]
    assert all(c.n == 1 for c in cells)  # folded separately, never together
    assert sorted(d.sequence_id or "" for d in days) == ["", "seq-a", "seq-b"]


def test_sequence_id_filters_cells_days_and_values(sequenced_part: str) -> None:
    base = _cells_request(sequenced_part).model_dump(exclude={"input_set_codes"})
    only_a = read_models.InputSetCellsRequest.model_validate({**base, "sequence_id": "seq-a"})
    with MeasurementsQuery() as q:
        cells = q.input_set_cells(only_a)
        assert [c.sequence_id for c in cells] == ["seq-a"]
        assert [d.sequence_id for d in q.input_set_days(only_a)] == ["seq-a"]
        code = cells[0].input_set_code
        rows = q.input_set_values(_request(sequenced_part, code, sequence_id="seq-a"))
        assert {r.sequence_id for r in rows} == {"seq-a"}
        assert len(q.input_set_values(_request(sequenced_part, code))) == 3


def test_cell_drill_down_is_exact_on_sequence_id(sequenced_part: str) -> None:
    with MeasurementsQuery() as q:
        cells = q.input_set_cells(_cells_request(sequenced_part))
        assert any(c.sequence_id is None for c in cells)
        for cell in cells:
            request = InputSetValuesRequest.model_validate(
                {
                    "step_path": "sum/step",
                    "measurement_name": "v_out",
                    "since": _DAY1.date(),
                    "input_set_code": cell.input_set_code,
                    "cell": cell.model_dump(),
                }
            )
            rows = q.input_set_values(request)
            assert len(rows) == cell.row_count, cell
            assert {r.sequence_id for r in rows} == {cell.sequence_id}, cell


def test_cell_excludes_the_sequence_filter(sequenced_part: str) -> None:
    with MeasurementsQuery() as q:
        cell = q.input_set_cells(_cells_request(sequenced_part))[0]
    with pytest.raises(ValueError, match="cell is given"):
        InputSetValuesRequest.model_validate(
            {
                "step_path": "sum/step",
                "measurement_name": "v_out",
                "since": _DAY1.date(),
                "input_set_code": cell.input_set_code,
                "cell": cell.model_dump(),
                "sequence_id": "seq-a",
            }
        )


def test_include_an_unknown_field_is_null_on_every_row(values_part: str) -> None:
    """The key is present with a null value: a field no picked row holds is not an error."""
    code = _code_of_mean(values_part, 3.0)
    include = [FieldRef.output("no_such_field"), FieldRef.input("vin")]
    with MeasurementsQuery() as q:
        rows = q.input_set_values(_request(values_part, code, include=include))
    assert len(rows) == 2
    assert all(r.outputs == {"no_such_field": None} for r in rows)
    assert all(r.inputs == {"vin": 5.0} for r in rows)


def test_include_rejects_an_unknown_key(values_part: str) -> None:
    with pytest.raises(ValueError, match="unknown keys"):
        _request(values_part, "x", include=[{"role": "output", "name": "v_read", "bogus": 1}])


@pytest.fixture(scope="module")
def mixed_type_part() -> str:
    """Output ``flag`` is a float in input set vin=2 and a float and a text in input set vin=1."""
    part = f"PN-MIXED-{uuid4().hex[:8]}"
    _ingest(
        [
            _Meas(value=1.0, vector_index=0, inputs={"vin": 1.0}, outputs={"flag": 1.5}),
            _Meas(value=1.0, vector_index=1, inputs={"vin": 1.0}, outputs={"flag": "x"}),
            _Meas(value=2.0, vector_index=2, inputs={"vin": 2.0}, outputs={"flag": 2.5}),
        ],
        part,
        _DAY1,
    )
    return part


def test_include_type_is_judged_within_the_picked_set(mixed_type_part: str) -> None:
    """``flag`` is mixed-type in the index, but uniform in the picked input set: it resolves."""
    code = _code_of_mean(mixed_type_part, 2.0)
    with MeasurementsQuery() as q:
        rows = q.input_set_values(
            _request(mixed_type_part, code, include=[FieldRef.output("flag")])
        )
    assert [r.outputs for r in rows] == [{"flag": 2.5}]


def test_include_mixed_types_in_the_picked_set_is_a_clear_error(mixed_type_part: str) -> None:
    code = _code_of_mean(mixed_type_part, 1.0)
    with MeasurementsQuery() as q:
        with pytest.raises(IncludeFieldTypeError, match="value_type"):
            q.input_set_values(_request(mixed_type_part, code, include=[FieldRef.output("flag")]))
        rows = q.input_set_values(
            _request(mixed_type_part, code, include=[FieldRef.output("flag", "scalar:float")])
        )
    assert sorted(r.outputs["flag"] for r in rows if r.outputs["flag"] is not None) == [1.5]


def test_values_rows_equal_the_measurements_view_rows(values_part: str) -> None:
    """The drill-down selects its columns itself (a full-view read is slow); they must stay the
    view's: every row equals the ``measurements`` view's row at the same grain key."""
    code = _code_of_mean(values_part, 3.0)
    with MeasurementsQuery() as q:
        rows = q.input_set_values(_request(values_part, code))
        view = {
            (r["run_id"], r["step_path"], r["vector_index"], r["vector_retry"], r["ordinal"]): r
            for r in q._query_dicts(
                f"SELECT * FROM measurements WHERE uut_part_number = '{values_part}'"
            )
        }
    assert rows
    for row in rows:
        expected = view[
            (row.run_id, row.step_path, row.vector_index, row.vector_retry, row.ordinal)
        ]
        assert (
            row.model_dump(exclude={"inputs", "outputs", "attempt"})
            == MeasurementRow.model_validate(expected).model_dump()
        )


def test_values_of_an_unknown_set_are_empty(values_part: str) -> None:
    with MeasurementsQuery() as q:
        assert q.input_set_values(_request(values_part, "no-such-code")) == []


# A drill-down from a cell returns exactly that cell's rows: one input set (vin = 3.3) holding
# several outcomes, limit sets and attempts.


@pytest.fixture(scope="module")
def cell_part() -> str:
    part = f"PN-CELL-{uuid4().hex[:8]}"
    vin = {"vin": 3.3}
    ms = [
        _Meas(value=1.0, vector_index=0, inputs=vin, low=0.5, high=1.5),
        _Meas(value=9.0, vector_index=1, inputs=vin, low=0.5, high=1.5, outcome="failed"),
        _Meas(value=1.1, vector_index=2, inputs=vin, low=0.0),  # no upper limit
        # in-body retry of vector 3: attempt 0 failed and is superseded by attempt 1
        _Meas(
            value=2.0,
            vector_index=3,
            vector_retry=0,
            inputs=vin,
            low=0.5,
            high=1.5,
            outcome="failed",
        ),
        _Meas(value=1.2, vector_index=3, vector_retry=1, inputs=vin, low=0.5, high=1.5),
        _Meas(value=4.0, vector_index=4, inputs=vin),  # no limits at all
    ]
    _ingest(ms, part, _DAY1)
    return part


def _only_cell_set_code(part: str) -> str:
    with MeasurementsQuery() as q:
        codes = {c.input_set_code for c in q.input_set_cells(_cells_request(part))}
    (code,) = codes
    return code


def _values(part: str, **kw: object) -> list[InputSetValueRow]:
    code = _only_cell_set_code(part)
    with MeasurementsQuery() as q:
        return q.input_set_values(_request(part, code, **kw))


def test_drill_from_a_failed_cell_returns_only_that_cells_rows(cell_part: str) -> None:
    rows = _values(cell_part, outcome="failed", limit_low=0.5, limit_high=1.5)
    assert [r.measurement_value for r in rows] == [9.0]
    assert {r.measurement_outcome for r in rows} == {"failed"}


def test_unfiltered_drill_returns_every_row_of_the_set(cell_part: str) -> None:
    assert sorted(r.measurement_value or 0 for r in _values(cell_part)) == [1.0, 1.1, 1.2, 4.0, 9.0]


def test_limit_set_is_a_null_safe_exact_match(cell_part: str) -> None:
    no_upper = _values(cell_part, limit_low=0.0, limit_high=None)
    assert [r.measurement_value for r in no_upper] == [1.1]
    no_limits = _values(cell_part, limit_low=None, limit_high=None, limit_comparator=None)
    assert [r.measurement_value for r in no_limits] == [4.0]
    both = _values(cell_part, limit_low=0.5, limit_high=1.5)
    assert sorted(r.measurement_value or 0 for r in both) == [1.0, 1.2, 9.0]


def test_outcome_alone_narrows(cell_part: str) -> None:
    rows = _values(cell_part, outcome="passed")
    assert sorted(r.measurement_value or 0 for r in rows) == [1.0, 1.1, 1.2, 4.0]


def test_rows_say_which_attempt_they_are(cell_part: str) -> None:
    rows = _values(cell_part, include_retried=True, limit_low=0.5, limit_high=1.5)
    by_value = {r.measurement_value: r.attempt for r in rows}
    assert by_value == {1.0: "final", 9.0: "final", 2.0: "retried", 1.2: "final"}
    assert {r.attempt for r in _values(cell_part)} == {"final"}  # retried are not returned


def test_drill_from_a_retried_cell(cell_part: str) -> None:
    """The retried cell (failed, attempt `retried`) is `include_retried` plus its own key."""
    rows = _values(cell_part, include_retried=True, outcome="failed", limit_low=0.5, limit_high=1.5)
    assert {(r.measurement_value, r.attempt) for r in rows} == {(9.0, "final"), (2.0, "retried")}


@pytest.fixture(scope="module")
def drill_name() -> str:
    """A measurement name no other test uses: the cells below are this fixture's alone."""
    name = f"v_drill_{uuid4().hex[:8]}"
    runs_dir = resolve_data_dir() / "runs" / "test-input-set-values"
    limits = {"low": 1.0, "high": 5.0, "comparator": "GELE"}
    same_inputs = {"vin": 5.0}
    runs: list[tuple[list[_Meas], dict[str, Any]]] = [
        # part P, station S, production: limits, a failed row, and an in-body retry
        (
            [
                _Meas(name=name, value=3.0, vector_index=0, inputs=same_inputs, **limits),
                _Meas(
                    name=name,
                    value=9.0,
                    vector_index=1,
                    vector_retry=0,
                    outcome="failed",
                    inputs=same_inputs,
                    **limits,
                ),
                _Meas(
                    name=name,
                    value=4.0,
                    vector_index=1,
                    vector_retry=1,
                    inputs=same_inputs,
                    **limits,
                ),
            ],
            {"part": "PN-D", "station": "bench-d", "phase": "production"},
        ),
        # the same measurement on another part: must stay out of P's cells
        ([_Meas(name=name, value=3.5, inputs=same_inputs, **limits)], {"part": "PN-E"}),
        # 17-significant-digit limits: must round-trip exactly through the cell match
        (
            [
                _Meas(
                    name=name,
                    value=0.0,
                    inputs=same_inputs,
                    low=-0.40015552639681573,
                    high=0.19460469481782638,
                    comparator="GELE",
                )
            ],
            {"part": "PN-F"},
        ),
        # no part, no station, no phase, no limits
        (
            [_Meas(name=name, value=2.0, inputs=same_inputs)],
            {"part": None, "station": None, "phase": None},
        ),
        # no recorded outcome, no limits
        ([_Meas(name=name, value=2.5, outcome=None, inputs=same_inputs)], {}),  # type: ignore[arg-type]
    ]
    for ms, kw in runs:
        path, _ = _synthetic_run(Path("."), ms, started=_DAY1, output_dir=runs_dir, **kw)
        notifier = RunStore()
        try:
            notifier.notify_new_run(path)
        finally:
            notifier.close()
    return name


def _drill_cells(name: str) -> list[read_models.InputSetCell]:
    request = read_models.InputSetCellsRequest(
        step_path="sum/step", measurement_name=name, since=_DAY1.date(), include_retried=True
    )
    with MeasurementsQuery() as q:
        return q.input_set_cells(request)


def _drill(name: str, cell: read_models.InputSetCell, **kw: object) -> list[InputSetValueRow]:
    request = InputSetValuesRequest.model_validate(
        {
            "step_path": "sum/step",
            "measurement_name": name,
            "since": _DAY1.date(),
            "input_set_code": cell.input_set_code,
            "cell": cell.model_dump(),
            **kw,
        }
    )
    with MeasurementsQuery() as q:
        return q.input_set_values(request)


def test_every_cell_drills_to_exactly_its_own_rows(drill_name: str) -> None:
    cells = _drill_cells(drill_name)
    assert any(c.uut_part_number is None for c in cells)
    assert any(c.station_hostname is None for c in cells)
    assert any(c.test_phase is None for c in cells)
    assert any(c.measurement_outcome is None for c in cells)
    assert any(c.limit_low is None and c.limit_high is None for c in cells)
    assert any(c.attempt == "retried" for c in cells)
    for cell in cells:
        rows = _drill(drill_name, cell)
        assert len(rows) == cell.row_count, cell
        assert {r.attempt for r in rows} == {cell.attempt}, cell
        assert {r.uut_part_number for r in rows} == {cell.uut_part_number}, cell
        assert {r.station_hostname for r in rows} == {cell.station_hostname}, cell
        assert {r.test_phase for r in rows} == {cell.test_phase}, cell
        assert {r.measurement_outcome for r in rows} == {cell.measurement_outcome}, cell
        assert {(r.limit_low, r.limit_high, r.limit_comparator) for r in rows} == {
            (cell.limit_low, cell.limit_high, cell.limit_comparator)
        }, cell


def test_cell_excludes_the_separate_filters(drill_name: str) -> None:
    cell = _drill_cells(drill_name)[0]
    for extra in (
        {"uut_part_number": "PN-D"},
        {"station_hostname": "x"},
        {"test_phase": ["production"]},
        {"outcome": "passed"},
        {"include_retried": True},
        {"limit_low": None},
    ):
        with pytest.raises(ValueError, match="cell"):
            _drill(drill_name, cell, **extra)


def test_cell_must_agree_with_the_request_identity(drill_name: str) -> None:
    cell = _drill_cells(drill_name)[0]
    with pytest.raises(ValueError, match="cell"):
        _drill(drill_name, cell, input_set_code="other")
