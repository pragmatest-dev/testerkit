"""Every recorded input / output value carries ``source_method`` at rest (L3c-12, Y175).

``operator`` / ``stand_in`` / ``code``: a prompt answer is ``operator`` or ``stand_in``, a
value a test writes is ``code`` (the default). The mark rides on the existing end events as
per-name maps, like units and pins, and on the ``Observation`` event.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pyarrow.parquet as pq
import pytest

from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends._row_helpers import RunParquetRow, encode_io_structs
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.events import (
    MeasurementRecorded,
    OutputRecorded,
    RunEnded,
    RunStarted,
    StepEnded,
    StepStarted,
    VectorEnded,
    VectorStarted,
)
from testerkit.data.models import TestVector
from testerkit.execution._state import captured_as, push_current_vector, reset_current_vector
from testerkit.execution.harness import Context, TestHarness

T0 = datetime(2026, 6, 20, 12, 0, 0, tzinfo=UTC)


def _by_name(entries: list[dict[str, Any]]) -> dict[str, str | None]:
    return {e["name"]: e["source_method"] for e in entries}


def test_an_entry_defaults_to_code_and_takes_the_mark_from_the_map() -> None:
    entries = encode_io_structs(
        {"lux": 100.0, "vin": 5.0},
        {"lux": "lx"},
        source_methods={"lux": "auto_answer"},
    )
    assert _by_name(entries) == {"lux": "auto_answer", "vin": "code"}


def test_the_flat_row_carries_the_mark_only_on_the_entry() -> None:
    row = RunParquetRow(
        record_type="vector",
        run_id=str(uuid.uuid4()),
        session_id=str(uuid.uuid4()),
        uut_serial_number="SN",
        step_name="s",
        step_index=0,
        vector_index=0,
        inputs={"vin": 5.0},
        outputs={"lux": 100.0},
        input_source_methods={"vin": "operator"},
        output_source_methods={"lux": "auto_answer"},
    )
    flat = row.to_flat_dict(at_rest=True)
    assert "input_source_methods" not in flat and "output_source_methods" not in flat
    assert _by_name(flat["inputs"]) == {"vin": "operator"}
    assert _by_name(flat["outputs"]) == {"lux": "auto_answer"}


def _rows(ended: list[Any], tmp_path: Path) -> list[dict[str, Any]]:
    """Fold *ended* (events after a run start) and read the at-rest rows back."""
    acc = EventAccumulator()
    session_id, run_id = uuid.uuid4(), uuid.uuid4()
    acc.on_event(
        RunStarted(session_id=session_id, run_id=run_id, uut_serial_number="SN-SRC", occurred_at=T0)
    )
    acc.on_event(
        MeasurementRecorded(
            session_id=session_id,
            run_id=run_id,
            step_name="s",
            step_index=0,
            measurement_name="vout",
            value=3.3,
            outcome="passed",
        )
    )
    for make in ended:
        acc.on_event(make(session_id, run_id))
    path = materialize_run_to_parquet(acc, tmp_path / "results", outcome="passed")
    assert path is not None
    return pq.read_table(path).to_pylist()


def test_the_run_row_carries_the_marks_the_run_ended_with(tmp_path: Path) -> None:
    rows = _rows(
        [
            lambda s, r: RunEnded(
                session_id=s,
                run_id=r,
                outcome="passed",
                inputs={"supply": 5.0},
                outputs={"ambient": 23.5, "reading": 7.0},
                input_source_methods={"supply": "operator"},
                output_source_methods={"ambient": "auto_answer"},
            )
        ],
        tmp_path,
    )
    (run_row,) = [r for r in rows if r["record_type"] == "run"]
    assert _by_name(run_row["inputs"]) == {"supply": "operator"}
    assert _by_name(run_row["outputs"]) == {"ambient": "auto_answer", "reading": "code"}


def test_a_step_row_carries_the_marks_and_an_observation_adds_its_own(tmp_path: Path) -> None:
    rows = _rows(
        [
            lambda s, r: StepStarted(session_id=s, run_id=r, step_name="s", step_index=0),
            lambda s, r: OutputRecorded(
                session_id=s,
                run_id=r,
                step_name="s",
                step_index=0,
                name="lux",
                value=100.0,
                source_method="auto_answer",
            ),
            lambda s, r: StepEnded(
                session_id=s,
                run_id=r,
                step_name="s",
                step_index=0,
                outcome="passed",
                inputs={"vin": 5.0},
                input_source_methods={"vin": "operator"},
            ),
            lambda s, r: RunEnded(session_id=s, run_id=r, outcome="passed"),
        ],
        tmp_path,
    )
    (step_row,) = [r for r in rows if r["record_type"] == "step"]
    assert _by_name(step_row["inputs"]) == {"vin": "operator"}
    assert _by_name(step_row["outputs"]) == {"lux": "auto_answer"}


def test_a_vector_row_carries_the_marks(tmp_path: Path) -> None:
    rows = _rows(
        [
            lambda s, r: VectorStarted(
                session_id=s, run_id=r, step_name="s", step_index=0, vector_index=0
            ),
            lambda s, r: VectorEnded(
                session_id=s,
                run_id=r,
                step_name="s",
                step_index=0,
                vector_index=0,
                outcome="passed",
                outputs={"lux": 100.0},
                output_source_methods={"lux": "operator"},
            ),
            lambda s, r: RunEnded(session_id=s, run_id=r, outcome="passed"),
        ],
        tmp_path,
    )
    (vector_row,) = [r for r in rows if r["record_type"] == "vector"]
    assert _by_name(vector_row["outputs"]) == {"lux": "operator"}


class _Log:
    def __init__(self) -> None:
        self.events: list[Any] = []

    def emit(self, event: Any) -> None:
        self.events.append(event)


@pytest.fixture
def context_and_log(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Context, _Log]]:
    log = _Log()
    scope = SimpleNamespace(
        event_log=log,
        test_run=SimpleNamespace(run_id=uuid.uuid4()),
        _current_step_index=0,
        announce_vector=lambda vector: None,
    )
    ctx = Context(harness=TestHarness(session_id=uuid.uuid4()))
    import testerkit.execution.harness as harness_mod

    monkeypatch.setattr(harness_mod, "get_current_run_scope", lambda: scope)
    monkeypatch.setattr(harness_mod, "get_current_step", lambda: object())
    yield ctx, log


def test_observe_and_configure_mark_the_vector_and_the_event(
    context_and_log: tuple[Context, _Log],
) -> None:
    ctx, log = context_and_log
    vec = TestVector(index=0)
    token = push_current_vector(vec)
    try:
        with captured_as("operator"):
            ctx.configure("vin", 5.0)
        with captured_as("auto_answer"):
            ctx.observe("lux", 100.0)
        ctx.observe("temp", 25.0)
    finally:
        reset_current_vector(token)
    assert vec.observation_source_methods == {"lux": "auto_answer"}
    events = {e.name: e for e in log.events if isinstance(e, OutputRecorded)}
    assert events["lux"].source_method == "auto_answer"
    assert events["temp"].source_method is None
    assert ctx._observed_source_methods == {"lux": "auto_answer"}
    assert ctx._configured_source_methods == {"vin": "operator"}
