"""Station edit page."""

from collections.abc import Callable

from nicegui import ui

from testerkit.config_errors import ConfigError
from testerkit.ui.shared.components import (
    AutoSaver,
    labeled_input,
    labeled_textarea,
    render_definition_error,
    setup_hash_sync_for_tabs,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import (
    definition_options,
    instrument_type_options,
    load_station_config,
    save_station,
    station_warnings,
)


@ui.page("/stations/{station_id}/edit")
def station_edit_page(station_id: str):
    """Station edit page with form interface."""
    try:
        config = load_station_config(station_id)
        definitions = definition_options() if config else []
    except ConfigError as exc:
        create_layout("Edit Station")
        render_definition_error(exc)
        return

    if config:
        create_layout(f"Edit {config.name or station_id}")
    else:
        create_layout("Edit Station")

    if not config:
        with ui.column().classes("w-full p-6"):
            ui.label("Station not found.").classes("text-xl text-slate-600")
            ui.link("← Back to Stations", "/stations").classes("text-blue-600 hover:underline")
        return

    # Mutable form data
    form_data = {
        "id": config.id or station_id,
        "name": config.name or "",
        "location": config.location or "",
        "base": config.base,
        "hostname": config.hostname,
        "timezone": config.timezone,
        "description": config.description or "",
        "instruments": (
            {k: v.model_dump() for k, v in config.instruments.items()} if config.instruments else {}
        ),
    }

    type_options = instrument_type_options()

    # Auto-save
    def do_save():
        station_data = {
            "id": form_data["id"],
            "name": form_data["name"],
            "location": form_data["location"],
            "description": form_data["description"],
            "base": form_data["base"],
            "hostname": form_data["hostname"],
            "timezone": form_data["timezone"],
        }
        save_station(station_id, station_data, form_data["instruments"])
        for warning in station_warnings(station_id):
            ui.notify(warning, type="warning", multi_line=True)

    saver = AutoSaver(do_save, delay=1.0)

    with ui.column().classes("w-full p-6 gap-6"):
        # Header
        with ui.row().classes("w-full items-center justify-between"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("edit").classes("text-slate-600")
                ui.label(f"Edit Station: {config.name or station_id}").classes(
                    "text-lg font-semibold text-slate-700"
                )

            with ui.row().classes("gap-2 items-center"):
                ui.label("Changes auto-saved").classes("text-sm text-slate-400 italic")
                ui.button(
                    "Back",
                    icon="arrow_back",
                    on_click=lambda: ui.navigate.to(f"/stations/{station_id}"),
                ).props("flat")

        # Tabs
        with ui.tabs().classes("w-full") as tabs:
            info_tab = ui.tab("Info", icon="info")
            instruments_tab = ui.tab("Instruments", icon="cable")

        setup_hash_sync_for_tabs(tabs, ["Info", "Instruments"])

        with ui.tab_panels(tabs, value=info_tab).classes("w-full"):
            with ui.tab_panel(info_tab):
                _render_info_tab(form_data, saver)

            with ui.tab_panel(instruments_tab):
                _render_instruments_tab(form_data, type_options, definitions, saver)

        ui.link("← Back to Station", f"/stations/{station_id}").classes(
            "text-blue-600 hover:underline mt-4"
        )


def _render_info_tab(form_data: dict, saver: AutoSaver):
    """Render the info edit tab."""
    with ui.card().classes("w-full"):
        with ui.card_section():
            ui.label("Basic Information").classes("font-semibold mb-4")
            with ui.column().classes("gap-4 w-full max-w-xl"):
                labeled_input(
                    "Station ID",
                    form_data["id"],
                    readonly=True,
                )
                labeled_input(
                    "Name",
                    form_data["name"],
                    on_change=lambda e: (
                        form_data.update({"name": e.value}),
                        saver.trigger(),
                    ),
                )
                labeled_input(
                    "Location",
                    form_data["location"],
                    on_change=lambda e: (
                        form_data.update({"location": e.value}),
                        saver.trigger(),
                    ),
                )
                labeled_textarea(
                    "Description",
                    form_data["description"],
                    on_change=lambda e: (
                        form_data.update({"description": e.value}),
                        saver.trigger(),
                    ),
                )


def _render_instruments_tab(
    form_data: dict, type_options: list[str], definitions: list[str], saver: AutoSaver
):
    """Render the instruments edit tab."""
    instruments = form_data["instruments"]

    with ui.card().classes("w-full"):
        with ui.card_section():
            with ui.row().classes("items-center justify-between w-full mb-4"):
                ui.label("Instruments").classes("font-semibold")

                def on_add_instrument(inst_name, inst_data):
                    form_data["instruments"][inst_name] = inst_data
                    saver.trigger()
                    ui.notify(f"Added instrument: {inst_name}", type="positive")

                ui.button(
                    "Add Instrument",
                    icon="add",
                    on_click=lambda: _show_add_instrument_dialog(
                        type_options, definitions, on_add_instrument
                    ),
                ).props("flat color=primary dense")

            if instruments:
                for inst_name, inst_data in instruments.items():
                    _render_instrument_expansion(
                        inst_name, inst_data, type_options, definitions, saver
                    )
            else:
                ui.label("No instruments configured. Click 'Add Instrument' to add one.").classes(
                    "text-slate-500 italic"
                )


def _choices(options: list[str], current: str | None) -> list[str]:
    """The dropdown options, plus the role's current value when it is not among them."""
    return options if not current or current in options else [*options, current]


def _render_instrument_expansion(
    inst_name: str,
    inst_data: dict,
    type_options: list[str],
    definitions: list[str],
    saver: AutoSaver,
):
    """Render an instrument expansion panel."""
    mocked = inst_data.get("mock", False)
    with ui.expansion(inst_name, icon="cable").classes("w-full"):
        with ui.column().classes("gap-4 p-2"):
            with ui.row().classes("gap-4 items-end"):
                labeled_input(
                    "Driver",
                    inst_data.get("driver", ""),
                    on_change=lambda e, d=inst_data: (
                        d.update({"driver": e.value}),
                        saver.trigger(),
                    ),
                )
                with ui.column().classes("gap-1 flex-1"):
                    ui.label("Resource name").classes("text-sm font-medium text-slate-700")
                    ui.input(
                        value=inst_data.get("resource_name", ""),
                        on_change=lambda e, d=inst_data: (
                            d.update({"resource_name": e.value}),
                            saver.trigger(),
                        ),
                    ).props("outlined dense").classes("w-full")
            with ui.row().classes("gap-4 items-end"):
                with ui.column().classes("gap-1 flex-1"):
                    ui.label("Type").classes("text-sm font-medium text-slate-700")
                    ui.select(
                        options=_choices(type_options, inst_data.get("type")),
                        value=inst_data.get("type"),
                        on_change=lambda e, d=inst_data: (
                            d.update({"type": e.value}),
                            saver.trigger(),
                        ),
                    ).props("outlined dense").classes("w-full")
                with ui.column().classes("gap-1 flex-1"):
                    ui.label("Definition").classes("text-sm font-medium text-slate-700")
                    ui.select(
                        options=_choices(definitions, inst_data.get("definition")),
                        value=inst_data.get("definition"),
                        on_change=lambda e, d=inst_data: (
                            d.update({"definition": e.value}),
                            saver.trigger(),
                        ),
                    ).props("outlined dense clearable").classes("w-full")
                labeled_input(
                    "Serial number",
                    inst_data.get("serial_number") or "",
                    on_change=lambda e, d=inst_data: (
                        d.update({"serial_number": e.value or None}),
                        saver.trigger(),
                    ),
                )
            with ui.row().classes("gap-4"):
                ui.checkbox(
                    "Mocked",
                    value=mocked,
                    on_change=lambda e, d=inst_data: (
                        d.update({"mock": e.value}),
                        saver.trigger(),
                    ),
                )
            if inst_data.get("description"):
                ui.label(inst_data["description"]).classes("text-sm text-slate-500")


# -----------------------------------------------------------------------------
# Dialogs
# -----------------------------------------------------------------------------


def _show_add_instrument_dialog(type_options: list[str], definitions: list[str], on_add: Callable):
    """Show dialog to add a new role."""
    inst_form: dict = {
        "name": "",
        "type": type_options[0] if type_options else "",
        "definition": None,
        "driver": "",
        "resource_name": "",
        "serial_number": "",
        "mock": False,
    }

    with ui.dialog() as dialog, ui.card().classes("w-96"):
        with ui.card_section():
            ui.label("Add Instrument").classes("text-lg font-semibold")
        with ui.card_section().classes("flex flex-col gap-4"):
            with ui.column().classes("gap-1"):
                ui.label("Name").classes("text-sm font-medium text-slate-700")
                ui.input(
                    placeholder="e.g., dmm, psu",
                    on_change=lambda e: inst_form.update({"name": e.value}),
                ).props("outlined dense").classes("w-full")
            with ui.column().classes("gap-1"):
                ui.label("Type").classes("text-sm font-medium text-slate-700")
                ui.select(
                    options=type_options,
                    value=inst_form["type"],
                    on_change=lambda e: inst_form.update({"type": e.value}),
                ).props("outlined dense").classes("w-full")
            with ui.column().classes("gap-1"):
                ui.label("Definition").classes("text-sm font-medium text-slate-700")
                ui.select(
                    options=definitions,
                    value=None,
                    on_change=lambda e: inst_form.update({"definition": e.value}),
                ).props("outlined dense clearable").classes("w-full")
            with ui.column().classes("gap-1"):
                ui.label("Driver (Python import path)").classes(
                    "text-sm font-medium text-slate-700"
                )
                ui.input(
                    placeholder="e.g., examples.drivers.DMM",
                    on_change=lambda e: inst_form.update({"driver": e.value}),
                ).props("outlined dense").classes("w-full")
            with ui.column().classes("gap-1"):
                ui.label("Resource name").classes("text-sm font-medium text-slate-700")
                ui.input(
                    placeholder="e.g., TCPIP::192.168.1.100::INSTR",
                    on_change=lambda e: inst_form.update({"resource_name": e.value}),
                ).props("outlined dense").classes("w-full")
            with ui.column().classes("gap-1"):
                ui.label("Serial number").classes("text-sm font-medium text-slate-700")
                ui.input(
                    on_change=lambda e: inst_form.update({"serial_number": e.value}),
                ).props("outlined dense").classes("w-full")
            ui.checkbox(
                "Mocked",
                on_change=lambda e: inst_form.update({"mock": e.value}),
            )
        with ui.card_actions().classes("justify-end"):
            ui.button("Cancel", on_click=dialog.close).props("flat")

            def add():
                if not inst_form["name"]:
                    ui.notify("Instrument name is required", type="warning")
                    return
                name = inst_form.pop("name")
                on_add(name, {k: v for k, v in inst_form.items() if v not in (None, "")})
                dialog.close()

            ui.button("Add", on_click=add).props("color=primary")
    dialog.open()
