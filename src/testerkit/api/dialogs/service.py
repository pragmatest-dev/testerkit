"""The operator prompt queue's operations: the one set of functions the HTTP routes and the
``testerkit_dialogs`` MCP tool both call.

A launcher (``testerkit serve``, an MCP server) hosts the queue of the runs it launched.
A run posts each prompt as a dialog; the operator, or an agent relaying for the operator,
answers it.
"""

from __future__ import annotations

from uuid import UUID

from testerkit.api.dialogs.manager import get_dialog_manager
from testerkit.api.dialogs.models import (
    ChoiceDialog,
    ConfirmDialog,
    Dialog,
    DialogResponse,
    InputDialog,
)
from testerkit.api.models import DialogCreate, DialogRespondRequest
from testerkit.api.responses import DialogCreateResponse, DialogRespondAck, DialogsListResponse
from testerkit.api.runner import get_runner


class DialogError(Exception):
    """A queue operation that was refused: the HTTP status and the message to give."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def parse_dialog_id(value: str) -> UUID:
    try:
        return UUID(value)
    except ValueError as exc:
        raise DialogError(400, "Invalid UUID format") from exc


def dialog_from_request(request: DialogCreate) -> Dialog:
    """Build the dialog an API request describes."""
    common = {
        "title": request.title,
        "message": request.message,
        "run_id": request.run_id,
        "launch_session": request.launch_session,
        "step_name": request.step_name,
        "timeout_seconds": request.timeout_seconds,
        "agent_answers_allowed": request.agent_answers_allowed,
    }
    if request.type == "choice":
        return ChoiceDialog(
            **common, choices=request.choices or [], allow_multiple=request.allow_multiple
        )
    if request.type == "input":
        return InputDialog(
            **common,
            placeholder=request.placeholder,
            default_value=request.default_value,
            suggestions=request.suggestions,
            input_type=request.input_type,
        )
    return ConfirmDialog(
        **common, confirm_label=request.confirm_label, cancel_label=request.cancel_label
    )


def list_dialogs(run_id: str | None = None) -> DialogsListResponse:
    """The pending dialogs, those of one run when *run_id* is given."""
    dialogs = get_dialog_manager().get_pending_dialogs(run_id)
    return DialogsListResponse(dialogs=[d.model_dump(mode="json") for d in dialogs])


def create_dialog(request: DialogCreate) -> DialogCreateResponse:
    """Register a run's dialog.

    Raises:
        DialogError: the dialog's launch session is not one this launcher started (404).
    """
    if not get_runner().owns_launch_session(request.launch_session):
        raise DialogError(
            404,
            "This prompt queue did not launch the run asking (launch session "
            f"{request.launch_session!r}); it accepts prompts only from runs it launched. "
            "A run started by hand asks in its terminal.",
        )
    dialog = dialog_from_request(request)
    get_dialog_manager().register_dialog(dialog)
    return DialogCreateResponse(dialog_id=str(dialog.id), status="pending")


def get_dialog(dialog_id: str) -> Dialog:
    """One pending dialog.

    Raises:
        DialogError: no pending dialog has that id (404).
    """
    dialog = get_dialog_manager().get_pending_dialog_by_id(parse_dialog_id(dialog_id))
    if dialog is None:
        raise DialogError(404, "Dialog not found")
    return dialog


def respond_to_dialog(dialog_id: str, request: DialogRespondRequest) -> DialogRespondAck:
    """Answer a pending dialog.

    Raises:
        DialogError: no pending dialog has that id (404); or the answer is an agent's own
            (``answered_by="agent"``) and the asking run does not allow it (403), in which
            case the dialog stays pending for a person.
    """
    uuid = parse_dialog_id(dialog_id)
    manager = get_dialog_manager()
    dialog = manager.get_pending_dialog_by_id(uuid)
    if dialog is None:
        raise DialogError(404, "Dialog not found")
    if request.answered_by == "agent" and not dialog.agent_answers_allowed:
        raise DialogError(
            403,
            "This run does not let an agent answer for the operator: an agent's own answer "
            "is accepted only in the development phase or with mock instruments. The "
            "question stays pending; ask the operator and respond with their answer "
            "(answered_by omitted).",
        )
    response = DialogResponse(
        dialog_id=uuid,
        confirmed=request.confirmed,
        choice=request.choice,
        choices=request.choices,
        value=request.value,
        cancelled=request.cancelled,
        answered_by=request.answered_by,
    )
    if not manager.respond(uuid, response):
        raise DialogError(404, "Dialog not found")
    return DialogRespondAck(status="ok")
