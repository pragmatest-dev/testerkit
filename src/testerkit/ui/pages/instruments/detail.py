"""Instrument detail page."""

from urllib.parse import quote

import yaml
from nicegui import ui

from testerkit.config_errors import ConfigError
from testerkit.models.asset import InstrumentAsset, asset_definition, kind_of_asset
from testerkit.store import scan_assets, scan_stations
from testerkit.ui.pages.versions import versions_tab, versions_view
from testerkit.ui.shared.components import (
    config_error_card,
    config_error_card_for,
    data_table,
    definition_problem_lines,
    page_header,
    page_layout,
    render_capability_detail,
    setup_hash_sync_for_tabs,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import (
    asset_definition_problems,
    definition_file,
    load_asset_by_id,
    load_catalog_entry_by_type,
    stations_using_definition,
)


@ui.page("/instruments/{instrument_type}")
def instrument_detail_page(instrument_type: str):
    """Instrument definition or asset detail page."""
    entry = None
    asset = None
    error: Exception | None = None
    try:
        entry = load_catalog_entry_by_type(instrument_type)
        if not entry:
            asset = load_asset_by_id(instrument_type)
    except (OSError, ValueError, yaml.YAMLError) as exc:  # ConfigError is a ValueError
        error = exc

    if entry:
        create_layout(entry.name or instrument_type)
    elif asset:
        create_layout(f"{asset_definition(asset)} {asset.serial_number}")
    elif error:
        create_layout(instrument_type)
    else:
        create_layout("Instrument Not Found")

    with page_layout():
        if isinstance(error, ConfigError):
            config_error_card_for(error, instrument_type)
            versions_view("instrument", instrument_type)
        elif error:
            # A syntax or encoding error from another file does not say which file.
            assets = scan_assets(skip_broken_definitions=True)
            named = asset_definition_problems(assets.items)
            config_error_card(assets.problems + [p for found in named.values() for p in found])
        elif entry:
            _render_instrument_detail(instrument_type, entry)
        elif asset:
            _render_asset_detail(instrument_type, asset)
        else:
            _render_not_found()
            versions_view("instrument", instrument_type)


def _render_instrument_detail(instrument_type: str, entry):
    """Render the instrument detail view."""

    def _buttons() -> None:
        ui.button(
            "Edit",
            icon="edit",
            on_click=lambda: ui.navigate.to(f"/instruments/{quote(entry.id)}/edit"),
        ).classes("testerkit-button").props("color=primary dense")
        ui.button(
            "Back",
            icon="arrow_back",
            on_click=lambda: ui.navigate.to("/instruments"),
        ).classes("testerkit-button").props("flat")

    page_header(
        entry.name or instrument_type,
        icon="device_unknown",
        beside=lambda: ui.label(entry.type or instrument_type).classes(
            "text-sm text-muted font-mono"
        ),
        buttons=_buttons,
    )

    # Info card
    with ui.card().classes("w-full"):
        with ui.card_section():
            ui.label(entry.description or "").classes("text-muted")
            _info_field("File to edit", definition_file("instruments", entry.id) or "")

    # Tabs
    with ui.tabs().classes("w-full") as tabs:
        caps_tab = ui.tab("Capabilities", icon="tune")
        ui.tab("SCPI Commands", icon="terminal")
        ui.tab("Simulation", icon="sim_card")
        ui.tab("Versions", icon="difference")

    setup_hash_sync_for_tabs(tabs, ["Capabilities", "SCPI Commands", "Simulation", "Versions"])

    with ui.tab_panels(tabs, value=caps_tab).classes("w-full"):
        with ui.tab_panel("Capabilities"):
            _render_capabilities_tab(entry.capabilities)

        with ui.tab_panel("SCPI Commands"):
            _render_scpi_tab({})

        with ui.tab_panel("Simulation"):
            _render_simulation_tab({})

        with ui.tab_panel("Versions"):
            versions_tab(tabs, "instrument", entry.id)

    ui.link("← Back to Instruments", "/instruments").classes("text-accent hover:underline mt-4")


def _render_capabilities_tab(capabilities: list):
    """Render the capabilities tab as a table — one row per capability.

    Click a row to open the typed-detail dialog showing the
    capability's full schema (specs, qualifiers, parameters).
    """
    if not capabilities:
        ui.label("No capabilities defined.").classes("text-muted italic")
        return

    rows: list[dict] = []
    detail_by_name: dict[str, dict] = {}
    for cap in capabilities:
        if hasattr(cap, "function"):
            function = cap.function.value
            direction = cap.direction.value
            cap_dict = cap.model_dump()
            description = ""
        else:
            function = cap.get("function", "")
            direction = cap.get("direction", "")
            cap_dict = cap
            description = cap.get("description") or ""
        name = f"{function}_{direction}"
        # Count specs/qualifiers/parameters for an at-a-glance density column.
        specs = cap_dict.get("specs") or []
        qualifiers = cap_dict.get("qualifiers") or []
        parameters = cap_dict.get("parameters") or []
        rows.append(
            {
                "name": name,
                "function": function,
                "direction": direction,
                "specs": len(specs),
                "qualifiers": len(qualifiers),
                "parameters": len(parameters),
                "description": description,
            }
        )
        detail_by_name[name] = cap_dict

    columns = [
        {
            "name": "name",
            "label": "Capability",
            "field": "name",
            "align": "left",
            "sortable": True,
        },
        {
            "name": "function",
            "label": "Function",
            "field": "function",
            "align": "left",
            "sortable": True,
        },
        {
            "name": "direction",
            "label": "Direction",
            "field": "direction",
            "align": "left",
            "sortable": True,
        },
        {"name": "specs", "label": "Specs", "field": "specs", "align": "right"},
        {"name": "qualifiers", "label": "Qualifiers", "field": "qualifiers", "align": "right"},
        {"name": "parameters", "label": "Params", "field": "parameters", "align": "right"},
        {"name": "description", "label": "Description", "field": "description", "align": "left"},
    ]
    data_table(
        columns=columns,
        rows=rows,
        row_key="name",
        on_row_click=lambda r: _open_capability_dialog(r["name"], detail_by_name[r["name"]]),
    )


def _open_capability_dialog(name: str, cap_dict: dict) -> None:
    """Open a dialog with the full capability schema."""
    with ui.dialog() as dialog, ui.card().classes("min-w-[600px]"):
        with ui.card_section():
            with ui.row().classes("items-center justify-between w-full"):
                ui.label(name).classes("text-lg font-semibold")
                ui.button(icon="close", on_click=dialog.close).classes("testerkit-button").props(
                    "flat dense round"
                )
        with ui.card_section():
            render_capability_detail(cap_dict)
    dialog.open()


def _render_scpi_tab(scpi_commands: dict):
    """Render the SCPI commands tab."""
    if scpi_commands:
        columns = [
            {"name": "command", "label": "Command", "field": "command", "align": "left"},
            {"name": "scpi", "label": "SCPI", "field": "scpi", "align": "left"},
        ]
        rows = [{"command": cmd, "scpi": scpi} for cmd, scpi in scpi_commands.items()]
        data_table(columns=columns, rows=rows, row_key="command")
    else:
        ui.label("No SCPI commands defined.").classes("text-muted italic")


def _render_simulation_tab(simulation: dict):
    """Render the simulation tab."""
    if simulation:
        with ui.card().classes("w-full"):
            with ui.card_section():
                if simulation.get("idn"):
                    _info_field("IDN Response", simulation["idn"])

                defaults = simulation.get("defaults", {})
                if defaults:
                    ui.label("Default Values").classes("text-xs text-muted mt-4")
                    with ui.grid(columns=3).classes("gap-4 mt-2"):
                        for key, value in defaults.items():
                            _info_field(key, str(value))
    else:
        ui.label("No simulation configuration.").classes("text-muted italic")


def _info_field(label: str, value: str):
    """Render an info field."""
    with ui.column().classes("gap-1"):
        ui.label(label).classes("text-xs text-muted")
        ui.label(value).classes("font-medium font-mono")


def _render_asset_detail(instrument_id: str, asset):
    """Render detail view for an asset file."""
    # Identity card
    with ui.card().classes("w-full"):
        with ui.card_section():
            with ui.row().classes("items-center justify-between w-full"):
                with ui.row().classes("items-center gap-4"):
                    ui.icon("inventory_2").classes("text-3xl text-muted")
                    with ui.column().classes("gap-0"):
                        ui.label(f"{asset_definition(asset)} {asset.serial_number}").classes(
                            "testerkit-title"
                        )
                        ui.label(instrument_id).classes("text-sm text-muted font-mono")
                ui.button(
                    "Edit",
                    icon="edit",
                    on_click=lambda: ui.navigate.to(f"/assets/edit?select={quote(asset.id)}"),
                ).classes("testerkit-button").props("color=primary dense")

        with ui.card_section():
            with ui.grid(columns=3).classes("gap-6"):
                _info_field("File to edit", definition_file("assets", asset.id) or "")
                _info_field("Kind", kind_of_asset(asset))
                _info_field("Definition", asset_definition(asset))
                _info_field("Serial", asset.serial_number)
                _info_field("Location", asset.location or "")

    # Calibration card
    if isinstance(asset, InstrumentAsset) and (
        asset.cal_due or asset.cal_last or asset.cal_certificate or asset.cal_lab
    ):
        with ui.card().classes("w-full"):
            with ui.card_section():
                ui.label("Calibration").classes("text-lg font-semibold")
            with ui.card_section():
                with ui.grid(columns=3).classes("gap-6"):
                    _info_field("Due Date", str(asset.cal_due or ""))
                    _info_field("Last Calibration", str(asset.cal_last or ""))
                    _info_field("Certificate", asset.cal_certificate or "")
                    _info_field("Lab", asset.cal_lab or "")

    # Linked stations: the roles that use this copy's definition (a copy is matched to a role
    # by definition and serial, not by role name)
    linked_stations = []
    if isinstance(asset, InstrumentAsset):
        station_scan = scan_stations()
        definition_problem_lines(station_scan.problems, kind="station")
        linked_stations = stations_using_definition(asset.instrument, station_scan.items)
    if linked_stations:
        with ui.card().classes("w-full"):
            with ui.card_section():
                with ui.row().classes("items-center gap-2"):
                    ui.label("Linked Stations").classes("text-lg font-semibold")
                    ui.badge(str(len(linked_stations))).props("outline")
            with ui.card_section():
                for station in linked_stations:
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("dns").classes("text-muted")
                        ui.link(
                            f"{station.name} ({station.id})", f"/stations/{station.id}"
                        ).classes("text-accent hover:underline")
                        ui.label(f"Role: {station.role}").classes("text-xs text-muted")

    ui.link("← Back to Instruments", "/instruments").classes("text-accent hover:underline mt-4")


def _render_not_found():
    """Render instrument not found message."""
    with ui.card().classes("w-full p-6 text-center"):
        ui.label("Instrument not found.").classes("text-xl text-muted")
        ui.link("← Back to Instruments", "/instruments").classes("text-accent hover:underline")
