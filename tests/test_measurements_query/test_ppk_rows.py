"""Ppk rows: one per step and set of conditions (Y248), and one reading of each unit unless
asked otherwise (Y247).

Runs go through the canonical runs daemon, isolated by a unique ``uut_part_number``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.analysis.measurement_facets import PpkRow
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from tests.test_read_models import _Meas, _synthetic_run

_T0 = datetime(2026, 4, 6, 12, 0, tzinfo=UTC)


def _ingest(part: str, serial: str, day: int, measured: list[_Meas], station: str = "bench-a"):
    path, _ = _synthetic_run(
        Path("."),
        measured,
        part=part,
        station=station,
        serial=serial,
        started=_T0 + timedelta(days=day),
        output_dir=resolve_data_dir() / "runs" / "test-ppk-rows",
    )
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()


def _rail(value: float, *, load: float, index: int, retry: int = 0) -> _Meas:
    return _Meas(
        value=value,
        low=3.2,
        high=3.4,
        inputs={"load": load},
        vector_index=index,
        vector_retry=retry,
    )


def _ppk(part: str, **kwargs) -> dict[tuple[str, str | None], PpkRow]:
    with MeasurementsQuery() as q:
        rows = q.ppk(part=part, phase="all", **kwargs)
    return {(r.station, r.conditions): r for r in rows}


def _numbers(row: PpkRow) -> tuple[int, int, float | None, float | None]:
    return row.n, row.readings_left_out, row.mean, row.ppk


@pytest.fixture(scope="module")
def ten_units() -> str:
    """Ten boards, each read at two loads; SN01 is then run again and reads 3.39 V.

    First readings at load 0 are five of 3.29 and five of 3.31: mean 3.30, sigma
    sqrt(0.001 / 9) = 0.010541, Ppk 0.10 / (3 * sigma) = 3.162. At load 1 they are five of
    3.24 and five of 3.26: mean 3.25, the same sigma, Ppk 0.05 / (3 * sigma) = 1.581.
    """
    part = f"PN-PPK-{uuid4().hex[:8]}"
    for unit in range(1, 11):
        step = -0.01 if unit % 2 else 0.01
        _ingest(
            part,
            f"SN{unit:02d}",
            0,
            [
                _rail(round(3.30 + step, 2), load=0.0, index=0),
                _rail(round(3.25 + step, 2), load=1.0, index=1),
            ],
        )
    _ingest(part, "SN01", 1, [_rail(3.39, load=0.0, index=0)])
    return part


def test_one_row_per_set_of_conditions_from_each_unit_s_first_reading(ten_units: str) -> None:
    rows = _ppk(ten_units)
    assert set(rows) == {("bench-a", "load=0"), ("bench-a", "load=1")}
    assert _numbers(rows["bench-a", "load=0"]) == (10, 1, 3.3, 3.162)
    assert _numbers(rows["bench-a", "load=1"]) == (10, 0, 3.25, 1.581)
    assert {r.readings for r in rows.values()} == {"first"}
    assert {r.step_path for r in rows.values()} == {"sum/step"}


def test_last_and_all(ten_units: str) -> None:
    # Last: four of 3.29, five of 3.31 and 3.39: mean 3.31, sigma sqrt(0.008 / 9).
    assert _numbers(_ppk(ten_units, readings="last")["bench-a", "load=0"]) == (10, 1, 3.31, 1.006)
    # All: eleven readings, mean 36.39 / 11.
    assert _numbers(_ppk(ten_units, readings="all")["bench-a", "load=0"]) == (
        11,
        0,
        3.308182,
        1.058,
    )


def test_a_retry_and_a_filter_never_make_a_later_reading_the_first() -> None:
    part = f"PN-PPK-{uuid4().hex[:8]}"
    # A retry inside one run, then a run on another bench two days later.
    _ingest(
        part,
        "SN01",
        0,
        [_rail(3.31, load=0.0, index=0), _rail(3.33, load=0.0, index=0, retry=1)],
    )
    _ingest(part, "SN01", 2, [_rail(3.35, load=0.0, index=0)], station="bench-b")

    first = _ppk(part, min_samples=1)
    assert {key: (row.n, row.mean) for key, row in first.items()} == {
        ("bench-a", "load=0"): (1, 3.31)
    }
    assert _ppk(part, min_samples=1, station="bench-b") == {}
    assert _ppk(part, min_samples=1, since="2026-04-07") == {}
    last = _ppk(part, min_samples=1, readings="last")
    assert {key: (row.n, row.mean) for key, row in last.items()} == {
        ("bench-b", "load=0"): (1, 3.35)
    }


def test_another_value_of_readings_is_refused() -> None:
    with MeasurementsQuery() as q, pytest.raises(ValueError, match="'first', 'last' or 'all'"):
        q.ppk(readings="latest")  # type: ignore[arg-type]
