"""The status of any run in the project, read from the event log (Y218 (115), (118)).

A run's events say how far it is whoever started it: the operator UI, an MCP server, the HTTP
API, a terminal, an agent's own shell or CI. :func:`status_of_run` answers for all of them
with the run's own record (outcome, message, start and end), and never leaves a run whose
process died reading ``running`` forever.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from testerkit.api.models import RunStatus
from testerkit.data.event_store import EventStore
from testerkit.data.models import Outcome

# A planned step has one entry; a step run again (under a swept class, or retried) writes a
# StepStarted/StepEnded pair per execution, told apart by the sweep vector and the retry.
_Execution = tuple[str, int | None, int]


class _StepEvent(BaseModel):
    """The part of a step's started/ended event that says which execution it is."""

    step_name: str = ""
    step_path: str = ""
    vector_outer_index: int | None = None
    retry: int = 0

    @property
    def step(self) -> str:
        return self.step_path or self.step_name

    @property
    def execution(self) -> _Execution:
        return (self.step, self.vector_outer_index, self.retry)


def _events(store: EventStore, run: UUID, kind: str) -> list[dict[str, Any]]:
    # One event type per query: only the events this answer reads cross the wire, and a
    # status poll writes and flushes nothing.
    return store.events(run_id=run, event_type=kind, flush=False)


def _outcome(value: Any) -> Outcome | None:
    """The outcome a run recorded; one this version does not know (a newer writer) reads as
    none rather than failing the poll."""
    try:
        return Outcome(value) if value else None
    except ValueError:
        return None


def _session_end(store: EventStore, session: str | None) -> dict[str, Any] | None:
    """The ``SessionEnded`` of the run's session (a reaped session of a dead process), if any."""
    if not session:
        return None
    ended = store.events(session_id=UUID(session), event_type="session.ended", limit=1, flush=False)
    return ended[-1] if ended else None


def run_status(run_id: str, *, data_dir: Path | None = None) -> RunStatus | None:
    """The status of the run *run_id* from the event log, or ``None`` when it has no such run.

    ``running`` until the run records its end, then ``ended`` with the run's own ``outcome``
    and ``message``. A run whose session was closed without one (its process is gone) reads
    ``ended`` as ``aborted``, the outcome the runs daemon's orphan sweep records for it.
    ``progress_pct`` is the share of the run's planned steps
    that have ended (100 once the run has ended); ``current_step`` is the step in flight, else the
    last one that ended. A run that has not written its first event yet has no status here;
    :func:`status_of_run` asks the launcher.
    """
    try:
        run_uuid = UUID(run_id)
    except ValueError:
        return None
    store = EventStore.get_shared(data_dir)
    started = _events(store, run_uuid, "run.started")
    if not started:
        return None
    # The session's end is read before the run's: a run records its end before its session
    # closes, so a closed session with no run end is a run that never recorded one. (A run
    # that has ended needs no session read; the order is what makes the pair race-free.)
    session_end = _session_end(store, str(started[0].get("session_id") or ""))
    ended = _events(store, run_uuid, "run.ended")
    planned_events = _events(store, run_uuid, "test.steps_discovered")
    planned = len(planned_events[-1].get("items") or []) if planned_events else 0
    begun = [_StepEvent.model_validate(e) for e in _events(store, run_uuid, "test.step_started")]
    finished = [_StepEvent.model_validate(e) for e in _events(store, run_uuid, "test.step_ended")]

    open_steps = {e.execution for e in begun} - {e.execution for e in finished}
    in_flight = [e for e in begun if e.execution in open_steps]
    if in_flight:
        current = in_flight[-1].step_name
    else:
        current = finished[-1].step_name if finished else ""

    started_at = datetime.fromisoformat(str(started[0]["occurred_at"]))
    if ended:
        end = ended[-1]
        return RunStatus(
            run_id=run_id,
            status="ended",
            outcome=_outcome(end.get("outcome")),
            message=end.get("message"),
            started_at=started_at,
            ended_at=datetime.fromisoformat(str(end["occurred_at"])),
            progress_pct=100,
            current_step=current or None,
        )
    done = len({e.step for e in finished})
    progress = min(99, round(100 * done / planned)) if planned else 0
    if session_end is not None:
        return RunStatus(
            run_id=run_id,
            status="ended",
            outcome=Outcome.ABORTED,
            started_at=started_at,
            ended_at=datetime.fromisoformat(str(session_end["occurred_at"])),
            progress_pct=progress,
            current_step=current or None,
        )
    return RunStatus(
        run_id=run_id,
        status="running",
        started_at=started_at,
        progress_pct=progress,
        current_step=current or None,
    )


def status_of_run(
    run_id: str, *, launched: RunStatus | None, data_dir: Path | None = None
) -> RunStatus | None:
    """The status of *run_id*: its event log first, then *launched*, what the launcher that
    started it (``TestRunner.get_status``) knows, ``None`` for a run nothing here launched.

    A launch whose first event has not landed is known to the launcher only. A launched
    process that died before recording the run's end (anything but a normal pytest exit)
    ends the run as ``aborted``, whatever the log (which cannot know) still says: the runs
    daemon's orphan sweep records the same outcome for it. An exit that says only that the
    unit failed (pytest's exit code 1) never overrides a log that still reads ``running``:
    the run's own end, with its real outcome, is about to be recorded. ``None`` when neither
    knows the run.
    """
    logged = run_status(run_id, data_dir=data_dir)
    if logged is None:
        return launched
    if logged.status == "ended" or launched is None:
        return logged
    if launched.status == "ended" and launched.outcome is Outcome.ABORTED:
        return logged.model_copy(
            update={
                "status": "ended",
                "outcome": launched.outcome,
                "message": launched.message,
                "ended_at": launched.ended_at,
            }
        )
    return logged
