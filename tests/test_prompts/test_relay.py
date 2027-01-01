"""The prompt relay on the event log, in one process (Y218 (107)): the open-question reducer
and the asking run as sole judge of the offers made to it."""

from __future__ import annotations

import asyncio
import contextvars
import os
import queue
import select
import sys
import threading
import time
import uuid
from types import SimpleNamespace
from typing import Any, Literal
from unittest.mock import MagicMock

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.api.models import PromptAnswerRequest
from testerkit.cli import main
from testerkit.data.event_store import EventStore
from testerkit.data.events import (
    PromptAnswer,
    PromptAnswered,
    PromptAnswerOffered,
    PromptOpened,
    RunEnded,
    SessionEnded,
)
from testerkit.execution._state import (
    set_current_site_index,
    set_current_site_name,
    set_session_scope,
)
from testerkit.mcp.tools import prompts_tool
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import ask
from testerkit.prompts.core import (
    PromptStoppedError,
    UnansweredInCIError,
    _Keyboard,
    _keyboard_for,
    _Read,
    answered_by,
    reset_agent_answers_allowed,
    set_agent_answers_allowed,
    set_terminal_scope,
)
from testerkit.prompts.relay import OpenPrompts, open_prompts, watch_open_prompts
from tests.high_fds import descriptors_past_1024
from tests.polling import wait_until


class FakeStore:
    """An event store that delivers offers to subscribers (no daemon)."""

    def __init__(self) -> None:
        self.callbacks: list[Any] = []

    def on_event(
        self, callback: Any, *, event_type: str, session_id: Any, since: Any = None
    ) -> Any:
        assert event_type == "prompt.answer_offered"  # the subscription is narrowed by type
        assert since is not None  # and replays only from when the question was asked
        self.callbacks.append(callback)
        return lambda: self.callbacks.remove(callback)

    def offer(
        self,
        prompt_id: Any,
        answer: PromptAnswer,
        by: Literal["operator", "agent", "agent_relayed"] = "operator",
    ) -> None:
        evt = PromptAnswerOffered(
            session_id=uuid.uuid4(), prompt_id=prompt_id, answer=answer, answered_by=by
        ).model_dump(mode="json")
        for callback in list(self.callbacks):
            callback(evt)


@pytest.fixture()
def relay(monkeypatch: pytest.MonkeyPatch) -> Any:
    """A session whose event log records what is emitted, and a store that carries offers."""
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", str(uuid.uuid4()))  # a launcher started the run
    monkeypatch.setattr("testerkit.prompts.core.get_current_run_scope", lambda: None)
    monkeypatch.setattr("testerkit.execution.prompt_events.event_store_for", lambda _scope: None)
    store = FakeStore()
    session_id = uuid.uuid4()
    monkeypatch.setattr("testerkit.prompts.core.relay_target", lambda _scope: (store, session_id))
    scope = SimpleNamespace(session_id=session_id, event_log=MagicMock())
    set_session_scope(scope)
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
    # The suite's own run may allow agents (development phase); these tests say so themselves.
    token = set_agent_answers_allowed(lambda: False)
    # The suite's own pytest hands the terminal back around a prompt; these tests read capsys.
    previous_scope = set_terminal_scope(None)
    yield SimpleNamespace(store=store, scope=scope)
    set_terminal_scope(previous_scope)
    reset_agent_answers_allowed(token)
    set_session_scope(None)


def _emitted(scope: Any, kind: type) -> list[Any]:
    return [c.args[0] for c in scope.event_log.emit.call_args_list if isinstance(c.args[0], kind)]


def _close_in_project_log(store: EventStore, session: uuid.UUID, prompt_id: uuid.UUID) -> None:
    """Answer a question a test left in the project's real event log, so none stays open there."""
    store.emit(
        PromptAnswered(
            session_id=session,
            prompt_id=prompt_id,
            prompt_type="confirm",
            response_type="answered",
            duration_seconds=0.0,
        )
    )
    store.flush()


def _type_when_asked(relay: Any, terminal: Any, text: str) -> threading.Thread:
    """From another thread: type *text* once the question is visible to other processes (it is
    published after the keyboard opens, so the line always counts as typed after it appeared)."""
    already_asked = len(_emitted(relay.scope, PromptOpened))

    def run() -> None:
        try:
            wait_until(
                lambda: len(_emitted(relay.scope, PromptOpened)) > already_asked or None,
                timeout=10,
                what="the question to be asked",
            )
        except AssertionError:
            return  # the asking test fails on its own timeout
        terminal.type(text)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def _offer_when_asked(relay: Any, *offers: tuple[PromptAnswer, str]) -> threading.Thread:
    """From another thread: wait for the question, then make each offer in order."""

    def run() -> None:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            opened = _emitted(relay.scope, PromptOpened)
            if opened and relay.store.callbacks:
                for answer, by in offers:
                    relay.store.offer(opened[0].prompt_id, answer, by)
                return
            time.sleep(0.01)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


@pytest.mark.usefixtures("prompts_may_wait")
def test_a_choice_question_carries_what_an_answerer_needs(relay: Any) -> None:
    _offer_when_asked(relay, (PromptAnswer(choice=1), "operator"))
    config = PromptConfig(message="Which?", prompt_type="choice", choices=["a", "b"])
    assert ask(config) == "b"
    (opened,) = _emitted(relay.scope, PromptOpened)
    assert opened.choices == ["a", "b"] and opened.prompt_type == "choice"
    assert opened.agent_answers_allowed is False
    relay.scope.event_log.flush.assert_called()  # visible to other processes at once
    (responded,) = _emitted(relay.scope, PromptAnswered)
    assert (responded.response_type, responded.choice) == ("answered", 1)


@pytest.mark.usefixtures("prompts_may_wait")
def test_a_number_question_says_so_and_ignores_an_offer_that_is_not_a_number(relay: Any) -> None:
    _offer_when_asked(
        relay,
        (PromptAnswer(value="abc"), "operator"),
        (PromptAnswer(value="nan"), "operator"),
        (PromptAnswer(value="inf"), "operator"),
        (PromptAnswer(value="12.5"), "operator"),
    )
    assert ask(PromptConfig(message="Read lux", prompt_type="number")) == 12.5
    (opened,) = _emitted(relay.scope, PromptOpened)
    assert (opened.prompt_type, opened.input_type) == ("number", "number")


@pytest.mark.usefixtures("prompts_may_wait")
def test_the_first_valid_offer_wins(relay: Any) -> None:
    _offer_when_asked(
        relay, (PromptAnswer(value="first"), "operator"), (PromptAnswer(value="second"), "operator")
    )
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "first"
    (responded,) = _emitted(relay.scope, PromptAnswered)
    assert responded.value == "first"


@pytest.mark.usefixtures("prompts_may_wait")
def test_an_agents_own_offer_is_refused_unless_the_run_allows_it(relay: Any) -> None:
    _offer_when_asked(
        relay, (PromptAnswer(value="agent"), "agent"), (PromptAnswer(value="person"), "operator")
    )
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "person"
    assert answered_by() == "operator"
    (responded,) = _emitted(relay.scope, PromptAnswered)
    assert responded.response_type == "answered"


@pytest.mark.usefixtures("prompts_may_wait")
def test_an_agents_own_offer_is_taken_where_the_run_allows_it(relay: Any) -> None:
    token = set_agent_answers_allowed(lambda: True)
    try:
        _offer_when_asked(relay, (PromptAnswer(value="agent"), "agent"))
        assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "agent"
    finally:
        reset_agent_answers_allowed(token)
    assert answered_by() == "agent"
    (opened,) = _emitted(relay.scope, PromptOpened)
    assert opened.agent_answers_allowed is True
    (responded,) = _emitted(relay.scope, PromptAnswered)
    assert responded.response_type == "agent_answered"


@pytest.mark.usefixtures("prompts_may_wait")
def test_a_passed_on_answer_needs_no_mocks_and_is_marked_as_passed_on(relay: Any) -> None:
    _offer_when_asked(relay, (PromptAnswer(value="14"), "agent_relayed"))
    assert ask(PromptConfig(message="Cable?", prompt_type="text")) == "14"
    assert answered_by() == "agent_relayed"
    (responded,) = _emitted(relay.scope, PromptAnswered)
    assert responded.response_type == "answered"


def test_an_answer_over_mcp_has_to_say_who_chose_it() -> None:
    from testerkit.mcp.server import create_mcp_server

    tool = asyncio.run(create_mcp_server().get_tool("testerkit_prompts"))
    assert tool is not None
    for said in ({}, {"answered_by": "operator"}):
        call = {"action": "answer", "prompt_id": str(uuid.uuid4()), "value": "1", **said}
        result = str(asyncio.run(tool.run(call)).structured_content)
        assert "agent_relayed" in result and "answered_by" in result
    assert PromptAnswerRequest(value="1").answered_by == "operator"  # HTTP and the command line


@pytest.mark.usefixtures("prompts_may_wait")
def test_a_cancel_offer_ends_the_prompt(relay: Any) -> None:
    _offer_when_asked(relay, (PromptAnswer(stopped=True), "operator"))
    with pytest.raises(PromptStoppedError):
        ask(PromptConfig(message="Go?", prompt_type="confirm"))
    (responded,) = _emitted(relay.scope, PromptAnswered)
    assert responded.response_type == "stopped"


def test_a_prompt_timeout_ends_it(relay: Any) -> None:
    with pytest.raises(PromptStoppedError, match="timed out"):
        ask(PromptConfig(message="Go?", prompt_type="confirm", timeout_seconds=1))
    (responded,) = _emitted(relay.scope, PromptAnswered)
    assert responded.response_type == "timed_out"


@pytest.mark.usefixtures("prompts_may_wait")
def test_a_multi_site_question_is_titled_with_its_site(relay: Any) -> None:
    set_current_site_name("B")
    try:
        _offer_when_asked(relay, (PromptAnswer(confirmed=True), "operator"))
        assert ask(PromptConfig(message="Close the lid")) is True
    finally:
        set_current_site_name(None)
    assert _emitted(relay.scope, PromptOpened)[0].title == "Site B"


@pytest.mark.usefixtures("prompts_may_wait")
def test_an_unnamed_site_of_a_multi_site_launch_is_titled_with_its_index(
    relay: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("_TESTERKIT_SITE_COUNT", "2")
    set_current_site_index(1)
    try:
        _offer_when_asked(relay, (PromptAnswer(confirmed=True), "operator"))
        assert ask(PromptConfig(message="Close the lid")) is True
    finally:
        set_current_site_index(0)
    assert _emitted(relay.scope, PromptOpened)[0].title == "Site 1"


@pytest.mark.usefixtures("prompts_may_wait")
def test_a_run_started_by_hand_with_no_terminal_publishes_its_question_and_waits(
    relay: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("_TESTERKIT_SESSION_ID")  # no launcher started it
    _offer_when_asked(relay, (PromptAnswer(confirmed=True), "operator"))
    assert ask(PromptConfig(message="Go?")) is True
    (opened,) = _emitted(relay.scope, PromptOpened)
    printed = capsys.readouterr().out
    assert "Go?" in printed and f"answer {opened.prompt_id} --confirm, or" in printed
    assert printed.strip().count("\n") == 0, "one line names the question and how to answer"


def test_without_a_terminal_or_a_session_a_prompt_cannot_be_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from testerkit.prompts.core import PromptUnavailableError

    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    monkeypatch.setattr("testerkit.prompts.core.relay_target", lambda _scope: None)
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
    with pytest.raises(PromptUnavailableError, match="no session to publish"):
        ask(PromptConfig(message="Go?", timeout_seconds=1))  # without one, CI refuses first


@pytest.mark.usefixtures("prompts_may_wait")
def test_the_terminal_and_an_offer_race_and_the_keyboard_can_win(relay: Any, terminal: Any) -> None:
    terminal.type("2\n")
    config = PromptConfig(message="Which?", prompt_type="choice", choices=["a", "b"])
    assert ask(config) == "b"
    (responded,) = _emitted(relay.scope, PromptAnswered)
    assert (responded.response_type, responded.choice) == ("answered", 1)


@pytest.mark.usefixtures("prompts_may_wait")
def test_the_terminal_and_an_offer_race_and_an_offer_can_win(relay: Any, terminal: Any) -> None:
    _offer_when_asked(relay, (PromptAnswer(choice=0), "operator"))
    config = PromptConfig(message="Which?", prompt_type="choice", choices=["a", "b"])
    assert ask(config) == "a"


def _event(kind: str, **fields: Any) -> dict[str, Any]:
    return {"event_type": kind, **fields}


def _opened(prompt_id: str, session: str, run: str | None = None) -> dict[str, Any]:
    return _event(
        "prompt.opened",
        prompt_id=prompt_id,
        prompt_type="confirm",
        title="t",
        message="m",
        session_id=session,
        run_id=run,
    )


class TestOpenPrompts:
    def test_a_question_is_open_until_it_is_answered(self) -> None:
        state = OpenPrompts()
        prompt, session = str(uuid.uuid4()), str(uuid.uuid4())
        state.apply(_opened(prompt, session))
        assert [str(d.id) for d in state.open()] == [prompt]
        state.apply(_event("prompt.answered", prompt_id=prompt, session_id=session))
        assert state.open() == []

    def test_the_end_of_its_run_closes_it(self) -> None:
        state = OpenPrompts()
        prompt, session, run = (str(uuid.uuid4()) for _ in range(3))
        state.apply(_opened(prompt, session, run))
        state.apply(_event("run.ended", run_id=run, session_id=session))
        assert state.open() == []

    def test_the_end_of_its_session_closes_it_even_before_a_run_exists(self) -> None:
        state = OpenPrompts()
        prompt, session = str(uuid.uuid4()), str(uuid.uuid4())
        state.apply(_opened(prompt, session))
        state.apply(_event("session.ended", session_id=session))
        assert state.open() == []

    def test_an_end_that_arrives_first_still_closes_it(self) -> None:
        """A replay and the live stream interleave: the order events arrive in is not fixed."""
        state = OpenPrompts()
        prompt, session = str(uuid.uuid4()), str(uuid.uuid4())
        state.apply(_event("session.ended", session_id=session))
        state.apply(_opened(prompt, session))
        assert state.open() == []

    def test_every_open_question_shows_and_can_be_narrowed(self) -> None:
        state = OpenPrompts()
        a, b = str(uuid.uuid4()), str(uuid.uuid4())
        sa, sb, run = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        state.apply(_opened(a, sa, run))
        state.apply(_opened(b, sb))
        assert {str(d.id) for d in state.open()} == {a, b}
        assert [str(d.id) for d in state.open(session_id=sb)] == [b]
        assert [str(d.id) for d in state.open(run_id=run)] == [a]


# The keyboard: a thread reads typed lines into a queue (Y218 (114)).


@pytest.mark.usefixtures("prompts_may_wait")
def test_two_lines_typed_at_once_answer_two_prompts(relay: Any, terminal: Any) -> None:
    """A scanner or a paste sends both lines together; the second is not stranded."""
    terminal.type("LOT-1\nLOT-2\n")
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "LOT-1"
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "LOT-2"


def test_a_timeout_ends_a_terminal_prompt(relay: Any, terminal: Any) -> None:
    with pytest.raises(PromptStoppedError, match="timed out"):
        ask(PromptConfig(message="Go?", timeout_seconds=1))
    (responded,) = _emitted(relay.scope, PromptAnswered)
    assert responded.response_type == "timed_out"


def test_a_confirm_discards_lines_typed_before_it_appeared(relay: Any, terminal: Any) -> None:
    """A stray Enter must not confirm a prompt nobody saw (Y218 (119)); the same keyboard still
    confirms a prompt whose Enter is typed after it appeared."""
    terminal.type("\n")
    with pytest.raises(PromptStoppedError, match="timed out"):
        ask(PromptConfig(message="Cover closed?", timeout_seconds=1))
    _type_when_asked(relay, terminal, "\n")
    assert ask(PromptConfig(message="Cover closed again?", timeout_seconds=10)) is True


def test_a_confirm_takes_a_line_typed_after_it_appeared(relay: Any, terminal: Any) -> None:
    _type_when_asked(relay, terminal, "\n")
    assert ask(PromptConfig(message="Cover closed?", timeout_seconds=10)) is True


@pytest.mark.usefixtures("prompts_may_wait")
@pytest.mark.parametrize("prompt_type", ["text", "number", "choice"])
def test_a_prompt_that_takes_input_keeps_lines_typed_ahead(
    relay: Any, terminal: Any, prompt_type: Literal["text", "number", "choice"]
) -> None:
    """A barcode scanner answers consecutive prompts; typed-ahead lines are kept (Y218 (119))."""
    typed = {"text": "LOT-7", "number": "4.5", "choice": "2"}[prompt_type]
    terminal.type(f"{typed}\n")
    config = PromptConfig(
        message="Next?",
        prompt_type=prompt_type,
        choices=["a", "b"] if prompt_type == "choice" else None,
    )
    assert ask(config) == {"text": "LOT-7", "number": 4.5, "choice": "b"}[prompt_type]


def _typed_lines(keyboard: Any) -> list[Any]:
    """The typed lines waiting in the keyboard's queue (not its wake-up marks)."""
    return [item for item in list(keyboard._lines.queue) if isinstance(item, tuple)]


def _stays(condition: Any, seconds: float = 0.6) -> bool:
    """Whether *condition* holds for *seconds* (several poll periods of the keyboard's reader,
    which looks every 0.1 s): the way to show something does NOT happen."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not condition():
            return False
        time.sleep(0.02)
    return True


def test_a_running_reader_would_keep_a_line_so_the_discard_tests_can_fail(
    relay: Any, terminal: Any
) -> None:
    """Positive control for the keyboard-leak tests below: with a prompt open and nothing
    taken, the reader does queue a typed line."""
    keyboard = _keyboard_for(sys.stdin)
    opened = keyboard.open()
    try:
        terminal.type("kept\n")
        wait_until(lambda: _typed_lines(keyboard) or None, what="the reader to queue the line")
    finally:
        keyboard.close(opened)


def test_from_the_moment_another_answerer_takes_a_question_typing_is_discarded(
    relay: Any, terminal: Any
) -> None:
    """Y218 (125): no timing window; a line typed while the taken prompt is still winding down
    is dropped by the running reader."""
    keyboard = _keyboard_for(sys.stdin)
    opened = keyboard.open()
    try:
        keyboard.taken_elsewhere()
        terminal.type("typed-after-the-take\n")
        assert _stays(lambda: not _typed_lines(keyboard)), "the line was queued"
        assert keyboard._thread is not None  # the reader was running, and dropped it
        assert not select.select([sys.stdin], [], [], 0)[0], "the reader never read the line"
    finally:
        keyboard.close(opened)


@pytest.mark.usefixtures("prompts_may_wait")
def test_lines_typed_after_a_taken_question_never_answer_the_next_prompt(
    relay: Any, terminal: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """Whether typed while the question closes or after it, the next text prompt does not take
    them; it takes what is typed once it appears. The terminal says why."""
    _offer_when_asked(relay, (PromptAnswer(value="from-ui"), "operator"))
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "from-ui"
    assert "answered elsewhere" in capsys.readouterr().out.lower()
    terminal.type("for-the-first-question\n")  # typed after the take, before the next prompt
    with pytest.raises(PromptStoppedError, match="timed out"):
        ask(PromptConfig(message="Lot?", prompt_type="text", timeout_seconds=1))
    _type_when_asked(relay, terminal, "for-the-next-question\n")
    assert ask(PromptConfig(message="Lot?", prompt_type="text", timeout_seconds=10)) == (
        "for-the-next-question"
    )


def test_a_question_still_open_after_another_is_taken_shows_itself_again_and_takes_the_next_line(
    relay: Any, terminal: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """Y218 (132): the still-open question is "the next prompt appearing": it says it is still
    waiting, and what is typed after that answers it."""
    keyboard = _keyboard_for(sys.stdin)
    first, second = keyboard.open(), keyboard.open()
    read = keyboard.reader(
        None, time.monotonic() + 30, opened=second, typed_ahead=True, message="Second?"
    )
    answered: list[str] = []
    reader_thread = threading.Thread(target=lambda: answered.append(read("> ")), daemon=True)
    reader_thread.start()
    try:
        keyboard.taken_elsewhere()
        out = ""

        def shows_again() -> str | None:
            nonlocal out
            out += capsys.readouterr().out
            return out if "still waiting: second?" in out.lower() else None

        wait_until(shows_again, timeout=20, what="the open question to show itself again")
        assert not answered
        terminal.type("for-the-other-prompt\n")
        reader_thread.join(10)
        assert answered == ["for-the-other-prompt"]
    finally:
        if reader_thread.is_alive():  # the test failed before it was answered
            terminal.type("\n")
            reader_thread.join(10)
        keyboard.close(first)
        keyboard.close(second)


def test_a_take_between_the_opening_and_the_first_read_is_not_missed(
    relay: Any, terminal: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """A question is published before its prompt starts reading, so another one can be taken in
    between. The prompt still shows itself again; otherwise typing stays discarded and its
    answer is lost."""
    keyboard = _keyboard_for(sys.stdin)
    first, second = keyboard.open(), keyboard.open()
    try:
        read = keyboard.reader(
            None, time.monotonic() + 10, opened=second, typed_ahead=True, message="Second?"
        )
        keyboard.taken_elsewhere()
        thread = threading.Thread(
            target=lambda: (
                wait_until(lambda: not keyboard._discarding or None, what="the re-show"),
                terminal.type("my answer\n"),
            ),
            daemon=True,
        )
        thread.start()
        assert read("> ") == "my answer"
        thread.join(10)
        assert "still waiting: second?" in capsys.readouterr().out.lower()
    finally:
        keyboard.close(first)
        keyboard.close(second)


def test_the_waiting_reader_leaves_the_keyboard_free_for_other_prompts(
    relay: Any, terminal: Any
) -> None:
    """The reader thread does not hold the read lock while it waits for typing: holding it
    kept another prompt from opening for up to 13 s on Python 3.11 and 3.12."""
    keyboard = _keyboard_for(sys.stdin)
    opened = keyboard.open()
    try:
        free = 0
        for _ in range(20):
            if keyboard._read_lock.acquire(blocking=False):
                keyboard._read_lock.release()
                free += 1
            time.sleep(0.02)
        assert free >= 15, f"the read lock was free only {free} times of 20"
    finally:
        keyboard.close(opened)


def test_lines_typed_between_a_take_and_the_re_show_are_discarded(
    relay: Any, terminal: Any
) -> None:
    """Y218 (132): from the take until the still-open question shows itself again every line
    is discarded; a line typed after the re-show is kept. (Driven in order: the take, the stale
    line is read and dropped by the running reader, then the re-show, then a fresh line.)"""
    keyboard = _keyboard_for(sys.stdin)
    opened = keyboard.open()
    try:
        keyboard.taken_elsewhere()
        terminal.type("stale\n")
        wait_until(
            lambda: not select.select([sys.stdin], [], [], 0)[0] or None,
            what="the reader to take the stale line",
        )
        assert not _typed_lines(keyboard), "the stale line was kept"
        keyboard._show_again("Second?")  # the still-open question shows itself again
        terminal.type("fresh\n")
        lines = wait_until(lambda: _typed_lines(keyboard) or None, what="the fresh line")
        assert [text for _arrived, text in lines] == ["fresh"]
    finally:
        keyboard.close(opened)


def test_the_re_show_discards_what_was_typed_but_not_yet_read(relay: Any, terminal: Any) -> None:
    """Y218 (132): the re-show drains the terminal before it stops discarding, so a line typed
    before the re-show that the reader has not read yet is dropped, not stamped after it."""
    keyboard = _keyboard_for(sys.stdin)  # no prompt open: nothing reads the terminal
    keyboard._discarding = True  # as after another answerer took a question
    terminal.type("typed-before-the-re-show\n")
    assert select.select([sys.stdin], [], [], 1)[0], "the line never reached the terminal"
    keyboard._show_again("Second?")
    assert not select.select([sys.stdin], [], [], 0)[0], "the re-show left the line unread"
    assert not _typed_lines(keyboard), "a line typed before the re-show was kept"
    terminal.type("typed-after\n")
    keyboard._drain()
    assert [text for _arrived, text in _typed_lines(keyboard)] == ["typed-after"]


def test_opening_a_prompt_cannot_deadlock_with_the_reader_or_a_taken_question(
    relay: Any, terminal: Any
) -> None:
    """One lock order everywhere (the read lock, then the state lock). The reader thread holds
    the read lock while it waits on the terminal and then takes the state lock; a prompt
    opening must not hold the state lock while it waits for the read lock. Here this thread
    plays the reader (holds the read lock, then needs the state lock) while another prompt
    opens; with the opposite order each waits for the other and the open never returns."""
    keyboard = _keyboard_for(sys.stdin)
    opens: list[Any] = []
    opener = threading.Thread(target=lambda: opens.append(keyboard.open()), daemon=True)
    with keyboard._read_lock:
        opener.start()
        # The opener is now waiting for the read lock: it does not return while we hold it.
        assert _stays(lambda: opener.is_alive() and not opens, seconds=0.5), (
            "the opener returned although the read lock was held"
        )
        done = threading.Event()

        def reader_side() -> None:
            keyboard._taken_count()  # the state lock, as the reader's put or a take needs it
            done.set()

        side = threading.Thread(target=reader_side, daemon=True)
        side.start()
        assert done.wait(5), "the state lock is held by a prompt waiting for the read lock"
    opener.join(10)
    assert opens, "opening the prompt never returned"
    keyboard.close(opens[0])


def test_with_two_questions_open_one_taken_elsewhere_the_other_shows_itself_again(
    relay: Any, terminal: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    """Y218 (132) end to end: two prompts ask at one keyboard; another answerer takes the
    first. The terminal says so, shows the second as still waiting, and what is typed after
    that answers the second."""
    answers: dict[str, Any] = {}

    def ask_in_thread(message: str) -> threading.Thread:
        context = contextvars.copy_context()

        def run() -> None:
            config = PromptConfig(message=message, prompt_type="text", timeout_seconds=30)
            answers[message] = context.run(ask, config)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread

    threads: list[threading.Thread] = []
    first_thread = ask_in_thread("First?")
    threads.append(first_thread)
    wait_until(lambda: len(_emitted(relay.scope, PromptOpened)) == 1 or None, what="first asked")
    second_thread = ask_in_thread("Second?")
    threads.append(second_thread)
    wait_until(lambda: len(_emitted(relay.scope, PromptOpened)) == 2 or None, what="second asked")
    try:
        first_id = next(
            e.prompt_id for e in _emitted(relay.scope, PromptOpened) if e.message == "First?"
        )
        relay.store.offer(first_id, PromptAnswer(value="from-ui"))
        first_thread.join(25)
        assert answers == {"First?": "from-ui"}
        output = ""

        def shown() -> str | None:
            nonlocal output
            output += capsys.readouterr().out
            return output if "still waiting: second?" in output.lower() else None

        wait_until(shown, timeout=20, what="the second question to show itself again")
        assert output.lower().count("answered elsewhere") == 1
        terminal.type("for-the-second\n")
        second_thread.join(25)
        assert answers == {"First?": "from-ui", "Second?": "for-the-second"}
    finally:
        for thread in threads:
            if thread.is_alive():  # frees a prompt still waiting after a failure
                terminal.type("release\n")
            thread.join(10)


@pytest.mark.usefixtures("prompts_may_wait")
def test_a_question_the_keyboard_answered_keeps_the_lines_typed_ahead(
    relay: Any, terminal: Any
) -> None:
    """Scanners: the answered question's keyboard carries the next line to the next prompt."""
    terminal.type("LOT-1\nLOT-2\n")
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "LOT-1"
    assert ask(PromptConfig(message="Lot?", prompt_type="text", timeout_seconds=5)) == "LOT-2"


@pytest.mark.usefixtures("prompts_may_wait")
def test_the_keyboard_is_not_read_between_prompts(relay: Any, terminal: Any) -> None:
    """A test's own input() or pdb gets its line, not a reader left running."""
    keyboard = _keyboard_for(sys.stdin)
    terminal.type("answer\n")
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "answer"
    assert keyboard._thread is None, "the prompt's reader is gone"
    terminal.type("for-the-test-itself\n")
    # A reader left running polls every 0.1 s: the line must still be in the terminal after
    # several periods (test_a_running_reader_would_keep_a_line... shows one would take it).
    assert _stays(lambda: select.select([sys.stdin], [], [], 0)[0]), "a reader took the line"
    assert sys.stdin.readline() == "for-the-test-itself\n"


@pytest.mark.usefixtures("prompts_may_wait")
def test_a_waiting_prompt_never_blocks_without_a_timeout(relay: Any, terminal: Any) -> None:
    """Ctrl-C is not heard in an untimed queue wait on Windows: every wait has a bound."""
    keyboard = _keyboard_for(sys.stdin)
    waits: list[float | None] = []

    class Spy(queue.Queue):
        def get(self, block: bool = True, timeout: float | None = None) -> Any:
            waits.append(timeout)
            return super().get(block, timeout)

    keyboard._lines = Spy()
    _type_when_asked(relay, terminal, "x\n")
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "x"
    assert waits and all(wait is not None and wait <= 0.2 for wait in waits)


@pytest.mark.usefixtures("prompts_may_wait")
def test_where_select_cannot_wait_on_stdin_a_blocking_reader_still_answers(
    relay: Any, terminal: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows: no ``select`` on stdin, so one blocked ``readline`` per open prompt."""
    monkeypatch.setattr("testerkit.prompts.core._selectable", lambda _stream: None)
    config = PromptConfig(message="Which?", prompt_type="choice", choices=["a", "b"])
    _type_when_asked(relay, terminal, "9\n2\n")  # an invalid line, then a pick
    assert ask(config) == "b"


@pytest.mark.usefixtures("prompts_may_wait")
def test_a_closed_keyboard_leaves_the_prompt_open_to_an_offer(relay: Any, terminal: Any) -> None:
    os.close(terminal._fd)  # Ctrl-D: the terminal has no more to give
    terminal._fd = os.open(os.devnull, os.O_WRONLY)
    _offer_when_asked(relay, (PromptAnswer(value="from-ui"), "operator"))
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "from-ui"


@pytest.mark.usefixtures("prompts_may_wait")
def test_an_offer_wins_over_an_idle_keyboard_at_once(relay: Any, terminal: Any) -> None:
    _offer_when_asked(relay, (PromptAnswer(value="from-ui"), "operator"))
    started = time.monotonic()
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "from-ui"
    assert time.monotonic() - started < 5, "the wait ended on the offer, not on a poll or a key"


def test_an_invalid_offer_is_refused_by_the_shared_check_and_by_the_run() -> None:
    from testerkit.prompts.relay import answer_problem

    nothing = PromptAnswer()
    assert answer_problem("confirm", nothing) is not None
    assert answer_problem("confirm", PromptAnswer(confirmed=True)) is None
    assert answer_problem("choice", PromptAnswer(choice=2), choices=["a", "b"]) is not None
    assert answer_problem("choice", PromptAnswer(choice=1), choices=["a", "b"]) is None
    assert answer_problem("number", PromptAnswer(value="x")) is not None
    assert answer_problem("number", PromptAnswer(value="4")) is None
    assert answer_problem("text", nothing) is not None
    assert answer_problem("choice", PromptAnswer(stopped=True), choices=[]) is None


def test_a_run_end_that_arrives_first_still_closes_the_question() -> None:
    state = OpenPrompts()
    prompt, session, run = (str(uuid.uuid4()) for _ in range(3))
    state.apply(_event("run.ended", run_id=run, session_id=session))
    state.apply(_opened(prompt, session, run))
    assert state.open() == []


def _old_question(store: EventStore, *, closed_by: Literal["answer", "run", "session"]) -> None:
    """A question in the project's history that is no longer open."""
    session, run, prompt_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    store.emit(
        PromptOpened(
            session_id=session,
            run_id=run,
            prompt_id=prompt_id,
            prompt_type="confirm",
            title="Old",
            message="Old question",
        )
    )
    if closed_by == "answer":
        store.emit(
            PromptAnswered(
                session_id=session,
                run_id=run,
                prompt_id=prompt_id,
                prompt_type="confirm",
                response_type="answered",
                duration_seconds=0.0,
            )
        )
    elif closed_by == "run":
        store.emit(RunEnded(session_id=session, run_id=run, outcome="passed"))
    else:
        store.emit(SessionEnded(session_id=session))


def _remembers_what_ended(reduced: OpenPrompts) -> bool:
    """Whether the reducer still holds ids of ended runs, sessions and answered questions: an
    ending that arrives BEFORE its question's opening closes that question only if it does."""
    for ending in (
        {"event_type": "run.ended", "run_id": str(uuid.uuid4())},
        {"event_type": "session.ended", "session_id": str(uuid.uuid4())},
        {"event_type": "prompt.answered", "prompt_id": str(uuid.uuid4())},
    ):
        opening = {
            "event_type": "prompt.opened",
            "prompt_id": ending.get("prompt_id") or str(uuid.uuid4()),
            "session_id": ending.get("session_id") or str(uuid.uuid4()),
            "run_id": ending.get("run_id"),
            "prompt_type": "confirm",
            "title": "Probe",
            "message": "?",
        }
        before = len(reduced.open())
        reduced.apply(ending)
        reduced.apply(opening)
        shown = len(reduced.open()) > before
        reduced.apply(ending)  # close the probe again
        if not shown:
            return True
    return False


def test_the_bell_starts_from_what_is_open_and_follows_only_what_comes_after(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Y218 (130): the real subscription (no stub) against the project's event log, under a
    history of many ended questions, runs and sessions: one open-questions query, no replay of
    that history, nothing kept for it, and the open question (and only it) is shown."""
    store = EventStore.get_shared()
    for kind in ("answer", "run", "session"):
        for _ in range(60):
            _old_question(store, closed_by=kind)  # type: ignore[arg-type]
    session, prompt_id = uuid.uuid4(), uuid.uuid4()
    store.emit(
        PromptOpened(
            session_id=session,
            prompt_id=prompt_id,
            prompt_type="confirm",
            title="Open",
            message="Cover closed?",
        )
    )
    store.flush()
    queries: list[str] = []
    real_query = store._flight_query

    def counted(sql: str) -> Any:
        queries.append(sql)
        return real_query(sql)

    def forbidden(**_: Any) -> Any:
        raise AssertionError("the bell replayed the event log")

    with monkeypatch.context() as patched:
        patched.setattr(store, "_flight_query", counted)
        patched.setattr(store, "events", forbidden)
        reduced, stop = watch_open_prompts(store)
    try:
        # The event cursor, and ONE open-questions query: the count does not follow history.
        assert len(queries) == 2, queries
        assert [d.id for d in reduced.open(session_id=str(session))] == [prompt_id]
        assert not any(d.title == "Old" for d in reduced.open())
        # Nothing is kept for the history (the reducer holds only what is open).
        assert not _remembers_what_ended(reduced)
        # From then on it follows the live stream.
        _close_in_project_log(store, session, prompt_id)
        wait_until(
            lambda: not reduced.open(session_id=str(session)) or None,
            timeout=30,
            what="the answer to reach the bell",
        )
        assert not _remembers_what_ended(reduced)
    finally:
        stop()
        _close_in_project_log(store, session, prompt_id)


def test_open_prompts_is_that_one_query_and_agrees_with_the_bell() -> None:
    store = EventStore.get_shared()
    _old_question(store, closed_by="run")
    session, prompt_id = uuid.uuid4(), uuid.uuid4()
    store.emit(
        PromptOpened(
            session_id=session,
            prompt_id=prompt_id,
            prompt_type="confirm",
            title="Open",
            message="Ready?",
        )
    )
    store.flush()
    try:
        wait_until(
            lambda: open_prompts(store, session_id=str(session)) or None,
            timeout=30,
            what="the question to be indexed",
        )
        reduced, stop = watch_open_prompts(store)
        try:
            assert [d.id for d in open_prompts(store, session_id=str(session))] == [prompt_id]
            assert [d.id for d in reduced.open(session_id=str(session))] == [prompt_id]
        finally:
            stop()
    finally:
        _close_in_project_log(store, session, prompt_id)


def test_the_http_routes_list_get_refuse_and_offer() -> None:
    """The routes against a question in the project's event log (no run needed)."""
    store = EventStore.get_shared()
    session, prompt_id = uuid.uuid4(), uuid.uuid4()
    store.emit(
        PromptOpened(
            session_id=session,
            prompt_id=prompt_id,
            prompt_type="choice",
            title="Select",
            message="Which?",
            choices=["a", "b"],
        )
    )
    store.flush()
    try:
        app = FastAPI()
        app.include_router(create_api_router())
        client = TestClient(app)
        listed = client.get("/api/prompts", params={"session_id": str(session)}).json()
        assert [d["id"] for d in listed["prompts"]] == [str(prompt_id)]
        assert client.get(f"/api/prompts/{prompt_id}").json()["choices"] == ["a", "b"]
        assert client.get(f"/api/prompts/{uuid.uuid4()}").status_code == 404
        url = f"/api/prompts/{prompt_id}/answer"
        refused = client.post(url, json={"choice": 5})
        assert refused.status_code == 422 and "choice index" in refused.json()["detail"]
        assert client.post(url, json={"choice": 1}).json() == {"status": "offered"}
        offers = store.events(session_id=session, event_type="prompt.answer_offered")
        assert [o["answer"]["choice"] for o in offers] == [1]
    finally:
        _close_in_project_log(store, session, prompt_id)


# CI: a prompt nobody can answer fails at once (Y218 (120)).


def test_under_ci_a_prompt_with_no_timeout_fails_naming_use_auto_answers(
    relay: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CI", "true")
    with pytest.raises(UnansweredInCIError, match="TESTERKIT_USE_AUTO_ANSWERS"):
        ask(PromptConfig(message="Serial?", prompt_type="text"))
    assert not _emitted(relay.scope, PromptOpened), "nothing was published, nothing waits"


def test_under_ci_a_prompt_with_a_timeout_still_waits_for_an_answer(
    relay: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CI", "1")
    _offer_when_asked(relay, (PromptAnswer(value="from-an-agent-in-ci"), "operator"))
    config = PromptConfig(message="Lot?", prompt_type="text", timeout_seconds=30)
    assert ask(config) == "from-an-agent-in-ci"


def test_under_ci_use_auto_answers_still_answers(
    relay: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")
    assert ask(PromptConfig(message="Go?")) is True


@pytest.mark.usefixtures("prompts_may_wait")
@pytest.mark.parametrize("value", ["", "0", "false", "False"])
def test_a_ci_variable_that_is_off_changes_nothing(
    relay: Any, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("CI", value)
    _offer_when_asked(relay, (PromptAnswer(confirmed=True), "operator"))
    assert ask(PromptConfig(message="Go?")) is True


def test_an_answer_that_cannot_answer_the_question_is_refused_up_front_and_never_offered() -> None:
    """A number question in the project's event log: the MCP tool and the CLI refuse an answer
    that does not fit it, with nothing offered; one that fits is offered."""
    store = EventStore.get_shared()
    session, prompt_id = uuid.uuid4(), uuid.uuid4()
    store.emit(
        PromptOpened(
            session_id=session,
            prompt_id=prompt_id,
            prompt_type="number",
            input_type="number",
            title="Input",
            message="Read lux",
        )
    )
    store.flush()
    try:
        by = "agent_relayed"
        for answer in (
            PromptAnswerRequest(answered_by=by),
            PromptAnswerRequest(value="abc", answered_by=by),
        ):
            refused = prompts_tool("answer", str(prompt_id), answer=answer)
            assert refused["status"] == 422 and "number" in refused["detail"]
        no_flags = CliRunner().invoke(main, ["prompts", "answer", str(prompt_id)])
        assert no_flags.exit_code != 0 and "number prompt" in no_flags.output
        offers = store.events(session_id=session, event_type="prompt.answer_offered")
        assert offers == [], "nothing was offered for an answer that does not fit"
        answer = PromptAnswerRequest(value="2", answered_by=by)
        ack = prompts_tool("answer", str(prompt_id), answer=answer)
        assert ack == {"status": "offered"}
        offers = store.events(session_id=session, event_type="prompt.answer_offered")
        assert [o["answer"]["value"] for o in offers] == ["2"]
    finally:
        _close_in_project_log(store, session, prompt_id)


@pytest.mark.skipif(os.name == "nt", reason="Windows reads the keyboard with a blocked read")
def test_the_keyboard_is_read_where_its_descriptor_is_past_1024() -> None:
    with descriptors_past_1024():
        read, write = os.pipe()
        os.write(write, b"yes\n")
        os.close(write)
        with os.fdopen(read, encoding="utf-8") as stream:
            keyboard = _Keyboard(stream)
            assert keyboard._take_available(1.0) is _Read.LINES
