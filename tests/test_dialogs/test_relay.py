"""The prompt relay on the event log, in one process (Y218 (107)): the open-question reducer
and the asking run as sole judge of the offers made to it."""

from __future__ import annotations

import io
import os
import threading
import time
import uuid
from types import SimpleNamespace
from typing import Any, Literal
from unittest.mock import MagicMock

import pytest

from testerkit.data.events import DialogAnswer, DialogAnswerOffered, DialogOpened, DialogResponded
from testerkit.execution._state import set_current_site_name, set_session_scope
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import ask
from testerkit.prompts.core import (
    PromptCancelledError,
    answered_by,
    reset_agent_answers_allowed,
    set_agent_answers_allowed,
)
from testerkit.prompts.relay import OpenDialogs


class FakeStore:
    """An event store that delivers offers to subscribers (no daemon)."""

    def __init__(self) -> None:
        self.callbacks: list[Any] = []

    def on_event(self, callback: Any, *, event_type: str, session_id: Any) -> Any:
        assert event_type == "dialog.answer_offered"  # the subscription is narrowed by type
        self.callbacks.append(callback)
        return lambda: self.callbacks.remove(callback)

    def offer(
        self, dialog_id: Any, answer: DialogAnswer, by: Literal["operator", "agent"] = "operator"
    ) -> None:
        evt = DialogAnswerOffered(
            session_id=uuid.uuid4(), dialog_id=dialog_id, answer=answer, answered_by=by
        ).model_dump(mode="json")
        for callback in list(self.callbacks):
            callback(evt)


@pytest.fixture()
def relay(monkeypatch: pytest.MonkeyPatch) -> Any:
    """A session whose event log records what is emitted, and a store that carries offers."""
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", str(uuid.uuid4()))  # a launcher started the run
    monkeypatch.setattr("testerkit.prompts.core.get_current_run_scope", lambda: None)
    monkeypatch.setattr("testerkit.execution.dialog_events.event_store_for", lambda _scope: None)
    store = FakeStore()
    session_id = uuid.uuid4()
    monkeypatch.setattr("testerkit.prompts.core.relay_target", lambda _scope: (store, session_id))
    scope = SimpleNamespace(session_id=session_id, event_log=MagicMock())
    set_session_scope(scope)
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
    # The suite's own run may allow agents (development phase); these tests say so themselves.
    token = set_agent_answers_allowed(lambda: False)
    yield SimpleNamespace(store=store, scope=scope)
    reset_agent_answers_allowed(token)
    set_session_scope(None)


def _emitted(scope: Any, kind: type) -> list[Any]:
    return [c.args[0] for c in scope.event_log.emit.call_args_list if isinstance(c.args[0], kind)]


def _offer_when_asked(relay: Any, *offers: tuple[DialogAnswer, str]) -> threading.Thread:
    """From another thread: wait for the question, then make each offer in order."""

    def run() -> None:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            opened = _emitted(relay.scope, DialogOpened)
            if opened and relay.store.callbacks:
                for answer, by in offers:
                    relay.store.offer(opened[0].dialog_id, answer, by)
                return
            time.sleep(0.01)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def test_a_choice_question_carries_what_an_answerer_needs(relay: Any) -> None:
    _offer_when_asked(relay, (DialogAnswer(choice=1), "operator"))
    config = PromptConfig(message="Which?", prompt_type="choice", choices=["a", "b"])
    assert ask(config) == "b"
    (opened,) = _emitted(relay.scope, DialogOpened)
    assert opened.choices == ["a", "b"] and opened.dialog_type == "choice"
    assert opened.agent_answers_allowed is False
    relay.scope.event_log.flush.assert_called()  # visible to other processes at once
    (responded,) = _emitted(relay.scope, DialogResponded)
    assert (responded.response_type, responded.choice) == ("answered", 1)


def test_a_number_question_says_so_and_ignores_an_offer_that_is_not_a_number(relay: Any) -> None:
    _offer_when_asked(
        relay, (DialogAnswer(value="abc"), "operator"), (DialogAnswer(value="12.5"), "operator")
    )
    assert ask(PromptConfig(message="Read lux", prompt_type="number")) == 12.5
    (opened,) = _emitted(relay.scope, DialogOpened)
    assert (opened.dialog_type, opened.input_type) == ("input", "number")


def test_the_first_valid_offer_wins(relay: Any) -> None:
    _offer_when_asked(
        relay, (DialogAnswer(value="first"), "operator"), (DialogAnswer(value="second"), "operator")
    )
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "first"
    (responded,) = _emitted(relay.scope, DialogResponded)
    assert responded.value == "first"


def test_an_agents_own_offer_is_refused_unless_the_run_allows_it(relay: Any) -> None:
    _offer_when_asked(
        relay, (DialogAnswer(value="agent"), "agent"), (DialogAnswer(value="person"), "operator")
    )
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "person"
    assert answered_by() == "operator"
    (responded,) = _emitted(relay.scope, DialogResponded)
    assert responded.response_type == "answered"


def test_an_agents_own_offer_is_taken_where_the_run_allows_it(relay: Any) -> None:
    token = set_agent_answers_allowed(lambda: True)
    try:
        _offer_when_asked(relay, (DialogAnswer(value="agent"), "agent"))
        assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "agent"
    finally:
        reset_agent_answers_allowed(token)
    assert answered_by() == "agent"
    (opened,) = _emitted(relay.scope, DialogOpened)
    assert opened.agent_answers_allowed is True
    (responded,) = _emitted(relay.scope, DialogResponded)
    assert responded.response_type == "agent_answered"


def test_a_cancel_offer_ends_the_prompt(relay: Any) -> None:
    _offer_when_asked(relay, (DialogAnswer(cancelled=True), "operator"))
    with pytest.raises(PromptCancelledError):
        ask(PromptConfig(message="Go?", prompt_type="confirm"))
    (responded,) = _emitted(relay.scope, DialogResponded)
    assert responded.response_type == "cancelled"


def test_a_prompt_timeout_ends_it(relay: Any) -> None:
    with pytest.raises(PromptCancelledError, match="timed out"):
        ask(PromptConfig(message="Go?", prompt_type="confirm", timeout_seconds=1))
    (responded,) = _emitted(relay.scope, DialogResponded)
    assert responded.response_type == "timed_out"


def test_a_multi_site_question_is_titled_with_its_site(relay: Any) -> None:
    set_current_site_name("B")
    try:
        _offer_when_asked(relay, (DialogAnswer(confirmed=True), "operator"))
        assert ask(PromptConfig(message="Close the lid")) is True
    finally:
        set_current_site_name(None)
    assert _emitted(relay.scope, DialogOpened)[0].title == "Site B"


def test_a_run_started_by_hand_with_no_terminal_does_not_wait_for_nobody(
    relay: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from testerkit.prompts.core import PromptUnavailableError

    monkeypatch.delenv("_TESTERKIT_SESSION_ID")
    with pytest.raises(PromptUnavailableError, match="nobody is set to answer"):
        ask(PromptConfig(message="Go?"))


def test_without_a_terminal_or_a_session_a_prompt_cannot_be_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from testerkit.prompts.core import PromptUnavailableError

    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
    monkeypatch.setattr("testerkit.prompts.core.relay_target", lambda _scope: None)
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
    with pytest.raises(PromptUnavailableError, match="no terminal on stdin"):
        ask(PromptConfig(message="Go?"))


class _PipeStdin(io.TextIOWrapper):
    def isatty(self) -> bool:  # a terminal that is really a pipe we write to
        return True


@pytest.fixture()
def keyboard(monkeypatch: pytest.MonkeyPatch) -> Any:
    read_fd, write_fd = os.pipe()
    stdin = _PipeStdin(os.fdopen(read_fd, "rb"))
    monkeypatch.setattr("sys.stdin", stdin)
    yield write_fd
    os.close(write_fd)
    stdin.close()


def test_the_terminal_and_an_offer_race_and_the_keyboard_can_win(relay: Any, keyboard: int) -> None:
    os.write(keyboard, b"2\n")
    config = PromptConfig(message="Which?", prompt_type="choice", choices=["a", "b"])
    assert ask(config) == "b"
    (responded,) = _emitted(relay.scope, DialogResponded)
    assert (responded.response_type, responded.choice) == ("answered", 1)


def test_the_terminal_and_an_offer_race_and_an_offer_can_win(relay: Any, keyboard: int) -> None:
    _offer_when_asked(relay, (DialogAnswer(choice=0), "operator"))
    config = PromptConfig(message="Which?", prompt_type="choice", choices=["a", "b"])
    assert ask(config) == "a"


def _event(kind: str, **fields: Any) -> dict[str, Any]:
    return {"event_type": kind, **fields}


def _opened(dialog_id: str, session: str, run: str | None = None) -> dict[str, Any]:
    return _event(
        "dialog.opened",
        dialog_id=dialog_id,
        dialog_type="confirm",
        title="t",
        message="m",
        session_id=session,
        run_id=run,
    )


class TestOpenDialogs:
    def test_a_question_is_open_until_it_is_answered(self) -> None:
        state = OpenDialogs()
        dialog, session = str(uuid.uuid4()), str(uuid.uuid4())
        state.apply(_opened(dialog, session))
        assert [str(d.id) for d in state.open()] == [dialog]
        state.apply(_event("dialog.responded", dialog_id=dialog, session_id=session))
        assert state.open() == []

    def test_the_end_of_its_run_closes_it(self) -> None:
        state = OpenDialogs()
        dialog, session, run = (str(uuid.uuid4()) for _ in range(3))
        state.apply(_opened(dialog, session, run))
        state.apply(_event("run.ended", run_id=run, session_id=session))
        assert state.open() == []

    def test_the_end_of_its_session_closes_it_even_before_a_run_exists(self) -> None:
        state = OpenDialogs()
        dialog, session = str(uuid.uuid4()), str(uuid.uuid4())
        state.apply(_opened(dialog, session))
        state.apply(_event("session.ended", session_id=session))
        assert state.open() == []

    def test_an_end_that_arrives_first_still_closes_it(self) -> None:
        """A replay and the live stream interleave: the order events arrive in is not fixed."""
        state = OpenDialogs()
        dialog, session = str(uuid.uuid4()), str(uuid.uuid4())
        state.apply(_event("session.ended", session_id=session))
        state.apply(_opened(dialog, session))
        assert state.open() == []

    def test_every_open_question_shows_and_can_be_narrowed(self) -> None:
        state = OpenDialogs()
        a, b = str(uuid.uuid4()), str(uuid.uuid4())
        sa, sb, run = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        state.apply(_opened(a, sa, run))
        state.apply(_opened(b, sb))
        assert {str(d.id) for d in state.open()} == {a, b}
        assert [str(d.id) for d in state.open(session_id=sb)] == [b]
        assert [str(d.id) for d in state.open(run_id=run)] == [a]
