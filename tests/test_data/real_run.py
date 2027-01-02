"""Run files written by the real writer, with links in ``outputs`` (the current run schema)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.events import (
    MeasurementRecorded,
    OutputRecorded,
    RunEnded,
    RunStarted,
    StepEnded,
    StepStarted,
)
from tests.test_data.test_overlay_schema_consistency import _SESSION_ID, _T0, _ts


def write_run(
    data_dir: Path,
    links: dict[str, str],
    *,
    part: str = "PN-100",
    station: str = "st1",
    started: datetime | None = None,
    run_fields: dict[str, Any] | None = None,
) -> Path:
    """One run whose vector observes ``links`` (outputs), written under ``data_dir``.

    ``started`` sets the run's date folder (default: a fixed past date). ``run_fields`` are
    more fields of the run, such as the address of a file it saved.

    ``data_dir`` is the data dir (``<data>/runs/<date>``, the client's layout) or the runs dir
    (``<data>/runs/runs/<date>``, the daemon's layout).
    """
    run_id = uuid4()
    t0 = started or _T0
    acc = EventAccumulator()
    step = {"step_name": "t", "step_index": 0, "step_path": "t", "vector_index": 0}
    acc.on_event(
        RunStarted(
            session_id=_SESSION_ID,
            run_id=run_id,
            station_definition=station,
            station_name="Station One",
            station_hostname="host-1",
            site_index=0,
            uut_serial_number=f"SN-{run_id}",
            uut_part_number=part,
            occurred_at=t0,
            **(run_fields or {}),
        )
    )
    acc.on_event(
        StepStarted(
            session_id=_SESSION_ID,
            run_id=run_id,
            step_type="test",
            step_target="tests/test_x.py::t",
            occurred_at=_ts(1),
            **step,
        )
    )
    for name, uri in links.items():
        acc.on_event(
            OutputRecorded(
                session_id=_SESSION_ID,
                run_id=run_id,
                name=name,
                value=uri,
                occurred_at=_ts(1, 10),
                **{**step, "vector_index": None},  # step-scope: lands in the step's outputs
            )
        )
    acc.on_event(
        MeasurementRecorded(
            session_id=_SESSION_ID,
            run_id=run_id,
            measurement_name="vout",
            value=2.0,
            unit="V",
            outcome="passed",
            **step,
        )
    )
    acc.on_event(
        StepEnded(
            session_id=_SESSION_ID, run_id=run_id, outcome="passed", occurred_at=_ts(2), **step
        )
    )
    acc.on_event(
        RunEnded(session_id=_SESSION_ID, run_id=run_id, outcome="passed", occurred_at=_ts(3))
    )
    path = materialize_run_to_parquet(acc, data_dir, outcome="passed", run_ended_at=_ts(3))
    assert path is not None
    return path
