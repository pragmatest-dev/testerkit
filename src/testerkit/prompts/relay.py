"""The operator-prompt relay on the event log (Y218 (107)).

A run asks by emitting ``DialogOpened`` (flushed at once). Any process that shares the
project's data directory (the operator UI, ``testerkit dialogs``, an MCP server, the HTTP
API) lists the open questions with :func:`open_dialogs` and answers one with
:func:`offer_answer`, which emits ``DialogAnswerOffered``. The asking run is the sole judge:
:class:`OfferWatch` takes the first valid offer, and the run records ``DialogResponded``.

A question is open from its ``DialogOpened`` until its ``DialogResponded``, the run's
``RunEnded`` or the session's ``SessionEnded`` (the session reaper closes a crashed run's).
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ValidationError

from testerkit.data.event_store import EventStore
from testerkit.data.events import DialogAnswer, DialogAnswerOffered

DIALOG_OPENED = "dialog.opened"
DIALOG_RESPONDED = "dialog.responded"
DIALOG_ANSWER_OFFERED = "dialog.answer_offered"
RUN_ENDED = "run.ended"
SESSION_ENDED = "session.ended"


class OpenDialog(BaseModel):
    """A question a run is waiting on, as read from the event log."""

    id: UUID
    type: Literal["confirm", "choice", "input"]
    title: str
    message: str
    session_id: str
    run_id: str | None = None
    step_name: str | None = None
    choices: list[str] | None = None  # a choice question's options
    input_type: Literal["text", "number"] | None = None  # an input question's value
    agent_answers_allowed: bool = False  # whether an agent's own answer is accepted
    suggestions: list[str] | None = None  # an input question's recent values, newest first
    opened_at: datetime | None = None


def answer_problem(
    dialog_type: str,
    answer: DialogAnswer,
    *,
    choices: list[str] | None = None,
    input_type: str | None = None,
) -> str | None:
    """Why *answer* does not answer a question of this kind, or ``None`` when it does.

    The one rule the run (to judge an offer) and every answerer (HTTP, MCP, CLI, to refuse an
    offer up front) share. A cancel answers any question.
    """
    if answer.cancelled:
        return None
    if dialog_type == "confirm":
        return None if answer.confirmed else "This is a confirm question: answer with confirm."
    if dialog_type == "choice":
        count = len(choices or [])
        if count == 0:
            return "This choice question offers no choices to answer with."
        if answer.choice is not None and 0 <= answer.choice < count:
            return None
        return f"This is a choice question: answer with a choice index from 0 to {count - 1}."
    if dialog_type == "input":
        if answer.value is None:
            kind = "a number" if input_type == "number" else "a value"
            return f"This is an input question: answer with {kind}."
        if input_type == "number" and parse_number_text(answer.value) is None:
            return f"This is a number question: {answer.value!r} is not a number."
        return None
    return f"This question cannot be answered here (kind {dialog_type!r})."


class OpenDialogs:
    """The open questions, reduced from dialog, run-end and session-end events.

    Feed it events in any order until :meth:`settle` (a read and the live stream interleave):
    an event that closes a question also stops a later-arriving ``DialogOpened`` from opening
    it.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._open: dict[str, OpenDialog] = {}
        self._answered: set[str] = set()
        self._ended_runs: set[str] = set()
        self._ended_sessions: set[str] = set()
        self._ordered = False  # True once events are known to arrive in order (see settle)

    def apply(self, evt: dict[str, Any]) -> None:
        """Take one event; events of other types are ignored."""
        kind = evt.get("event_type")
        with self._lock:
            if kind == DIALOG_OPENED:
                self._opened(evt)
            elif kind == DIALOG_RESPONDED:
                dialog_id = str(evt.get("dialog_id"))
                if not self._ordered:
                    self._answered.add(dialog_id)
                self._open.pop(dialog_id, None)
            elif kind == RUN_ENDED and evt.get("run_id"):
                run_id = str(evt["run_id"])
                if not self._ordered:
                    self._ended_runs.add(run_id)
                self._drop(lambda d: d.run_id == run_id)
            elif kind == SESSION_ENDED:
                session_id = str(evt.get("session_id"))
                if not self._ordered:
                    self._ended_sessions.add(session_id)
                self._drop(lambda d: d.session_id == session_id)

    def settle(self) -> None:
        """Forget the ids kept to order events that arrive out of order (a live answer that
        beat the first read of what is open). Call it once that read has been applied: from
        then on events arrive in order, so the state follows the open questions alone."""
        with self._lock:
            self._ordered = True
            self._answered.clear()
            self._ended_runs.clear()
            self._ended_sessions.clear()

    def _opened(self, evt: dict[str, Any]) -> None:
        dialog_id = str(evt.get("dialog_id"))
        run_id = str(evt["run_id"]) if evt.get("run_id") else None
        session_id = str(evt.get("session_id"))
        if (
            dialog_id in self._answered
            or run_id in self._ended_runs
            or session_id in self._ended_sessions
        ):
            return
        dialog_type = evt.get("dialog_type")
        if dialog_type not in ("confirm", "choice", "input"):
            return  # a kind this relay cannot ask in
        self._open[dialog_id] = OpenDialog(
            id=UUID(dialog_id),
            type=dialog_type,
            title=evt.get("title") or "",
            message=evt.get("message") or "",
            session_id=session_id,
            run_id=run_id,
            step_name=evt.get("step_name"),
            choices=evt.get("choices"),
            input_type=evt.get("input_type"),
            agent_answers_allowed=bool(evt.get("agent_answers_allowed")),
            suggestions=evt.get("suggestions"),
            opened_at=evt.get("occurred_at"),
        )

    def _drop(self, matches: Callable[[OpenDialog], bool]) -> None:
        for dialog_id in [key for key, dialog in self._open.items() if matches(dialog)]:
            del self._open[dialog_id]

    def open(self, *, session_id: str | None = None, run_id: str | None = None) -> list[OpenDialog]:
        """The open questions, oldest first; narrowed to one session and/or run when given."""
        with self._lock:
            dialogs = list(self._open.values())
        dialogs = [d for d in dialogs if session_id is None or d.session_id == session_id]
        dialogs = [d for d in dialogs if run_id is None or d.run_id == run_id]
        return sorted(dialogs, key=lambda d: d.opened_at.isoformat() if d.opened_at else "")


def open_dialogs(
    store: EventStore, *, session_id: str | None = None, run_id: str | None = None
) -> list[OpenDialog]:
    """The questions open now in the store's project (Y218 (130)): one query against the
    events index, :meth:`EventStore.open_dialog_events` (a ``dialog.opened`` with no
    ``dialog.responded`` whose run and session have not ended; the session reaper ends a
    crashed run's). What is read and held follows the open questions, not the project's age.
    Narrowed to one session and/or run when given. A pure reader: it flushes nothing.
    """
    reduced = OpenDialogs()
    for evt in store.open_dialog_events(
        session_id=UUID(session_id) if session_id is not None else None,
        run_id=UUID(run_id) if run_id is not None else None,
    ):
        reduced.apply(evt)
    return reduced.open()


def watch_open_dialogs(store: EventStore) -> tuple[OpenDialogs, Callable[[], None]]:
    """Keep the open questions of the whole project current (for a long-lived process).

    Starts from the one open-questions query (:func:`open_dialogs`), then follows only the
    events that arrive from that moment on: no history is replayed, and the ids the reducer
    keeps to order events are dropped once the first answer is in, so what the process holds
    follows what is open. Returns the reduced state and the unsubscribe function. Blocks for
    the query, so a long-lived UI process calls it off its event loop.
    """
    reduced = OpenDialogs()
    # Follow first, then read what is open: an event between the two reaches the reducer
    # either way, and it takes events in any order.
    unsubscribe = store.on_event(reduced.apply, replay="none")
    try:
        for evt in store.open_dialog_events():
            reduced.apply(evt)
    except BaseException:
        unsubscribe()
        raise
    reduced.settle()
    return reduced, unsubscribe


def offer_answer(
    store: EventStore,
    dialog: OpenDialog,
    answer: DialogAnswer,
    *,
    answered_by: Literal["operator", "agent"] = "operator",
) -> None:
    """Offer *answer* to the open *dialog*: emit ``DialogAnswerOffered`` and flush, so the
    asking run (another process) sees it at once. The run decides whether to take it."""
    store.emit(
        DialogAnswerOffered(
            session_id=UUID(dialog.session_id),
            run_id=UUID(dialog.run_id) if dialog.run_id else None,
            dialog_id=dialog.id,
            answer=answer,
            answered_by=answered_by,
        )
    )
    store.flush()


class Offer(BaseModel):
    """An offered answer the run accepted."""

    answer: DialogAnswer
    answered_by: Literal["operator", "agent"]


class OfferWatch:
    """The asking run's view of the offers to one open question.

    The run is the sole judge (Y218 (107)): the first *valid* offer wins. An offer is valid
    when ``is_valid(answer)`` says so and, for an agent's own answer, the run allows it
    (Y218 (86)); any other offer is left unmatched and the question stays open.

    Use as a context manager around the wait; :attr:`taken` is set when an offer is accepted
    and *on_taken* (if given) is called, to wake whatever else is waiting. *opened_at* bounds
    the replay of offers made before the subscription.
    """

    def __init__(
        self,
        store: EventStore,
        *,
        session_id: UUID,
        dialog_id: UUID,
        is_valid: Callable[[DialogAnswer], bool],
        agent_answers_allowed: bool,
        opened_at: datetime | None = None,
        on_taken: Callable[[], None] | None = None,
    ) -> None:
        self._store = store
        self._opened_at = opened_at
        self._on_taken = on_taken
        self._session_id = session_id
        self._dialog_id = str(dialog_id)
        self._is_valid = is_valid
        self._agent_ok = agent_answers_allowed
        self._lock = threading.Lock()
        self._unsubscribe: Callable[[], None] | None = None
        self.taken = threading.Event()
        self.offer: Offer | None = None

    def __enter__(self) -> OfferWatch:
        # An offer cannot predate its question: replay only from when it was asked.
        self._unsubscribe = self._store.on_event(
            self._on_event,
            event_type=DIALOG_ANSWER_OFFERED,
            session_id=self._session_id,
            since=self._opened_at,
        )
        return self

    def __exit__(self, *_: object) -> None:
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None

    def _on_event(self, evt: dict[str, Any]) -> None:
        if str(evt.get("dialog_id")) != self._dialog_id:
            return
        try:
            offered = DialogAnswerOffered.model_validate(evt)
        except ValidationError:
            return
        if offered.answered_by == "agent" and not self._agent_ok:
            return
        if not self._is_valid(offered.answer):
            return
        with self._lock:
            if self.offer is None:
                self.offer = Offer(answer=offered.answer, answered_by=offered.answered_by)
                self.taken.set()
                if self._on_taken is not None:
                    self._on_taken()


def parse_number_text(text: str | None) -> float | None:
    """The number *text* holds, or ``None`` (what a number question accepts). "nan" and "inf"
    are not numbers: they can't be saved as one."""
    try:
        number = float((text or "").strip())
    except ValueError:
        return None
    return number if math.isfinite(number) else None
