"""Terminal fence — which rows of an ended session are left out, and which are exempt.

The daemon's own completions (a run's async ``RunMaterialized`` and a reaper ``RunEnded``,
both ``derived=True``) and replicated re-ingests (``replicated=True``, judged at their source
daemon) are never late. ``_fence_late`` returns the kept table and the ids of the rows left
out (for the do_put disposition ack). The time rule itself: ``test_late_events.py``.
"""

from __future__ import annotations

import pyarrow as pa

from testerkit.data._duckdb_daemon import _End, _fence_late, _json_is_derived, _json_is_exempt


def _batch(rows: list[tuple[str, str]]) -> pa.Table:
    """rows = list of (session_id, json). Row ids are ``e0``, ``e1``, … in order, so
    rejection assertions can name the dropped rows. Every row happened at microsecond 200."""
    return pa.table(
        {
            "id": [f"e{i}" for i in range(len(rows))],
            "session_id": [r[0] for r in rows],
            "event_type": ["measurement.recorded"] * len(rows),
            "occurred_at": pa.array([200] * len(rows), pa.timestamp("us", tz="UTC")),
            "json": [r[1] for r in rows],
        }
    )


# --------------------------------------------------------------------------- #
# _json_is_derived                                                            #
# --------------------------------------------------------------------------- #


def test_derived_true():
    assert _json_is_derived('{"derived": true}')


def test_derived_false_absent_malformed():
    assert not _json_is_derived('{"derived": false}')
    assert not _json_is_derived("{}")
    assert not _json_is_derived(None)
    assert not _json_is_derived("not json")


# --------------------------------------------------------------------------- #
# _json_is_exempt (derived OR replicated)                                     #
# --------------------------------------------------------------------------- #


def test_exempt_on_derived_or_replicated():
    assert _json_is_exempt('{"derived": true}')
    assert _json_is_exempt('{"replicated": true}')
    assert _json_is_exempt('{"derived": false, "replicated": true}')


def test_not_exempt_absent_false_malformed():
    assert not _json_is_exempt('{"derived": false, "replicated": false}')
    assert not _json_is_exempt("{}")
    assert not _json_is_exempt(None)
    assert not _json_is_exempt("not json")


# --------------------------------------------------------------------------- #
# _fence_late                                                                 #
# --------------------------------------------------------------------------- #

_ENDS = {"s1": _End(at=100, writer_key="w0", offset=5)}


def test_no_ends_passes_everything():
    t = _batch([("s1", "{}"), ("s2", "{}")])
    out, rejected = _fence_late(t, {})
    assert rejected == []
    assert out.num_rows == 2


def test_late_producer_write_rejected():
    out, rejected = _fence_late(_batch([("s1", "{}")]), _ENDS)
    assert rejected == ["e0"]
    assert out.num_rows == 0


def test_late_exempt_rows_kept():
    # RunMaterialized / reaper RunEnded carry ``derived``; a replicated re-ingest of a
    # session's own events was judged at its source.
    t = _batch([("s1", '{"derived": true}'), ("s1", '{"replicated": true}')])
    out, rejected = _fence_late(t, _ENDS)
    assert rejected == []
    assert out.num_rows == 2


def test_mixed_batch_drops_only_late_producer_rows():
    t = _batch(
        [
            ("s1", "{}"),  # late → drop
            ("s1", '{"derived": true}'),
            ("s2", "{}"),  # no end
        ]
    )
    out, rejected = _fence_late(t, _ENDS)
    assert rejected == ["e0"]
    assert out.column("id").to_pylist() == ["e1", "e2"]
