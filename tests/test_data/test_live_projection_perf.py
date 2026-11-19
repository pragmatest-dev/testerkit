"""Steady-push cost of the live projection with many never-ran rows (plan option F §5).

Run with: pytest tests/test_data/test_live_projection_perf.py -m benchmark -s
Excluded from default runs: every test is marked ``@pytest.mark.benchmark``
(``addopts = -m 'not benchmark'``), like ``test_perf.py``.

A push here is ``LiveRunProjection.refresh`` + the sync diff, timed after one catch-up
refresh, for a run with ``never`` collected-but-unrun variants and ``executed`` finished
step paths. Two cases per size: a *shift-all* push (a new variant of the already-started
step starts, so every later never-ran row's index moves by one) and a *new path* push
(another step path starts).
"""

from __future__ import annotations

import inspect
import statistics
import time
from typing import Any

import duckdb
import pytest

from testerkit.data._accumulator_pool import AccumulatorPool
from testerkit.data.events import StepsDiscovered, StepStarted
from testerkit.data.live_projection import LiveRunProjection, PartitionedAccumulator
from testerkit.data.live_rows import LiveSyncState
from tests.test_data.live_streams import (
    RUN_ID,
    SESSION_ID,
    _step_kwargs,
    as_dicts,
    plain_step_events,
    run_started,
    sweep_point_events,
    ts,
)

pytestmark = pytest.mark.benchmark

RID = str(RUN_ID)
PUSHES = 5
# The caller-owned connection only exists once the projection takes one; the same file
# measures the build before it.
_TAKES_CONNECTION = "con" in inspect.signature(LiveRunProjection.refresh).parameters


def _item(path: str, node: str, idx: int, vi: int) -> dict[str, Any]:
    return {
        "node_id": node,
        "step_index": idx,
        "step_path": path,
        "markers": None,
        "vector_count_planned": 1,
        "vector_index": vi,
    }


def _events(never: int, executed: int) -> list[Any]:
    """``executed`` finished plain steps, a started ``sweep`` step with ``never``
    collected variants, and one never-ran ``late`` path to start in the second case."""
    items = [_item("sweep", f"t.py::sweep[{i}]", executed, i) for i in range(never)]
    items.append(_item("late", "t.py::late", executed + 1, 0))
    events: list[Any] = [
        run_started(),
        StepsDiscovered(session_id=SESSION_ID, run_id=RUN_ID, items=items, occurred_at=ts(0.5)),
    ]
    for k in range(executed):
        events += plain_step_events(f"plain{k}", k, t=1 + k * 0.001)
    events.append(
        StepStarted(**_step_kwargs("sweep", executed, RUN_ID), vector_index=None, occurred_at=ts(2))
    )
    return events


def _push(proj: LiveRunProjection, state: LiveSyncState, acc: Any, con: Any, n: int) -> float:
    t0 = time.perf_counter()
    if _TAKES_CONNECTION:
        proj.refresh(acc, con=con)
    else:
        proj.refresh(acc)
    assert proj.header is not None
    pushes = state.build_pushes_from(
        RID, proj.header, proj.docs, proj.hashes, now=float(n), now_ns=n + 1
    )
    elapsed = time.perf_counter() - t0
    for push in pushes:
        state.commit(push, now=float(n))
    return elapsed


@pytest.mark.parametrize("executed", [10, 500])
@pytest.mark.parametrize("never", [0, 250, 500, 1000, 2000, 5000])
def test_steady_push_cost(never: int, executed: int) -> None:
    pool = AccumulatorPool(PartitionedAccumulator)
    for evt in as_dicts(_events(never, executed)):
        pool.dispatch(evt)
    acc = pool.get(RID)
    assert isinstance(acc, PartitionedAccumulator)
    proj, state = LiveRunProjection(), LiveSyncState()
    con = duckdb.connect(":memory:")
    t0 = time.perf_counter()
    _push(proj, state, acc, con, 0)
    catch_up = time.perf_counter() - t0

    shift = []
    for k in range(PUSHES):  # a new variant of the started step: every later row shifts
        for evt in as_dicts(sweep_point_events("sweep", executed, 1 + k, t=50 + k)):
            pool.dispatch(evt)
        shift.append(_push(proj, state, acc, con, 1 + k))
    for evt in as_dicts(plain_step_events("late", executed + 1, t=90)):  # another path starts
        pool.dispatch(evt)
    new_path = _push(proj, state, acc, con, PUSHES + 1)
    con.close()
    print(  # noqa: T201
        f"[live push] never_ran={never:5d} executed={executed:3d}: catch-up "
        f"{1000 * catch_up:7.1f} ms; shift-all push median "
        f"{1000 * statistics.median(shift):6.1f} ms max {1000 * max(shift):6.1f} ms; "
        f"new-path push {1000 * new_path:6.1f} ms"
    )
