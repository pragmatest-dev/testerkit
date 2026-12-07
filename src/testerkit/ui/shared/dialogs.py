"""Dialog components for operator interactions."""

from collections.abc import Callable
from typing import Any

from nicegui import ui

from testerkit.api.dialogs import Dialog, DialogResponse, DialogType, get_dialog_manager


def create_dialog_container(launch_session: str | None = None) -> Callable[[str], None]:
    """Create a container for operator dialogs.

    This sets up a timer that polls for pending dialogs and displays them.
    Uses in-process DialogManager directly (same process as server).

    *launch_session* is the launch whose dialogs show: every site of a launch shares its
    session, and a prompt asked before its run exists already carries it. ``None`` shows
    every pending dialog. Returns a function that shows the pending dialog with a given id,
    for an operator who dismissed it or who answers a site other than the first waiting.
    """

    dialog_container = ui.column().classes("hidden")
    state: dict[str, Any] = {"current_dialog_id": None, "wanted_id": None, "choice": 0, "input": ""}

    def pending() -> list[Dialog]:
        manager = get_dialog_manager()
        dialogs = manager.get_pending_dialogs()
        if launch_session is None:
            return dialogs
        return [d for d in dialogs if d.launch_session == launch_session]

    def reopen(dialog_id: str) -> None:
        state["wanted_id"] = dialog_id
        state["current_dialog_id"] = None  # the next poll draws it again

    def check_dialogs():
        manager = get_dialog_manager()
        dialogs = pending()
        # The dialog an operator asked for (the Answer button), else the first waiting.
        dialog = next((d for d in dialogs if str(d.id) == state["wanted_id"]), None) or (
            dialogs[0] if dialogs else None
        )
        if dialog is None or str(dialog.id) != state["wanted_id"]:
            state["wanted_id"] = None

        if dialog and str(dialog.id) != state["current_dialog_id"]:
            state["current_dialog_id"] = str(dialog.id)
            state["choice"] = getattr(dialog, "default_choice", 0)
            state["input"] = getattr(dialog, "default_value", "")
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
                            if dialog.type == DialogType.CONFIRM:
                                pass  # Just buttons

                            elif dialog.type == DialogType.CHOICE:
                                choices = getattr(dialog, "choices", [])
                                options = {i: choice for i, choice in enumerate(choices)}
                                ui.radio(
                                    options=options,
                                    value=state["choice"],
                                    on_change=lambda e: state.update({"choice": e.value}),
                                ).classes("w-full")

                            elif dialog.type == DialogType.INPUT:
                                suggestions = getattr(dialog, "suggestions", [])
                                if suggestions:
                                    # Recent values as an editable dropdown: pick one or type
                                    # a new one (typed text counts without pressing Enter).
                                    select = ui.select(
                                        options=suggestions,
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
                                        placeholder=getattr(dialog, "placeholder", ""),
                                        value=state["input"],
                                        on_change=lambda e: state.update({"input": e.value}),
                                    ).classes("w-full")

                            elif dialog.type == DialogType.IMAGE:
                                image_url = getattr(dialog, "image_url", None)
                                image_path = getattr(dialog, "image_path", None)
                                if image_url:
                                    ui.image(image_url).classes("w-full rounded")
                                elif image_path:
                                    ui.image(image_path).classes("w-full rounded")

                        with ui.card_actions().classes("justify-end gap-2"):
                            # Capture dialog in closure
                            captured_dialog = dialog

                            def respond_cancel():
                                manager.respond(
                                    captured_dialog.id,
                                    DialogResponse(dialog_id=captured_dialog.id, cancelled=True),
                                )
                                modal.close()
                                state["current_dialog_id"] = None
                                dialog_container.classes(add="hidden")

                            def respond_confirm():
                                response = DialogResponse(
                                    dialog_id=captured_dialog.id,
                                    confirmed=True,
                                )
                                if captured_dialog.type == DialogType.CHOICE:
                                    response.choice = state["choice"]
                                elif captured_dialog.type == DialogType.INPUT:
                                    response.value = state["input"]

                                manager.respond(captured_dialog.id, response)
                                modal.close()
                                state["current_dialog_id"] = None
                                dialog_container.classes(add="hidden")

                            ui.button("Cancel", on_click=respond_cancel).props("flat")
                            ui.button(
                                getattr(dialog, "confirm_label", "OK"),
                                on_click=respond_confirm,
                            ).props("color=primary")

        elif not dialog and state["current_dialog_id"]:
            state["current_dialog_id"] = None
            dialog_container.classes(add="hidden")

    ui.timer(0.5, check_dialogs)
    return reopen
