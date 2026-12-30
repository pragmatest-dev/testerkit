"""Station detail page."""

from urllib.parse import quote

from nicegui import ui

from testerkit.config_errors import ConfigError
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from testerkit.execution.phase_policy import phase_label
from testerkit.ui.pages.versions import observed_or, versions_tab, versions_view
from testerkit.ui.shared.components import (
    config_error_card_for,
    data_table,
    format_datetime,
    info_field,
    page_header,
    page_layout,
    setup_hash_sync_for_tabs,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import (
    definition_file,
    get_station_capabilities,
    load_station_config,
    resolve_station_instrument_records,
    usage_stats_by,
)


@ui.page("/stations/{station_id}")
def station_detail_page(station_id: str):
    """Station detail page with tabbed interface."""
    error: ConfigError | None = None
    try:
        config = load_station_config(station_id)
    except ConfigError as exc:
        config, error = None, exc

    if config:
        create_layout(config.name or station_id)
    elif error:
        create_layout(station_id)
    else:
        create_layout("Station Not Found")

    with page_layout():
        if error:
            config_error_card_for(error, station_id)
            versions_view("station", station_id)
        elif config:
            _render_station_detail(station_id, config)
        else:
            observed_or("station", station_id, "/stations", _render_not_found)


def _render_station_detail(station_id: str, config):
    """Render the station detail view."""
    instruments = config.instruments or {}

    def _buttons() -> None:
        ui.button(
            "Edit",
            icon="edit",
            on_click=lambda: ui.navigate.to(f"/stations/{quote(station_id)}/edit"),
        ).classes("testerkit-button").props("color=primary dense")
        ui.button(
            "Back",
            icon="arrow_back",
            on_click=lambda: ui.navigate.to("/stations"),
        ).classes("testerkit-button").props("flat")

    page_header(
        "Station Information",
        icon="settings_input_hdmi",
        beside=lambda: _render_last_run(station_id),
        buttons=_buttons,
    )

    # Station info card
    with ui.card().classes("w-full"):
        with ui.card_section():
            with ui.grid(columns=3).classes("gap-6"):
                info_field("Station ID", config.id or "")
                info_field("Name", config.name or "")
                info_field("Location", config.location or "")
                info_field("Base", config.base or "")
                info_field("File to edit", definition_file("stations", station_id) or "")
                with ui.column().classes("gap-1 col-span-3"):
                    ui.label("Description").classes("text-xs text-muted")
                    ui.label(config.description or "").classes("font-semibold")

    # Tabbed content
    with ui.tabs().classes("w-full") as tabs:
        instruments_tab = ui.tab("Instruments", icon="cable")
        capabilities_tab = ui.tab("Capabilities", icon="list_alt")
        runs_tab = ui.tab("Recent Runs", icon="history")
        ui.tab("Versions", icon="difference")

    setup_hash_sync_for_tabs(tabs, ["Instruments", "Capabilities", "Recent Runs", "Versions"])

    with ui.tab_panels(tabs, value=instruments_tab).classes("w-full"):
        with ui.tab_panel(instruments_tab):
            _render_instruments_tab(station_id, instruments)

        with ui.tab_panel(capabilities_tab):
            _render_capabilities_tab(station_id, config)

        with ui.tab_panel(runs_tab):
            _render_runs_tab(station_id)

        with ui.tab_panel("Versions"):
            versions_tab(tabs, "station", station_id)

    # Actions
    with ui.row().classes("mt-6 gap-2"):
        ui.button(
            "Start Test",
            icon="play_arrow",
            on_click=lambda: ui.navigate.to(f"/launch?station={station_id}"),
        ).classes("testerkit-button").props("color=primary")
        ui.link("← Back to Stations", "/stations").classes(
            "text-accent hover:underline self-center"
        )


def _render_last_run(station_id: str):
    """The last run recorded for this station, from the Query API."""
    last_run = usage_stats_by("station_definition").get(station_id, {}).get("last_run")
    if last_run:
        with ui.badge(color=None).props("outline").classes("text-muted"):
            ui.html(f"Last run {format_datetime(last_run)}", sanitize=False)
    else:
        ui.badge("No runs from this station yet", color=None).props("outline").classes("text-muted")


def _render_instruments_tab(station_id: str, instruments: dict):
    """Render the instruments tab as a table — one row per instrument."""
    if not instruments:
        ui.label("No instruments configured.").classes("text-muted italic")
        return

    records = resolve_station_instrument_records(station_id)

    columns = [
        {"name": "name", "label": "Name", "field": "name", "align": "left", "sortable": True},
        {"name": "driver", "label": "Driver", "field": "driver", "align": "left"},
        {"name": "definition", "label": "Definition", "field": "definition", "align": "left"},
        {
            "name": "resource_name",
            "label": "Resource name",
            "field": "resource_name",
            "align": "left",
        },
        {
            "name": "pinned_serial",
            "label": "Pinned serial number",
            "field": "pinned_serial",
            "align": "left",
        },
        {
            "name": "identity",
            "label": "Manufacturer / Model",
            "field": "identity",
            "align": "left",
        },
        {"name": "serial", "label": "Serial", "field": "serial", "align": "left"},
        {
            "name": "cal_due",
            "label": "Cal Due",
            "field": "cal_due",
            "align": "left",
            "sortable": True,
        },
        {"name": "status", "label": "Status", "field": "status", "align": "center"},
    ]
    rows = []
    for name, inst in instruments.items():
        record = records.get(name)
        info = record.info if record else None
        cal = record.calibration if record else None

        identity = ""
        serial = ""
        if info:
            mfr = info.manufacturer or ""
            model = info.model or ""
            identity = f"{mfr} {model}".strip()
            serial = str(info.serial or "")

        cal_due = ""
        if cal and cal.due:
            cal_due = cal.due.isoformat() if hasattr(cal.due, "isoformat") else str(cal.due)

        rows.append(
            {
                "name": name,
                "driver": inst.driver or "",
                "definition": inst.definition or "",
                "resource_name": inst.resource_name or "",
                "pinned_serial": inst.serial_number or "",
                "identity": identity,
                "serial": serial,
                "cal_due": cal_due,
                "status": "Mocked" if inst.mock else "Ready",
            }
        )
    data_table(
        columns=columns,
        rows=rows,
        row_key="name",
    )


def _render_capabilities_tab(station_id: str, config):
    """Render the capabilities tab — what this station's instruments can do.

    `station_id` is unused today; kept on the signature for symmetry with
    the sibling renderers and so a future "compatible parts/tests"
    panel can be added without a churn-y signature change.
    """
    _ = station_id
    # Station capabilities summary
    station_caps = get_station_capabilities(config)
    if station_caps:
        with ui.card().classes("w-full mb-4"):
            with ui.card_section():
                ui.label("Station Capabilities").classes("font-semibold")
                ui.label("What this station's instruments can measure/source").classes(
                    "text-xs text-muted"
                )
            with ui.card_section():
                columns = [
                    {"name": "role", "label": "Role", "field": "role", "align": "left"},
                    {"name": "capability", "label": "Capability", "field": "capability"},
                    {"name": "function", "label": "Function", "field": "function"},
                    {"name": "direction", "label": "Direction", "field": "direction"},
                ]
                rows = [
                    {
                        "role": cap.role,
                        "capability": cap.name,
                        "function": cap.function,
                        "direction": cap.direction,
                    }
                    for cap in station_caps
                ]
                data_table(columns=columns, rows=rows, row_key="capability")


def _render_runs_tab(station_id: str):
    """Render the recent runs tab."""
    backend = ParquetBackend(data_dir=resolve_data_dir())
    all_runs = backend.list_runs(limit=100)
    station_runs = [r for r in all_runs if r.station_definition == station_id]

    if station_runs:
        columns = [
            {"name": "uut", "label": "UUT", "field": "uut", "align": "left"},
            {"name": "outcome", "label": "Outcome", "field": "outcome", "align": "center"},
            {
                "name": "phase",
                "label": "Phase",
                "field": "phase",
                "align": "left",
                "style": "white-space: normal; min-width: 7rem",  # a rehearsal wraps on a phone
            },
            {"name": "project", "label": "Project", "field": "project", "align": "left"},
            {"name": "started", "label": "Started", "field": "started", "align": "left"},
        ]
        rows = [
            {
                "full_run_id": r.test_run_id or "",
                "uut": r.uut_serial_number or "",
                "project": r.project_name or "",
                "started": format_datetime(r.started_at),
                "phase": phase_label(r.test_phase, r.run_rehearsal),
                "outcome": r.outcome or "",
            }
            for r in station_runs[:20]
        ]
        data_table(
            columns=columns,
            rows=rows,
            row_key="full_run_id",
            on_row_click=lambda r: ui.navigate.to(f"/results/{r['full_run_id']}"),
            time_columns=["started"],
        )
    else:
        ui.label("No runs found on this station.").classes("text-muted italic")


def _render_not_found():
    """Render station not found message."""
    with ui.card().classes("w-full p-6 text-center"):
        ui.label("Station not found.").classes("text-xl text-muted")
        ui.link("← Back to Stations", "/stations").classes("text-accent hover:underline")
