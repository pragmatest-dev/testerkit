"""Part detail page."""

from urllib.parse import quote

from nicegui import ui

from testerkit.store import scan_parts, scan_stations
from testerkit.ui.pages.versions import observed_or, versions_tab, versions_view
from testerkit.ui.shared.components import (
    config_error_card,
    data_table,
    definition_problem_lines,
    info_field,
    page_header,
    page_layout,
    render_capability_detail,
    render_match_findings,
    setup_hash_sync_for_tabs,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import (
    definition_file,
    discover_parts,
    get_compatible_stations_for_part,
    get_required_capabilities,
    load_part_model,
)


@ui.page("/parts/{part_id}")
def part_detail_page(part_id: str):
    """Part detail page with tabbed interface."""
    scan = scan_parts()
    part = next((p for p in discover_parts(scan) if p["id"] == part_id), None)
    broken = [problem for problem in scan.problems if problem.id == part_id]

    if part:
        create_layout(part["name"])
    elif broken:
        create_layout(part_id)
    else:
        create_layout("Part Not Found")

    with page_layout():
        if part:
            _render_part_detail(part_id, part)
        elif broken:
            config_error_card(broken)
            versions_view("part", part_id)
        else:
            observed_or("part", part_id, "/parts", _render_not_found)


def _render_part_detail(part_id: str, part: dict):
    """Render the part detail view."""

    def _buttons() -> None:
        ui.button(
            "Edit",
            icon="edit",
            on_click=lambda: ui.navigate.to(f"/parts/{quote(part_id)}/edit"),
        ).classes("testerkit-button").props("color=primary dense")
        ui.button(
            "Back",
            icon="arrow_back",
            on_click=lambda: ui.navigate.to("/parts"),
        ).classes("testerkit-button").props("flat")

    revision = part.get("revision")
    page_header(
        "Part Information",
        icon="inventory_2",
        badge=f"Rev {revision}" if revision else None,
        buttons=_buttons,
    )

    # Part info card
    with ui.card().classes("w-full"):
        with ui.card_section():
            with ui.grid(columns=2).classes("gap-6"):
                info_field("Part ID", part["id"])
                info_field("Name", part["name"])
                info_field("File to edit", definition_file("parts", part_id) or "")
                with ui.column().classes("gap-1 col-span-2"):
                    ui.label("Description").classes("text-xs text-muted")
                    ui.label(part.get("description", "")).classes("font-semibold")

    # Tabbed content
    characteristics = part.get("characteristics", {}) or {}
    pins = part.get("pins", []) or []

    with ui.tabs().classes("w-full") as tabs:
        pins_tab = ui.tab("Pins", icon="memory")
        char_tab = ui.tab("Characteristics", icon="tune")
        stations_tab = ui.tab("Stations", icon="memory")
        ui.tab("Versions", icon="difference")

    setup_hash_sync_for_tabs(tabs, ["Pins", "Characteristics", "Stations", "Versions"])

    with ui.tab_panels(tabs, value=pins_tab).classes("w-full"):
        with ui.tab_panel(pins_tab):
            _render_pins_tab(pins)

        with ui.tab_panel(char_tab):
            _render_characteristics_tab(characteristics)

        with ui.tab_panel(stations_tab):
            _render_stations_tab(part_id)

        with ui.tab_panel("Versions"):
            versions_tab(tabs, "part", part_id)

    ui.link("← Back to Parts", "/parts").classes("text-accent hover:underline mt-4")


def _render_pins_tab(pins: list):
    """Render the pins tab."""
    if pins:
        columns = [
            {"name": "name", "label": "Pin", "field": "name", "align": "left"},
            {"name": "designator", "label": "Designator", "field": "designator"},
            {"name": "type", "label": "Type", "field": "type"},
            {"name": "net", "label": "Net", "field": "net"},
            {"name": "description", "label": "Description", "field": "description"},
        ]
        rows = [
            {
                "name": pin.get("name", ""),
                "designator": pin.get("designator", ""),
                "type": pin.get("type", ""),
                "net": pin.get("net", ""),
                "description": pin.get("description", ""),
            }
            for pin in pins
        ]
        data_table(columns=columns, rows=rows, row_key="name")
    else:
        ui.label("No pins defined.").classes("text-muted italic")


def _render_characteristics_tab(characteristics: dict):
    """Render the characteristics tab."""
    if characteristics:
        with ui.card().classes("w-full"):
            for name, char in characteristics.items():
                with ui.expansion(
                    f"{name}  —  {char.get('function', '')} ({char.get('direction', '')})",
                    icon="tune",
                ).classes("w-full"):
                    with ui.column().classes("gap-1 p-2"):
                        with ui.row().classes("gap-4"):
                            with ui.column().classes("gap-0"):
                                ui.label("Units").classes("text-xs text-muted")
                                ui.label(char.get("unit", "—")).classes("font-mono")
                            with ui.column().classes("gap-0"):
                                ui.label("SpecBands").classes("text-xs text-muted")
                                ui.label(str(len(char.get("specs", [])))).classes("font-mono")
                        render_capability_detail(char)
    else:
        ui.label("No characteristics defined.").classes("text-muted italic")


def _render_stations_tab(part_id: str):
    """Render the stations tab with required capabilities and compatible stations."""
    part_model = load_part_model(part_id)
    if not part_model:
        ui.label("Part details unavailable.").classes("text-muted italic")
        return

    required_caps = get_required_capabilities(part_model)
    if required_caps:
        with ui.card().classes("w-full mb-4"):
            with ui.card_section():
                ui.label("Required Instrument Capabilities").classes("font-semibold")
                ui.label("Instruments needed to test this part").classes("text-xs text-muted")
            with ui.card_section():
                columns = [
                    {
                        "name": "char",
                        "label": "Characteristic",
                        "field": "char",
                        "align": "left",
                    },
                    {"name": "function", "label": "Function", "field": "function"},
                    {"name": "direction", "label": "Inst. Direction", "field": "direction"},
                    {"name": "signals", "label": "Signals", "field": "signals"},
                ]
                rows = [
                    {
                        "char": cap["characteristic"],
                        "function": cap["function"],
                        "direction": cap["direction"],
                        "signals": cap.get("signals", ""),
                    }
                    for cap in required_caps
                ]
                data_table(columns=columns, rows=rows, row_key="char")

    station_scan = scan_stations()
    definition_problem_lines(station_scan.problems, kind="station")
    compatible_stations = get_compatible_stations_for_part(part_id, station_scan.items)
    with ui.row().classes("items-center gap-2 mt-4 mb-2"):
        ui.icon("memory").classes("text-muted")
        ui.label("Compatible Stations").classes("font-semibold text-text")
        ui.badge(f"{len(compatible_stations)} found").props("outline")

    if compatible_stations:
        with ui.row().classes("gap-4 flex-wrap mb-4"):
            for station in compatible_stations:
                with ui.card().classes("w-64"):
                    with ui.card_section():
                        ui.label(station["name"]).classes("font-semibold")
                        ui.label(station.get("location", "")).classes("text-xs text-muted")
                        render_match_findings(
                            station["notes"], station["problems"], station["unchecked"]
                        )
                    with ui.card_actions():

                        def go_to_station(_, s=station):
                            ui.navigate.to(f"/stations/{s['id']}")

                        ui.button(
                            "View",
                            icon="visibility",
                            on_click=go_to_station,
                        ).classes("testerkit-button").props("flat dense")
    else:
        ui.label("No compatible stations found.").classes("text-muted italic mb-4")


def _render_not_found():
    """Render part not found message."""
    with ui.card().classes("w-full p-6 text-center"):
        ui.label("Part not found.").classes("text-xl text-muted")
        ui.link("← Back to Parts", "/parts").classes("text-accent hover:underline")
