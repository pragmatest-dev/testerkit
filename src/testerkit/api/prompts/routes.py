"""The ``/prompts`` routes: the project's open prompts and offering an answer.
Each route calls the function of the same name in :mod:`testerkit.api.prompts.service`."""

from __future__ import annotations

from typing import NoReturn

from fastapi import APIRouter, HTTPException
from fastapi.routing import APIRoute

from testerkit.api.models import PromptAnswerRequest
from testerkit.api.params import (
    PromptId,
    PromptRun,
    PromptSession,
)
from testerkit.api.prompts.service import (
    PromptRefused,
    answer_prompt,
    get_prompt,
    list_prompts,
)
from testerkit.api.responses import PromptAnswerAck, PromptsListResponse
from testerkit.prompts.relay import OpenPrompt


def _refuse(exc: PromptRefused) -> NoReturn:
    raise HTTPException(status_code=exc.status, detail=exc.detail) from exc


def prompt_router(route_class: type[APIRoute] = APIRoute) -> APIRouter:
    """The ``/prompts`` routes, to be included under the API prefix."""
    router = APIRouter(route_class=route_class)

    @router.get("/prompts", response_model=PromptsListResponse)
    def list_open(
        run_id: PromptRun = None,
        session_id: PromptSession = None,
    ):
        """List the open prompts of the project (every run's), optionally of one run or session."""
        try:
            return list_prompts(run_id, session_id).model_dump(mode="json")
        except PromptRefused as exc:
            _refuse(exc)

    @router.get("/prompts/{prompt_id}", response_model=OpenPrompt)
    def get_one(
        prompt_id: PromptId,
    ):
        """Get one open prompt, with its choices and input type."""
        try:
            return get_prompt(prompt_id).model_dump(mode="json")
        except PromptRefused as exc:
            _refuse(exc)

    @router.post("/prompts/{prompt_id}/answer", response_model=PromptAnswerAck)
    def answer(
        prompt_id: PromptId,
        request: PromptAnswerRequest,
    ):
        """Offer an answer to an open prompt; the asking run takes the first valid offer."""
        try:
            return answer_prompt(prompt_id, request).model_dump()
        except PromptRefused as exc:
            _refuse(exc)

    return router
