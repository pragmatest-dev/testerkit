"""The ``/dialogs`` routes: the project's open operator questions and offering an answer.
Each route calls the function of the same name in :mod:`testerkit.api.dialogs.service`."""

from __future__ import annotations

from typing import NoReturn

from fastapi import APIRouter, HTTPException
from fastapi.routing import APIRoute

from testerkit.api.dialogs.service import (
    DialogError,
    get_dialog,
    list_dialogs,
    respond_to_dialog,
)
from testerkit.api.models import DialogRespondRequest
from testerkit.api.params import (
    DialogId,
    DialogRun,
    DialogSession,
)
from testerkit.api.responses import DialogRespondAck, DialogsListResponse
from testerkit.prompts.relay import OpenDialog


def _refuse(exc: DialogError) -> NoReturn:
    raise HTTPException(status_code=exc.status, detail=exc.detail) from exc


def dialog_router(route_class: type[APIRoute] = APIRoute) -> APIRouter:
    """The ``/dialogs`` routes, to be included under the API prefix."""
    router = APIRouter(route_class=route_class)

    @router.get("/dialogs", response_model=DialogsListResponse)
    def list_open(
        run_id: DialogRun = None,
        session_id: DialogSession = None,
    ):
        """List the open dialogs of the project (every run's), optionally of one run or session."""
        try:
            return list_dialogs(run_id, session_id).model_dump(mode="json")
        except DialogError as exc:
            _refuse(exc)

    @router.get("/dialogs/{dialog_id}", response_model=OpenDialog)
    def get_one(
        dialog_id: DialogId,
    ):
        """Get one open dialog, with its choices and input type."""
        try:
            return get_dialog(dialog_id).model_dump(mode="json")
        except DialogError as exc:
            _refuse(exc)

    @router.post("/dialogs/{dialog_id}/respond", response_model=DialogRespondAck)
    def respond(
        dialog_id: DialogId,
        request: DialogRespondRequest,
    ):
        """Offer an answer to an open dialog; the asking run takes the first valid offer."""
        try:
            return respond_to_dialog(dialog_id, request).model_dump()
        except DialogError as exc:
            _refuse(exc)

    return router
