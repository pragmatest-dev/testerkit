"""``testerkit validate``, the part about profiles: each is laid over its sequence as a run
does it, and counted and checked there."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from testerkit.cli.validate_discovered import check_discovered
from testerkit.config_errors import ConfigError, with_file
from testerkit.copies import no_such_fixture, no_such_station
from testerkit.execution.phase_policy import policy_for, unlisted_phase_line
from testerkit.execution.profile_steps import (
    Layer,
    apply_profile_interface,
    check_profile,
    settings_in_words,
    settings_needing_sequence,
    skip_effects,
)
from testerkit.execution.profiles import mock_instruments_default
from testerkit.execution.sequence import (
    CallableCheck,
    ConnectionSets,
    StepVectors,
    StepWarning,
    UnsetParam,
    check_calls,
    check_sequence,
    load_called,
    sequences_run,
)
from testerkit.models.config_problem import FileWarning
from testerkit.models.sequence import SequenceStepConfig
from testerkit.prompts.core import auto_answers_active
from testerkit.store import (
    definition_files,
    find_sequence_file,
    load_fixture,
    load_sequence,
    load_strict,
    part_base_chain,
    scan_parts,
)

if TYPE_CHECKING:
    from testerkit.cli.validate import LoadTest
    from testerkit.models.project import ProfileConfig, ProjectConfig
    from testerkit.models.sequence import SequenceConfig
    from testerkit.models.station import StationDefinition


NOT_COUNTED = "not counted: the sequence has a problem"


@dataclass
class ProfileCheck:
    """What one profile's check says."""

    errors: list[Exception] = field(default_factory=list)
    previews: list[str] = field(default_factory=list)
    vectors: list[StepVectors] = field(default_factory=list)
    warnings: list[StepWarning] = field(default_factory=list)
    # The warnings about the profile itself; ``validate`` sets their file.
    file_warnings: list[FileWarning] = field(default_factory=list)
    # The params no value reaches, with the steps that need each one.
    noted: dict[UnsetParam, dict[str, None]] = field(default_factory=dict)


def settings_problems(
    root: Path, path: Path, profile: ProfileConfig, project: ProjectConfig
) -> list[Exception]:
    """What the profile names that the project does not have: its fixture and stations."""
    found: list[ConfigError] = []
    if profile.fixture:
        fixtures = definition_files(root / "fixtures", project_root=root)
        if profile.fixture not in {f.stem for f in fixtures}:
            missing = no_such_fixture("profile fixture", profile.fixture, fixtures)
            found.append(ConfigError(field="fixture", problem=missing.problem, fix=missing.fix))
    stations = definition_files(root / "stations", project_root=root)
    for listed in profile.stations or []:
        if listed not in {f.stem for f in stations}:
            missing = no_such_station("the profile's `stations:`", listed, stations)
            found.append(ConfigError(field="stations", problem=missing.problem, fix=missing.fix))
    return [with_file(error, path) for error in found]


def check_profile_file(
    root: Path,
    path: Path,
    profile: ProfileConfig,
    load_test: LoadTest,
    stations: list[tuple[StationDefinition, list[str]]],
    sequences: Mapping[Path, bool],
    project: ProjectConfig | None,
    on_file: Callable[[Path | None], None] = lambda _: None,
    connections: ConnectionSets | None = None,
    check_callable: CallableCheck | None = None,
) -> ProfileCheck:
    """The profile of *path*: what it names, and the sequence it lays itself over.
    *project* is ``None`` when the project's files do not load."""
    found = ProfileCheck()
    if project is not None:
        found.errors += settings_problems(root, path, profile, project)
    if profile.sequence:
        of_sequence = _against_sequence(
            root,
            path,
            profile,
            load_test,
            stations,
            sequences,
            on_file,
            connections,
            check_callable,
        )
        # An error that names no file is the profile's.
        found.errors += [
            with_file(e, path) if isinstance(e, ConfigError) else e for e in of_sequence.errors
        ]
        found.previews, found.vectors = of_sequence.previews, of_sequence.vectors
        found.warnings = of_sequence.warnings
        if not found.errors and profile.fixture:
            found.errors += _no_common_part(root, path, profile)
    elif profile.steps:
        roles = {
            role
            for station in _stations_of(profile, stations)
            if station is not None
            for role in station.instruments
        }
        check_discovered(root, path, profile, found, on_file, roles)
    if project is not None:
        found.previews += stand_in_notes(profile, project)
        found.file_warnings += _sequence_settings_warnings(path, profile, project)
        found.file_warnings += _unlisted_phase_warnings(path, profile, project)
        found.previews += [w.line() for w in found.file_warnings]
    return found


def _sequence_settings_warnings(
    path: Path, profile: ProfileConfig, project: ProjectConfig
) -> list[FileWarning]:
    """What the profile says about a sequence's run when nothing gives it one (Y333). A warning:
    `--sequence` can still give one, except to a profile with `steps:`."""
    keys = settings_needing_sequence(profile)
    # `default_sequence` gives way to a profile with `steps:` and no `sequence:`.
    if not keys or profile.sequence or (project.default_sequence and not profile.steps):
        return []
    named, need = settings_in_words(keys)
    fix = "add `sequence:` to the profile"
    if not profile.steps:
        fix += ", or start its runs with `--sequence`"
    return [
        FileWarning(
            file=str(path),
            field=keys[0] if len(keys) == 1 else None,
            problem=f"{named} {need} a sequence: a run of this profile without one is refused",
            fix=fix,
        )
    ]


def _unlisted_phase_warnings(
    path: Path, profile: ProfileConfig, project: ProjectConfig
) -> list[FileWarning]:
    """A profile's phase that ``phases:`` does not list runs (Y245); a mistyped one is worth a
    look."""
    line = unlisted_phase_line(profile.test_phase, project) if profile.test_phase else None
    if line is None:
        return []
    return [
        FileWarning(
            file=str(path),
            field="test_phase",
            problem=line,
            fix="correct the name, or list it under `phases:` in testerkit.yaml",
        )
    ]


def _no_common_part(root: Path, path: Path, profile: ProfileConfig) -> list[Exception]:
    """No part that a run could name is in the `parts:` of both the profile's fixture and its
    sequence, or a sequence that one calls (Y332). Nothing is said while a file does not load:
    its own line says why."""
    assert profile.sequence and profile.fixture
    sequence_file = find_sequence_file(profile.sequence, project_root=root)
    fixtures = definition_files(root / "fixtures", project_root=root)
    fixture_file = next((f for f in fixtures if f.stem == profile.fixture), None)
    if sequence_file is None or fixture_file is None:
        return []
    try:
        fixture = load_fixture(fixture_file)
        sequence = load_strict(load_sequence, sequence_file)
        chains = [
            part_base_chain(file) for file in definition_files(root / "parts", project_root=root)
        ]
    except ValueError:
        return []
    listing = [(f"fixture {profile.fixture!r}", fixture.parts)]
    listing += [(f"sequence {s.id!r}", s.parts) for s in sequences_run(sequence, sequence_file)]
    lists = [(name, parts) for name, parts in listing if parts is not None]
    known = {chain[0] for chain in chains}
    if len(lists) < 2 or any(not known.issuperset(parts) for _, parts in lists):
        return []
    if any(all(set(chain) & set(parts) for _, parts in lists) for chain in chains):
        return []
    said = ", ".join(f"{name}: {parts}" for name, parts in lists)
    return [
        ConfigError(
            file=path,
            field="parts",
            problem=f"no part is in every `parts:` list of this profile's run ({said})",
            fix="add a part to the lists that lack it, or choose another fixture or sequence",
        )
    ]


def stand_in_notes(profile: ProfileConfig, project: ProjectConfig) -> list[str]:
    """The mocks and auto answers that the profile's phase does not run with."""
    phase = profile.test_phase
    if phase is None:
        return []
    policy = policy_for(phase, project)
    on: list[str] = []
    if policy.setting("require_real_hardware", phase):
        on += ["mock instruments"] if mock_instruments_default(profile, project) else []
        on += [f"`steps.{key}.mocks`" for key, entry in profile.steps.items() if entry.mocks]
    if policy.setting("require_operator_answers", phase):
        on += ["auto answers"] if profile.use_auto_answers else []
    if not on:
        return []
    return [f"note: phase {phase!r} does not run with {', '.join(on)}"]


def _against_sequence(
    root: Path,
    path: Path,
    profile: ProfileConfig,
    load_test: LoadTest,
    stations: list[tuple[StationDefinition, list[str]]],
    sequences: Mapping[Path, bool],
    on_file: Callable[[Path | None], None],
    connections: ConnectionSets | None,
    check_callable: CallableCheck | None,
) -> ProfileCheck:
    """The profile of *path*, held to the sequence it names. *sequences* says of each
    sequence file of this validation, by its real path, whether it failed."""
    name = path.stem
    found = ProfileCheck()
    assert profile.sequence
    file = find_sequence_file(profile.sequence, project_root=root)
    if file is None:
        try:
            check_profile(name, profile, root)  # says which sequences there are
        except ValueError as exc:
            found.errors.append(exc)
        return found
    failed = sequences.get(file.resolve())
    on_file(file)
    try:
        sequence = load_strict(load_sequence, file)
        _tell_called(sequence, file, on_file)
        check_calls(sequence, file)
    except ValueError as exc:
        return _not_counted() if failed else ProfileCheck(errors=[exc])
    scan = scan_parts(project_root=root)
    parts = [] if scan.problems else scan.items
    theirs: list[Exception] = []
    passed = False
    for station in _stations_of(profile, stations):
        roles = set(station.instruments) if station is not None else None
        check = partial(
            check_sequence,
            sequence,
            file,
            load_test,
            roles,
            station.id if station is not None else "",
            parts=parts,
            connections=connections,
            check_callable=check_callable,
            noted=found.noted,
            auto_answers=profile.use_auto_answers or auto_answers_active(),
        )
        counted: list[StepVectors] = []
        warned: list[StepWarning] = []
        try:
            lines = check(counted=counted, warned=warned, layer=Layer(profile, name))
        except ValueError as exc:
            if _named(exc) == path.resolve():
                return ProfileCheck(errors=[exc])
            if not _has_it_too(check, exc):
                return ProfileCheck(errors=[_of_the_profile(exc, name, path)])
            theirs.append(exc)
        else:
            passed = True
            _merge(found, lines, counted, warned)
    if theirs:
        if failed:
            return _not_counted()
        # A station that cannot run the sequence at all says nothing about the profile,
        # unless the profile lists it or there is no other.
        if failed is None or profile.stations is not None or not passed:
            return ProfileCheck(errors=[theirs[0]])
    interfaced = apply_profile_interface(name, profile, sequence)
    found.previews += skip_lines(name, profile, interfaced, file)
    return found


def _tell_called(
    sequence: SequenceConfig, file: Path, on_file: Callable[[Path | None], None]
) -> None:
    """Tell *on_file* every sequence *sequence* calls, directly or through others."""
    found = {file}
    callers = [(sequence, file)]
    for caller, caller_file in callers:  # grows while it is walked
        for step in caller.all_steps:
            if isinstance(step, SequenceStepConfig):
                callee, callee_file = load_called(step, caller_file)
                if callee_file not in found:
                    found.add(callee_file)
                    on_file(callee_file)
                    callers.append((callee, callee_file))


def _not_counted() -> ProfileCheck:
    return ProfileCheck(previews=[NOT_COUNTED])


def _named(error: Exception) -> Path | None:
    file = error.file if isinstance(error, ConfigError) else None
    return None if file is None else file.resolve()


def _has_it_too(check: Callable[[], object], error: Exception) -> bool:
    """Whether the sequence gives *error* without the profile."""
    try:
        check()
    except ValueError as exc:
        return _what(exc) == _what(error)
    return False


def _what(error: Exception) -> tuple[str | None, str]:
    if isinstance(error, ConfigError):
        return error.field, error.problem
    return None, str(error)


def _of_the_profile(error: Exception, name: str, path: Path) -> Exception:
    """*error*, which is there only with the profile, as an error of the profile's file."""
    if not isinstance(error, ConfigError):
        return ConfigError(file=path, problem=f"profile {name!r}: {error}")
    said = error.problem
    if not said.startswith(f"profile {name!r}:"):
        said = f"profile {name!r}: {said}"
    return ConfigError(file=path, field=error.field, problem=said, fix=error.fix)


def skip_lines(
    name: str, profile: ProfileConfig | None, sequence: SequenceConfig, file: Path
) -> list[str]:
    """One line per step the skips knock out at run time, with its cause (Y218 (76), (77))."""
    effects = skip_effects(name, profile, sequence, file, load_called)
    return [
        *(f"{path}: skipped, {knock.why}" for path, knock in effects.knock_on.items()),
        *(f"{path}: not run, {why}" for path, why in effects.contained.items()),
    ]


def _stations_of(
    profile: ProfileConfig, stations: list[tuple[StationDefinition, list[str]]]
) -> list[StationDefinition | None]:
    """The stations the profile lists, or a base of which it lists, else every selectable one."""
    listed = profile.stations
    chosen = [s for s, chain in stations if listed is None or set(chain) & set(listed)]
    return [*chosen] or [None]


def _merge(
    found: ProfileCheck,
    lines: list[str],
    counted: list[StepVectors],
    warned: list[StepWarning],
) -> None:
    """One station's preview stands for all; a warning of any of them counts."""
    added = [n for n in lines if n.startswith("warning:") and n not in found.previews]
    found.previews = [*found.previews, *added] if found.previews else lines
    found.vectors = found.vectors or counted
    found.warnings = list(dict.fromkeys([*found.warnings, *warned]))
