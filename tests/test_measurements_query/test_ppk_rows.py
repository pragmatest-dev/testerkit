"""Ppk rows: one per step and set of conditions (Y248), and one reading of each unit unless
asked otherwise (Y247).

Runs go through the canonical runs daemon, isolated by a unique ``uut_part_number``.
"""

from __future__ import annotations

from dataclasses import replace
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
        rows = q.ppk(uut_part_number=part, test_phase="all", **kwargs)
    return {(r.station_hostname, r.conditions): r for r in rows}


def _numbers(row: PpkRow) -> tuple[int, int, float | None, float | None]:
    return row.n, row.readings_left_out, round(row.mean or 0, 6), row.ppk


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
    assert _ppk(part, min_samples=1, station_hostname="bench-b") == {}
    assert _ppk(part, min_samples=1, since="2026-04-07") == {}
    last = _ppk(part, min_samples=1, readings="last")
    assert {key: (row.n, row.mean) for key, row in last.items()} == {
        ("bench-b", "load=0"): (1, 3.35)
    }


@pytest.mark.parametrize("no_number", [None, float("nan"), float("inf")])
def test_a_reading_that_is_no_number_does_not_take_the_unit_s_place(
    no_number: float | None,
) -> None:
    part = f"PN-PPK-{uuid4().hex[:8]}"

    def run(unit: int, day: int, value: float | None) -> None:
        _ingest(part, f"SN{unit:02d}", day, [_rail(value, load=0.0, index=0)])  # type: ignore[arg-type]

    run(1, 0, no_number)
    run(1, 1, 3.25)
    run(2, 0, 3.31)
    run(3, 0, no_number)
    run(3, 1, 3.35)
    run(4, 0, 3.30)
    run(4, 1, 3.39)

    row = _ppk(part, min_samples=1)["bench-a", "load=0"]

    assert (row.n, row.mean, row.readings_left_out) == (4, 3.3025, 1)

    run(2, 1, no_number)
    last = _ppk(part, min_samples=1, readings="last")["bench-a", "load=0"]
    assert (last.n, last.mean) == (4, 3.325)  # 3.25, 3.31, 3.35, 3.39


def test_the_last_reading_is_the_latest_one_not_the_one_retried_most() -> None:
    part = f"PN-PPK-{uuid4().hex[:8]}"
    # Two vectors at the same conditions; only the first one was retried.
    measured = [(3.31, 0, 0), (3.33, 0, 1), (3.35, 1, 0)]
    _ingest(
        part,
        "SN01",
        0,
        [
            replace(
                _rail(value, load=0.0, index=index, retry=retry),
                at=_T0 + timedelta(seconds=second),
            )
            for second, (value, index, retry) in enumerate(measured)
        ],
    )

    assert _ppk(part, min_samples=1, readings="last")["bench-a", "load=0"].mean == 3.35
    assert _ppk(part, min_samples=1)["bench-a", "load=0"].mean == 3.31


def test_conditions_that_read_the_same_show_the_digits_that_differ() -> None:
    part = f"PN-PPK-{uuid4().hex[:8]}"
    _ingest(
        part,
        "SN01",
        0,
        [_rail(3.31, load=0.3, index=0), _rail(3.29, load=0.1 + 0.2, index=1)],
    )

    assert set(_ppk(part, min_samples=1)) == {
        ("bench-a", "load=0.3"),
        ("bench-a", "load=0.30000000000000004"),
    }


def test_a_small_mean_and_sigma_are_not_rounded_to_zero() -> None:
    part = f"PN-PPK-{uuid4().hex[:8]}"
    for unit, amps in enumerate((2e-7, 2.2e-7), start=1):
        _ingest(part, f"SN{unit:02d}", 0, [_Meas(value=amps, unit="A", high=1e-6)])

    (row,) = _ppk(part, min_samples=1).values()

    assert row.mean == pytest.approx(2.1e-7)
    assert row.sigma == pytest.approx(1.4142e-8, rel=1e-3)


def test_another_value_of_readings_is_refused() -> None:
    with MeasurementsQuery() as q, pytest.raises(ValueError, match="'first', 'last' or 'all'"):
        q.ppk(readings="latest")  # type: ignore[arg-type]
