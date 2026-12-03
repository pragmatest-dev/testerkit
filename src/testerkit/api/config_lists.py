"""Config list responses shared by the HTTP routes and the MCP list tool (Y144).

Each function scans every definition file of one kind and returns the entries that
loaded plus a ``problems`` entry for each file that did not.
"""

from __future__ import annotations

from pathlib import Path

from testerkit.api.responses import (
    FixturesListResponse,
    FixtureSummary,
    InstrumentAssetsResponse,
    InstrumentsListResponse,
    InstrumentSummary,
    LimitOrigin,
    PartsListResponse,
    ProfileDetail,
    ProfileKeyMatch,
    ProfilesListResponse,
    ProfileStepView,
    SequencesListResponse,
    SequenceSummary,
    StationsListResponse,
)
from testerkit.config_errors import ConfigError
from testerkit.matching.service import summarize_part
from testerkit.models.project import ProfileEntry
from testerkit.models.sequence import CallStep, SequenceConfig, SequenceStep, Step
from testerkit.store import (
    get_sequence,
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


def _walk_steps(sequence: SequenceConfig, prefix: str, root: Path | None, seen: tuple[str, ...]):
    """Every step path of *sequence* with its step and owning sequence (calls expanded)."""
    for step in sequence.steps:
        path = f"{prefix}{step.name}"
        yield path, step, sequence
        if isinstance(step, CallStep) and step.sequence not in seen:
            callee = get_sequence(step.sequence, project_root=root)
            if callee is not None:
                yield from _walk_steps(callee, f"{path}/", root, (*seen, step.sequence))


def _step_view(path: str, step: Step, owner: SequenceConfig, entry) -> ProfileStepView:
    overrides = sorted(entry.model_fields_set) if entry is not None else []
    limits: list[LimitOrigin] = []
    marks: list[str] = []
    if isinstance(step, SequenceStep):
        names = {*owner.limits, *step.limits, *(entry.limits if entry else {})}
        for name in sorted(names):
            if entry is not None and name in entry.limits:
                origin = "removed by profile" if entry.limits[name] is None else "profile"
            elif name in step.limits:
                origin = "step"
            else:
                origin = "sequence default"
            limits.append(LimitOrigin(name=name, origin=origin))
        marks = [
            next(iter(mark))
            for mark in [*owner.marks, *step.marks, *(entry.marks if entry else [])]
        ]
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
        overrides=overrides,
        limits=limits,
        marks=marks,
    )


def profile_detail(profile_id: str, project_root: Path | None = None) -> ProfileDetail | None:
    """One profile with its steps resolved against its sequence (the feed for every surface).

    A profile that names a sequence lists each step of it (calls expanded) with the limits
    and marks it ends up with and the layer each limit comes from, and what each ``steps:``
    key names. A profile without a sequence lists its keys only: they name discovered tests,
    matched when pytest collects. ``None`` when there is no such profile.
    """
    found = get_profile_entry(profile_id, project_root)
    if found is None:
        return None
    config = found.config
    sequence = get_sequence(config.sequence, project_root=project_root) if config.sequence else None
    if sequence is None:
        return ProfileDetail(
            id=found.id,
            config=config,
            steps=[],
            keys=[ProfileKeyMatch(key=key, matched=None) for key in config.steps],
        )
    walked = list(_walk_steps(sequence, "", project_root, (sequence.id,)))
    paths = {path for path, _, _ in walked}
    return ProfileDetail(
        id=found.id,
        config=config,
        steps=[_step_view(p, s, o, config.steps.get(p)) for p, s, o in walked],
        keys=[
            ProfileKeyMatch(key=key, matched=[key] if key in paths else []) for key in config.steps
        ],
    )


def list_instrument_assets_response(project_root: Path | None = None) -> InstrumentAssetsResponse:
    """Every instrument asset file: the assets that loaded and the files that did not."""
    scan = scan_instrument_assets(project_root=project_root)
    return InstrumentAssetsResponse(
        assets=[a.model_dump() for a in scan.items], problems=scan.problems
    )
