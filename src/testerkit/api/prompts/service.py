"""The open prompts and how to answer one: the one set of functions the HTTP routes,
the ``testerkit_prompts`` MCP tool and ``testerkit prompts`` all call.

A run asks by emitting ``PromptOpened``; every open prompt of the project is listed here,
whichever process asked. An answer is an *offer* (``PromptAnswerOffered``): the asking run
takes the first valid one and records the response, so :func:`answer_prompt` reports that
the offer was made, not that it was taken.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from testerkit.api.models import PromptAnswerRequest
from testerkit.api.responses import PromptAnswerAck, PromptsListResponse
from testerkit.data.event_store import EventStore
from testerkit.data.events import PromptAnswer
from testerkit.prompts.relay import OpenPrompt, answer_problem, offer_answer, open_prompts


class PromptRefused(Exception):
    """A prompt operation that was refused: the HTTP status and the message to give."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def parse_prompt_id(value: str) -> UUID:
    try:
        return UUID(value)
    except ValueError as exc:
        raise PromptRefused(400, "Invalid UUID format") from exc


def _store(data_dir: Path | None) -> EventStore:
    return EventStore.get_shared(data_dir)


def list_prompts(
    run_id: str | None = None, session_id: str | None = None, *, data_dir: Path | None = None
) -> PromptsListResponse:
    """The prompts open in the project, narrowed to one run and/or session when given."""
    for value in (run_id, session_id):
        if value is not None:
            parse_prompt_id(value)  # both are UUIDs
    return PromptsListResponse(
        prompts=open_prompts(_store(data_dir), run_id=run_id, session_id=session_id)
    )


def get_prompt(prompt_id: str, *, data_dir: Path | None = None) -> OpenPrompt:
    """One open prompt.

    Raises:
        PromptRefused: no open prompt has that id (404).
    """
    uuid = parse_prompt_id(prompt_id)
    for prompt in open_prompts(_store(data_dir)):
        if prompt.id == uuid:
            return prompt
    raise PromptRefused(404, "No open prompt has that id (it may have been answered or ended).")


def answer_prompt(
    prompt_id: str, request: PromptAnswerRequest, *, data_dir: Path | None = None
) -> PromptAnswerAck:
    """Offer an answer to an open prompt.

    The asking run decides: it takes the first valid offer. An agent's own answer
    (``answered_by="agent"``) is refused by the run when its phase has
    ``require_operator_answers``; the prompt then stays open for a person. List the open
    prompts again to see whether the offer was taken.

    Raises:
        PromptRefused: no open prompt has that id (404), or the answer does not answer this
            kind of prompt (422), the same for every answerer.
    """
    prompt = get_prompt(prompt_id, data_dir=data_dir)
    answer = PromptAnswer(
        confirmed=request.confirmed,
        choice=request.choice,
        value=request.value,
        stopped=request.stopped,
    )
    problem = answer_problem(prompt.type, answer, choices=prompt.choices)
    if problem is not None:
        raise PromptRefused(422, problem)
    offer_answer(_store(data_dir), prompt, answer, answered_by=request.answered_by)
    return PromptAnswerAck(status="offered")
