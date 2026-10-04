"""M4 display reduction (docs/48 D25): `m4_table` is pure and keeps the shape of the signal
(first, last, min, max per pixel column); channels are stored raw and only displayed reduced."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pyarrow as pa
import pytest

from testerkit.data.channels import window as cd

T0 = datetime(2026, 10, 3, 12, 0, 0, tzinfo=UTC)


def table(
    values: Sequence[float | None], *, step_ms: int = 1, dtype: pa.DataType | None = None
) -> pa.Table:
    return pa.table(
        {
            "received_at": pa.array(
                [T0 + timedelta(milliseconds=i * step_ms) for i in range(len(values))],
                type=pa.timestamp("us", tz="UTC"),
            ),
            "value": pa.array(values, type=dtype or pa.float64()),
            "sample_offset": pa.array(list(range(len(values))), type=pa.int64()),
        }
    )


def offsets(t: pa.Table) -> list[int]:
    return t.column("sample_offset").to_pylist()


def test_at_or_below_the_limit_returns_the_same_table() -> None:
    t = table([float(i) for i in range(40)])
    assert cd.m4_table(t, 40) is t
    assert cd.m4_table(t, 100) is t


def test_keeps_a_single_sample_spike() -> None:
    values = [0.0] * 10_000
    values[5_003] = 100.0  # one sample: M4 keeps it
    out = cd.m4_table(table(values), 400)
    assert 5_003 in offsets(out)
    assert 100.0 in out.column("value").to_pylist()
    assert out.num_rows <= 400


def test_keeps_a_single_sample_dip() -> None:
    values = [5.0] * 10_000
    values[7_777] = -50.0
    assert 7_777 in offsets(cd.m4_table(table(values), 400))


def test_keeps_first_and_last_of_every_bucket_and_of_the_window() -> None:
    n = 10_000
    t = table([float(i % 7) for i in range(n)])
    out = cd.m4_table(t, 400)
    kept = offsets(out)
    assert kept[0] == 0 and kept[-1] == n - 1
    buckets = 400 // 4
    ids = cd._bucket_ids(t, buckets).tolist()
    firsts, lasts = {}, {}
    for i, b in enumerate(ids):
        firsts.setdefault(b, i)
        lasts[b] = i
    kept_set = set(kept)
    assert all(firsts[b] in kept_set and lasts[b] in kept_set for b in firsts)


def test_output_is_ascending_a_subset_and_never_invents_rows() -> None:
    t = table([float((i * 37) % 101) for i in range(5_000)])
    out = cd.m4_table(t, 100)
    kept = offsets(out)
    assert kept == sorted(set(kept)) and set(kept) <= set(range(5_000))
    assert out.column("value").to_pylist() == [t.column("value")[i].as_py() for i in kept]
    assert out.schema == t.schema


def test_bounded_by_the_limit() -> None:
    for limit in (8, 20, 100, 1_001):
        out = cd.m4_table(table([float(i % 13) for i in range(20_000)]), limit)
        assert out.num_rows <= max(limit, 4)


def test_bucket_extremes_survive_a_sine() -> None:
    import math

    values = [math.sin(i / 50.0) for i in range(20_000)]
    out = cd.m4_table(table(values), 800)
    assert max(out.column("value").to_pylist()) == pytest.approx(max(values))
    assert min(out.column("value").to_pylist()) == pytest.approx(min(values))


def test_irregular_time_buckets_follow_the_time_axis() -> None:
    # 5000 samples in the first 50 ms, then one sample 10 s later: the late sample is kept.
    ts = [T0 + timedelta(microseconds=10 * i) for i in range(5_000)] + [T0 + timedelta(seconds=10)]
    t = pa.table(
        {
            "received_at": pa.array(ts, type=pa.timestamp("us", tz="UTC")),
            "value": pa.array([1.0] * 5_001),
            "sample_offset": pa.array(list(range(5_001)), type=pa.int64()),
        }
    )
    assert 5_000 in offsets(cd.m4_table(t, 40))


def test_null_values_do_not_break_it() -> None:
    values: Sequence[float | None] = [None] * 100 + [1.0, 2.0] + [None] * 100
    out = cd.m4_table(table(values), 8)
    assert out.num_rows <= 8
    assert 101 in offsets(out) and 100 in offsets(out) or 101 in offsets(out)


def test_non_numeric_values_keep_first_and_last_per_bucket() -> None:
    n = 1_000
    t = pa.table(
        {
            "received_at": pa.array(
                [T0 + timedelta(milliseconds=i) for i in range(n)],
                type=pa.timestamp("us", tz="UTC"),
            ),
            "value": pa.array([[float(i), 1.0] for i in range(n)]),
            "sample_offset": pa.array(list(range(n)), type=pa.int64()),
        }
    )
    out = cd.m4_table(t, 40)
    kept = offsets(out)
    assert kept[0] == 0 and kept[-1] == n - 1 and len(kept) <= 40


def test_all_rows_at_one_instant_buckets_by_position() -> None:
    t = pa.table(
        {
            "received_at": pa.array([T0] * 1_000, type=pa.timestamp("us", tz="UTC")),
            "value": pa.array([float(i) for i in range(1_000)]),
        }
    )
    out = cd.m4_table(t, 40)
    assert out.num_rows <= 40 and out.column("value")[0].as_py() == 0.0
    assert out.column("value")[out.num_rows - 1].as_py() == 999.0
