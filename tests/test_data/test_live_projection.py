"""Incremental live projection == whole-run projection (docs/41 M6 design change).

``LiveRunProjection`` re-projects only the partitions that changed. The reference is
``project_run`` + ``to_live_docs`` over the whole run: after EVERY event (and after
random batches of events) the incremental docs, hashes and header must equal it, and
must rejoin to the whole-run ``run_detail``.
"""

from __future__ import annotations

import functools
import random
from typing import Any

import duckdb
import pyarrow as pa
import pytest

from testerkit.data import live_projection
from testerkit.data._accumulator_pool import AccumulatorPool
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import _build_step_row_from_acc, _build_unified_rows_from_acc
from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    StepEnded,
    StepsDiscovered,
    StepStarted,
    VectorEnded,
    VectorStarted,
)
from testerkit.data.live_projection import (
    LiveRunProjection,
    PartitionedAccumulator,
    _table,
    project_run,
)
from testerkit.data.live_rows import (
    DEFAULT_VECTOR_BUCKET_WIDTH,
    LiveSyncState,
    build_header,
    content_hash,
    rejoin,
    sort_detail,
    to_live_docs,
)
from testerkit.data.read_models import RunDetail, RunDetailParts, run_detail_parts
from tests.test_data.live_streams import (
    RUN_ID,
    SESSION_ID,
    _step_kwargs,
    as_dicts,
    plain_step_events,
    representative_events,
    retried_step_events,
    run_started,
    sweep_point_events,
    swept_step_events,
    ts,
)

RID = str(RUN_ID)


@functools.cache
def _con() -> duckdb.DuckDBPyConnection:
    """One connection for every refresh here, as the live pusher has; opening one costs more
    than a projection query. One thread: the queries are tiny, and more threads only take CPU
    from the other test workers."""
    return duckdb.connect(":memory:", config={"threads": 1})


def _assert_equivalent(
    acc: EventAccumulator, proj: LiveRunProjection, where: str, *, rejoined: bool = True
) -> None:
    full = project_run(acc, con=_con())
    assert full is not None
    docset = to_live_docs(full, vector_bucket_width=proj._width)
    assert {r: content_hash(d) for r, d in docset.docs.items()} == proj.hashes, where
    assert proj.header == build_header(full, truncated=docset.truncated), where
    assert proj.header is not None
    if rejoined and full.run.ended_at is not None:
        # Only at the end: while a step is on a retry, the at-rest builders give its
        # measurement rows the PREVIOUS attempt's `step_ended_at` (a min-retry lookup),
        # which the step doc (the value the docs carry) rightly does not.
        assert rejoin(proj.header.run, proj.docs.values()) == sort_detail(full), where


def _replay(
    events: list[Any],
    *,
    batches: list[int] | None = None,
    rejoined: bool = True,
    width: int = DEFAULT_VECTOR_BUCKET_WIDTH,
) -> None:
    """Feed ``events``; after every batch (default: every event) the incremental
    projection must equal the whole-run one."""
    pool = AccumulatorPool(lambda: PartitionedAccumulator(width))
    proj = LiveRunProjection(width)
    dicts = as_dicts(events)
    sizes = batches or [1] * len(dicts)
    i = 0
    for n, size in enumerate(sizes):
        for evt in dicts[i : i + size]:
            pool.dispatch(evt)
        i += size
        acc = pool.get(RID)
        assert acc is not None
        if acc._run_started is None:
            continue
        proj.refresh(acc, con=_con())
        where = f"after batch {n} (event {i}: {dicts[i - 1]['event_type']})"
        _assert_equivalent(acc, proj, where, rejoined=rejoined)
    assert i == len(dicts) or batches is not None


def _with_ghosts(events: list[Any]) -> list[Any]:
    """Representative stream whose discovered items include steps that never run."""
    out = list(events)
    idx = next(i for i, e in enumerate(out) if isinstance(e, StepsDiscovered))
    discovered = out[idx]
    extra = [
        {
            "step_target": "tests/test_hw.py::never",
            "step_index": 9,
            "step_path": "never",
            "markers": None,
            "vector_count_planned": 1,
        },
    ]
    out[idx] = discovered.model_copy(update={"items": [*discovered.items, *extra]})
    return out


def test_every_prefix_of_the_representative_run() -> None:
    _replay(representative_events())
    _replay(representative_events(ended=False))


@pytest.mark.parametrize("width", [1, 4, 100])
def test_the_vector_bucket_width_changes_the_layout_not_the_projection(width: int) -> None:
    """Any bucket width gives the same rows as the whole-run build; only the chunk
    doc layout (how many docs) differs."""
    events = [run_started(), *swept_step_events("s", 0, vectors=10, t=1)]
    _replay(events, width=width)
    pool = AccumulatorPool()
    for evt in as_dicts(events):
        pool.dispatch(evt)
    acc = pool.get(RID)
    assert acc is not None
    full = project_run(acc, con=_con())
    assert full is not None
    docs = to_live_docs(full, vector_bucket_width=width).docs.values()
    buckets = {d.bucket for d in docs if d.kind == "chunk" and d.key.step_path == "s"}
    assert buckets == {f"v{i}" for i in range(-(-10 // width))}


def test_never_ran_steps_match_the_whole_run_build() -> None:
    # A never-ran row of a step path that also ran shares its step key with the real
    # step, so the two collapse to one doc (same as the whole-run build): no rejoin check.
    _replay(_with_ghosts(representative_events()), rejoined=False)


def _planned_sweep(count: int) -> StepsDiscovered:
    item = {
        "step_target": "tests/test_hw.py::s",
        "step_index": 0,
        "step_path": "s",
        "step_type": "test",
        "markers": None,
        "vector_count_planned": count,
        "sweeps": [{"vin": [1.0 + i / 10 for i in range(count)]}],
    }
    return StepsDiscovered(session_id=SESSION_ID, run_id=RUN_ID, items=[item], occurred_at=ts(0.5))


@pytest.mark.parametrize("width", [1, 2, 100])
def test_never_ran_sweep_points_match_the_whole_run_build(width: int) -> None:
    """A sweep that ran only some of its planned points: the points that never ran project
    as placeholders live exactly as they do in the whole-run build (L3c review M1)."""
    events = [
        run_started(),
        _planned_sweep(5),
        *swept_step_events("s", 0, vectors=2, t=1),
        RunEnded(
            session_id=SESSION_ID,
            run_id=RUN_ID,
            outcome="terminated",
            message="stopped",
            occurred_at=ts(9),
        ),
    ]
    _replay(events, width=width)
    pool = AccumulatorPool(lambda: PartitionedAccumulator(width))
    for evt in as_dicts(events):
        pool.dispatch(evt)
    acc = pool.get(RID)
    assert acc is not None
    proj = LiveRunProjection(width)
    proj.refresh(acc)
    live = rejoin(proj.header.run, proj.docs.values())  # type: ignore[union-attr]
    assert sorted(v.vector_index or 0 for v in live.vectors) == [0, 1, 2, 3, 4]


def test_multi_bucket_sweep_in_random_batches() -> None:
    events = [run_started(), *swept_step_events("sweep", 0, vectors=40, t=1)]
    events += plain_step_events("plain", 1, t=3)
    rng = random.Random(7)
    sizes: list[int] = []
    left = len(events)
    while left:
        n = min(left, rng.randint(1, 25))
        sizes.append(n)
        left -= n
    _replay(events, batches=sizes)


def test_measurement_before_its_vector_reclassifies() -> None:
    """A measurement can land before its VectorStarted: step-scope until the vector
    appears, then it moves to the sweep bucket."""
    kw = {"session_id": SESSION_ID, "run_id": RUN_ID, "step_name": "s", "step_index": 0}
    events: list[Any] = [
        run_started(),
        StepStarted(**kw, step_path="s", occurred_at=ts(1)),
        MeasurementRecorded(
            **kw, step_path="s", vector_index=2, measurement_name="early", value=1.0, unit="V"
        ),
        VectorStarted(**kw, step_path="s", vector_index=2, inputs={"x": 1}, occurred_at=ts(2)),
        VectorEnded(**kw, step_path="s", vector_index=2, outcome="passed", occurred_at=ts(2)),
        StepEnded(**kw, step_path="s", outcome="passed", occurred_at=ts(3)),
    ]
    _replay(events)


def test_out_of_order_positions_reindex_earlier_docs() -> None:
    """A step that sorts BEFORE an already-projected one arrives late: the run-wide
    per-name ``index`` of the earlier-arrived rows shifts, so their docs are re-sent."""
    events: list[Any] = [run_started()]
    events += swept_step_events("late", 5, vectors=2, t=1)
    events += swept_step_events("early", 1, vectors=2, t=5)  # same names, lower step_index
    events.append(
        RunEnded(session_id=SESSION_ID, run_id=RUN_ID, outcome="passed", occurred_at=ts(60))
    )
    _replay(events)


def test_a_new_sweep_point_projects_only_its_bucket(monkeypatch: pytest.MonkeyPatch) -> None:
    """The cost guard behind M6: after the first projection, one more sweep point
    re-projects exactly one partition, whatever the sweep length."""
    pool = AccumulatorPool(PartitionedAccumulator)
    for evt in as_dicts(
        [run_started(), *swept_step_events("s", 0, vectors=200, t=1, finish=False)]
    ):
        pool.dispatch(evt)
    acc = pool.get(RID)
    assert acc is not None
    proj = LiveRunProjection()
    proj.refresh(acc)
    calls: list[tuple[str, int | None]] = []
    real = PartitionedAccumulator.partition

    def spy(self: PartitionedAccumulator, path: str, bucket: int | None) -> EventAccumulator:
        calls.append((path, bucket))
        return real(self, path, bucket)

    monkeypatch.setattr(PartitionedAccumulator, "partition", spy)
    for evt in as_dicts(sweep_point_events("s", 0, 200, t=50)):
        pool.dispatch(evt)
    assert proj.refresh(acc) is True
    assert calls == [("s", 200 // 16)]
    _assert_equivalent(acc, proj, "after one more point")
    assert proj.refresh(acc) is False  # nothing changed


def test_header_tracks_run_end_without_reprojecting_rows() -> None:
    events = representative_events(ended=False)
    pool = AccumulatorPool(PartitionedAccumulator)
    proj = LiveRunProjection()
    for evt in as_dicts(events):
        pool.dispatch(evt)
    acc = pool.get(RID)
    assert acc is not None
    proj.refresh(acc)
    assert proj.header is not None and proj.header.state == "running"
    pool.dispatch(as_dicts(representative_events()[-1:])[0])
    proj.refresh(acc)
    assert proj.header.state == "ended" and proj.header.run.outcome == "failed"
    _assert_equivalent(acc, proj, "after RunEnded")


def _discovered(*extra: dict[str, Any]) -> StepsDiscovered:
    return StepsDiscovered(
        session_id=SESSION_ID,
        run_id=RUN_ID,
        items=[dict(e) for e in extra],
        occurred_at=ts(0.5),
    )


def _item(path: str, node: str, idx: int, vi: int | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {
        "step_target": node,
        "step_index": idx,
        "step_path": path,
        "markers": None,
        "vector_count_planned": 1,
    }
    if vi is not None:
        item["vector_index"] = vi
    return item


def _final_step_docs(events: list[Any]) -> tuple[LiveRunProjection, dict[str, Any]]:
    pool = AccumulatorPool(PartitionedAccumulator)
    for evt in as_dicts(events):
        pool.dispatch(evt)
    acc = pool.get(RID)
    assert acc is not None
    proj = LiveRunProjection()
    proj.refresh(acc)
    _assert_equivalent(acc, proj, "final", rejoined=False)
    steps = {
        d.key.step_path + f"#{d.key.step_retry}": d.step
        for d in proj.docs.values()
        if d.kind == "step"
    }
    return proj, steps


def test_an_executed_step_keeps_its_doc_over_a_never_ran_row_of_the_same_path() -> None:
    _, steps = _final_step_docs(_with_ghosts(representative_events()))
    sweep = steps["sweep#0"]
    assert sweep is not None
    assert sweep["outcome"] is not None and sweep["started_at"] is not None
    assert sweep["step_name"] != "tests/test_hw.py::sweep[5]"
    assert sweep["step_index"] == 0


def test_a_pure_never_ran_path_keeps_the_last_row_as_its_doc() -> None:
    events = representative_events()
    idx = next(i for i, e in enumerate(events) if isinstance(e, StepsDiscovered))
    extra = [_item("ghostly", "t.py::ghostly[a]", 9, 0), _item("ghostly", "t.py::ghostly[b]", 9, 1)]
    events[idx] = events[idx].model_copy(update={"items": [*events[idx].items, *extra]})
    _, steps = _final_step_docs(events)
    doc = steps["ghostly#0"]
    assert doc is not None
    assert doc["outcome"] is None and doc["started_at"] is None
    assert doc["step_name"] == "ghostly[b]"


def test_a_path_goes_from_never_ran_to_executed_during_the_run() -> None:
    events: list[Any] = [
        run_started(),
        _discovered(_item("late", "t.py::late", 0), _item("other", "t.py::other", 1)),
        *plain_step_events("late", 0, t=1),
    ]
    _replay(events, rejoined=False)
    _, steps = _final_step_docs(events)
    assert steps["late#0"]["outcome"] is not None
    assert steps["other#0"]["outcome"] is None


def test_retries_of_a_step_with_a_never_ran_row_match_the_whole_run_build() -> None:
    events = [
        run_started(),
        _discovered(_item("flaky", "t.py::flaky", 0), _item("flaky", "t.py::flaky[2]", 0, 2)),
        *retried_step_events("flaky", 0, t=1),
    ]
    _replay(events, rejoined=False)
    _, steps = _final_step_docs(events)
    assert steps["flaky#0"]["outcome"] is not None
    assert steps["flaky#1"]["outcome"] is not None


# --------------------------------------------------------------------------- #
# Never-ran rows at scale: warm == cold, byte for byte                        #
# --------------------------------------------------------------------------- #


def _passes(path: str, idx: int, n: int) -> dict[str, Any]:
    """One plan entry whose step loops over ``n`` outer passes (``n`` never-ran rows)."""
    return {
        **_item(path, f"t.py::{path}", idx),
        "step_type": "test",
        "outer_sweeps": [{"x": list(range(n))}],
    }


def _variants(path: str, n: int, idx: int = 0) -> list[dict[str, Any]]:
    """``n`` collected variants of one step path (``@parametrize`` style)."""
    return [_item(path, f"t.py::{path}[{i}]", idx, i) for i in range(n)]


def _variant_block(path: str, idx: int, vis: list[int], t: float) -> list[Any]:
    """The step ``path`` executing only the variants ``vis`` (the rest were deselected or
    are still to run), in that order."""
    kw = _step_kwargs(path, idx, RUN_ID)
    out: list[Any] = [StepStarted(**kw, vector_index=None, occurred_at=ts(t))]
    for k, vi in enumerate(vis):
        out += sweep_point_events(path, idx, vi, t=t + 0.01 * (k + 1))
    out.append(
        StepEnded(
            **kw, vector_index=None, outcome="passed", occurred_at=ts(t + 0.01 * (len(vis) + 2))
        )
    )
    return out


def _run_end() -> RunEnded:
    return RunEnded(session_id=SESSION_ID, run_id=RUN_ID, outcome="passed", occurred_at=ts(900))


def _lockstep(
    events: list[Any], *, batch: int = 1, width: int = DEFAULT_VECTOR_BUCKET_WIDTH
) -> None:
    """After every ``batch`` events: the long-lived projection (its caches warm) and a
    fresh one over a fresh accumulator holding the same events (nothing cached) must
    produce byte-identical pushes, in the same doc order, hashes and header; and both
    must equal the whole-run build. Two ``LiveSyncState`` run in lockstep, as the pusher's
    would across pushes."""
    dicts = as_dicts(events)
    warm_pool = AccumulatorPool(lambda: PartitionedAccumulator(width))
    warm, warm_state, cold_state = LiveRunProjection(width), LiveSyncState(), LiveSyncState()
    for n, start in enumerate(range(0, len(dicts), batch)):
        end = min(start + batch, len(dicts))
        for evt in dicts[start:end]:
            warm_pool.dispatch(evt)
        acc = warm_pool.get(RID)
        assert acc is not None
        if acc._run_started is None:
            continue
        cold_pool = AccumulatorPool(lambda: PartitionedAccumulator(width))
        for evt in dicts[:end]:
            cold_pool.dispatch(evt)
        cold_acc = cold_pool.get(RID)
        assert cold_acc is not None
        cold = LiveRunProjection(width)
        warm.refresh(acc, con=_con())
        cold.refresh(cold_acc, con=_con())
        where = f"after {end} events ({dicts[end - 1]['event_type']})"
        assert warm.header is not None and cold.header is not None
        assert list(warm.docs) == list(cold.docs), where
        assert warm.hashes == cold.hashes, where
        assert warm.header == cold.header, where
        warm_pushes = warm_state.build_pushes_from(
            RID, warm.header, warm.docs, warm.hashes, now=float(n), now_ns=n + 1
        )
        cold_pushes = cold_state.build_pushes_from(
            RID, cold.header, cold.docs, cold.hashes, now=float(n), now_ns=n + 1
        )
        assert [p.model_dump_json() for p in warm_pushes] == [
            p.model_dump_json() for p in cold_pushes
        ], where
        for push in warm_pushes:
            warm_state.commit(push, now=float(n))
        for push in cold_pushes:
            cold_state.commit(push, now=float(n))
        _assert_equivalent(acc, warm, where, rejoined=False)


def test_warm_pushes_equal_cold_pushes_for_the_representative_run() -> None:
    _lockstep(_with_ghosts(representative_events()))
    _lockstep(_with_ghosts(representative_events(ended=False)), batch=7)


def _deselected_stream(n: int) -> list[Any]:
    """``n`` collected variants of ``sweep`` of which only a middle block (and two out of
    order) run, plus distinct never-ran paths, a plain step that runs, a retried step, an
    empty-``step_target`` pair, then a second discovery that adds and removes items."""
    mid = n // 2
    items = [
        *_variants("sweep", n),
        _item("plain", "t.py::plain", 1),
        *_variants("never", 3, 4),
        *_variants("flaky", 2, 2),
        _item("anon", "", 5),
        _item("anon", "", 5),
    ]
    rediscovered = [
        *_variants("sweep", n + 5),  # five new variants, same prefix
        _item("plain", "t.py::plain", 1),
        *_variants("never", 1, 4),  # two of three removed
        *_variants("flaky", 2, 2),
        _item("renamed", "t.py::renamed", 6),
    ]
    return [
        run_started(),
        _discovered(*items),
        *_variant_block("sweep", 0, [*range(mid, mid + 6), mid - 3, mid + 20], t=1),
        _discovered(*rediscovered),
        *plain_step_events("plain", 1, t=3),
        *retried_step_events("flaky", 2, t=5),
        _discovered(*rediscovered[:-1]),
        RunEnded(session_id=SESSION_ID, run_id=RUN_ID, outcome="passed", occurred_at=ts(60)),
        _discovered(*items[:10]),  # a ghost change AFTER the run ended
    ]


def test_many_deselected_variants_300_every_event() -> None:
    _lockstep(_deselected_stream(300))


def test_many_deselected_variants_5000_in_batches() -> None:
    _lockstep(_deselected_stream(5000), batch=9)


def test_a_variant_starting_late_shifts_every_later_never_ran_row() -> None:
    n = 40
    events: list[Any] = [run_started(), _discovered(*_variants("sweep", n)), _run_start_step(0)]
    for vi in (5, 0, 39, 17, 18):  # later variants start in an arbitrary order
        events += sweep_point_events("sweep", 0, vi, t=2 + vi * 0.01)
    _lockstep(events)


def _run_start_step(idx: int) -> StepStarted:
    return StepStarted(**_step_kwargs("sweep", idx, RUN_ID), vector_index=None, occurred_at=ts(1))


def test_empty_step_targets_do_not_collide() -> None:
    items = [_item("anon", "", 0), _item("anon", "", 0), _item("anon2", "", 1)]
    events: list[Any] = [run_started(), _discovered(*items), *plain_step_events("other", 2, t=1)]
    _lockstep(events)


def test_tests_of_one_name_in_two_files_are_two_steps_live() -> None:
    """One path, two ``step_target``s: the live run keeps a step, its reading and its outcome
    for each, as the saved run does. A reading names no target: its ``step_index`` tells."""
    targets = [f"tests/test_{f}.py::test_voltage" for f in "ab"]
    events: list[Any] = [
        run_started(),
        _discovered(*(_item("test_voltage", t, i) for i, t in enumerate(targets))),
    ]
    for i, (target, outcome) in enumerate(zip(targets, ("failed", "passed"), strict=True)):
        kw = _step_kwargs("test_voltage", i, RUN_ID)
        events += [
            StepStarted(**kw, vector_index=None, step_target=target, occurred_at=ts(1 + i)),
            MeasurementRecorded(
                **kw,
                vector_index=None,
                measurement_name="v_out",
                value=float(i),
                unit="V",
                outcome=outcome,
                occurred_at=ts(1.1 + i),
            ),
            StepEnded(
                **kw,
                vector_index=None,
                outcome=outcome,
                step_target=target,
                occurred_at=ts(1.2 + i),
            ),
        ]
    _lockstep(events)

    pool = AccumulatorPool(PartitionedAccumulator)
    for evt in as_dicts(events):
        pool.dispatch(evt)
    acc = pool.get(RID)
    assert acc is not None
    saved = project_run(acc, con=_con())
    assert saved is not None
    assert [(s.step_target, s.outcome) for s in saved.steps] == [
        (targets[0], "failed"),
        (targets[1], "passed"),
    ]
    assert [(m.step_target, m.measurement_value) for m in saved.measurements] == [
        (targets[0], 0.0),
        (targets[1], 1.0),
    ]


def test_a_never_ran_row_differs_between_indexes_only_in_step_index() -> None:
    """The invariant behind caching never-ran rows: the projected ``StepRow`` of one
    collected item depends on its ``index`` through ``step_index`` alone."""
    pool = AccumulatorPool(PartitionedAccumulator)
    for evt in as_dicts(
        [run_started(), _discovered(*_variants("sweep", 4)), *plain_step_events("a", 0, t=1)]
    ):
        pool.dispatch(evt)
    acc = pool.get(RID)
    assert isinstance(acc, PartitionedAccumulator)
    entries = acc.ghost_entries()
    assert len(entries) == 4

    def project(entry: dict[str, Any]) -> dict[str, Any]:
        row = _build_step_row_from_acc(acc, entry, run_ended_at=None, run_outcome=None)
        assert row is not None
        (step,) = run_detail_parts(_table([row]), only=frozenset({"steps"}), con=_con()).steps
        assert step.step_index == entry["index"]
        return step.model_dump(mode="json")

    entry = entries[2]
    low, high = project({**entry, "index": 1}), project({**entry, "index": 4000})
    assert low["step_index"] == 1 and high["step_index"] == 4000
    del low["step_index"], high["step_index"]
    assert low == high
    # projecting a batch at once equals projecting each alone (the SQL is row-independent)
    batch = [
        r
        for e in entries
        if (r := _build_step_row_from_acc(acc, e, run_ended_at=None, run_outcome=None))
    ]
    together = {
        (s.step_index, s.step_name): s
        for s in run_detail_parts(_table(batch), only=frozenset({"steps"}), con=_con()).steps
    }
    assert {k: s.model_dump(mode="json") for k, s in together.items()} == {
        (e["index"], e["name"]): project(e) for e in entries
    }


# --------------------------------------------------------------------------- #
# Cost guards: starting an item must not re-project the never-ran rows         #
# --------------------------------------------------------------------------- #


class _Spies:
    """Counts of the expensive calls a refresh can make."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.row_builds = 0
        self.sql_calls = 0
        self.connects = 0
        self.ghost_docs = 0
        real_row = live_projection._build_step_row_from_acc
        real_sql = live_projection.run_detail_parts
        real_connect = duckdb.connect
        real_doc = live_projection.step_doc

        def row(*a: Any, **k: Any) -> Any:
            self.row_builds += 1
            return real_row(*a, **k)

        def sql(*a: Any, **k: Any) -> Any:
            self.sql_calls += 1
            return real_sql(*a, **k)

        def connect(*a: Any, **k: Any) -> Any:
            self.connects += 1
            return real_connect(*a, **k)

        def doc(*a: Any, **k: Any) -> Any:
            self.ghost_docs += 1
            return real_doc(*a, **k)

        monkeypatch.setattr(live_projection, "_build_step_row_from_acc", row)
        monkeypatch.setattr(live_projection, "run_detail_parts", sql)
        monkeypatch.setattr(duckdb, "connect", connect)
        monkeypatch.setattr(live_projection, "step_doc", doc)


def _warm_projection(events: list[Any], con: duckdb.DuckDBPyConnection) -> tuple[Any, Any, Any]:
    pool = AccumulatorPool(PartitionedAccumulator)
    for evt in as_dicts(events):
        pool.dispatch(evt)
    acc = pool.get(RID)
    assert isinstance(acc, PartitionedAccumulator)
    proj = LiveRunProjection()
    proj.refresh(acc, con=con)
    return pool, acc, proj


def test_starting_one_more_item_does_not_reproject_the_never_ran_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    con = duckdb.connect(":memory:")
    events = [
        run_started(),
        _discovered(*_variants("sweep", 200)),
        *_variant_block("sweep", 0, [0, 1], 1),
    ]
    events.pop()  # the step is still running
    pool, acc, proj = _warm_projection(events, con)
    spies = _Spies(monkeypatch)
    for evt in as_dicts(sweep_point_events("sweep", 0, 2, t=50)):
        pool.dispatch(evt)
    assert proj.refresh(acc, con=con) is True
    assert spies.row_builds == 0  # no never-ran row is rebuilt: a start only shifts them
    assert spies.sql_calls <= 1  # the dirty bucket's one call, none for the never-ran rows
    assert spies.connects == 0
    _assert_equivalent(acc, proj, "after one more item", rejoined=False)
    con.close()


def test_a_shift_of_every_never_ran_row_builds_one_doc_per_path_and_no_sql(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    n = 5000
    con = duckdb.connect(":memory:")
    events = [
        run_started(),
        _discovered(_passes("sweep", 0, n), _passes("other", 1, 3)),
    ]
    pool, acc, proj = _warm_projection(events, con)
    assert proj.header is not None and proj.header.run.num_steps == n + 3
    spies = _Spies(monkeypatch)
    kw = _step_kwargs("sweep", 0, RUN_ID)
    for evt in as_dicts(
        [
            StepStarted(**kw, vector_index=None, vector_outer_index=17, occurred_at=ts(50)),
            StepEnded(
                **kw,
                vector_index=None,
                vector_outer_index=17,
                outcome="passed",
                occurred_at=ts(51),
            ),
        ]
    ):  # the rows after the executed pass shift by one
        pool.dispatch(evt)
    assert proj.refresh(acc, con=con) is True
    assert spies.row_builds == 0
    assert spies.sql_calls <= 1  # the executed step's one call, none for the never-ran rows
    # each planned pass is its own row and doc: one rebuilt per never-ran row, no more
    assert spies.ghost_docs <= n + 3
    assert proj.header.run.num_steps == n + 3  # pass 17 left the never-ran rows
    _assert_equivalent(acc, proj, "after the shift", rejoined=False)
    con.close()


# --------------------------------------------------------------------------- #
# run_detail_parts on a caller-owned connection                               #
# --------------------------------------------------------------------------- #


def _normalised(parts: RunDetailParts) -> RunDetail:
    """The parts in one total order (the SQL gives rows in no fixed order)."""
    return sort_detail(
        RunDetail(
            run=parts.runs[0],
            steps=parts.steps,
            vectors=parts.vectors,
            measurements=parts.measurements,
            inputs=parts.inputs,
            outputs=parts.outputs,
        )
    )


def _tables() -> list[pa.Table]:
    out = []
    for events in (
        representative_events(),
        [run_started(), *swept_step_events("s", 0, vectors=5, t=1)],
    ):
        pool = AccumulatorPool(PartitionedAccumulator)
        for evt in as_dicts(events):
            pool.dispatch(evt)
        acc = pool.get(RID)
        assert acc is not None
        out.append(_table(_build_unified_rows_from_acc(acc, None, None)))
    return out


def test_a_caller_connection_gives_the_same_parts_twice_over_two_tables() -> None:
    con = duckdb.connect(":memory:")
    for _ in range(2):
        for table in _tables():
            assert _normalised(run_detail_parts(table, con=con)) == _normalised(
                run_detail_parts(table)
            )
    with pytest.raises(duckdb.Error):
        con.sql("SELECT * FROM run_src")  # the source is unregistered after every call
    con.execute("SELECT 1")  # and the caller's connection is still open
    con.close()


def test_a_failing_call_leaves_a_fresh_connection_working() -> None:
    table = _tables()[0]
    con = duckdb.connect(":memory:")
    with pytest.raises(duckdb.Error):
        run_detail_parts(pa.table({"not_a_run_column": [1]}), only=frozenset({"steps"}), con=con)
    fresh = duckdb.connect(":memory:")
    assert _normalised(run_detail_parts(table, con=fresh)) == _normalised(run_detail_parts(table))
    fresh.close()
    con.close()
