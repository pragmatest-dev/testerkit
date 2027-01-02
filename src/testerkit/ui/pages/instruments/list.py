"""Instrument library list page — Catalog + Inventory as tabs.

The Inventory tab uses the merged-with-badge pattern (Configured /
In use / Observed) — same shape as ``/stations``, ``/parts``,
and ``/fixtures``. The Catalog tab lists instrument *types* (templates,
not physical things); the observed side doesn't fit cleanly there and
is intentionally not surfaced.
"""

from typing import Any
from urllib.parse import quote

from nicegui import ui

from testerkit.api.runner import served_project_root
from testerkit.models.asset import Asset
from testerkit.models.catalog import InstrumentDefinition
from testerkit.models.config_problem import DefinitionScan
from testerkit.store import scan_assets, scan_catalog_entries
from testerkit.ui.editor import session
from testerkit.ui.pages.instruments.editor import new_instrument
from testerkit.ui.shared.components import (
    HeaderProblems,
    data_table,
    definition_problem_lines,
    format_datetime,
    page_header,
    page_layout,
    problem_table_rows,
    problems_filter_active,
    problems_filter_state,
    problems_toggle_url,
    push_url_state,
    status_cell_slot,
    with_problem_columns,
    with_row_keys,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.live_files import follow_files
from testerkit.ui.shared.services import (
    asset_definition_problems,
    instrument_assets_with_provenance,
)

# Filter chip vocabulary — keep in lockstep with InstrumentAssetRow.provenance.
# The Runs column already conveys "has activity", so the chip stays
# binary: Configured (YAML exists) vs Observed (orphan).
_FILTER_OPTIONS = ["All", "Configured", "Observed"]
_FILTER_TO_PROVENANCE = {
    "Configured": "configured",
    "Observed": "observed_only",
}


@ui.page("/instruments")
def instruments_page(filter: str = "All", status: str = ""):
    """Instruments listing — Catalog (types) + Inventory (assets) tabs."""
    create_layout("Instruments")
    follow_files(page_layout(), _draw, filter=filter, status=status)


def _draw(filter: str = "All", status: str = "") -> None:
    """Read the files and draw the list; again when a file changed."""

    active_filter = filter if filter in _FILTER_OPTIONS else "All"
    problems_only = problems_filter_active(status)
    catalog_scan = scan_catalog_entries()
    asset_scan = scan_assets(skip_broken_definitions=True)

    page_header(
        "Instruments",
        icon="precision_manufacturing",
        actions=[("New", "add", _new_instrument)],
        problems=HeaderProblems(
            total=len(catalog_scan.problems) + len(asset_scan.problems),
            active=problems_only,
            on_click=lambda: ui.navigate.to(
                problems_toggle_url(
                    "/instruments", problems_only=problems_only, filter=active_filter
                )
            ),
        ),
    )

    with ui.tabs().classes("w-full") as tabs:
        catalog_tab = ui.tab("Catalog", icon="menu_book")
        inventory_tab = ui.tab("Inventory", icon="inventory_2")
    with ui.tab_panels(tabs, value=catalog_tab).classes("w-full"):
        with ui.tab_panel(catalog_tab):
            _render_catalog_tab(catalog_scan, problems_only)
        with ui.tab_panel(inventory_tab):
            _render_inventory_tab(active_filter, asset_scan, problems_only)


def _new_instrument() -> None:
    new_instrument(session.workspace(served_project_root()), served_project_root())


def _render_catalog_tab(scan: DefinitionScan[InstrumentDefinition], problems_only: bool):
    """Catalog = instrument type definitions (capabilities + SCPI + simulation).

    Templates, not physical things — the merged-with-badge pattern
    doesn't fit here, so the Catalog tab keeps its original shape.
    """
    instrument_types: list[InstrumentDefinition] = list(scan.items)
    if not instrument_types and not scan.problems:
        with ui.card().classes("w-full p-6 text-center"):
            ui.icon("precision_manufacturing").classes("text-4xl text-line-strong")
            ui.label("No instrument types defined.").classes("text-muted mt-2")
            ui.label(
                "Run `testerkit instrument new --from generic_dmm`, or add instruments/<id>.yaml."
            ).classes("text-sm text-muted")
        return

    columns = [
        {"name": "id", "label": "ID", "field": "id", "align": "left", "sortable": True},
        {"name": "type", "label": "Type", "field": "type", "align": "left", "sortable": True},
        {"name": "name", "label": "Name", "field": "name", "align": "left", "sortable": True},
        {"name": "description", "label": "Description", "field": "description", "align": "left"},
        {
            "name": "capabilities",
            "label": "Capabilities",
            "field": "capabilities",
            "align": "right",
        },
    ]
    columns = with_problem_columns(columns, status_field="status", has_problems=bool(scan.problems))
    rows = problem_table_rows(scan.problems, columns, status_field="status", id_field="id")
    if problems_only:
        instrument_types = []
    for entry in instrument_types:
        cap_names = sorted(
            {f"{cap.function.value}_{cap.direction.value}" for cap in entry.capabilities}
        )
        rows.append(
            {
                "id": entry.id,
                "type": entry.type,
                "name": entry.name or "",
                "description": entry.description or "",
                "capabilities": len(cap_names),
                "status": "ok",
            }
        )
    table = data_table(
        columns=columns,
        rows=with_row_keys(rows, "id"),
        row_key="row_key",
        on_row_click=lambda r: ui.navigate.to(f"/instruments/{quote(str(r['id']))}"),
    )
    table.props('data-testid="instruments-catalog-table"')
    status_cell_slot(table, "status")


def _render_inventory_tab(active_filter: str, scan: DefinitionScan[Asset], problems_only: bool):
    """Inventory = physical asset files joined with observed-from-runs.

    Each row carries a status chip (Configured / In use / Observed)
    derived by joining the asset YAMLs against distinct instrument ids
    seen in ``instruments_materialized`` across run history.
    """
    rows_data = instrument_assets_with_provenance(scan)
    shown: set[str] = set()
    for kind, problems in asset_definition_problems(scan.items).items():
        definition_problem_lines([p for p in problems if p.file not in shown], kind=kind)
        shown.update(p.file for p in problems)

    with ui.row().classes("w-full justify-end"):
        ui.button("Edit", icon="edit", on_click=lambda: ui.navigate.to("/assets/edit")).classes(
            "testerkit-button"
        ).props("color=primary dense")
    if not rows_data and not scan.problems:
        with ui.card().classes("w-full bg-accent-soft border-line"):
            with ui.card_section():
                with ui.row().classes("items-start gap-3"):
                    ui.icon("info", color="primary").classes("mt-1")
                    with ui.column().classes("gap-1"):
                        ui.label("No instrument assets configured or observed.").classes(
                            "font-semibold text-text"
                        )
                        ui.label(
                            "Add one as assets/<name>.yaml (instrument: <definition>, "
                            "serial_number: ...), or run `testerkit station setup`."
                        ).classes("text-sm text-text")
        return

    columns = [
        {
            "name": "provenance",
            "label": "Status",
            "field": "provenance",
            "align": "left",
            "sortable": True,
        },
        {"name": "id", "label": "ID", "field": "id", "align": "left", "sortable": True},
        {"name": "definition", "label": "Definition", "field": "definition", "align": "left"},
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
        {"name": "cal_lab", "label": "Cal Lab", "field": "cal_lab", "align": "left"},
        {"name": "runs", "label": "Runs", "field": "runs", "align": "right", "sortable": True},
        {
            "name": "last_run",
            "label": "Last Run",
            "field": "last_run",
            "align": "left",
            "sortable": True,
        },
    ]

    columns = with_problem_columns(
        columns, status_field="provenance", has_problems=bool(scan.problems)
    )
    problem_rows = problem_table_rows(scan.problems, columns, status_field="provenance")

    def _to_table_row(r) -> dict:
        return {
            "id": r.id,
            "definition": r.definition,
            "identity": r.identity,
            "serial": r.serial,
            "cal_due": r.cal_due,
            "cal_lab": r.cal_lab,
            "runs": r.runs,
            "last_run": format_datetime(r.last_run) if r.last_run else "—",
            "provenance": r.provenance,
        }

    all_rows = with_row_keys([_to_table_row(r) for r in rows_data], "id")

    def _filtered(selected: str) -> list[dict]:
        if problems_only:
            return problem_rows
        if selected == "All":
            return problem_rows + all_rows
        wanted = _FILTER_TO_PROVENANCE.get(selected)
        return [row for row in all_rows if row["provenance"] == wanted]

    filter_buttons: dict[str, Any] = {}

    def _apply_filter(selected: str) -> None:
        for opt, btn in filter_buttons.items():
            if opt == selected:
                btn.props(remove="outline")
                btn.props("unelevated color=primary")
            else:
                btn.props(remove="unelevated")
                btn.props("outline color=primary")
        table.rows = _filtered(selected)
        table.update()
        push_url_state(
            "/instruments", {"filter": selected, "status": problems_filter_state(problems_only)}
        )

    with ui.card().classes("w-full").props('data-testid="instruments-filters"'):
        with ui.row().classes("items-center gap-2"):
            ui.label("Show").classes("text-sm font-medium text-muted mr-2")
            for opt in _FILTER_OPTIONS:
                btn = (
                    ui.button(opt, on_click=lambda _e, o=opt: _apply_filter(o))
                    .classes("testerkit-button")
                    .props("dense no-caps")
                )
                if opt == active_filter:
                    btn.props("unelevated color=primary")
                else:
                    btn.props("outline color=primary")
                filter_buttons[opt] = btn

    table = data_table(
        columns=columns,
        rows=_filtered(active_filter),
        row_key="row_key",
        on_row_click=lambda r: (
            ui.navigate.to(f"/instruments/{r['id']}")
            if r.get("provenance") != "observed_only"
            else None
        ),
        time_columns=["last_run"],
    )
    table.props('data-testid="instruments-inventory-table"')

    status_cell_slot(table, "provenance")
