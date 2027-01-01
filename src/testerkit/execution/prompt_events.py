"""Prompt events for every prompt, wherever it is asked.

A prompt inside a run emits into the run's event log with the run's id. A prompt asked at
session start (identity, ``required_inputs``, serials) comes before any run exists: it emits
into the session's event log with the session id and, for a launched run, that run's id
(``_TESTERKIT_RUN_ID``), otherwise no run id. With neither a run nor a session open nothing
is emitted.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from testerkit.data.events import PromptAnswered, PromptOpened
from testerkit.data.files import FileStore, run_file_store
from testerkit.execution._state import get_event_store, get_session_scope
from testerkit.execution.run_scope import launched_run_id


def _target(run_scope: Any) -> tuple[Any, UUID, UUID | None] | None:
    """Where an event goes: ``(event_log, session_id, run_id)``, or ``None``."""
    if run_scope is not None and run_scope.event_log is not None:
        return run_scope.event_log, run_scope._session_id, run_scope.test_run.run_id
    session = get_session_scope()
    if session is not None and session.event_log is not None:
        return session.event_log, session.session_id, launched_run_id()
    return None


def event_store_for(run_scope: Any) -> Any:
    """The EventStore the run's (or session's) events go through, or ``None``."""
    store = get_event_store()
    if store is not None:
        return store
    session = get_session_scope()
    return getattr(session, "event_store", None)


def relay_target(run_scope: Any) -> tuple[Any, UUID] | None:
    """``(event_store, session_id)`` a question can be relayed through, or ``None`` when the
    prompt has no session to be emitted into."""
    target = _target(run_scope)
    store = event_store_for(run_scope)
    if target is None or store is None:
        return None
    return store, target[1]


def picture_store(run_scope: Any) -> FileStore | None:
    """The files store that the run's prompt events refer to; ``None`` with no event log."""
    if (relay := relay_target(run_scope)) is None:
        return None
    return run_file_store(relay[0]._data_dir)


def flush_events(run_scope: Any) -> None:
    """Make every event emitted so far visible to other processes (a prompt's question must
    not wait in the write buffer)."""
    store = event_store_for(run_scope)
    if store is not None:
        store.flush()
        return
    target = _target(run_scope)
    if target is not None:
        target[0].flush()


def emit_prompt_opened(
    run_scope: Any,
    *,
    prompt_id: UUID,
    prompt_type: str,
    title: str,
    message: str,
    step_name: str | None = None,
    blocking: bool = True,
    choices: list[str] | None = None,
    input_type: str | None = None,
    agent_answers_allowed: bool | None = None,
    suggestions: list[str] | None = None,
    image: str | None = None,
    flush: bool = False,
) -> None:
    """Emit ``PromptOpened`` into the run's event log, else the session's.

    *flush* makes it visible to other processes at once (a question another process may
    answer, Y218 (107))."""
    target = _target(run_scope)
    if target is None:
        return
    event_log, session_id, run_id = target
    event_log.emit(
        PromptOpened(
            session_id=session_id,
            run_id=run_id,
            prompt_id=prompt_id,
            prompt_type=prompt_type,
            title=title,
            message=message,
            step_name=step_name,
            blocking=blocking,
            choices=choices,
            input_type=input_type,
            agent_answers_allowed=agent_answers_allowed,
            suggestions=suggestions,
            image=image,
        )
    )
    if flush:
        flush_events(run_scope)


def emit_prompt_answered(
    run_scope: Any,
    *,
    prompt_id: UUID,
    prompt_type: str,
    response_type: str,
    duration_seconds: float,
    value: str | None = None,
    choice: int | None = None,
    flush: bool = False,
) -> None:
    """Emit ``PromptAnswered`` into the run's event log, else the session's.

    *flush* makes it visible to other processes at once, so an answered question closes for
    every answerer without waiting for the run's next flush (Y218 (107))."""
    target = _target(run_scope)
    if target is None:
        return
    event_log, session_id, run_id = target
    event_log.emit(
        PromptAnswered(
            session_id=session_id,
            run_id=run_id,
            prompt_id=prompt_id,
            prompt_type=prompt_type,
            response_type=response_type,
            duration_seconds=duration_seconds,
            value=value,
            choice=choice,
        )
    )
    if flush:
        flush_events(run_scope)
