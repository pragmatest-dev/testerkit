"""Launch test page."""

import logging

from nicegui import ui

from testerkit.api.models import LaunchRequest
from testerkit.api.runner import get_runner
from testerkit.config_errors import ConfigError
from testerkit.ui.shared.components import push_url_state, render_definition_error
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import (
    discover_launchable_stations,
    discover_parts,
    discover_profiles,
    discover_sequences,
    discover_tests,
    get_compatible_stations_for_part,
)

logger = logging.getLogger(__name__)


@ui.page("/launch")
def launch_page(part: str = "", station: str = "", test_profile: str = "", mock: str = ""):
    """Test launch page.

    Args:
        part: Pre-fill part ID from query param
        station: Pre-fill station ID from query param
        test_profile: Pre-fill profile name from query param. Set by the
            ``/profiles/{name}`` Launch button so a profile-driven run
            opens with the right profile already chosen.
        mock: Pre-fill mock checkbox ("1" = checked)
    """
    create_layout("Launch Test")

    try:
        parts = discover_parts()
        all_stations = discover_launchable_stations()
        tests = discover_tests()
        profiles = discover_profiles()
        sequences = discover_sequences()
    except ConfigError as exc:
        # A definition the launch needs did not load: refuse to launch and say why.
        render_definition_error(exc)
        return

    # Form state - use dict for NiceGUI binding
    # Pre-fill from query params if provided
    form = {
        "part_id": part,
        "uut_serial": "",
        "test_path": "",
        "sequence": "",
        "station_id": station,
        "test_profile": test_profile,
        "operator": "",
        "mock": mock == "1",
    }

    # Reactive state for filtered stations
    station_options = {}
    station_select = None
    station_hint = None

    def update_station_options():
        """Update station dropdown based on selected part."""
        nonlocal station_options
        compatible: list | None = None
        # Display label rule: friendly name only (operator-facing). The
        # internal station_id stays as the form value so the backend
        # can identify the target station; it is NOT shown in the
        # dropdown text per the "no station_id in operator UI" rule.
        #
        # ``get_compatible_stations_for_part`` returns ``list[dict]``;
        # ``discover_stations`` returns ``list[StationDefinition]``. The
        # local ``_id_name`` helper normalizes both shapes to ``(id,
        # name)`` so the three branches below build station_options the
        # same way regardless of source.
        if form["part_id"]:
            launchable = {s.id for s in all_stations}
            compatible = [
                s
                for s in get_compatible_stations_for_part(form["part_id"])
                if _id_name(s)[0] in launchable
            ]
            if compatible:
                station_options = dict(_id_name(s) for s in compatible)
            else:
                # No compatible stations - show all with warning
                station_options = dict(_id_name(s) for s in all_stations)
        else:
            # No part selected - show all stations
            station_options = dict(_id_name(s) for s in all_stations)

        if station_select:
            station_select.options = station_options
            station_select.update()

        # Update hint
        if station_hint:
            if not form["part_id"]:
                station_hint.text = "Showing all stations. Select a part to filter."
                station_hint.classes(replace="text-xs text-slate-500")
            elif compatible:
                station_hint.text = f"{len(compatible)} compatible station(s)"
                station_hint.classes(replace="text-xs text-emerald-600")
            else:
                station_hint.text = "No compatible stations - consider mock mode"
                station_hint.classes(replace="text-xs text-amber-600")
            station_hint.update()

    # Initialize station options
    try:
        update_station_options()
    except ConfigError as exc:
        render_definition_error(exc)
        return

    def _mirror_to_url() -> None:
        """Mirror the current form's URL-shareable fields back to the URL.

        Lets an operator open `/launch?test_profile=smoke`, change the
        dropdown, and share the resulting URL — same bookmarkability
        rule the filter pages follow. Form-only fields (UUT serial,
        operator name) are intentionally NOT mirrored: they belong to
        the run instance, not the launch configuration.
        """
        push_url_state(
            "/launch",
            {
                "part": form["part_id"],
                "station": form["station_id"],
                "test_profile": form["test_profile"],
                "mock": "1" if form["mock"] else "",
            },
        )

    async def submit_launch():
        if not form["uut_serial"] or not form["station_id"]:
            ui.notify("Please fill in required fields", type="warning")
            return

        chosen = next((p for p in parts if p["id"] == form["part_id"]), None)
        request = LaunchRequest(
            uut_part_number=chosen["part_number"] if chosen else None,
            uut_revision=(chosen["revision"] or None) if chosen else None,
            uut_serial_number=form["uut_serial"],
            station_id=form["station_id"],
            test_path=form["test_path"] or None,
            sequence=form["sequence"] or None,
            test_profile=form["test_profile"] or None,
            operator=form["operator"] or None,
            mock_instruments=form["mock"],
        )
        runner = get_runner()
        try:
            run_id = await runner.start(request)
        except (OSError, ValueError, RuntimeError) as exc:
            logger.exception("Failed to start test run")
            ui.notify(f"Failed to start test run: {exc}", type="negative")
            return
        ui.navigate.to(f"/live/{run_id}")

    # data-testid attribute is a stable selector for the
    # screenshot-regeneration script (scripts/regenerate-ui-
    # screenshots.py). Don't drop it without updating that script's
    # MANIFEST.
    with ui.column().classes("w-full max-w-xl p-6 gap-6"):
        with ui.card().classes("w-full").props('data-testid="launch-form"'):
            with ui.card_section():
                ui.label("Test Configuration").classes("text-lg font-semibold")

            with ui.card_section().classes("flex flex-col gap-4"):
                # 1. Part selection (first)
                with ui.column().classes("gap-1"):
                    ui.label("Part").classes("text-sm font-medium text-slate-700")
                    ui.select(
                        options={p["id"]: p["name"] for p in parts},
                    ).bind_value(form, "part_id").on_value_change(
                        lambda _: (update_station_options(), _mirror_to_url())
                    ).classes("w-full").props("outlined dense clearable")

                # 2. UUT Serial
                _labeled_input(form, "uut_serial", "UUT Serial Number", "e.g., DPB001-0001")

                # 3. Sequence and test path (both optional: with neither, the project's
                # default_sequence runs, as `pytest` does)
                ui.separator().classes("my-2")
                with ui.column().classes("gap-1"):
                    ui.label("Sequence (optional)").classes("text-sm font-medium text-slate-700")
                    ui.select(options={s: s for s in sequences}).bind_value(
                        form, "sequence"
                    ).classes("w-full").props("outlined dense clearable")
                with ui.column().classes("gap-1"):
                    ui.label("Test Path (optional)").classes("text-sm font-medium text-slate-700")
                    ui.select(
                        options={t["path"]: f"{t['name']} ({t['path']})" for t in tests},
                    ).bind_value(form, "test_path").classes("w-full").props(
                        "outlined dense clearable"
                    )

                ui.separator().classes("my-2")

                # 4. Station (filtered by part)
                with ui.column().classes("gap-1"):
                    ui.label("Station").classes("text-sm font-medium text-slate-700")
                    station_select = (
                        ui.select(
                            options=station_options,
                        )
                        .bind_value(form, "station_id")
                        .on_value_change(lambda _: _mirror_to_url())
                        .classes("w-full")
                        .props("outlined dense")
                    )
                    station_hint = ui.label(
                        "Showing all stations. Select a part to filter."
                    ).classes("text-xs text-slate-500")

                # 5. Profile (optional) — selects a testerkit.yaml profile
                # for limit / fixture / sweep overrides. Empty = no
                # profile (use the test's own defaults). Pre-filled from
                # ?test_profile=<name> when navigated from /profiles/{name}.
                with ui.column().classes("gap-1"):
                    ui.label("Profile (optional)").classes("text-sm font-medium text-slate-700")
                    profile_options = {"": "(none)"}
                    for p in profiles:
                        profile_options[p.name] = p.name
                    # If the URL specifies a profile not in the discovered
                    # set, still allow it to round-trip as the form value
                    # — the run will fail visibly at pytest time instead
                    # of silently dropping the param.
                    if test_profile and test_profile not in profile_options:
                        profile_options[test_profile] = f"{test_profile} (unknown)"
                    ui.select(options=profile_options).bind_value(
                        form, "test_profile"
                    ).on_value_change(lambda _: _mirror_to_url()).classes("w-full").props(
                        "outlined dense clearable"
                    )

                # 6. Simulate checkbox
                with ui.row().classes("items-center gap-2 mt-2"):
                    ui.checkbox("Mock Hardware").bind_value(form, "mock").on_value_change(
                        lambda _: _mirror_to_url()
                    )
                    ui.label("Run without real instruments").classes("text-xs text-slate-500")

                ui.separator().classes("my-2")

                # 7. Operator (optional)
                _labeled_input(form, "operator", "Operator (optional)", "Your name")

            with ui.card_actions().classes("justify-end"):
                ui.button("Start Test", icon="play_arrow", on_click=submit_launch).props(
                    "color=primary"
                )


def _labeled_input(form: dict, key: str, label: str, placeholder: str):
    """Create a labeled input field with binding."""
    with ui.column().classes("gap-1"):
        ui.label(label).classes("text-sm font-medium text-slate-700")
        ui.input(placeholder=placeholder).bind_value(form, key).classes("w-full").props(
            "outlined dense"
        )


def _id_name(station) -> tuple[str, str]:
    """Normalize a station to ``(id, name)`` regardless of source shape.

    ``get_compatible_stations_for_part`` returns dicts (FastAPI/JSON
    surface), while ``discover_stations`` returns ``StationDefinition``
    Pydantic objects (the YAML store surface). The /launch page
    consumes both. This helper folds the two access patterns into
    one so call-sites don't repeat the dict-vs-object branching.

    Falls back to ``id`` for ``name`` when the latter is empty so the
    dropdown still shows a label rather than a blank entry.
    """
    if isinstance(station, dict):
        sid = station["id"]
        return sid, station.get("name") or sid
    return station.id, station.name or station.id
