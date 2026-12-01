"""A record's message (why it ended as it did) is carried by the end events, folded
into the ``step_message`` / ``vector_message`` / ``run_message`` row columns, and
read back by ``StepsQuery`` as ``message``."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pyarrow.parquet as pq

from testerkit.analysis.steps_query import StepsQuery
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.events import (
    RunEnded,
    RunStarted,
    StepEnded,
    StepStarted,
    VectorEnded,
    VectorStarted,
)
from testerkit.data.run_store import RunStore

_T0 = datetime(2026, 12, 1, 12, 0, 0, tzinfo=UTC)


def _record_run() -> tuple[str, str]:
    acc = EventAccumulator()
    run_id, session_id = uuid4(), uuid4()
    acc.on_event(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            occurred_at=_T0,
            station_definition="STA-MSG-1",
            station_hostname="bench-msg",
            uut_serial_number=f"SN-MSG-{run_id}",
            uut_part_number="PN-MSG-1",
            part_definition="PART-MSG-1",
            test_phase="development",
        )
    )

    def step(index: int, name: str) -> dict:
        return {
            "session_id": session_id,
            "run_id": run_id,
            "step_name": name,
            "step_index": index,
            "step_path": name,
            "step_type": "test",
            "step_target": f"tests/test_msg.py::{name}",
        }

    skipped, errored, swept, plain = (
        step(0, "skipped"),
        step(1, "errored"),
        step(2, "swept"),
        step(3, "plain"),
    )
    for s in (skipped, errored, swept, plain):
        acc.on_event(StepStarted(**s))
    acc.on_event(StepEnded(**skipped, outcome="skipped", message="not selected (narrowed by -k)"))
    acc.on_event(StepEnded(**errored, outcome="errored", message="ValueError: boom"))
    vec = {
        k: swept[k] for k in ("session_id", "run_id", "step_name", "step_index", "step_path")
    } | {"step_target": swept["step_target"]}
    acc.on_event(VectorStarted(**vec, vector_index=0, inputs={"v": 1}))
    acc.on_event(
        VectorEnded(**vec, vector_index=0, outcome="failed", message="AssertionError: v too low")
    )
    acc.on_event(StepEnded(**swept, outcome="failed"))
    acc.on_event(StepEnded(**plain, outcome="passed"))
    acc.on_event(
        RunEnded(
            session_id=session_id, run_id=run_id, outcome="terminated", message="KeyboardInterrupt"
        )
    )
    path = materialize_run_to_parquet(
        acc, resolve_data_dir() / "runs" / "test-step-message", outcome="terminated"
    )
    assert path is not None
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()
    return str(run_id), str(path)


def test_message_at_rest_and_in_steps_query() -> None:
    run_id, path = _record_run()

    rows = pq.read_table(path).to_pylist()
    by_type: dict[str, list[dict]] = {}
    for r in rows:
        by_type.setdefault(r["record_type"], []).append(r)
    (run_row,) = by_type["run"]
    assert run_row["run_message"] == "KeyboardInterrupt"
    steps = {r["step_path"]: r["step_message"] for r in by_type["step"]}
    assert steps == {
        "skipped": "not selected (narrowed by -k)",
        "errored": "ValueError: boom",
        "swept": None,
        "plain": None,
    }
    (vector_row,) = by_type["vector"]
    assert vector_row["vector_message"] == "AssertionError: v too low"

    with StepsQuery() as q:
        listed = {s.step_path: s.message for s in q.list_for_run(run_id)}
        assert listed["skipped"] == "not selected (narrowed by -k)"
        assert listed["errored"] == "ValueError: boom"
        assert listed["plain"] is None
        (node,) = [n for n in q.tree_for_run(run_id) if n.step.step_path == "swept"]
        assert [v.message for v in node.vectors] == ["AssertionError: v too low"]
