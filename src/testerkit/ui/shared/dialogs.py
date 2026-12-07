"""Dialog components for operator interactions: the project's open questions, read from the
event log, answered by offering an answer (Y218 (107))."""

import threading
import time
from collections.abc import Callable
from typing import Any

from nicegui import ui

from testerkit.data.event_store import EventStore
from testerkit.data.events import DialogAnswer
from testerkit.prompts.relay import (
    OpenDialog,
    OpenDialogs,
    offer_answer,
    parse_number_text,
    watch_open_dialogs,
)

_watch_lock = threading.Lock()
_watched: OpenDialogs | None = None

# How long an answer this UI offered hides its question: the asking run records the response
# a moment later, and a question the run did not take (an invalid answer) shows again.
_OFFERED_HIDE_SECONDS = 10.0


def get_open_dialogs(
    *, session_id: str | None = None, run_id: str | None = None
) -> list[OpenDialog]:
    """The project's open questions, from one subscription this process keeps on the event log."""
    global _watched
    with _watch_lock:
        if _watched is None:
            _watched, _ = watch_open_dialogs(EventStore.get_shared())
        watched = _watched
    return watched.open(session_id=session_id, run_id=run_id)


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
    state: dict[str, Any] = {"current_dialog_id": None, "wanted_id": None, "choice": 0, "input": ""}
    offered: dict[str, float] = {}

    def pending() -> list[OpenDialog]:
        now = time.monotonic()
        for dialog_id in [k for k, at in offered.items() if now - at > _OFFERED_HIDE_SECONDS]:
            del offered[dialog_id]
        return [d for d in get_open_dialogs(session_id=session_id) if str(d.id) not in offered]

    def reopen(dialog_id: str) -> None:
        state["wanted_id"] = dialog_id
        state["current_dialog_id"] = None  # the next poll draws it again

    def offer(dialog: OpenDialog, answer: DialogAnswer) -> None:
        offer_answer(EventStore.get_shared(), dialog, answer)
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
            state["choice"] = 0
            state["input"] = ""
            dialog_container.classes(remove="hidden")
            dialog_container.clear()

            with dialog_container:
                with ui.dialog(value=True) as modal:
                    with ui.card().classes("w-96"):
                        with ui.card_section():
                            ui.label(dialog.title).classes("text-lg font-semibold")

                        with ui.card_section():
                            ui.label(dialog.message).classes("text-slate-600 mb-4")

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
