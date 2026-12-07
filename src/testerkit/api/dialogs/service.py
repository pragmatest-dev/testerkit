"""The open operator questions and how to answer one: the one set of functions the HTTP routes,
the ``testerkit_dialogs`` MCP tool and ``testerkit dialogs`` all call.

A run asks by emitting ``DialogOpened``; every open question of the project is listed here,
whichever process asked. An answer is an *offer* (``DialogAnswerOffered``): the asking run
takes the first valid one and records the response, so :func:`respond_to_dialog` reports that
the offer was made, not that it was taken.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from testerkit.api.models import DialogRespondRequest
from testerkit.api.responses import DialogRespondAck, DialogsListResponse
from testerkit.data.event_store import EventStore
from testerkit.data.events import DialogAnswer
from testerkit.prompts.relay import OpenDialog, answer_problem, offer_answer, open_dialogs


class DialogError(Exception):
    """A dialog operation that was refused: the HTTP status and the message to give."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def parse_dialog_id(value: str) -> UUID:
    try:
        return UUID(value)
    except ValueError as exc:
        raise DialogError(400, "Invalid UUID format") from exc


def _store(data_dir: Path | None) -> EventStore:
    return EventStore.get_shared(data_dir)


def list_dialogs(
    run_id: str | None = None, session_id: str | None = None, *, data_dir: Path | None = None
) -> DialogsListResponse:
    """The questions open in the project, narrowed to one run and/or session when given."""
    for value in (run_id, session_id):
        if value is not None:
            parse_dialog_id(value)  # both are UUIDs
    return DialogsListResponse(
        dialogs=open_dialogs(_store(data_dir), run_id=run_id, session_id=session_id)
    )


def get_dialog(dialog_id: str, *, data_dir: Path | None = None) -> OpenDialog:
    """One open question.

    Raises:
        DialogError: no open question has that id (404).
    """
    uuid = parse_dialog_id(dialog_id)
    for dialog in open_dialogs(_store(data_dir)):
        if dialog.id == uuid:
            return dialog
    raise DialogError(404, "No open dialog has that id (it may have been answered or ended).")


def respond_to_dialog(
    dialog_id: str, request: DialogRespondRequest, *, data_dir: Path | None = None
) -> DialogRespondAck:
    """Offer an answer to an open question.

    The asking run decides: it takes the first valid offer. An agent's own answer
    (``answered_by="agent"``) is refused by the run unless it allows one (the development
    phase or mock instruments); the question then stays open for a person. List the open
    questions again to see whether the offer was taken.

    Raises:
        DialogError: no open question has that id (404), or the answer does not answer this
            kind of question (422), the same for every answerer.
    """
    dialog = get_dialog(dialog_id, data_dir=data_dir)
    answer = DialogAnswer(
        confirmed=request.confirmed,
        choice=request.choice,
        value=request.value,
        cancelled=request.cancelled,
    )
    problem = answer_problem(
        dialog.type, answer, choices=dialog.choices, input_type=dialog.input_type
    )
    if problem is not None:
        raise DialogError(422, problem)
    offer_answer(_store(data_dir), dialog, answer, answered_by=request.answered_by)
    return DialogRespondAck(status="offered")
