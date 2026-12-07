"""The prompt queue's HTTP routes (``/dialogs``), mounted by ``testerkit serve`` and by an
MCP server's prompt queue. Each route calls the function of the same name in
:mod:`testerkit.api.dialogs.service`."""

from __future__ import annotations

import asyncio
from typing import NoReturn

from fastapi import APIRouter, HTTPException
from fastapi.routing import APIRoute

from testerkit.api.dialogs.manager import get_dialog_manager
from testerkit.api.dialogs.models import DialogResponse
from testerkit.api.dialogs.service import (
    DialogError,
    create_dialog,
    get_dialog,
    list_dialogs,
    parse_dialog_id,
    respond_to_dialog,
)
from testerkit.api.models import DialogCreate, DialogRespondRequest
from testerkit.api.responses import (
    DialogCreateResponse,
    DialogRespondAck,
    DialogsListResponse,
    GenericObjectResponse,
)


def _refuse(exc: DialogError) -> NoReturn:
    raise HTTPException(status_code=exc.status, detail=exc.detail) from exc


def dialog_router(route_class: type[APIRoute] = APIRoute) -> APIRouter:
    """The ``/dialogs`` routes, to be included under the API prefix."""
    router = APIRouter(route_class=route_class)

    @router.get("/dialogs", response_model=DialogsListResponse)
    def list_pending(run_id: str | None = None):
        """List pending dialogs."""
        return list_dialogs(run_id).model_dump()

    @router.post("/dialogs", response_model=DialogCreateResponse)
    def create(request: DialogCreate):
        """Create a pending dialog (from a test subprocess this launcher started)."""
        try:
            return create_dialog(request).model_dump()
        except DialogError as exc:
            _refuse(exc)

    @router.get("/dialogs/{dialog_id}", response_model=GenericObjectResponse)
    def get_one(dialog_id: str):
        """Get a specific pending dialog, with the fields of its type (choices, input type, ...)."""
        try:
            return get_dialog(dialog_id).model_dump(mode="json")
        except DialogError as exc:
            _refuse(exc)

    @router.get("/dialogs/{dialog_id}/wait", response_model=DialogResponse)
    async def wait_for_response(dialog_id: str, timeout: float | None = None):
        """Long-poll waiting for dialog response.

        Blocks until the dialog is responded to, or until *timeout* seconds when one is given.
        Used by test subprocesses to wait for operator input.
        """
        try:
            uuid = parse_dialog_id(dialog_id)
        except DialogError as exc:
            _refuse(exc)
        manager = get_dialog_manager()

        # Check if dialog exists
        if manager.get_pending_dialog_by_id(uuid) is None:
            # Maybe already responded
            response = manager.get_response(uuid)
            if response:
                return response.model_dump(mode="json")
            raise HTTPException(status_code=404, detail="Dialog not found")

        # Wait for response with polling
        poll_interval = 0.5
        elapsed = 0.0
        while timeout is None or elapsed < timeout:
            response = manager.get_response(uuid)
            if response:
                return response.model_dump(mode="json")
            await asyncio.sleep(poll_interval)
            elapsed += poll_interval

        return DialogResponse(dialog_id=uuid, timed_out=True).model_dump(mode="json")

    @router.post("/dialogs/{dialog_id}/respond", response_model=DialogRespondAck)
    def respond(dialog_id: str, request: DialogRespondRequest):
        """Respond to a pending dialog."""
        try:
            return respond_to_dialog(dialog_id, request).model_dump()
        except DialogError as exc:
            _refuse(exc)

    return router
