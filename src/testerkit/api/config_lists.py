"""Config list responses shared by the HTTP routes and the MCP list tool (Y144).

Each function scans every definition file of one kind and returns the entries that
loaded plus a ``problems`` entry for each file that did not.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from testerkit.api.responses import (
    FixturesListResponse,
    FixtureSummary,
    InstrumentAssetsResponse,
    InstrumentsListResponse,
    InstrumentSummary,
    LimitLayer,
    LimitOrigin,
    PartsListResponse,
    ProfileDetail,
    ProfileKeyMatch,
    ProfilesListResponse,
    ProfileStepView,
    SequencesListResponse,
    SequenceSummary,
    SettingLayer,
    SettingView,
    StationsListResponse,
)
from testerkit.config_errors import ConfigError
from testerkit.execution.profile_steps import (
    apply_profile_interface,
    apply_profile_steps,
    check_profile_steps,
    discovered_keys,
    static_tests,
)
from testerkit.execution.sequence import check_calls, effective_step, load_called
from testerkit.matching.service import summarize_part
from testerkit.models.project import ProfileConfig, ProfileEntry, ProfileStep
from testerkit.models.sequence import CallStep, SequenceConfig, SequenceStep, Step
from testerkit.models.test_config import MeasurementLimitConfig
from testerkit.store import (
    find_sequence_file,
    load_sequence,
    load_strict,
    scan_catalog_entries,
    scan_fixtures,
    scan_instrument_assets,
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
            SequenceSummary(id=s.id, interface=sequence_interface(s))
            for s in sorted(scan.items, key=lambda s: s.id)
        ],
        problems=scan.problems,
    )


def list_parts_response(project_root: Path | None = None) -> PartsListResponse:
    """Every part file: the parts that loaded and the files that did not."""
    scan = scan_parts(project_root=project_root)
    return PartsListResponse(parts=[summarize_part(p) for p in scan.items], problems=scan.problems)


def list_stations_response(project_root: Path | None = None) -> StationsListResponse:
    """Every station file: the stations that loaded and the files that did not."""
    scan = scan_stations(project_root=project_root)
    return StationsListResponse(
        stations=[{"id": s.id, **s.model_dump()} for s in scan.items], problems=scan.problems
    )


def list_fixtures_response(project_root: Path | None = None) -> FixturesListResponse:
    """Every fixture file: the fixtures that loaded and the files that did not."""
    scan = scan_fixtures(project_root=project_root)
    return FixturesListResponse(
        fixtures=[
            FixtureSummary(
                id=f.id, name=f.name or f.id, parts=f.parts, connection_count=len(f.connections)
            )
            for f in scan.items
        ],
        problems=scan.problems,
    )


def list_instruments_response(project_root: Path | None = None) -> InstrumentsListResponse:
    """Every instrument definition in the project, plus the files that did not load."""
    scan = scan_catalog_entries(project_root=project_root)
    return InstrumentsListResponse(
        instruments=[InstrumentSummary(id=e.id, type=e.type, name=e.name) for e in scan.items],
        problems=scan.problems,
    )


def list_profiles_response(project_root: Path | None = None) -> ProfilesListResponse:
    """Every profile: the profiles that loaded and the ones that did not."""
    scan = scan_profiles(project_root=project_root)
    return ProfilesListResponse(profiles=scan.items, problems=scan.problems)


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
    return "sequence default"


def _step_view(
    path: str,
    original: Step,
    step: Step,
    owner: SequenceConfig,
    entry: ProfileStep | None,
    profile: ProfileConfig,
) -> ProfileStepView:
    """One step as the run leaves it: the profile's entry laid over *original* (-> *step*)."""
    limits: list[LimitOrigin] = []
    marks: list[str] = []
    settings: list[SettingView] = []
    if isinstance(step, SequenceStep) and isinstance(original, SequenceStep):
        effective = effective_step(owner, step)
        for name in sorted({*effective.entry.limits, *effective.removed_limits}):
            limit = effective.entry.limits.get(name)
            limit_origin: LimitLayer
            in_entry = entry is not None and name in entry.limits
            if limit is None:
                limit_origin = "removed by profile" if in_entry else "removed by step"
            elif in_entry:
                limit_origin = "profile"
            elif original.limits.get(name) is not None:
                limit_origin = "step"
            else:
                limit_origin = "sequence default"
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
    on_fail = getattr(step, "on_fail", None)
    if on_fail is not None:
        settings.append(
            SettingView(name="on_fail", value=on_fail, origin=_layer("on_fail", entry, original))
        )
    elif profile.on_fail is not None:
        settings.append(
            SettingView(name="on_fail", value=profile.on_fail, origin="profile default")
        )
    elif owner.on_fail is not None:
        settings.append(SettingView(name="on_fail", value=owner.on_fail, origin="sequence default"))
    kind = (
        "test"
        if isinstance(step, SequenceStep)
        else "call"
        if isinstance(step, CallStep)
        else "prompt"
    )
    target = (
        step.test
        if isinstance(step, SequenceStep)
        else f"sequence {step.sequence}"
        if isinstance(step, CallStep)
        else "prompt"
    )
    return ProfileStepView(
        path=path,
        kind=kind,
        target=target,
        skipped=bool(entry is not None and entry.skip),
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
) -> list[ProfileStepView]:
    """Every step of *sequence* (calls expanded) as *profile* leaves it."""
    applied = apply_profile_steps(sequence, profile, prefix, name)
    views: list[ProfileStepView] = []
    for original, step in zip(sequence.steps, applied.steps, strict=True):
        path = f"{prefix}{step.name}"
        views.append(_step_view(path, original, step, applied, profile.steps.get(path), profile))
        if isinstance(step, CallStep):
            callee, callee_file = load_called(step, file)
            views.extend(_views(callee, callee_file, f"{path}/", name, profile))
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
    found = get_profile_entry(profile_id, project_root)
    if found is None:
        return None
    config = found.config
    if not config.sequence:
        tests = static_tests(project_root or Path.cwd())
        return ProfileDetail(
            id=found.id,
            config=config,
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
    file = find_sequence_file(config.sequence, project_root=project_root)
    if file is None:
        ids = sorted(s.id for s in scan_sequences(project_root=project_root).items)
        raise ConfigError(
            field="sequence",
            problem=(
                f"profile {found.id!r} names sequence {config.sequence!r}, which does not exist"
            ),
            fix=f"name one of: {', '.join(ids) or 'no sequence files found'}",
        )
    sequence = load_strict(load_sequence, file)
    check_calls(sequence, file)
    check_profile_steps(found.id, config, sequence, file, load_called)
    sequence = apply_profile_interface(found.id, config, sequence)
    steps = _views(sequence, file, "", found.id, config)
    return ProfileDetail(
        id=found.id,
        config=config,
        steps=steps,
        keys=[ProfileKeyMatch(key=key, matched=[key]) for key in config.steps],
    )


def list_instrument_assets_response(project_root: Path | None = None) -> InstrumentAssetsResponse:
    """Every instrument asset file: the assets that loaded and the files that did not."""
    scan = scan_instrument_assets(project_root=project_root)
    return InstrumentAssetsResponse(
        assets=[a.model_dump() for a in scan.items], problems=scan.problems
    )
