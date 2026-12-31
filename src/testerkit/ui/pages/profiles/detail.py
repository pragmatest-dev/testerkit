"""Profile detail page — view one profile's summary and YAML."""

from functools import partial
from urllib.parse import quote

from nicegui import ui

from testerkit.api.config_lists import profile_detail
from testerkit.api.responses import ProfileStepView
from testerkit.config_errors import ConfigError
from testerkit.models.project import ProfileConfig
from testerkit.store import authoring_dump, scan_profiles
from testerkit.ui.pages.versions import observed_or, versions_tab, versions_view
from testerkit.ui.shared.components import (
    config_error_card,
    config_error_card_for,
    data_table,
    page_layout,
    setup_hash_sync_for_tabs,
)
from testerkit.ui.shared.layout import create_layout


@ui.page("/profiles/{name}")
def profile_detail_page(name: str):
    """One profile — header card + its YAML. Read-only — edits land via the
    file system (no in-browser editor yet)."""
    create_layout(f"Profile · {name}")

    scan = scan_profiles()
    profile = next((entry.config for entry in scan.items if entry.id == name), None)
    broken = [problem for problem in scan.problems if problem.id == name]

    with page_layout():
        if broken:
            config_error_card(broken)
            ui.link("← Back to Profiles", "/profiles").classes("text-accent hover:underline")
            versions_view("profile", name)
            return
        if profile is None:
            observed_or("profile", name, "/profiles", partial(_render_not_found, name))
            return

        # Header row
        with ui.row().classes("items-center justify-between w-full"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("layers").classes("text-muted")
                ui.label(name).classes("testerkit-title")
            with ui.row().classes("gap-2"):
                if profile.sequence:  # one without a sequence has no editor
                    ui.button(
                        "Edit",
                        icon="edit",
                        on_click=lambda: ui.navigate.to(f"/profiles/{quote(name)}/edit"),
                    ).classes("testerkit-button").props("flat")
                ui.button(
                    "Launch Test",
                    icon="play_arrow",
                    on_click=lambda: ui.navigate.to(f"/launch?test_profile={name}"),
                ).classes("testerkit-button").props("color=primary")

        with ui.tabs().classes("w-full") as tabs:
            overview = ui.tab("Overview", icon="layers")
            ui.tab("Versions", icon="difference")
        setup_hash_sync_for_tabs(tabs, ["Overview", "Versions"])

        with ui.tab_panels(tabs, value=overview).classes("w-full"):
            with ui.tab_panel("Versions"):
                versions_tab(tabs, "profile", name)
            with ui.tab_panel(overview):
                _render_overview(name, profile)

        with ui.row().classes("mt-2"):
            ui.link("← Back to Profiles", "/profiles").classes("text-accent hover:underline")


def _render_overview(name: str, profile: ProfileConfig) -> None:
    # Summary card — phase, sequence, stations, fixture, steps
    with ui.card().classes("w-full"):
        with ui.card_section():
            ui.label("Summary").classes("font-semibold")
        with ui.card_section(), ui.row().classes("gap-6 flex-wrap"):
            _meta_field("Phase", profile.test_phase or "—")
            _meta_field("Sequence", profile.sequence or "—")
            _meta_field("Stations", ", ".join(profile.stations or []) or "—")
            _meta_field("Fixture", profile.fixture or "—")
            _meta_field("Steps", str(len(profile.steps)))

    try:
        detail = profile_detail(name)
    except ConfigError as exc:
        config_error_card_for(exc, name)
        ui.link("← Back to Profiles", "/profiles").classes("text-accent hover:underline")
        return
    if detail is not None and detail.steps:
        with ui.card().classes("w-full"):
            with ui.card_section():
                ui.label("Steps").classes("font-semibold")
                ui.label(
                    "The profile's sequence, as this profile leaves it. "
                    "Each limit names the layer it comes from."
                ).classes("text-xs text-muted")
            data_table(
                [
                    {"name": "path", "label": "Step", "field": "path", "align": "left"},
                    {"name": "target", "label": "Runs", "field": "target", "align": "left"},
                    {
                        "name": "description",
                        "label": "Description",
                        "field": "description",
                        "align": "left",
                    },
                    {"name": "limits", "label": "Limits", "field": "limits", "align": "left"},
                    {"name": "marks", "label": "Marks", "field": "marks", "align": "left"},
                    {"name": "state", "label": "State", "field": "state", "align": "left"},
                ],
                [
                    {
                        "path": step.path,
                        "target": step.target,
                        "description": step.description or "",
                        "limits": ", ".join(
                            f"{x.name} ({_layer_words(x.origin)})"
                            + (f": {x.value}" if x.value else "")
                            for x in step.limits
                        ),
                        "marks": ", ".join(step.marks),
                        "state": _state(step),
                    }
                    for step in detail.steps
                ],
                row_key="path",
            )

    if detail is not None and detail.keys:
        with ui.card().classes("w-full"):
            with ui.card_section():
                ui.label("Keys").classes("font-semibold")
                ui.label("What each `steps:` key names.").classes("text-xs text-muted")
            data_table(
                [
                    {"name": "key", "label": "Key", "field": "key", "align": "left"},
                    {"name": "names", "label": "Names", "field": "names", "align": "left"},
                ],
                [
                    {
                        "key": key.key,
                        "names": ", ".join(key.matched) or "nothing",
                    }
                    for key in detail.keys
                ],
                row_key="key",
            )

    # The profile's own configuration, unmerged
    with ui.card().classes("w-full"):
        with ui.card_section():
            ui.label("Profile YAML").classes("font-semibold")
            ui.label("This profile's own file.").classes("text-xs text-muted")
        with ui.card_section():
            yaml_text = authoring_dump(profile)
            ui.code(yaml_text, language="yaml").classes("w-full")


@ui.page("/profiles/{name}/edit")
def profile_edit_page(name: str) -> None:
    """A profile is edited on its tab of its sequence's page."""
    sequence = next((e.config.sequence for e in scan_profiles().items if e.id == name), None)
    if sequence is None:
        ui.navigate.to(f"/profiles/{quote(name)}")
    else:
        ui.navigate.to(f"/sequences/{quote(sequence)}/edit?profile={quote(name)}")


def _state(step: ProfileStepView) -> str:
    """A skipped step's state: why it is skipped and the layer that says so, like a limit's."""
    if not step.skipped:
        return ""
    skip = next((s for s in step.settings if s.name == "skip"), None)
    return f"{skip.value} ({_layer_words(skip.origin)})" if skip is not None else "skipped"


def _layer_words(origin: str) -> str:
    """The layer a value comes from, as words: ``sequence_default`` is "sequence default"."""
    return origin.replace("_", " ")


def _meta_field(label: str, value: str) -> None:
    with ui.column().classes("gap-0"):
        ui.label(label).classes("text-xs text-muted")
        ui.label(value).classes("text-sm font-medium text-text")


def _render_not_found(name: str) -> None:
    with ui.card().classes("w-full p-6 text-center"):
        ui.label(f"Profile '{name}' not found.").classes("text-xl text-muted")
        ui.link("← Back to Profiles", "/profiles").classes("text-accent hover:underline")
