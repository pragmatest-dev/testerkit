"""Launch test page."""

import logging
from collections.abc import Callable
from functools import partial
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.responses import Response
from nicegui import app, ui
from nicegui.elements.mixins.validation_element import ValidationElement

from testerkit.api.models import LaunchRequest
from testerkit.api.runner import get_runner, served_project_root
from testerkit.config_errors import ConfigError
from testerkit.data.pictures import content_response
from testerkit.execution.profiles import launch_rules_phase, load_project_defaults
from testerkit.execution.prompt_images import read_picture
from testerkit.models.test_config import PromptConfig
from testerkit.store import scan_assets, scan_parts, scan_stations
from testerkit.ui.shared.components import (
    definition_problem_lines,
    page_header,
    page_layout,
    push_url_state,
    render_definition_error,
)
from testerkit.ui.shared.dialogs import picture_shown
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import (
    asset_definition_problems,
    discover_launchable_stations,
    discover_parts,
    discover_profiles,
    discover_sequences,
    discover_tests,
    get_compatible_stations_for_part,
    launch_field_problem,
    launch_input_problem,
    launch_input_required,
    launch_mock_default,
    launch_profile_choice,
    launch_required_inputs,
    launch_sites,
    launch_station_choice,
)

logger = logging.getLogger(__name__)


@ui.page("/launch")
def launch_page(
    part: str = "",
    station: str = "",
    test_profile: str | None = None,
    mock: str = "",
    rehearse: str = "",
    test_phase: str = "",
    test: str = "",
):
    """Test launch page.

    Args:
        part: Pre-fill part ID from query param
        station: Pre-fill station ID from query param
        test_profile: Pre-fill profile name from query param. Set by the
            ``/profiles/{name}`` Launch button so a profile-driven run
            opens with the right profile already chosen. Empty: no profile.
            Absent: the one a run would use.
        mock: Set the mock checkbox: ``1``/``true`` on, ``0``/``false`` off; absent →
            the value the run would use.
        rehearse: ``1`` pre-selects a rehearsal.
        test_phase: ``development`` pre-selects a development run.
        test: Pre-fill the test path, from the Launch button of a test's page.
    """
    create_layout("Launch Test")

    try:
        # A broken part or station file is left out and named on the form.
        part_scan = scan_parts()
        station_scan = scan_stations()
        asset_scan = scan_assets(skip_broken_definitions=True)
        # Files the assets name that did not load, unless a station line already names them.
        shown = {p.file for p in station_scan.problems}
        asset_problems = asset_scan.problems + [
            p
            for problems in asset_definition_problems(asset_scan.items).values()
            for p in problems
            if p.file not in shown
        ]
        parts = discover_parts(part_scan)
        all_stations = discover_launchable_stations(station_scan)
        tests = discover_tests()
        profiles = discover_profiles()
        sequences = discover_sequences()
        required_inputs = launch_required_inputs()
        project = load_project_defaults()
        profile_choice = launch_profile_choice()
        default_profile = profile_choice[0] if profile_choice else ""
        if test_profile is None:
            test_profile = default_profile
        mock_url = mock.lower()
        mock_explicit = mock_url in ("1", "true", "0", "false")
        mock_default = (
            mock_url in ("1", "true")
            if mock_explicit
            else launch_mock_default(test_profile or None, no_profile=not test_profile)
        )
    except ConfigError as exc:
        # A definition the launch needs did not load: refuse to launch and say why.
        render_definition_error(exc)
        return

    # Form state - use dict for NiceGUI binding
    # Pre-fill from query params if provided
    # The station the run would choose (Y96), computed once; the URL's ``station`` wins.
    station_choice = launch_station_choice()
    # A link naming no part file leaves Part empty, with a notice (Y218 (38) (a)).
    unknown_part = part if part and part not in {p["id"] for p in parts} else ""
    if unknown_part:
        part = ""
        if unknown_part in {p.id for p in part_scan.problems}:
            unknown_part = ""  # its problem line says why
    # The only part file is pre-selected; with several the operator must choose.
    elif not part and len(parts) == 1 and not part_scan.problems:
        part = parts[0]["id"]
    form = {
        "part_id": part,
        "uut_serial": "",
        "test_path": test,
        "sequence": "",
        "station_id": station or (station_choice[0] if station_choice else ""),
        "test_profile": test_profile,
        # "" (the profile's own phase), "rehearse" or "development"
        "run_as": "rehearse" if rehearse else "development" if test_phase == "development" else "",
        "operator": "",
        "mock": mock_default,
    }
    # One value per required input (testerkit.yaml `required_inputs:`); a blank that the run's
    # phase does not require is left out.
    input_values = dict.fromkeys(required_inputs, "")
    operator_prompt = project.required_inputs.get("operator_id")
    # An explicit mock choice (a ``mock`` URL parameter, or the operator's toggle) stops the
    # box following the profile.
    mock_state = {"explicit": mock_explicit}
    # A fixture with several sites takes a serial number for each, by the site's key.
    sites: list[tuple[str, str]] = []
    site_serials: dict[str, str] = {}
    sequence_select = None
    profile_sequences = {p.name: p.sequence for p in profiles}
    steps_only = {p.name for p in profiles if not p.sequence and p.steps_count}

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
                for s in get_compatible_stations_for_part(form["part_id"], station_scan.items)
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

        if station_choice and station_choice[0] not in station_options:
            # The station the run would choose stays selectable whatever the part filter says.
            station_options[station_choice[0]] = next(
                (_id_name(s)[1] for s in all_stations if s.id == station_choice[0]),
                station_choice[0],
            )
        if station_choice:
            # The station the run would choose, labelled with why (Y218 (39)).
            chosen, why = station_choice
            station_options[chosen] = f"{station_options.get(chosen) or chosen} ({why})"

        if station_select:
            station_select.options = station_options
            station_select.update()

        # Update hint
        if station_hint:
            if not form["part_id"]:
                station_hint.text = "Showing all stations. Select a part to filter."
                station_hint.classes(replace="text-xs text-muted")
            elif compatible:
                station_hint.text = f"{len(compatible)} compatible station(s)"
                station_hint.classes(replace="text-xs text-pass")
            else:
                station_hint.text = "No compatible stations - consider mock mode"
                station_hint.classes(replace="text-xs text-warn")
            station_hint.update()

    # Initialize station options
    try:
        update_station_options()
    except ConfigError as exc:
        render_definition_error(exc)
        return

    @ui.refreshable
    def serial_fields() -> None:
        if not sites:
            _labeled_input(form, "uut_serial", "UUT Serial Number (optional)", "e.g., DPB001-0001")
            return
        with ui.column().classes("gap-1 w-full").props('data-testid="site-serials"'):
            ui.label("UUT Serial Numbers (optional)").classes("text-sm font-medium text-text")
            with ui.grid().classes("w-full grid-cols-1 sm:grid-cols-2 gap-x-3 gap-y-2"):
                fields: list[ui.input] = []
                for key, label in sites:
                    check = partial(_given_twice, site_serials, sites, key)
                    field = ui.input(label, validation=check).bind_value(site_serials, key)
                    fields.append(field.classes("w-full"))
        for field in fields:
            field.on_value_change(lambda: [other.validate(return_result=False) for other in fields])
        # Enter, as a barcode scanner sends it, goes on to the next site.
        for field, after in zip(fields, fields[1:]):
            field.on("keydown.enter", partial(after.run_method, "focus"))

    def update_sites() -> None:
        """Show a serial number field per site of the fixture the form would use."""
        try:
            now = launch_sites(form["part_id"], form["station_id"], form["test_profile"] or "")
        except ConfigError as exc:
            render_definition_error(exc)
            return
        if now != sites:
            sites[:] = now
            for key, _ in now:
                site_serials.setdefault(key, "")
            serial_fields.refresh()

    def _mirror_to_url() -> None:
        """Mirror the current form's URL-shareable fields back to the URL.

        Lets an operator open `/launch?test_profile=smoke`, change the
        dropdown, and share the resulting URL — same bookmarkability
        rule the filter pages follow. Form-only fields (UUT serial,
        operator name) are intentionally NOT mirrored: they belong to
        the run instance, not the launch configuration.

        ``mock`` is written ``1``/``0`` once it is an explicit choice (Y218 (18));
        ``keep`` stops ``push_url_state`` dropping the ``0``.
        """
        params = {
            "part": form["part_id"],
            "station": form["station_id"],
            "rehearse": "1" if form["run_as"] == "rehearse" else "",
            "test_phase": "development" if form["run_as"] == "development" else "",
        }
        params["test"] = test if form["test_path"] == test else ""
        if mock_state["explicit"]:
            params["mock"] = "1" if form["mock"] else "0"
        # The default stays out of the URL; an empty value then says "no profile".
        chosen = form["test_profile"] or ""
        if chosen != default_profile:
            params["test_profile"] = chosen
        push_url_state("/launch", params, keep=("mock", "test_profile"))

    def _mock_default() -> bool | None:
        """The box's computed value for the chosen profile; ``None`` when a file did not load."""
        try:
            name = form["test_profile"] or None
            return launch_mock_default(name, no_profile=not name)
        except ConfigError as exc:
            render_definition_error(exc)
            return None

    def apply_profile() -> None:
        """A profile naming a sequence fixes the Sequence field; the box follows the profile."""
        bound = profile_sequences.get(form["test_profile"]) if form["test_profile"] else None
        if sequence_select is not None:
            if bound:
                sequence_select.set_options({bound: bound}, value=bound)
                sequence_select.disable()
            elif form["test_profile"] in steps_only:
                # Its own `steps:` and no sequence: the run is a plain pytest run (Y201).
                sequence_select.set_options({s: s for s in sequences}, value=None)
                sequence_select.disable()
            else:
                sequence_select.set_options({s: s for s in sequences})
                sequence_select.enable()
        if not mock_state["explicit"]:
            default = _mock_default()
            if default is not None:
                form["mock"] = default

    def on_mock_change(value: bool) -> None:
        """The operator's own toggle is an explicit choice; following the profile is not."""
        default = _mock_default()
        if default is not None and value != default:
            mock_state["explicit"] = True
        _mirror_to_url()

    def _phase() -> str:
        name = form["test_profile"] or ""
        return launch_rules_phase(
            project, name, form["run_as"] == "development", no_profile=not name
        )

    def _value_of(key: str) -> str:
        value = form["operator"] if key == "operator_id" else input_values[key]
        return "" if value is None else str(value)

    def _problem(key: str, value: str) -> str | None:
        return launch_input_problem(project, key, value, _phase())

    def _shown(key: str, value: str) -> str | None:
        return launch_field_problem(project, key, value, _phase())

    # The required-input fields by key, each with its label and the label's name.
    input_fields: dict[str, tuple[ui.label, str, str | None, ValidationElement]] = {}
    start_button: ui.button | None = None

    def check_inputs() -> None:
        """Label each required input as the run's phase has it, show what is wrong with its
        value, and keep Start Test off while the run would be refused."""
        ready = True
        required = launch_input_required(project, _phase())
        for key, (label, name, unit, element) in input_fields.items():
            notes = ["required" if required else "optional", *([unit] if unit else [])]
            label.set_text(f"{name} ({', '.join(notes)})")
            element.validate()
            ready = ready and _problem(key, _value_of(key)) is None
        if start_button is not None:
            start_button.set_enabled(ready)

    async def submit_launch():
        if any(_problem(key, _value_of(key)) for key in input_fields):
            check_inputs()
            return
        if parts and not form["part_id"]:
            ui.notify("Pick a part", type="warning")
            return
        if not form["station_id"] and station_choice is None:
            ui.notify("Please fill in required fields", type="warning")
            return

        serials = {key: site_serials[key].strip() for key, _ in sites}
        if any(serials.values()) and not all(serials.values()):
            ui.notify("Give a serial number for every site, or for none", type="warning")
            return
        if any(_given_twice(site_serials, sites, key, serials[key]) for key, _ in sites):
            return  # the form already says which field

        chosen = next((p for p in parts if p["id"] == form["part_id"]), None)
        request = LaunchRequest(
            uut_part_number=chosen["part_number"] if chosen else None,
            uut_revision=(chosen["revision"] or None) if chosen else None,
            uut_serial_number=None if sites else form["uut_serial"] or None,
            uut_serial_numbers=serials if any(serials.values()) else None,
            station_definition=form["station_id"] or None,
            test_path=form["test_path"] or None,
            sequence=form["sequence"] or None,
            # The default is left to the run, which resolves it as it does without a form.
            test_profile=(form["test_profile"] or None)
            if form["test_profile"] != default_profile
            else None,
            no_test_profile=bool(default_profile) and not form["test_profile"],
            operator_id=form["operator"] or None,
            rehearse=form["run_as"] == "rehearse",
            test_phase="development" if form["run_as"] == "development" else None,
            mock_instruments=form["mock"],
            inputs={k: str(v) for k, v in input_values.items() if v} or None,
        )
        try:
            launched = await get_runner().start(request, served_project_root())
        except (OSError, ValueError, RuntimeError) as exc:
            logger.exception("Failed to start test run")
            ui.notify(f"Failed to start test run: {exc}", type="negative")
            return
        ui.navigate.to(f"/results/{launched.run_id}")

    # data-testid attribute is a stable selector for the
    # screenshot-regeneration script (scripts/regenerate-ui-
    # screenshots.py). Don't drop it without updating that script's
    # MANIFEST.
    with page_layout(), ui.column().classes("w-full max-w-xl gap-3"):
        page_header("Launch Test", icon="play_arrow")
        with ui.card().classes("w-full").props('data-testid="launch-form"'):
            with ui.card_section():
                ui.label("Test Configuration").classes("text-lg font-semibold")

            with ui.card_section().classes("flex flex-col gap-4"):
                # 1. Part selection (first)
                with ui.column().classes("gap-1"):
                    ui.label("Part").classes("text-sm font-medium text-text")
                    ui.select(
                        options={p["id"]: p["name"] for p in parts},
                    ).bind_value(form, "part_id").on_value_change(
                        lambda _: (update_station_options(), update_sites(), _mirror_to_url())
                    ).classes("w-full").props("" if parts else "clearable")
                    if unknown_part:
                        ui.markdown(
                            f"part `{unknown_part}` from the link has no part file"
                        ).classes("text-xs text-warn")
                    definition_problem_lines(part_scan.problems)

                # 2. UUT Serial
                serial_fields()

                with ui.column().classes("gap-1"):
                    ui.label("Run as").classes("text-sm font-medium text-text")
                    ui.select(
                        options={
                            "": "The profile's phase",
                            "rehearse": "Rehearsal (the phase's policies, does not count)",
                            "development": "Development",
                        },
                    ).bind_value(form, "run_as").on_value_change(
                        lambda _: (check_inputs(), _mirror_to_url())
                    ).classes("w-full")

                # 3. Sequence and test path (both optional: with no sequence, the
                # project's default_sequence runs, as `pytest` does; a path narrows it)
                ui.separator().classes("my-2")
                with ui.column().classes("gap-1"):
                    ui.label("Sequence (optional)").classes("text-sm font-medium text-text")
                    sequence_select = (
                        ui.select(options={s: s for s in sequences})
                        .bind_value(form, "sequence")
                        .classes("w-full")
                        .props("clearable")
                    )
                with ui.column().classes("gap-1"):
                    ui.label("Test Path (optional)").classes("text-sm font-medium text-text")
                    ui.select(
                        options={t["path"]: f"{t['name']} ({t['path']})" for t in tests}
                        | ({test: test} if test else {}),
                    ).bind_value(form, "test_path").classes("w-full").props("clearable")

                ui.separator().classes("my-2")

                # 4. Station (filtered by part)
                with ui.column().classes("gap-1"):
                    ui.label("Station").classes("text-sm font-medium text-text")
                    station_select = (
                        ui.select(
                            options=station_options,
                        )
                        .bind_value(form, "station_id")
                        .on_value_change(lambda _: (update_sites(), _mirror_to_url()))
                        .classes("w-full")
                    )
                    station_hint = ui.label(
                        "Showing all stations. Select a part to filter."
                    ).classes("text-xs text-muted")
                    definition_problem_lines(station_scan.problems, kind="station")
                    definition_problem_lines(asset_problems)
                    update_station_options()  # the hint now exists: say what is shown

                # 5. Profile (optional) — selects a testerkit.yaml profile
                # for limit / fixture / sweep overrides. Empty = no
                # profile (use the test's own defaults). Pre-filled with the one a
                # run would use, or from ?test_profile=<name> (see /profiles/{name}).
                with ui.column().classes("gap-1"):
                    ui.label("Profile (optional)").classes("text-sm font-medium text-text")
                    profile_options = {"": "(none)"}
                    for p in profiles:
                        profile_options[p.name] = p.name
                    if profile_choice:
                        name, why = profile_choice
                        profile_options[name] = f"{name} ({why})"
                    # If the URL specifies a profile not in the discovered
                    # set, still allow it to round-trip as the form value
                    # — the run will fail visibly at pytest time instead
                    # of silently dropping the param.
                    if test_profile and test_profile not in profile_options:
                        profile_options[test_profile] = f"{test_profile} (unknown)"
                    ui.select(options=profile_options).bind_value(
                        form, "test_profile"
                    ).on_value_change(
                        lambda _: (
                            apply_profile(),
                            check_inputs(),
                            update_sites(),
                            _mirror_to_url(),
                        )
                    ).classes("w-full").props("" if default_profile else "clearable")
                apply_profile()

                # 6. Mock instruments checkbox
                with ui.row().classes("items-center gap-2 mt-2"):
                    ui.checkbox("Mock instruments").bind_value(form, "mock").on_value_change(
                        lambda e: on_mock_change(e.value)
                    )
                    ui.label("Run without real instruments").classes("text-xs text-muted")

                ui.separator().classes("my-2")

                # 7. Operator: the project's `operator_id` required input, when it has one
                if operator_prompt is None:
                    _labeled_input(form, "operator", "Operator (optional)", "Your name")
                else:
                    label, element = _required_input(
                        form, "operator", "Operator", operator_prompt, _shown, "operator_id"
                    )
                    if isinstance(element, ui.input):
                        element.props('placeholder="Your name"')
                    input_fields["operator_id"] = (label, "Operator", None, element)

                # 8. The project's other required inputs
                for key, prompt in required_inputs.items():
                    label, element = _required_input(
                        input_values, key, prompt.message, prompt, _shown, key
                    )
                    input_fields[key] = (label, prompt.message, prompt.unit, element)
                for *_, element in input_fields.values():
                    element.on_value_change(lambda _: check_inputs())

            with ui.card_actions().classes("justify-end"):
                start_button = (
                    ui.button("Start Test", icon="play_arrow", on_click=submit_launch)
                    .classes("testerkit-button")
                    .props("color=primary")
                )
    check_inputs()
    update_sites()


def _given_twice(
    serials: dict[str, str], sites: list[tuple[str, str]], key: str, value: str
) -> str | None:
    """What is wrong when an earlier site has this serial number."""
    for other, label in sites:
        if other == key:
            return None
        if value.strip() and serials[other].strip() == value.strip():
            return f"Same serial number as site {label}"
    return None


def _required_input(
    values: dict,
    value_key: str,
    name: str,
    prompt: PromptConfig,
    problem: Callable[[str, str], str | None],
    key: str,
) -> tuple[ui.label, ValidationElement]:
    """One required input: a dropdown when its prompt is a choice, else a text field (with the
    decimal keypad for a number: a browser's number field changes what was typed). A wrong
    value is named under the field; a missing one is marked by the label."""

    def validate(value: object) -> str | None:
        return problem(key, "" if value is None else str(value))

    with ui.column().classes("gap-1"):
        label = ui.label(name).classes("text-sm font-medium text-text")
        element: ValidationElement
        if prompt.prompt_type == "choice" and prompt.choices:
            element = ui.select(options=list(prompt.choices), validation=validate)
            element.props("clearable hide-bottom-space")
        else:
            element = ui.input(validation=validate)
            element.props("hide-bottom-space")
            if prompt.prompt_type == "number":
                element.props("inputmode=decimal")
        element.bind_value(values, value_key).classes("w-full")
        if prompt.image:
            _show_picture(key, prompt.image)
    return label, element


def _show_picture(name: str, image: str) -> None:
    """The picture of the required input *name*: the page holds its address, not its bytes."""
    try:
        read_picture(image, served_project_root())
    except ConfigError as exc:
        ui.label(exc.problem).classes("text-sm text-warn")
        return
    picture_shown(f"/launch-pictures/{quote(name, safe='')}")


@app.get("/launch-pictures/{name:path}")
def serve_input_picture(name: str) -> Response:
    """The picture of the project's required input *name*, read from the project's file (the
    run keeps it). The browser names the input and never a file."""
    try:
        prompt = load_project_defaults().required_inputs.get(name)
        if prompt is None or prompt.image is None:
            raise HTTPException(status_code=404)
        data, ending = read_picture(prompt.image, served_project_root())
    except ConfigError as exc:
        raise HTTPException(status_code=404, detail=exc.problem) from exc
    media_type, headers = content_response(ending)
    return Response(content=data, media_type=media_type, headers=headers)


def _labeled_input(form: dict, key: str, label: str, placeholder: str):
    """Create a labeled input field with binding."""
    with ui.column().classes("gap-1"):
        ui.label(label).classes("text-sm font-medium text-text")
        ui.input(placeholder=placeholder).bind_value(form, key).classes("w-full")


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
