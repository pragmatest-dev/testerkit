"""The button that ends a run from a prompt asks once before it does (Y276)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from testerkit.data.events import PromptAnswer
from testerkit.prompts.relay import OpenPrompt
from testerkit.ui.shared import dialogs

_ASKS = "Stop this run? The cleanup steps run, and the result is saved as terminated."


def _press(user: User, text: str, *, in_window: bool = False) -> None:
    """Click the button that says *text*, of the prompt or of the window that asks once.
    The window is built before the prompt's own buttons, so its button has the lower id."""
    buttons = [b for b in user.find(kind=ui.button).elements if b.text == text]
    button = (min if in_window else max)(buttons, key=lambda b: b.id)
    assert user.client is not None
    for listener in list(button._event_listeners.values()):
        if listener.type == "click":
            user.client.handle_event({"id": button.id, "listener_id": listener.id, "args": {}})


async def test_stop_run_asks_once_and_keep_testing_stops_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prompt = OpenPrompt(
        id=uuid.uuid4(),
        type="confirm",
        title="Confirm",
        message="Seat the board.",
        session_id=str(uuid.uuid4()),
        opened_at=datetime.now(UTC),
    )
    offered: list[PromptAnswer] = []
    monkeypatch.setattr(dialogs, "get_open_prompts", lambda session_id=None: [prompt])
    monkeypatch.setattr(dialogs, "_subscribe", lambda: (None, None))
    monkeypatch.setattr(dialogs, "offer_answer", lambda _store, _prompt, a: offered.append(a))

    def root() -> None:
        dialogs.create_prompt_container()

    async with user_simulation(root=root) as user:
        await user.open("/")
        await user.should_see("Seat the board.", retries=50)
        await user.should_not_see("Cancel")

        _press(user, "Stop run")
        await user.should_see(_ASKS)
        window = max(user.find(kind=ui.dialog).elements, key=lambda d: d.id)
        assert window.value
        _press(user, "Keep testing")
        assert not window.value and offered == []

        _press(user, "Stop run")
        assert window.value
        _press(user, "Stop run", in_window=True)
        assert offered == [PromptAnswer(stopped=True)]


@pytest.mark.parametrize("pressed", [True, False], ids=["pressed", "noticed"])
async def test_a_prompt_answered_elsewhere_stops_nothing_and_says_so(
    monkeypatch: pytest.MonkeyPatch, pressed: bool
) -> None:
    """The window that asks once is open when the terminal, an agent or a second browser
    answers: the operator presses Stop run at once, or the page notices first."""
    prompt = OpenPrompt(
        id=uuid.uuid4(),
        type="confirm",
        title="Confirm",
        message="Seat the board.",
        session_id=str(uuid.uuid4()),
        opened_at=datetime.now(UTC),
    )
    waiting = [prompt]
    offered: list[PromptAnswer] = []
    monkeypatch.setattr(dialogs, "get_open_prompts", lambda session_id=None: list(waiting))
    monkeypatch.setattr(dialogs, "_subscribe", lambda: (None, None))
    monkeypatch.setattr(dialogs, "offer_answer", lambda _store, _prompt, a: offered.append(a))

    def root() -> None:
        dialogs.create_prompt_container()

    async with user_simulation(root=root) as user:
        await user.open("/")
        await user.should_see("Seat the board.", retries=50)
        _press(user, "Stop run")
        windows = list(user.find(kind=ui.dialog).elements)
        assert len(windows) == 2 and any(w.value for w in windows)

        waiting.clear()
        if pressed:
            _press(user, "Stop run", in_window=True)
        await user.should_see("this did not stop the run", retries=50)
        assert not any(w.value for w in windows)
        assert offered == []
