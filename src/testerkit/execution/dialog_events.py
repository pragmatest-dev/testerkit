"""Dialog events for every prompt, wherever it is asked.

A prompt inside a run emits into the run's event log with the run's id. A prompt asked at
session start (identity, ``required_inputs``, serials) comes before any run exists: it emits
into the session's event log with the session id and, for a launched run, that run's id
(``_TESTERKIT_RUN_ID``), otherwise no run id. With neither a run nor a session open nothing
is emitted.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from testerkit.data.events import DialogOpened, DialogResponded
from testerkit.execution._state import get_session_scope
from testerkit.execution.run_scope import launched_run_id


def _target(run_scope: Any) -> tuple[Any, UUID, UUID | None] | None:
    """Where an event goes: ``(event_log, session_id, run_id)``, or ``None``."""
    if run_scope is not None and run_scope.event_log is not None:
        return run_scope.event_log, run_scope._session_id, run_scope.test_run.id
    session = get_session_scope()
    if session is not None and session.event_log is not None:
        return session.event_log, session.session_id, launched_run_id()
    return None


def emit_dialog_opened(
    run_scope: Any,
    *,
    dialog_id: UUID,
    dialog_type: str,
    title: str,
    message: str,
    step_name: str | None = None,
    blocking: bool = True,
) -> None:
    """Emit ``DialogOpened`` into the run's event log, else the session's."""
    target = _target(run_scope)
    if target is None:
        return
    event_log, session_id, run_id = target
    event_log.emit(
        DialogOpened(
            session_id=session_id,
            run_id=run_id,
            dialog_id=dialog_id,
            dialog_type=dialog_type,
            title=title,
            message=message,
            step_name=step_name,
            blocking=blocking,
        )
    )


def emit_dialog_responded(
    run_scope: Any,
    *,
    dialog_id: UUID,
    dialog_type: str,
    response_type: str,
    duration_seconds: float,
    value: str | None = None,
    choice: int | None = None,
) -> None:
    """Emit ``DialogResponded`` into the run's event log, else the session's."""
    target = _target(run_scope)
    if target is None:
        return
    event_log, session_id, run_id = target
    event_log.emit(
        DialogResponded(
            session_id=session_id,
            run_id=run_id,
            dialog_id=dialog_id,
            dialog_type=dialog_type,
            response_type=response_type,
            duration_seconds=duration_seconds,
            value=value,
            choice=choice,
        )
    )
