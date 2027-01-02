"""Fixture detail page."""

from urllib.parse import quote

from nicegui import ui

from testerkit.config_errors import ConfigError
from testerkit.store import scan_parts, scan_stations
from testerkit.ui.pages.versions import observed_or, versions_tab, versions_view
from testerkit.ui.shared.components import (
    config_error_card_for,
    data_table,
    definition_problem_lines,
    info_field,
    page_header,
    page_layout,
    setup_hash_sync_for_tabs,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import (
    definition_file,
    discover_parts,
    fixture_connections,
    get_compatible_stations_for_fixture,
    load_fixture_config,
)


@ui.page("/fixtures/{fixture_id}")
def fixture_detail_page(fixture_id: str):
    """Fixture detail page showing pin mappings and compatible stations."""
    error: ConfigError | None = None
    try:
        config = load_fixture_config(fixture_id)
    except ConfigError as exc:
        config, error = None, exc
    parts = {} if error else {p["id"]: p for p in discover_parts(scan_parts())}

    if config:
        create_layout(config.name or fixture_id)
    elif error:
        create_layout(fixture_id)
    else:
        create_layout("Fixture Not Found")

    with page_layout():
        if error:
            config_error_card_for(error, fixture_id)
            versions_view("fixture", fixture_id)
        elif config:
            _render_fixture_detail(fixture_id, config, parts)
        else:
            observed_or("fixture", fixture_id, "/fixtures", _render_not_found)


def _render_fixture_detail(fixture_id: str, config, parts: dict):
    """Render the fixture detail view."""
    # A fixture with sites has its connections under each site.
    connections = fixture_connections(config)

    def _buttons() -> None:
        ui.button(
            "Edit",
            icon="edit",
            on_click=lambda: ui.navigate.to(f"/fixtures/{quote(fixture_id)}/edit"),
        ).classes("testerkit-button").props("color=primary dense")
        ui.button(
            "Back",
            icon="arrow_back",
            on_click=lambda: ui.navigate.to("/fixtures"),
        ).classes("testerkit-button").props("flat")

    page_header(config.name or fixture_id, icon="hub", buttons=_buttons)

    # Fixture info card
    with ui.card().classes("w-full"):
        with ui.card_section():
            with ui.grid().classes("gap-6 grid-cols-2 sm:grid-cols-3"):
                info_field("Fixture ID", config.id or fixture_id)
                info_field("Parts", ", ".join(config.parts or []) or "any")
                info_field("Stations", ", ".join(config.stations or []) or "any")
                if config.sites:
                    info_field(
                        "Sites", ", ".join(s.name or str(i) for i, s in enumerate(config.sites))
                    )
                info_field("Connections", str(len(connections)))
                info_field("File to edit", definition_file("fixtures", fixture_id) or "")

            if config.description:
                with ui.column().classes("gap-1 mt-4"):
                    ui.label("Description").classes("text-xs text-muted")
                    ui.label(config.description).classes("text-text")

            # Part link
            for part_id in config.parts or []:
                part = parts.get(part_id)
                with ui.row().classes("items-center gap-2 mt-4"):
                    ui.icon("memory").classes("text-muted")
                    ui.label("Part:").classes("text-muted")
                    if part:
                        ui.link(
                            part.get("name", part_id),
                            f"/parts/{part_id}",
                        ).classes("text-accent hover:underline font-semibold")
                    else:
                        ui.label(part_id).classes("font-mono")

    # Tabbed content
    with ui.tabs().classes("w-full") as tabs:
        mappings_tab = ui.tab("Pin Mappings", icon="cable")
        stations_tab = ui.tab("Compatible Stations", icon="dns")
        diagram_tab = ui.tab("Diagram", icon="account_tree")
        ui.tab("Versions", icon="difference")

    setup_hash_sync_for_tabs(tabs, ["Pin Mappings", "Compatible Stations", "Diagram", "Versions"])

    with ui.tab_panels(tabs, value=mappings_tab).classes("w-full"):
        with ui.tab_panel(mappings_tab):
            _render_mappings_tab(connections)

        with ui.tab_panel(stations_tab):
            _render_stations_tab(fixture_id, connections)

        with ui.tab_panel(diagram_tab):
            _render_diagram_tab(config, connections)

        with ui.tab_panel("Versions"):
            versions_tab(tabs, "fixture", fixture_id)

    # Actions
    with ui.row().classes("mt-6 gap-2"):
        ui.link("← Back to Fixtures", "/fixtures").classes(
            "text-accent hover:underline self-center"
        )


def _render_mappings_tab(connections: dict):
    """Render the pin mappings table."""
    if not connections:
        ui.label("No pin mappings defined.").classes("text-muted italic")
        return

    columns = [
        {"name": "connection", "label": "Connection", "field": "connection", "align": "left"},
        {"name": "uut_pin", "label": "UUT Pin", "field": "uut_pin", "align": "left"},
        {"name": "net", "label": "Net", "field": "net", "align": "left"},
        {
            "name": "instrument",
            "label": "Instrument",
            "field": "instrument",
            "align": "left",
        },
        {
            "name": "channel",
            "label": "Channel",
            "field": "channel",
            "align": "left",
        },
        {
            "name": "description",
            "label": "Description",
            "field": "description",
            "align": "left",
        },
    ]
    named = [(*key.rpartition("/")[::2], fc) for key, fc in connections.items()]
    rows = [
        {
            "key": f"{site}/{name}",
            "site": site,
            "connection": name,
            "uut_pin": fc.uut_pin or "",
            "net": fc.net or "",
            "instrument": fc.instrument_role,
            "channel": fc.instrument_channel or "",
            "description": fc.description or "",
        }
        for site, name, fc in named
    ]
    if any(site for site, _, _ in named):
        columns.insert(0, {"name": "site", "label": "Site", "field": "site", "align": "left"})
    data_table(columns=columns, rows=rows, row_key="key")


def _render_stations_tab(fixture_id: str, connections: dict):
    """Render compatible stations."""
    # Get required instruments
    required_instruments = sorted(
        {c.instrument_role for c in connections.values() if c.instrument_role}
    )

    if required_instruments:
        with ui.row().classes("items-center gap-2 mb-4"):
            ui.label("Required instruments:").classes("text-sm text-muted")
            for inst in required_instruments:
                ui.badge(inst).props("outline")

    station_scan = scan_stations()
    definition_problem_lines(station_scan.problems, kind="station")
    compatible = get_compatible_stations_for_fixture(fixture_id, station_scan.items)

    if compatible:
        with ui.row().classes("items-center gap-2 mb-4"):
            ui.icon("check_circle", color="positive")
            ui.label(f"{len(compatible)} compatible station(s)").classes("text-pass font-semibold")

        with ui.row().classes("gap-4 flex-wrap"):
            for station in compatible:
                _station_card(station, required_instruments)
    else:
        with ui.card().classes("w-full p-6 text-center bg-warn-soft"):
            ui.icon("warning", color="warning").classes("text-2xl")
            ui.label("No compatible stations found").classes("text-warn font-semibold mt-2")
            ui.label(
                "Add these roles to a station file in stations/, "
                "or add stations/<id>.yaml with them."
            ).classes("text-warn text-sm mt-1")


def _station_card(station, required_instruments: list[str]):
    """Render a compatible station card."""
    station_instruments = set(station.instruments.keys()) if station.instruments else set()

    with ui.card().classes("w-72"):
        with ui.card_section():
            with ui.row().classes("items-center gap-2"):
                ui.icon("dns").classes("text-muted")
                ui.label(station.name or station.id).classes("font-semibold")

        with ui.card_section():
            ui.label(station.location or "").classes("text-sm text-muted")

            # Show which instruments are present
            ui.label("Instruments").classes("text-xs text-muted mt-3")
            with ui.column().classes("gap-1 mt-1"):
                for inst in required_instruments:
                    present = inst in station_instruments
                    with ui.row().classes("items-center gap-2"):
                        ui.icon(
                            "check_circle" if present else "cancel",
                            size="xs",
                            color="positive" if present else "negative",
                        )
                        ui.label(inst).classes("text-sm font-mono")

        with ui.card_actions():
            ui.button(
                "View Station",
                icon="visibility",
                on_click=lambda _, s=station: ui.navigate.to(f"/stations/{s.id}"),
            ).classes("testerkit-button").props("flat dense")


def _render_diagram_tab(fixture, connections: dict):
    """Render a Mermaid diagram of the fixture connections."""
    # Group connections by instrument
    by_instrument: dict[str, list] = {}
    for name, fc in connections.items():
        inst = fc.instrument_role or "unknown"
        if inst not in by_instrument:
            by_instrument[inst] = []
        by_instrument[inst].append((name, fc))

    part_family = ", ".join(fixture.parts or []) or "UUT"

    # Build Mermaid diagram
    lines = [
        "%%{init: {'flowchart': {'curve': 'stepBefore'}}}%%",
        "flowchart LR",
        f"    subgraph Part[{part_family}]",
    ]

    # Add UUT pins
    pin_ids = []
    for name, fc in connections.items():
        uut_pin = fc.uut_pin or name
        pin_id = f"pin_{name.replace('-', '_').replace('/', '_')}"
        pin_ids.append((pin_id, name, fc))
        lines.append(f"        {pin_id}[{uut_pin}]")
    lines.append("    end")

    # Add fixture subgraph
    lines.append("    subgraph Fixture")
    fixture_ids = []
    for pin_id, name, fc in pin_ids:
        fix_id = f"fix_{name.replace('-', '_').replace('/', '_')}"
        inst = fc.instrument_role or "?"
        channel = fc.instrument_channel or ""
        channel_str = f".{channel}" if channel else ""
        fixture_ids.append((fix_id, pin_id, inst))
        lines.append(f"        {fix_id}[{name} → {inst}{channel_str}]")
    lines.append("    end")

    # Add instruments subgraph
    instruments = sorted(by_instrument.keys())
    lines.append("    subgraph Station[Instruments]")
    for inst in instruments:
        inst_id = f"inst_{inst.replace('-', '_')}"
        lines.append(f"        {inst_id}[{inst}]")
    lines.append("    end")

    # Add connections
    for fix_id, pin_id, inst in fixture_ids:
        lines.append(f"    {pin_id} --- {fix_id}")
        inst_id = f"inst_{inst.replace('-', '_')}"
        lines.append(f"    {fix_id} --- {inst_id}")

    mermaid_code = "\n".join(lines)

    with ui.card().classes("w-full p-4"):
        ui.mermaid(mermaid_code).classes("w-full testerkit-diagram")


def _render_not_found():
    """Render fixture not found message."""
    with ui.card().classes("w-full p-6 text-center"):
        ui.label("Fixture not found.").classes("text-xl text-muted")
        ui.link("← Back to Fixtures", "/fixtures").classes("text-accent hover:underline")
