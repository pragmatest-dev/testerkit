"""The input-set cell query over the local index (D28 P1).

Runs go through the canonical singleton runs daemon (never a per-test daemon), isolated by a
unique `uut_part_number` per test. The cells read the local `measurements_day_summary` view: a
plain view over the existing measurement rows, no stored per-run table.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.data import read_models
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from tests.test_read_models import _Meas, _synthetic_run

_DAY1 = datetime(2026, 9, 26, 10, 0, tzinfo=UTC)
_DAY2 = _DAY1 + timedelta(days=1)


def _ingest(ms: list[_Meas], part: str, started: datetime) -> None:
    runs_dir = resolve_data_dir() / "runs" / "test-input-set-cells"
    path, _ = _synthetic_run(Path("."), ms, part=part, started=started, output_dir=runs_dir)
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()


@pytest.fixture(scope="module")
def cells_part() -> str:
    part = f"PN-CELLS-{uuid4().hex[:8]}"
    ms = [
        _Meas(value=1.0, vector_index=0, inputs={"vin": 3.3}),
        _Meas(value=3.0, vector_index=1, inputs={"vin": 5.0}),
        # in-body retry of vector 2: the first attempt is superseded
        _Meas(value=9.0, vector_index=2, vector_retry=0, inputs={"vin": 7.0}),
        _Meas(value=9.5, vector_index=2, vector_retry=1, inputs={"vin": 7.0}),
    ]
    _ingest(ms, part, _DAY1)
    _ingest(ms, part, _DAY2)
    return part


def _request(part: str, **kw: object) -> read_models.InputSetCellsRequest:
    return read_models.InputSetCellsRequest(
        step_path="sum/step",
        measurement_name="v_out",
        since=_DAY1.date(),
        uut_part_number=part,
        **kw,  # type: ignore[arg-type]
    )


def test_cells_merge_days_and_keep_input_sets_apart(cells_part: str) -> None:
    with MeasurementsQuery() as q:
        cells = q.input_set_cells(_request(cells_part))
    by_set = {c.input_set_code: c for c in cells}
    assert len(cells) == 3  # vin 3.3, vin 5.0, vin 7.0 (final attempt); never merged across sets
    assert all(c.attempt == "final" for c in cells)
    assert sorted(c.n for c in cells) == [2, 2, 2]  # two days merged into each cell
    assert sorted(c.mean for c in cells if c.mean is not None) == [1.0, 3.0, 9.5]
    assert len(by_set) == 3


def test_cells_include_retried_attempts_on_request(cells_part: str) -> None:
    with MeasurementsQuery() as q:
        cells = q.input_set_cells(_request(cells_part, include_retried=True))
    assert sorted(c.attempt for c in cells) == ["final", "final", "final", "retried"]
    (retried,) = [c for c in cells if c.attempt == "retried"]
    assert retried.mean == 9.0 and retried.n == 2


def test_cells_window_selects_days(cells_part: str) -> None:
    with MeasurementsQuery() as q:
        one_day = q.input_set_cells(_request(cells_part, until=_DAY1.date()))
        none = q.input_set_cells(
            _request(cells_part).model_copy(update={"since": _DAY2.date() + timedelta(days=5)})
        )
    assert sorted(c.n for c in one_day) == [1, 1, 1]
    assert none == []
