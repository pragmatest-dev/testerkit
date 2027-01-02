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

from testerkit.analysis.runs_query import RunsQuery
from testerkit.api.models import RunStatus
from testerkit.data.event_store import EventStore
from testerkit.data.models import Outcome, escalate_outcome, summarize_site_outcomes
from testerkit.execution.phase_policy import rehearsal_line

# A planned step has one entry; a step run again (under a swept class, or retried) writes a
# StepStarted/StepEnded pair per execution, told apart by the sweep vector and the retry.
_Execution = tuple[str, str | None, int | None, int]


class _StepEvent(BaseModel):
    """The part of a step's started/ended event that says which execution it is."""

    step_name: str = ""
    step_path: str = ""
    step_target: str | None = None
    vector_outer_index: int | None = None
    step_retry: int = 0

    @property
    def step(self) -> tuple[str, str | None]:
        """The step: two tests of one name in different files are two."""
        return (self.step_path or self.step_name, self.step_target)

    @property
    def execution(self) -> _Execution:
        return (*self.step, self.vector_outer_index, self.step_retry)


def _occurred(event: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(str(event["occurred_at"]))


def _events(store: EventStore, run: UUID, kind: str) -> list[dict[str, Any]]:
    # One event type per query: only the events this answer reads cross the wire, and a
    # status poll writes and flushes nothing.
    return store.events(run_id=run, event_type=kind, flush=False)


def _recorded_outcome(value: Any) -> Outcome | None:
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
    ``progress_pct`` is the share of the run's planned steps that have ended (100 once the run
    has ended); ``current_step`` is the step in flight, else the last one that ended. A run
    that has not written its first event yet has no status here; :func:`status_of_run` asks
    the launcher.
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
    begun = [_StepEvent.model_validate(e) for e in _events(store, run_uuid, "step.started")]
    finished = [_StepEvent.model_validate(e) for e in _events(store, run_uuid, "step.ended")]
    # Read after the steps: a run records its plan before its first step, so a step seen above
    # always has its plan here. The other way round a run could read 0 % in its second step.
    planned_events = _events(store, run_uuid, "steps.discovered")
    planned = len(planned_events[-1].get("items") or []) if planned_events else 0

    open_steps = {e.execution for e in begun} - {e.execution for e in finished}
    in_flight = [e for e in begun if e.execution in open_steps]
    if in_flight:
        current = in_flight[-1].step_name
    else:
        current = finished[-1].step_name if finished else ""

    # By the events' own clocks, not the order they reached the log: the first start and the
    # last end. The run's own end stands over one the orphan sweep wrote (``derived``).
    started_at = min(_occurred(e) for e in started)
    sequence_id = started[0].get("sequence_id")
    if ended:
        own = [e for e in ended if not e.get("derived")]
        end = max(own or ended, key=_occurred)
        return RunStatus(
            run_id=run_id,
            status="ended",
            outcome=_recorded_outcome(end.get("outcome")),
            message=end.get("message"),
            started_at=started_at,
            ended_at=_occurred(end),
            progress_pct=100,
            current_step=current or None,
            sequence_id=sequence_id,
        )
    done = len({e.step for e in finished})
    progress = min(99, round(100 * done / planned)) if planned else 0
    if session_end is not None:
        return RunStatus(
            run_id=run_id,
            status="ended",
            outcome=Outcome.ABORTED,
            started_at=started_at,
            ended_at=_occurred(session_end),
            progress_pct=progress,
            current_step=current or None,
            sequence_id=sequence_id,
        )
    return RunStatus(
        run_id=run_id,
        status="running",
        started_at=started_at,
        progress_pct=progress,
        current_step=current or None,
        sequence_id=sequence_id,
    )


def launch_status(launch_id: str, *, data_dir: Path | None = None) -> RunStatus | None:
    """The status of a multi-site launch id: its site runs rolled up (Y218 (131)), or ``None``
    when no run belongs to that launch.

    A launch is its session, and every site's run carries the launch id as its session id (the
    stored runs the run page's sites show), so this survives a server restart.
    ``running`` while any site's run is running, ``ended`` once all have ended; then the
    outcome is the most severe site outcome (the ladder of :func:`escalate_outcome`) and the
    message a short per-site summary such as ``3 sites: 2 passed, 1 failed``.
    """
    with RunsQuery(_data_dir=data_dir) as runs_query:
        runs = runs_query.list_for_session(launch_id, include_incomplete=True)
    if not runs:
        return None
    ended = [r for r in runs if r.ended_at]
    started = [r.started_at for r in runs if r.started_at]
    progress = round(100 * len(ended) / len(runs))
    if len(ended) < len(runs):
        return RunStatus(
            run_id=launch_id,
            status="running",
            started_at=min(started) if started else None,
            progress_pct=min(99, progress),
            sequence_id=runs[0].sequence_id,
        )
    outcome: Outcome | None = None
    site_outcomes = [_recorded_outcome(run.outcome) for run in runs]
    for site_outcome in site_outcomes:
        outcome = escalate_outcome(outcome, site_outcome)
    return RunStatus(
        run_id=launch_id,
        status="ended",
        outcome=outcome,
        message=summarize_site_outcomes(site_outcomes),
        started_at=min(started) if started else None,
        ended_at=max(r.ended_at for r in ended if r.ended_at),
        progress_pct=100,
        sequence_id=runs[0].sequence_id,
    )


def status_of_run(
    run_id: str, *, launched: RunStatus | None, data_dir: Path | None = None
) -> RunStatus | None:
    """The status of *run_id*: its own record in the event log, else *launched*, what the
    launcher that started it (``TestRunner.get_status``) knows, ``None`` for a run nothing
    here launched.

    An outcome is never inferred from a launched process's exit (Y218 (123)): once the run
    recorded anything, the answer is that record, including the runs daemon's orphan-sweep
    ``aborted`` for a run whose process died. A multi-site launch id is no run's id: it
    reports its site runs rolled up (:func:`launch_status`, Y218 (131)). A launch that ended
    before any run started has no outcome (no run exists) and a message giving the reason.
    """
    try:
        run_id = str(UUID(run_id))
    except ValueError:
        # A start of an id. The events are read by whole id, so the runs index names the run.
        with RunsQuery(_data_dir=data_dir) as runs_query:
            run = runs_query.get(run_id)
        if run is None or not run.run_id:
            return launched
        run_id = run.run_id
    logged = run_status(run_id, data_dir=data_dir)
    if logged is None:
        logged = launch_status(run_id, data_dir=data_dir)
        if logged is not None and logged.status == "ended" and launched is not None:
            if launched.status != "ended":
                # The launcher's process is still alive: a site that has not started its run yet
                # would make the launch look over (a restarted server has no launcher to ask).
                logged = RunStatus(
                    run_id=run_id,
                    status="running",
                    started_at=logged.started_at,
                    progress_pct=99,
                    current_step=logged.current_step,
                    sequence_id=logged.sequence_id,
                )
    if logged is None:
        return launched
    if launched is not None and launched.warning:
        logged = logged.model_copy(update={"warning": launched.warning})
    with RunsQuery(_data_dir=data_dir) as runs_query:
        row = runs_query.get(run_id)
        # A multi-site launch id is its session's id: any of its site runs says it.
        rows = [row] if row else runs_query.list_for_session(run_id, include_incomplete=True)
    phase = next((r.test_phase for r in rows if r.run_rehearsal and r.test_phase), None)
    if phase is None:
        return logged
    rehearsal = rehearsal_line(phase)
    message = f"{rehearsal}. {logged.message}" if logged.message else rehearsal
    return logged.model_copy(update={"message": message})
