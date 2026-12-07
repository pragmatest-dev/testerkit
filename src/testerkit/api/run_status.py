"""The status of any run in the project, read from the event log (Y218 (115)).

A run's events say how far it is whoever started it: the operator UI, an MCP server, the HTTP
API, a terminal, an agent's own shell or CI. :func:`run_status` answers for all of them with
the fields a launch's status has always had.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

from testerkit.api.models import RunStatus
from testerkit.data.event_store import EventStore
from testerkit.data.models import Outcome

# The outcomes of a run that count as completed (the run did not fail, error or stop early).
_FINISHED_WELL = (None, Outcome.PASSED, Outcome.SKIPPED, Outcome.DONE)


def _step_key(evt: dict[str, Any]) -> str:
    return str(evt.get("step_path") or evt.get("step_name") or "")


def run_status(run_id: str, *, data_dir: Path | None = None) -> RunStatus | None:
    """The status of the run *run_id*, or ``None`` when the event log has no such run.

    Read from the project's event log: ``running`` until the run ends, then ``completed`` (it
    passed or skipped) or ``failed``. ``progress_pct`` is the share of the run's planned steps
    that have ended (100 once the run has ended); ``current_step`` is the step in flight, else
    the last one that ended. A run that has not written its first event yet has no status here;
    a caller that launched it asks its own launcher (``TestRunner.get_status``).
    """
    try:
        run_uuid = UUID(run_id)
    except ValueError:
        return None
    store = EventStore.get_shared(data_dir)
    events = store.events(run_id=run_uuid)
    if not any(e.get("event_type") == "run.started" for e in events):
        return None

    planned = 0
    started: list[str] = []
    ended: list[str] = []
    ended_names: list[str] = []
    end: dict[str, Any] | None = None
    for evt in events:
        kind = evt.get("event_type")
        if kind == "test.steps_discovered":
            planned = len(evt.get("items") or [])
        elif kind == "test.step_started":
            started.append(_step_key(evt))
        elif kind == "test.step_ended":
            ended.append(_step_key(evt))
            ended_names.append(str(evt.get("step_name") or ""))
        elif kind == "run.ended":
            end = evt

    if end is not None:
        status = "completed" if end.get("outcome") in _FINISHED_WELL else "failed"
        progress = 100
    else:
        status = "running"
        done = len(set(ended))
        progress = min(99, round(100 * done / planned)) if planned else 0

    current: str | None = None
    open_steps = [k for k in started if k not in set(ended)]
    if open_steps:
        current = next(
            str(e.get("step_name") or "")
            for e in reversed(events)
            if e.get("event_type") == "test.step_started" and _step_key(e) == open_steps[-1]
        )
    elif ended_names:
        current = ended_names[-1]
    return RunStatus(
        run_id=run_id, status=status, progress_pct=progress, current_step=current or None
    )
