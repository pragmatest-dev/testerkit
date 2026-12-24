"""Shared channel windowed-read transforms — decode + display reduction.

The catalog-family (Arrow/Flight side) counterpart of ``run_projection`` for the
fact-table family: the shape-faithful transforms applied when reading a channel
window, single-sourced so the local :class:`~testerkit.data.channels.index.ChannelIndex`
and the cloud serving tier decode and reduce a channel window *identically*. A
bench and the cloud can never return a differently-shaped window from the same
segments.

Pure and dependency-light: no DuckDB, no I/O.
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
from tsdownsample import M4Downsampler, NaNM4Downsampler

from testerkit.data._catalog_keys import (
    SAMPLE_OFFSET_COL,
    SAMPLE_SESSION_COL,
    SAMPLE_WIRING_COL,
)
from testerkit.data._json_numbers import loads_numbers


def _numeric_values(table: pa.Table) -> np.ndarray | None:
    """``value`` as float64 (null -> NaN), or ``None`` when it is not numeric."""
    if "value" not in table.column_names:
        return None
    col = table.column("value")
    if not (pa.types.is_integer(col.type) or pa.types.is_floating(col.type)):
        return None
    return pc.cast(col, pa.float64()).fill_null(float("nan")).to_numpy(zero_copy_only=False)


def _bucket_ids(table: pa.Table, buckets: int) -> np.ndarray:
    """Pixel-column id (0..buckets-1, non-decreasing) per row, by ``received_at`` when the
    table has it and it spans a range, else by row position."""
    n = table.num_rows
    if "received_at" in table.column_names:
        t = pc.cast(table.column("received_at"), pa.int64()).to_numpy(zero_copy_only=False)
        t0, t1 = int(t.min()), int(t.max())
        if t1 > t0:
            ids = ((t - t0).astype(np.float64) * buckets / (t1 - t0)).astype(np.int64)
            return np.minimum(ids, buckets - 1)
    return np.minimum(np.arange(n, dtype=np.int64) * buckets // n, buckets - 1)


def m4_indices(table: pa.Table, max_points: int) -> list[int]:
    """Row indices M4 keeps (ascending), at most ``4 * (max_points // 4)`` (never fewer than
    4). ``table`` must be ordered by ``received_at`` ascending.

    Numeric channels use tsdownsample's M4 (``NaNM4Downsampler`` when the window has
    nulls, so a gap's NaN survives as a break); non-numeric channels keep each bucket's
    first and last row."""
    n = table.num_rows
    n_out = max(4, (max_points // 4) * 4)
    values = _numeric_values(table)
    if values is not None:
        x = None
        if "received_at" in table.column_names:
            t = pc.cast(table.column("received_at"), pa.int64()).to_numpy(zero_copy_only=False)
            if t[-1] > t[0]:
                x = t
        if n_out < 8:  # one pixel column: tsdownsample's M4 needs >= 2 bins
            keep = {0, n - 1}
            if not np.isnan(values).all():
                keep |= {int(np.nanargmin(values)), int(np.nanargmax(values))}
            return sorted(keep)
        ds = NaNM4Downsampler() if np.isnan(values).any() else M4Downsampler()
        args = (values,) if x is None else (x, values)
        idx = ds.downsample(*args, n_out=n_out)
        return sorted({0, n - 1, *np.asarray(idx).tolist()})
    ids = _bucket_ids(table, max(1, max_points // 4))
    starts = np.concatenate(([0], np.flatnonzero(np.diff(ids)) + 1))
    ends = np.concatenate((starts[1:], [n]))
    return sorted({*starts.tolist(), *(ends - 1).tolist()})


def m4_table(table: pa.Table, max_points: int) -> pa.Table:
    """M4-reduce an Arrow channel table for DISPLAY to at most ``max_points`` rows (the
    table itself when it already has that few).

    Channels are always stored raw; this reduces only what is displayed or transferred above
    a limit (docs/48 D25). M4 (Jugel et al., "M4: A Visualization-Oriented Time Series Data
    Aggregation", VLDB 2014) cuts the window's ``received_at`` range into pixel-column
    buckets and keeps each bucket's first, last, minimum and maximum row, so a line chart drawn
    from the result is pixel-identical to one drawn from every row: shape and single-sample
    spikes survive; it never smooths or averages. Non-numeric values (struct/array/string
    channels) keep each bucket's first and last row only. Never invents rows: the result is a
    subset of the input in the same order, and the window's first and last rows are kept.
    """
    if table.num_rows <= max_points:
        return table
    return table.take(m4_indices(table, max_points))


def dedup_on_sample_offset(table: pa.Table) -> pa.Table:
    """Collapse duplicate samples on the composite identity
    :data:`testerkit.data._catalog_keys.CHANNEL_SAMPLE_KEY`.

    The single shared implementation of the cross-consumer sample-dedup rule
    (docs/42 §3.2): both the local :meth:`~testerkit.data.channels.index.ChannelIndex.query`
    (union of the durable index + the live overlay, which can place the same
    sample in both) and the cloud's `channels_backend.windowed_series` (a
    sample landing in two overlapping forwarded segments) call this exact
    function so a sample is surfaced ONCE regardless of storage-layer overlap.

    `channel_id` is not read here — every caller already scopes its input to
    one channel before calling (a `WHERE channel_id = ?` / a `channel_id`-
    filtered segment set), so the columns actually compared are the
    remainder of the grain: `(wiring, session_id, sample_offset)` — each stream
    counts its own offsets, so two wirings of one name never collide. A table with
    no `wiring` column (the cloud's segments, one stream each) compares
    `(session_id, sample_offset)`. Keeps the FIRST
    occurrence of each key — the table must
    already be ordered the way the caller wants ties broken (both callers
    order by `received_at` ascending before calling this). Rows with an
    unstamped `sample_offset` (`None` or negative — legacy, pre-cursor data)
    are never collapsed: each is always kept, since a negative/absent offset
    doesn't reliably identify a sample. A no-op when the table is empty or
    has no `sample_offset` column at all (an even-older segment shape).
    """
    if table.num_rows == 0 or SAMPLE_OFFSET_COL not in table.column_names:
        return table
    sessions = table.column(SAMPLE_SESSION_COL).to_pylist()
    offsets = table.column(SAMPLE_OFFSET_COL).to_pylist()
    wirings = (
        table.column(SAMPLE_WIRING_COL).to_pylist()
        if SAMPLE_WIRING_COL in table.column_names
        else [None] * table.num_rows
    )
    seen: set[tuple[Any, Any, int]] = set()
    keep: list[int] = []
    for i, (w, s, o) in enumerate(zip(wirings, sessions, offsets, strict=True)):
        if o is not None and o >= 0:
            key = (w, s, o)
            if key in seen:
                continue
            seen.add(key)
        keep.append(i)
    return table if len(keep) == table.num_rows else table.take(keep)


def decode_value_column(table: pa.Table) -> pa.Table:
    """JSON-decode the VARCHAR ``value`` column back to typed values.

    Inverse of ``encode_value``: non-JSON strings pass through (matches
    ``batch_row_to_sample``). Values within one channel are homogeneous, so
    Arrow infers a single column type.
    """
    if "value" not in table.column_names or table.num_rows == 0:
        return table
    decoded: list[Any] = []
    for v in table.column("value").to_pylist():
        if v is None:
            decoded.append(None)
            continue
        try:
            decoded.append(loads_numbers(v))
        except (json.JSONDecodeError, TypeError):
            decoded.append(v)
    idx = table.column_names.index("value")
    return table.set_column(idx, "value", pa.array(decoded))
