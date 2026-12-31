"""Config list responses shared by the HTTP routes and the MCP list tool (Y144).

Each function scans every definition file of one kind and returns the entries that
loaded plus a ``problems`` entry for each file that did not.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from testerkit.api.responses import (
    AssetRow,
    AssetsResponse,
    FixtureResponse,
    FixturesListResponse,
    InstrumentResponse,
    InstrumentsListResponse,
    LimitLayer,
    LimitOrigin,
    PartResponse,
    PartsListResponse,
    ProfileDetail,
    ProfileKeyMatch,
    ProfilesListResponse,
    ProfileStepView,
    SequencesListResponse,
    SequenceSummary,
    SettingLayer,
    SettingView,
    StationResponse,
    StationsListResponse,
    definition_response,
)
from testerkit.config_errors import ConfigError
from testerkit.execution.profile_steps import (
    Layer,
    SkipEffects,
    check_profile,
    discovered_keys,
    skip_choices,
    skip_effects,
    static_tests,
)
from testerkit.execution.sequence import (
    CodeLayers,
    SkipChoice,
    cascade,
    effective_step,
    load_called,
)
from testerkit.models.asset import Asset, kind_of_asset
from testerkit.models.names_and_units import project_folder
from testerkit.models.project import ProfileConfig, ProfileEntry, ProfileStep
from testerkit.models.sequence import (
    CODE_STEPS,
    ActionStep,
    CodeStep,
    SequenceConfig,
    SequenceStepConfig,
    Step,
    TestStepConfig,
)
from testerkit.models.test_config import MeasurementLimitConfig, PromptConfig
from testerkit.store import (
    definition_snapshot,
    scan_assets,
    scan_catalog_entries,
    scan_fixtures,
    scan_parts,
    scan_profiles,
    scan_sequences,
    scan_stations,
)


def sequence_interface(sequence: SequenceConfig) -> str:
    """The sequence's id with its params and defaults, e.g. ``buck(temp=25, vin=5.0)``."""
    params = ", ".join(f"{name}={value}" for name, value in sequence.params.items())
    return f"{sequence.id}({params})"


def list_sequences_response(project_root: Path | None = None) -> SequencesListResponse:
    """Every sequence file: the sequences that loaded and the files that did not."""
    scan = scan_sequences(project_root=project_root)
    return SequencesListResponse(
        sequences=[
            SequenceSummary(
                id=s.id,
                interface=sequence_interface(s),
                description=s.description,
                step_count=len(s.all_steps),
                version=scan.versions[s.id],
            )
            for s in sorted(scan.items, key=lambda s: s.id)
        ],
        problems=scan.problems,
    )


def list_parts_response(project_root: Path | None = None) -> PartsListResponse:
    """Every part file: the parts that loaded and the files that did not.

    Each part is the body ``GET /parts/{id}`` returns: merged values and ``files`` (Y218 (68)).
    """
    scan = scan_parts(project_root=project_root)
    return PartsListResponse(
        parts=[
            definition_response(PartResponse, "part", p, project_root, version=scan.versions[p.id])
            for p in scan.items
        ],
        problems=scan.problems,
    )


def list_stations_response(project_root: Path | None = None) -> StationsListResponse:
    """Every station file: the stations that loaded and the files that did not."""
    scan = scan_stations(project_root=project_root)
    return StationsListResponse(
        stations=[
            definition_response(
                StationResponse, "station", s, project_root, version=scan.versions[s.id]
            )
            for s in scan.items
        ],
        problems=scan.problems,
    )


def list_fixtures_response(project_root: Path | None = None) -> FixturesListResponse:
    """Every fixture file: the fixtures that loaded and the files that did not."""
    scan = scan_fixtures(project_root=project_root)
    return FixturesListResponse(
        fixtures=[
            definition_response(
                FixtureResponse, "fixture", f, project_root, version=scan.versions[f.id]
            )
            for f in scan.items
        ],
        problems=scan.problems,
    )


def list_instruments_response(project_root: Path | None = None) -> InstrumentsListResponse:
    """Every instrument definition in the project, plus the files that did not load."""
    scan = scan_catalog_entries(project_root=project_root)
    return InstrumentsListResponse(
        instruments=[
            definition_response(
                InstrumentResponse, "instrument", e, project_root, version=scan.versions[e.id]
            )
            for e in scan.items
        ],
        problems=scan.problems,
    )


def list_profiles_response(
    project_root: Path | None = None,
    test_phase: str | None = None,
    sequence: str | None = None,
) -> ProfilesListResponse:
    """Every profile: the profiles that loaded and the ones that did not.

    ``test_phase`` and ``sequence`` keep only the profiles with that phase / sequence. The
    files that did not load are always listed in ``problems`` (``[]`` only when every file
    loaded, Y144): their phase and sequence are unknown, so a filter cannot rule them out.
    """
    scan = scan_profiles(project_root=project_root)
    profiles = [
        p.model_copy(update={"version": scan.versions[p.id]})
        for p in scan.items
        if (test_phase is None or p.config.test_phase == test_phase)
        and (sequence is None or p.config.sequence == sequence)
    ]
    return ProfilesListResponse(profiles=profiles, problems=scan.problems)


def get_profile_entry(profile_id: str, project_root: Path | None = None) -> ProfileEntry | None:
    """One profile by id, ``None`` when there is none; a profile that did not load raises."""
    scan = scan_profiles(project_root=project_root)
    for entry in scan.items:
        if entry.id == profile_id:
            return entry
    for problem in scan.problems:
        if problem.id == profile_id:
            raise ConfigError(
                problem=problem.problem,
                file=Path(problem.file),
                line=problem.line,
                field=problem.field,
                fix=problem.fix,
            )
    return None


def _limit_text(limit: MeasurementLimitConfig) -> str:
    """A limit as it is judged: its bounds, nominal and tolerance, or what it derives from."""
    parts: list[str] = []
    if limit.low is not None or limit.high is not None:
        low = "-inf" if limit.low is None else f"{limit.low:g}"
        high = "inf" if limit.high is None else f"{limit.high:g}"
        parts.append(f"{low} to {high}")
    if limit.nominal is not None:
        parts.append(f"nominal {limit.nominal}")
    if limit.tolerance_pct is not None:
        parts.append(f"+/-{limit.tolerance_pct:g}%")
    if limit.tolerance_abs is not None:
        parts.append(f"+/-{limit.tolerance_abs:g}")
    if limit.characteristic:
        parts.append(f"from {limit.characteristic}")
    if limit.bands:
        parts.append(f"{len(limit.bands)} bands")
    if limit.callable:
        parts.append(f"callable {limit.callable}")
    text = " ".join(parts) or "unbounded"
    return f"{text} {limit.unit}" if limit.unit else text


def _mark_text(mark: dict[str, Any]) -> str:
    ((name, payload),) = mark.items()
    return name if payload in (None, {}, []) else f"{name}: {payload}"


def _layer(field: str, entry: ProfileStep | None, step: Step) -> SettingLayer:
    """The layer that last states *field*: profile, step, or the sequence's defaults."""
    if entry is not None and field in entry.model_fields_set:
        return "profile"
    if field in step.model_fields_set:
        return "step"
    return "sequence_default"


def _policy_view(
    setting: str,
    entry: ProfileStep | None,
    original: Step,
    step: Step,
    profile: ProfileConfig,
    owner: SequenceConfig,
) -> SettingView | None:
    """``on_fail``, ``on_error`` or ``timeout_seconds`` as :func:`cascade` finds it: the value and
    the layer that states it, or the layer whose ``null`` removes an inherited one."""
    # A limit is what it is written on (Y320): nothing above a step hands it one.
    own = setting == "timeout_seconds"
    if own and setting not in step.model_fields_set:
        return None
    value = cascade(setting, step, profile, owner)
    if setting in step.model_fields_set:
        in_entry = entry is not None and setting in entry.model_fields_set
        origin: SettingLayer = _layer(setting, entry, original)
        removed: SettingLayer = "removed_by_profile" if in_entry else "removed_by_step"
        below = (original if in_entry else None, *(() if own else (profile, owner)))
    elif setting in profile.model_fields_set:
        origin, removed, below = "profile_default", "removed_by_profile", (owner,)
    else:
        origin, removed, below = "sequence_default", "removed_by_step", ()
    if value is not None:
        text = f"{value:g}" if setting == "timeout_seconds" else value
        return SettingView(name=setting, value=text, origin=origin)
    if any(getattr(source, setting, None) is not None for source in below):
        return SettingView(name=setting, value=None, origin=removed)
    return None


def _assume_code(
    owner: SequenceConfig, step: CodeStep
) -> tuple[SequenceConfig, CodeStep, CodeLayers]:
    """*owner* and *step* with what only the test's code can answer stood in for.

    The view never runs the test's code. A ``name: null`` that removes a prompt or param
    no file defines is taken to remove one the code defines; an ``auto_answers`` entry for a
    prompt no file defines is left to the run, which loads the code and checks it.
    """
    code = CodeLayers()
    for layer in (owner, step):
        for name, prompt in layer.prompts.items():
            if prompt is None:
                code.prompts[name] = PromptConfig(message="-")  # only its name is used
    for name, value in step.params.items():
        if value is None:
            code.params[name] = None
    known = {
        name
        for layer in (owner, step)
        for name, prompt in layer.prompts.items()
        if prompt is not None
    }

    def answers(layer: SequenceConfig | CodeStep) -> dict[str, Any]:
        return {k: v for k, v in layer.auto_answers.items() if v is not None and k in known}

    return (
        owner.model_copy(update={"auto_answers": answers(owner)}),
        step.model_copy(update={"auto_answers": answers(step)}),
        code,
    )


def _step_view(
    path: str,
    original: Step,
    step: Step,
    owner: SequenceConfig,
    entry: ProfileStep | None,
    profile: ProfileConfig,
    skip: SkipChoice | None,
    effects: SkipEffects,
) -> ProfileStepView:
    """One step as the run leaves it: the profile's entry laid over *original* (-> *step*).

    *skip* is what the sequence, the enclosing calls and the profile say about its ``skip:``;
    *effects* adds the skips that follow from them (a skipped requirement, a skipped call).
    """
    limits: list[LimitOrigin] = []
    marks: list[str] = []
    settings: list[SettingView] = []
    if isinstance(step, CODE_STEPS) and isinstance(original, CODE_STEPS):
        assumed_owner, assumed_step, code = _assume_code(owner, step)
        effective = effective_step(assumed_owner, assumed_step, code)
        for name in sorted({*effective.entry.limits, *effective.removed_limits}):
            limit = effective.entry.limits.get(name)
            limit_origin: LimitLayer
            in_entry = entry is not None and name in entry.limits
            if limit is None:
                limit_origin = "removed_by_profile" if in_entry else "removed_by_step"
            elif in_entry:
                limit_origin = "profile"
            elif original.limits.get(name) is not None:
                limit_origin = "step"
            else:
                limit_origin = "sequence_default"
            limits.append(
                LimitOrigin(
                    name=name,
                    origin=limit_origin,
                    value=None if limit is None else _limit_text(limit),
                )
            )
        marks = [_mark_text(mark) for mark in effective.entry.marks]
        if marks:
            settings.append(
                SettingView(
                    name="marks", value=", ".join(marks), origin=_layer("marks", entry, original)
                )
            )
        for name, value in effective.params.items():
            param_origin: SettingLayer = (
                "profile" if entry is not None and name in entry.params else "step"
            )
            settings.append(
                SettingView(name=f"param {name}", value=str(value), origin=param_origin)
            )
        if effective.sweep_layers:
            settings.append(
                SettingView(
                    name="sweeps",
                    value="; ".join(str(layer) for layer in effective.sweep_layers),
                    origin=_layer("sweeps", entry, original),
                )
            )
        if effective.entry.retry is not None:
            settings.append(
                SettingView(
                    name="retry",
                    value=f"max_retries {effective.entry.retry.max_retries}",
                    origin=_layer("retry", entry, original),
                )
            )
    in_cleanup = original.name in {cleanup.name for cleanup in owner.cleanup}
    for setting in ("on_fail", "on_error", "timeout_seconds"):
        if setting == "timeout_seconds" and not isinstance(step, (*CODE_STEPS, SequenceStepConfig)):
            continue  # a prompt step has no clock
        if in_cleanup and setting != "timeout_seconds":
            continue  # a cleanup step never stops anything, whatever is inherited
        view = _policy_view(setting, entry, original, step, profile, owner)
        if view is not None:
            settings.append(view)
    skipping = skip if skip is not None and skip.skips else None
    knocked_on = effects.knock_on.get(path)
    if skipping is not None:
        # Origins are the profile or the step as written in the sequence file. A step that
        # states `skip: false` inside a skipped call shows why it still does not run.
        settings.append(
            SettingView(
                name="skip",
                value=effects.contained.get(path, skipping.text),
                origin="profile" if skipping.layer == "profile" else "step",
            )
        )
    elif knocked_on is not None:
        settings.append(SettingView(name="skip", value=knocked_on.why, origin=knocked_on.origin))
    kind = (
        "action"
        if isinstance(step, ActionStep)
        else "test"
        if isinstance(step, TestStepConfig)
        else "sequence"
        if isinstance(step, SequenceStepConfig)
        else "prompt"
    )
    target = (
        step.test
        if isinstance(step, CODE_STEPS)
        else f"sequence {step.sequence}"
        if isinstance(step, SequenceStepConfig)
        else "prompt"
    )
    return ProfileStepView(
        path=path,
        kind=kind,
        target=target,
        description=step.description,
        skipped=skipping is not None or knocked_on is not None,
        overrides=sorted(entry.model_fields_set) if entry is not None else [],
        limits=limits,
        marks=marks,
        settings=settings,
    )


def _views(
    sequence: SequenceConfig,
    file: Path,
    prefix: str,
    name: str,
    profile: ProfileConfig,
    skips: dict[str, SkipChoice],
    effects: SkipEffects,
) -> list[ProfileStepView]:
    """Every step of *sequence* (calls expanded) as *profile* leaves it."""
    applied = Layer(profile, name).called(prefix, sequence).sequence
    views: list[ProfileStepView] = []
    for original, step in zip(sequence.all_steps, applied.all_steps, strict=True):
        path = f"{prefix}{step.name}"
        views.append(
            _step_view(
                path,
                original,
                step,
                applied,
                profile.steps.get(path),
                profile,
                skips.get(path),
                effects,
            )
        )
        if isinstance(step, SequenceStepConfig):
            callee, callee_file = load_called(step, file)
            views.extend(_views(callee, callee_file, f"{path}/", name, profile, skips, effects))
    return views


def profile_detail(profile_id: str, project_root: Path | None = None) -> ProfileDetail | None:
    """One profile with its steps resolved against its sequence (the feed for every surface).

    A profile that names a sequence lists each step of it (calls expanded) with the limits
    (resolved values and the layer each comes from), marks and settings it ends up with,
    and what each ``steps:`` key names. The checks a run makes of the profile against its
    sequence run here too: a missing sequence, a key naming no step, a field the step kind
    does not take, an undeclared param all raise a ``ConfigError``. A profile without a
    sequence lists its keys only: they name discovered tests, matched by reading the
    project's test files.
    ``None`` when there is no such profile.
    """
    with definition_snapshot("profiles", profile_id, project_root=project_root) as version:
        found = get_profile_entry(profile_id, project_root)
    if found is None:
        return None
    config = found.config
    if not config.sequence:
        tests = static_tests(project_root or project_folder() or Path.cwd())
        return ProfileDetail(
            id=found.id,
            config=config,
            version=version,
            steps=[],
            keys=[
                ProfileKeyMatch(
                    key=key,
                    matched=[
                        node_id
                        for cls_name, func_name, node_id in tests
                        if key in discovered_keys(config, cls_name, func_name, node_id)
                    ],
                )
                for key in config.steps
            ],
        )
    checked = check_profile(found.id, config, project_root)
    assert checked is not None  # the profile names a sequence
    sequence, file = checked
    skips = skip_choices(found.id, config, sequence, file, load_called)
    effects = skip_effects(found.id, config, sequence, file, load_called, skips)
    steps = _views(sequence, file, "", found.id, config, skips, effects)
    return ProfileDetail(
        id=found.id,
        config=config,
        version=version,
        steps=steps,
        keys=[ProfileKeyMatch(key=key, matched=[key]) for key in config.steps],
    )


def asset_row(asset: Asset, version: str | None = None) -> AssetRow:
    """An asset as HTTP, MCP and the CLI return it: its fields plus ``id`` and ``kind``."""
    return AssetRow(
        id=asset.id,
        kind=kind_of_asset(asset),
        version=version,
        **asset.model_dump(exclude_none=True),
    )


def list_assets_response(project_root: Path | None = None) -> AssetsResponse:
    """Every asset file: the assets that loaded and the files that did not."""
    scan = scan_assets(project_root=project_root)
    rows = [asset_row(a, scan.versions[a.id]) for a in scan.items]
    return AssetsResponse(assets=rows, problems=scan.problems)
