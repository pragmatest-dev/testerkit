"""Dialog components for operator interactions: the project's open questions, read from the
event log, answered by offering an answer (Y218 (107))."""

import threading
import time
from collections.abc import Callable
from typing import Any

from nicegui import ui

from testerkit.api.runner import served_project_root
from testerkit.data.data_dir import project_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.events import DialogAnswer
from testerkit.prompts.relay import (
    OpenDialog,
    OpenDialogs,
    offer_answer,
    parse_number_text,
    watch_open_dialogs,
)

_watch_lock = threading.Lock()  # guards the fields below; never held across slow work
_watched: OpenDialogs | None = None
_store: EventStore | None = None  # the event log the subscription (and every offer) uses
_unsubscribe: Callable[[], None] | None = None
_failure: tuple[float, str] | None = None  # when the last attempt failed, and why
_connecting = False  # a background attempt to open the subscription is under way
_generation = 0  # bumped by a reset, so an attempt begun before it is dropped

# How long a failed attempt to find the project's event log is not repeated.
_RETRY_SECONDS = 5.0

# How long an answer this UI offered hides its question: the asking run records the response
# a moment later, and a question the run did not take (an invalid answer) shows again.
_OFFERED_HIDE_SECONDS = 10.0


class PromptsUnavailableError(RuntimeError):
    """The project's event log cannot be opened, so its questions cannot be shown."""


def _first_line(exc: BaseException) -> str:
    return str(exc).splitlines()[0] if str(exc) else type(exc).__name__


def _connect(generation: int) -> None:
    """Open the subscription to the served project's event log (daemon start, the one
    open-questions query: slow, so never on the UI's event loop) and keep it.

    However it ends (even by an interrupt of this thread), the attempt is marked over, so a
    later read tries again.
    """
    global _watched, _store, _unsubscribe, _failure, _connecting
    failure = "the attempt to open the prompts ended without an answer"
    opened: tuple[OpenDialogs, EventStore, Callable[[], None]] | None = None
    try:
        store = EventStore.get_shared(project_data_dir(served_project_root()))
        watched, unsubscribe = watch_open_dialogs(store)
        opened = (watched, store, unsubscribe)
    except Exception as exc:  # noqa: BLE001 - the page must survive any failure here
        failure = _first_line(exc)
    finally:
        stale = False
        with _watch_lock:
            if generation == _generation:
                _connecting = False
                if opened is not None:
                    _failure = None
                    _watched, _store, _unsubscribe = opened
                else:
                    _failure = (time.monotonic(), failure)
            else:
                stale = True  # reset while this attempt ran
        if stale and opened is not None:
            opened[2]()


def _subscribe() -> tuple[OpenDialogs, EventStore] | None:
    """The subscription to the served project's event log and the log it reads, or ``None``
    while it is still opening.

    Never blocks: the first call starts opening it in a background thread, and the callers
    (page builds, ``ui.timer`` callbacks on the event loop) carry on with no questions until
    it is ready. A failed attempt is reported (and tried again after a pause), never turned
    into another folder.

    Raises:
        PromptsUnavailableError: the last attempt failed; the message says why.
    """
    global _connecting
    with _watch_lock:
        if _watched is not None and _store is not None:
            return _watched, _store
        if _failure is not None and (
            _connecting or time.monotonic() - _failure[0] < _RETRY_SECONDS
        ):
            # The last failure stands while a retry runs: no questions is not "none waiting".
            raise PromptsUnavailableError(_failure[1])
        if _connecting:
            return None
        _connecting = True
        generation = _generation
        failure = _failure
    threading.Thread(
        target=_connect, args=(generation,), name="prompts-connect", daemon=True
    ).start()
    if failure is not None:
        # A retry just began: the last failure still stands (no flicker to "connecting").
        raise PromptsUnavailableError(failure[1])
    return None


def reset_open_dialogs() -> None:
    """Drop the subscription (and a remembered failure); the next read opens a new one."""
    global _watched, _store, _unsubscribe, _failure, _connecting, _generation
    with _watch_lock:
        unsubscribe = _unsubscribe
        _watched = _store = _unsubscribe = _failure = None
        _connecting = False
        _generation += 1
    if unsubscribe is not None:
        unsubscribe()


def prompts_ready() -> bool:
    """Whether the subscription is open: until then (or while it is retrying) an empty list
    of questions means "not known yet", not "none waiting"."""
    with _watch_lock:
        return _watched is not None


def get_open_dialogs(
    *, session_id: str | None = None, run_id: str | None = None
) -> list[OpenDialog]:
    """The project's open questions, from one subscription this process keeps on the event
    log of the project it serves. Empty for the moment the subscription takes to open.

    Raises:
        PromptsUnavailableError: the project's event log cannot be opened (a broken
            ``testerkit.yaml``, no daemon); the message says why.
    """
    subscription = _subscribe()
    return subscription[0].open(session_id=session_id, run_id=run_id) if subscription else []


def create_dialog_container(session_id: str | None = None) -> Callable[[str], None]:
    """Create a container for operator dialogs.

    This sets up a timer that reads the open questions and displays the first one waiting.
    An answer is offered on the event log; the asking run takes it.

    *session_id* is the launch whose questions show (every site of a launch shares its
    session, and a question asked before its run exists already carries it). ``None`` shows
    every open question of the project. Returns a function that shows the question with a
    given id, for an operator who dismissed it or who answers a site other than the first
    waiting.
    """

    dialog_container = ui.column().classes("hidden")
    state: dict[str, Any] = {
        "current_dialog_id": None,
        "wanted_id": None,
        "choice": None,
        "input": "",
    }
    offered: dict[str, float] = {}

    def pending() -> list[OpenDialog]:
        now = time.monotonic()
        for dialog_id in [k for k, at in offered.items() if now - at > _OFFERED_HIDE_SECONDS]:
            del offered[dialog_id]
        try:
            dialogs = get_open_dialogs(session_id=session_id)
        except PromptsUnavailableError:
            return []  # the bell says so; the page itself carries on
        return [d for d in dialogs if str(d.id) not in offered]

    def reopen(dialog_id: str) -> None:
        state["wanted_id"] = dialog_id
        state["current_dialog_id"] = None  # the next poll draws it again

    def offer(dialog: OpenDialog, answer: DialogAnswer) -> None:
        try:
            subscription = _subscribe()  # the log the question came from
            if subscription is None:
                raise PromptsUnavailableError("the prompts are still starting; try again")
            offer_answer(subscription[1], dialog, answer)
        except (OSError, RuntimeError) as exc:  # PromptsUnavailableError is a RuntimeError
            ui.notify(f"The answer could not be sent: {_first_line(exc)}", type="negative")
            return
        offered[str(dialog.id)] = time.monotonic()

    def check_dialogs():
        dialogs = pending()
        # The dialog an operator asked for (the Answer button), else the first waiting.
        dialog = next((d for d in dialogs if str(d.id) == state["wanted_id"]), None) or (
            dialogs[0] if dialogs else None
        )
        if dialog is None or str(dialog.id) != state["wanted_id"]:
            state["wanted_id"] = None

        if dialog and str(dialog.id) != state["current_dialog_id"]:
            state["current_dialog_id"] = str(dialog.id)
            state["choice"] = None  # nothing selected until the operator picks
            state["input"] = ""
            dialog_container.classes(remove="hidden")
            dialog_container.clear()

            with dialog_container:
                with ui.dialog(value=True) as modal:
                    with ui.card().classes("w-96"):
                        with ui.card_section():
                            ui.label(dialog.title).classes("text-lg font-semibold")

                        with ui.card_section():
                            ui.label(dialog.message).classes(
                                "text-slate-600 mb-4 whitespace-pre-wrap"
                            )

                            # Dialog-specific content
                            if dialog.type == "confirm":
                                pass  # Just buttons

                            elif dialog.type == "choice":
                                choices = dialog.choices or []
                                options = {i: choice for i, choice in enumerate(choices)}
                                ui.radio(
                                    options=options,
                                    value=state["choice"],
                                    on_change=lambda e: state.update({"choice": e.value}),
                                ).classes("w-full")

                            elif dialog.type == "input":
                                if dialog.suggestions:
                                    # Recent values as an editable dropdown: pick one or type
                                    # a new one (typed text counts without pressing Enter).
                                    select = ui.select(
                                        options=dialog.suggestions,
                                        value=None,
                                        with_input=True,
                                        new_value_mode="add-unique",
                                        on_change=lambda e: state.update({"input": e.value or ""}),
                                    ).classes("w-full")
                                    select.props("hide-selected fill-input input-debounce=0")
                                    select.on(
                                        "input-value",
                                        lambda e: state.update({"input": e.args or ""}),
                                    )
                                else:
                                    ui.input(
                                        placeholder=(
                                            "A number" if dialog.input_type == "number" else ""
                                        ),
                                        value=state["input"],
                                        on_change=lambda e: state.update({"input": e.value}),
                                    ).classes("w-full")

                        with ui.card_actions().classes("justify-end gap-2"):
                            # Capture dialog in closure
                            captured_dialog = dialog

                            def close() -> None:
                                modal.close()
                                state["current_dialog_id"] = None
                                dialog_container.classes(add="hidden")

                            def respond_cancel():
                                offer(captured_dialog, DialogAnswer(cancelled=True))
                                close()

                            def respond_confirm():
                                answer = DialogAnswer(confirmed=True)
                                if captured_dialog.type == "choice":
                                    answer.choice = state["choice"]
                                    if answer.choice is None:
                                        ui.notify("Pick an answer.", type="warning")
                                        return
                                elif captured_dialog.type == "input":
                                    answer.value = state["input"]
                                    if captured_dialog.input_type == "number" and (
                                        parse_number_text(state["input"]) is None
                                    ):
                                        ui.notify("Enter a number.", type="warning")
                                        return
                                offer(captured_dialog, answer)
                                close()

                            ui.button("Cancel", on_click=respond_cancel).props("flat")
                            ui.button(
                                "Confirm" if dialog.type == "confirm" else "OK",
                                on_click=respond_confirm,
                            ).props("color=primary")

        elif not dialog and state["current_dialog_id"]:
            state["current_dialog_id"] = None
            dialog_container.classes(add="hidden")

    ui.timer(0.5, check_dialogs)
    return reopen
