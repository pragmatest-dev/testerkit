"""YAML validation command."""

from __future__ import annotations

import importlib
import json
import os
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import nullcontext
from functools import cache, partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import click
from pydantic import BaseModel, Field

from testerkit.cli._common import argument
from testerkit.cli.root import main
from testerkit.config_errors import ConfigError, file_warnings_reported, raise_all, with_file
from testerkit.execution.sequence import StepVectors, StepWarning, UnsetParam, swept_names
from testerkit.models.config_problem import ConfigProblem, FileNote, FileWarning
from testerkit.models.enums import instrument_type_synonym
from testerkit.models.names_and_units import (
    near_condition_name,
    project_folder,
    reset_project_root,
    set_project_root,
)
from testerkit.models.test_config import FixtureConnection
from testerkit.prompts.core import auto_answers_active
from testerkit.schema_export import FileType
from testerkit.utils import pending
from testerkit.utils.ranges import names_like_a_range

if TYPE_CHECKING:
    from testerkit.cli.validate_kept import ProfilesRun
    from testerkit.execution.sequence import CallableCheck, CodeLayers
    from testerkit.models.asset import Asset
    from testerkit.models.part import PartDefinition
    from testerkit.models.project import ProfileConfig, ProjectConfig
    from testerkit.models.sequence import CodeStep, SequenceConfig
    from testerkit.models.station import StationDefinition

    LoadTest = Callable[[CodeStep], tuple[Callable[..., object] | None, CodeLayers]]
    # Raises what importing the driver path would; returns anything when it would not.
    FindDriver = Callable[[str], object]


@main.command()
@argument(
    "paths",
    nargs=-1,
    type=click.Path(exists=True),
    help="Files or folders to check; left out, the usual folders of the project.",
)
@click.option(
    "--type",
    "-t",
    "file_type",
    type=click.Choice(
        [
            "instrument",
            "part",
            "station",
            "fixture",
            "asset",
            "profile",
            "project",
            "sequence",
        ]
    ),
    default=None,
    help="Explicit file type (skips auto-detection).",
)
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def validate(paths, file_type, as_json):
    """Validate YAML configuration files.

    Checks instrument, part, station, fixture, asset, profile, sequence,
    and project YAML files against their Pydantic schemas and reports errors
    with field paths.

    If no paths given, scans standard directories in the current project.

    Examples:
        testerkit validate instruments/keysight_34461a.yaml
        testerkit validate assets/ --type asset
        testerkit validate instruments/ stations/
        testerkit validate sequences/
        testerkit validate
    """
    # The whole project's folder; paths stay relative to where they were typed.
    here = Path.cwd()
    report = validate_project(project_folder() or here, [here / p for p in paths], file_type)
    if as_json and (report.files or report.not_checked):
        click.echo(
            report.model_dump_json(
                indent=2, exclude_none=True, exclude={"files": {"__all__": {"previews"}}}
            )
        )
    elif as_json:
        click.echo(json.dumps({"files": [], "passed": 0, "failed": 0}))
    elif not report.files:
        click.echo("No YAML files found.")
    else:
        for result in report.files:
            color = "green" if result.status == "passed" else "red"
            click.echo(click.style(f"{result.file} {result.status}", fg=color))
            for err in result.errors:
                click.echo(err)
            for line in result.previews:
                click.echo(f"  {line}")
        if report.not_checked:
            click.echo(report.not_checked)
        click.echo(f"\n{report.passed} passed, {report.failed} failed")
    if report.failed:
        raise SystemExit(1)


class FileResult(BaseModel):
    """One validated file: ``status`` is ``passed`` or ``failed``.

    ``previews`` are the lines the terminal prints under it; ``warnings`` are its ``warning:``
    lines as data, and ``notes`` its ``note:`` lines about what may well be as intended.
    """

    file: str
    status: Literal["passed", "failed"]
    errors: list[str] = Field(default_factory=list)
    previews: list[str] = Field(default_factory=list)
    # The counts behind the sweep lines of ``previews``, for the editors.
    vectors: list[StepVectors] = Field(default_factory=list, exclude=True)
    warnings: list[FileWarning] = Field(default_factory=list)
    notes: list[FileNote] = Field(default_factory=list)
    # The warnings about steps, for the editors.
    step_warnings: list[StepWarning] = Field(default_factory=list, exclude=True)
    # The errors with their file, field and fix apart, for the editors.
    problems: list[ConfigProblem] = Field(default_factory=list, exclude=True)

    @classmethod
    def failure(
        cls,
        file: Path,
        path: Path,
        errors: Sequence[Exception],
        warnings: Sequence[FileWarning] = (),
    ) -> FileResult:
        """The result for a *path* that failed, shown as *file*."""
        from testerkit.validation import error_lines

        return cls(
            file=str(file),
            status="failed",
            errors=[line for error in errors for line in error_lines(error)],
            problems=[ConfigProblem.from_error(error, path) for error in errors],
            previews=[w.line(with_field=True) for w in warnings],
            warnings=list(warnings),
        )


class ValidationReport(BaseModel):
    """What ``testerkit validate --json`` prints; ``not_checked`` says why the rest was skipped."""

    files: list[FileResult] = Field(default_factory=list)
    passed: int = 0
    failed: int = 0
    not_checked: str | None = Field(default=None)


def validate_project(
    root: Path,
    paths: Sequence[Path] = (),
    file_type: FileType | None = None,
    load_test: LoadTest | None = None,
    find_driver: FindDriver | None = None,
    kept: ProfilesRun | None = None,
) -> ValidationReport:
    """Validate *paths* (relative ones against *root*), or the project's standard folders.

    The project is *root*: nothing reads or changes the working directory. *load_test* finds
    a sequence step's test, as ``check_sequence`` takes it, and *find_driver* a station
    role's driver class; without them the project's code is imported. *kept* answers for a
    profile that nothing it reads has changed since.
    """
    token = set_project_root(root)
    try:
        with file_warnings_reported():
            return _validate_project(root, paths, file_type, load_test, find_driver, kept)
    finally:
        reset_project_root(token)


def _validate_project(
    root: Path,
    paths: Sequence[Path],
    file_type: FileType | None,
    load_test: LoadTest | None,
    find_driver: FindDriver | None,
    kept: ProfilesRun | None,
) -> ValidationReport:
    from testerkit.cli.validate_profiles import check_profile_file, skip_lines
    from testerkit.execution.prompt_images import picture_problems
    from testerkit.execution.role_clashes import project_clashes
    from testerkit.execution.sequence import check_sequence
    from testerkit.pytest_plugin.step_code import code_layers, import_step_test
    from testerkit.store import (
        FILE_LOADERS,
        definition_files,
        detect_file_type,
        listed_parts,
        load_profile,
        load_project_file,
        load_sequence,
        load_station,
        scan_assets,
        scan_catalog_entries,
        scan_fixtures,
        scan_parts,
        scan_stations,
    )
    from testerkit.validation import every_error, yaml_errors

    files: list[Path] = []
    paths = [root / p for p in paths]  # an absolute path stays itself
    resolved_root = root.resolve()
    # Naming the project root checks the whole project, as leaving out paths does: walking
    # the root would also pick up YAML in .venv and other tool folders.
    whole_project = not paths or any(p.resolve() == resolved_root for p in paths)
    if whole_project:
        for dirname in (
            "instruments",
            "assets",
            "parts",
            "stations",
            "fixtures",
            "sequences",
            "profiles",
        ):
            files.extend(definition_files(root / dirname, project_root=root))
        # Also check testerkit.yaml in project root
        project_yaml = root / "testerkit.yaml"
        if pending.is_file(project_yaml):
            files.append(project_yaml)
    for p in paths:
        if p.resolve() == resolved_root:
            continue
        if p.is_dir():
            files.extend(definition_files(p, project_root=root))
        else:
            files.append(p)

    # Project-level checks: one id in two files, a project file shadowing a
    # shipped definition. A project file that does not load is reported on
    # ``testerkit.yaml`` alone: the scans read its units and names, so they wait.
    project_errors: dict[Path, list[Exception]] = {}
    scanning = not paths or any(p.is_dir() for p in paths)
    project_yaml = root / "testerkit.yaml"
    project_problem = _project_problem(root)
    if project_problem is not None:
        # Nothing else is checked: the scans and every file's checks read ``testerkit.yaml``.
        return ValidationReport(
            files=[
                FileResult.failure(
                    _relative(project_yaml, root),
                    project_yaml,
                    every_error(project_problem),
                )
            ],
            failed=1,
            not_checked="fix testerkit.yaml first; other files were not checked",
        )
    if scanning:
        try:
            for scan in (
                scan_stations(project_root=root),
                scan_fixtures(project_root=root),
                scan_parts(project_root=root),
                scan_assets(project_root=root, skip_broken_definitions=True),
                scan_catalog_entries(project_root=root),
            ):
                for problem in scan.problems:
                    file = Path(problem.file).resolve()
                    if file.is_relative_to(root.resolve()):
                        error = ConfigError(
                            file=Path(problem.file),
                            line=problem.line,
                            field=problem.field,
                            problem=problem.problem,
                            fix=problem.fix,
                        )
                        project_errors.setdefault(file, []).append(error)
            _check_duplicate_part_claims(root, project_errors)
        except ConfigError as exc:
            blamed = (exc.file or project_yaml).resolve()
            project_errors.setdefault(blamed, []).append(exc)

    # its own file alone too: what it names is looked for, without reading the other files
    if scanning or project_yaml.resolve() in [p.resolve() for p in paths]:
        _check_default_sequence(root, project_errors)
        _check_default_profile(root, project_errors)
        _check_default_definitions(root, project_errors)
    stations = _selectable_stations(root)
    connections = _fixture_connections(root)
    templates = _station_template_files(root)

    report = ValidationReport()

    kinds = [file_type or detect_file_type(f, project_root=root) for f in files]
    results: dict[int, FileResult] = {}
    sequences_failed: dict[Path, bool] = {}
    said: set[str] = set()  # the warnings about a test's markers that a file has shown
    project = _project_config(root) if "profile" in kinds else None
    # Imports the project's code, as finding a step's test does; an editor gives its own.
    check_callable = None if load_test else _callable_check(root)
    # Profiles last: what one says depends on what its sequence says.
    for index in sorted(range(len(files)), key=lambda i: kinds[i] == "profile"):
        f, kind = files[index], kinds[index]
        rel = _relative(f, root)
        # An error that opens with another file's path is that file's to report.
        errors = [
            err
            for err in yaml_errors(f, file_type=file_type, project_root=root)
            if not _belongs_elsewhere(err, f)
        ]
        previews: list[str] = []
        vectors: list[StepVectors] = []
        warnings: list[StepWarning] = []
        others: list[FileWarning] = []
        notes: list[FileNote] = []
        if not errors and kind == "sequence":
            from testerkit.execution.profile_steps import Layer

            try:
                profile_name, profile = run_profile(root)
                profile_roles = dict(profile.roles) if profile is not None else {}
                given = given_by_profile(profile, f.stem)
                # A run of a profile for this sequence says which values it still misses.
                applies = profile is not None and profile.sequence == f.stem
                noted: dict[UnsetParam, dict[str, None]] = {}
                of_profile_run: dict[UnsetParam, dict[str, None]] = {}
                profile_checked = applies
                answers = auto_answers_active() or bool(profile and profile.use_auto_answers)
                sequence = load_sequence(f)
                if sequence.parts is not None:
                    listed_parts(
                        sequence.parts, field=f"sequence {sequence.id!r} parts", project_root=root
                    )
                for station in _stations_for_run(root, stations) or [None]:
                    roles = set(station.instruments) if station is not None else None
                    counted: list[StepVectors] = []
                    warned: list[StepWarning] = []
                    check = partial(
                        check_sequence,
                        sequence,
                        f,
                        load_test or _test_loader(root, import_step_test, code_layers),
                        roles,
                        station.id if station is not None else "",
                        parts=_parts_of(root),
                        given=given,
                        connections=connections,
                        check_callable=check_callable,
                        auto_answers=answers,
                    )
                    lines = check(
                        profile_roles=profile_roles,
                        profile=profile_name,
                        counted=counted,
                        warned=warned,
                        profiled_limits=_limits_of_profile(profile, f.stem),
                        noted=noted,
                    )
                    if profile is not None and profile_checked:
                        try:
                            check(layer=Layer(profile, profile_name), noted=of_profile_run)
                        except ValueError:
                            profile_checked = False  # reported on the profile
                    warnings = list(dict.fromkeys([*warnings, *warned]))
                    # One station's preview stands for all; a warning of any of them counts.
                    added = [n for n in lines if n.startswith("warning:") and n not in previews]
                    previews = [*previews, *added] if previews else lines
                    vectors = vectors or counted
                if profile_checked:
                    noted = of_profile_run
                    still = {(step, one.field) for one, steps in noted.items() for step in steps}
                    warnings = [w for w in warnings if not w.note or (w.step, w.field) in still]
                notes = _unset_notes(root, noted)
                previews = [*previews, *(n.line(with_field=True) for n in notes)]
                previews = [*previews, *skip_lines("", None, sequence, f)]
                others = _unused_param_warnings(str(rel), sequence, f, profile, profile_name)
                previews += [w.line() for w in others]
            except ValueError as exc:
                errors = every_error(exc)
        if not errors and kind == "profile":
            try:
                profile = load_profile(f)
                check = partial(
                    check_profile_file,
                    root,
                    f,
                    profile,
                    load_test or _test_loader(root, import_step_test, code_layers),
                    [(station, chain) for _, station, chain in stations],
                    sequences_failed,
                    project,
                    connections=connections,
                    check_callable=check_callable,
                )
                if kept is None:
                    of_profile = check()
                else:
                    failed = _sequence_failed(root, profile, sequences_failed)
                    of_profile = kept.answer(root, f, profile, failed, check)
                errors = [one for e in of_profile.errors for one in every_error(e)]
                vectors, warnings = of_profile.vectors, of_profile.warnings
                notes = _unset_notes(root, of_profile.noted)
                previews = [*of_profile.previews, *(n.line(with_field=True) for n in notes)]
                others = [w.model_copy(update={"file": str(rel)}) for w in of_profile.file_warnings]
            except ConfigError as exc:
                errors = [
                    with_file(e, f) if isinstance(e, ConfigError) else e for e in every_error(exc)
                ]
            except ValueError as exc:
                errors = [exc]
        if not errors and kind == "part":
            try:
                _check_part(root, f)
            except ConfigError as exc:
                errors = every_error(exc)
        if not errors and kind == "fixture":
            try:
                _check_fixture_fits(root, f, stations)
            except ConfigError as exc:
                errors = [with_file(exc, f)]
            else:
                notes = _partly_connected_notes(str(rel), root, f)
        if not errors and kind == "station" and f.resolve() not in templates:
            try:
                _check_station_roles(f, root, find_driver)
            except ConfigError as exc:
                errors = every_error(exc)
            else:
                roles = load_station(f).instruments
                errors = list(project_clashes(root, f, roles))
        if not errors:
            errors = [
                err for err in project_errors.get(f.resolve(), []) if not _belongs_elsewhere(err, f)
            ]
        if not errors and kind == "asset":
            errors = _station_address_errors(root, f)
        # Only a file that passed everything else is known to load.
        if not errors and kind in ("sequence", "profile", "project"):
            # the project file alone: a broken profile is that file's to report
            definition = load_project_file(f.parent) if kind == "project" else FILE_LOADERS[kind](f)
            errors = [with_file(p, f) for p in picture_problems(definition, root)]
        if kind == "sequence":
            sequences_failed[f.resolve()] = bool(errors)
        # What the file writes is said of a file that failed too: it may be the reason.
        written = _written_name_warnings(str(rel), kind, f)
        if errors:
            results[index] = FileResult.failure(rel, f, errors, written)
            report.failed += 1
        else:
            # What a test's markers write is said once, whichever files run the test.
            in_tests = {w.line() for w in warnings if w.in_test}
            previews = [
                line
                for i, line in enumerate(previews)
                if line not in in_tests or (line not in said and line not in previews[:i])
            ]
            of_steps = [
                FileWarning(
                    file=str(rel),
                    field=w.in_test or w.field or f"steps.{w.step}",
                    problem=w.problem,
                    fix=w.fix,
                )
                for w in warnings
                if not w.note and (not w.in_test or w.line() not in said)
            ]
            of_steps = [w for i, w in enumerate(of_steps) if w not in of_steps[:i]]
            said |= in_tests
            results[index] = FileResult(
                file=str(rel),
                status="passed",
                previews=[
                    *previews,
                    *(w.line(with_field=True) for w in written),
                    # A fixture's notes; the others are in their previews already.
                    *(n.line() for n in notes if kind == "fixture"),
                ],
                vectors=vectors,
                warnings=[*of_steps, *others, *written],
                step_warnings=warnings,
                notes=notes,
            )
            report.passed += 1
    report.files = [results[index] for index in range(len(files))]
    return _without_echoes(report, root)


def _project_config(root: Path) -> ProjectConfig | None:
    """``testerkit.yaml`` with the profiles that load, since a profile that does not is
    reported on its own file and changes nothing else; ``None`` when ``testerkit.yaml``
    itself does not load."""
    from testerkit.store import load_project_file, scan_profiles

    try:
        project = load_project_file(root)
    except ValueError:
        return None
    for entry in scan_profiles(project_root=root).items:
        project.profiles[entry.id] = entry.config
    return project


def _sequence_failed(
    root: Path, profile: ProfileConfig, sequences_failed: dict[Path, bool]
) -> bool | None:
    """What this validation says of the sequence *profile* names; ``None`` when it says
    nothing."""
    from testerkit.store import find_sequence_file

    if not profile.sequence:
        return None
    file = find_sequence_file(profile.sequence, project_root=root)
    return None if file is None else sequences_failed.get(file.resolve())


def _relative(path: Path, root: Path) -> Path:
    """*path* relative to the project root when it is inside it."""
    return path.relative_to(root) if path.is_relative_to(root) else path


def _project_problem(root: Path) -> Exception | None:
    """What is wrong with ``testerkit.yaml`` itself, else ``None``.

    An error that blames another file (a profile that ``testerkit.yaml`` loads) is that
    file's to report.
    """
    from testerkit.models.names_and_units import project_names_and_units
    from testerkit.store import load_project_config

    path = (root / "testerkit.yaml").resolve()
    try:
        load_project_config(root)
        project_names_and_units()
    except ConfigError as exc:
        if exc.file is None or exc.file.resolve() == path:
            return exc
    except ValueError as exc:
        return exc
    return None


def _belongs_elsewhere(error: Exception, file: Path) -> bool:
    """The error opens with the path of a different file: that file reports it."""
    head, found, _ = str(error).partition(".yaml")
    named = Path(head + found)
    return bool(found) and named.is_absolute() and named.resolve() != file.resolve()


def _without_echoes(report: ValidationReport, root: Path) -> ValidationReport:
    """*report* without the errors that a file repeats from a file that failed with them.

    An error that names another file is left out only when that file's own result holds it.
    A file with no other error stays failed, since a run can't load it, and names that file.
    """
    from testerkit.validation import error_lines

    def key(problem: ConfigProblem) -> tuple[Path, str | None, str]:
        return Path(problem.file).resolve(), problem.field, problem.problem

    own = {
        key(p)
        for result in report.files
        for p in result.problems
        if Path(p.file).resolve() == (root / result.file).resolve()
    }
    for index, result in enumerate(report.files):
        here = (root / result.file).resolve()
        kept = [
            (line, problem)
            for line, problem in zip(result.errors, result.problems, strict=False)
            if Path(problem.file).resolve() == here or key(problem) not in own
        ]
        # An error that is not one line each, or has nothing to leave out, stays as it is.
        if len(result.errors) != len(result.problems) or len(kept) == len(result.errors):
            continue
        if not kept:
            named = sorted({_relative(Path(p.file), root).as_posix() for p in result.problems})
            waits = ConfigError(
                file=here, problem=f"fix {' and '.join(named)} first: this file needs it"
            )
            kept = [(line, ConfigProblem.from_error(waits, here)) for line in error_lines(waits)]
        report.files[index] = result.model_copy(
            update={
                "errors": [line for line, _ in kept],
                "problems": [problem for _, problem in kept],
            }
        )
    return report


def _check_duplicate_part_claims(root: Path, project_errors: dict[Path, list[Exception]]) -> None:
    """Two part files claiming one (part number, revision) fail, each naming the other (Y31)."""
    from testerkit.store import definition_files, load_part, select_part_file

    candidates = []
    for path in definition_files(root / "parts", project_root=root):
        try:
            candidates.append((path, load_part(path)))
        except ValueError:
            continue  # the scan reports a part that does not load
    claims: dict[tuple[str, str | None], list[tuple[Path, PartDefinition]]] = {}
    for path, part in candidates:
        if part.part_number:
            claims.setdefault((part.part_number.lower(), part.revision), []).append((path, part))
    for (part_number, revision), group in claims.items():
        if len(group) < 2:
            continue
        for first in group:
            ordered = [first, *(item for item in group if item is not first)]
            try:
                select_part_file(ordered, part_number, revision)
            except ConfigError as exc:
                project_errors.setdefault(first[0].resolve(), []).append(exc)


def _loaded_assets(root: Path) -> list[Asset]:
    """Every asset that loads. One that fails a cross-file check is in it: that check is
    reported on the asset's own file, and stops nothing else."""
    from testerkit.store import scan_assets

    return scan_assets(project_root=root, skip_broken_definitions=True).items


def _station_address_errors(root: Path, path: Path) -> list[Exception]:
    """What a station asset's file lacks for a run to use it: an address for a role."""
    from testerkit.models.asset import StationAsset
    from testerkit.store import station_address_error

    for asset in _loaded_assets(root):
        if asset.id == path.stem and isinstance(asset, StationAsset):
            error = station_address_error(asset, project_root=root)
            return [error] if error else []
    return []


def _station_template_files(root: Path) -> set[Path]:
    """The station files that are templates (base-only, no instance facts), resolved."""
    # Lazy imports in this module keep ``testerkit --help`` fast: the store and the driver
    # loader are only needed once a project is validated.
    from testerkit.store import definition_files, load_station, station_templates

    files = []
    for path in definition_files(root / "stations", project_root=root):
        try:
            load_station(path)
        except ValueError:
            continue  # a station that does not load is reported on its own file only
        files.append(path)
    templates = station_templates(files, assets=_loaded_assets(root), project_root=root)
    return {path.resolve() for path in templates}


def _check_station_roles(path: Path, root: Path, find_driver: FindDriver | None) -> None:
    """Every station role names a driver that loads or a resource to open, unless it says
    ``mock: true`` (Y218 (5), (23)); the error names the file that declares the role."""
    from testerkit.instruments.lifecycle import (
        has_something_to_open,
        no_driver_error,
        project_drivers,
        require_driver_class,
    )
    from testerkit.store import declaring_file, load_station, resolve_catalog_ref

    station = load_station(path)
    found: list[ConfigError] = []
    with project_drivers(root) if find_driver is None else nullcontext():
        for role, entry in station.instruments.items():
            if entry.mock is True:
                continue
            driver = entry.driver
            if not driver and entry.definition:
                definition = resolve_catalog_ref(entry.definition, project_root=root)
                driver = definition.driver if definition is not None else None
            try:
                if not has_something_to_open(driver, entry.resource_name):
                    raise no_driver_error(role)
                if driver:
                    require_driver_class(role, driver, find_driver)
            except ConfigError as exc:
                found.append(with_file(exc, declaring_file(path, role, kind="station")))
    raise_all(found)


def _selectable_stations(root: Path) -> list[tuple[Path, StationDefinition, list[str]]]:
    """Each station a run could select: its file, definition and ``base:`` chain."""
    from testerkit.store import (
        definition_files,
        load_station,
        station_base_chain,
        station_templates,
    )

    files = definition_files(root / "stations", project_root=root)
    try:
        templates = station_templates(files, assets=_loaded_assets(root), project_root=root)
        return [
            (path, load_station(path), station_base_chain(path))
            for path in files
            if path not in templates
        ]
    except ValueError:
        return []  # a station file that does not load is reported on that file


def given_by_profile(profile: ProfileConfig | None, sequence_id: str) -> dict[str, set[str]]:
    """By step path, the test arguments *profile* gives the steps of the sequence it runs."""
    if profile is None or profile.sequence != sequence_id:
        return {}
    return {
        path: {*entry.params, *entry.roles, *swept_names(entry.sweeps)}
        for path, entry in profile.steps.items()
    }


def _unset_notes(root: Path, noted: Mapping[UnsetParam, Collection[str]]) -> list[FileNote]:
    """The ``note:`` of each param that no value reaches, with the steps that need it."""
    return [
        FileNote(
            file=str(one.file.relative_to(root) if one.file.is_relative_to(root) else one.file),
            field=one.field,
            problem=one.problem(list(steps)),
            fix=one.fix,
        )
        for one, steps in noted.items()
    ]


def _limits_of_profile(profile: ProfileConfig | None, sequence_id: str) -> dict[str, set[str]]:
    """By step path, the limits *profile* sets on the steps of the sequence it runs."""
    if profile is None or profile.sequence != sequence_id:
        return {}
    return {path: set(entry.limits) for path, entry in profile.steps.items()}


def run_profile(root: Path) -> tuple[str, ProfileConfig | None]:
    """The name and profile a plain ``pytest`` run would use (Y156)."""
    from testerkit.execution.profiles import (
        ProfileError,
        resolve_active_profile,
        resolve_default_profile,
    )

    project = _project_config(root)
    if project is None:
        return "", None  # reported on testerkit.yaml
    try:
        name, profile = resolve_active_profile(
            resolve_default_profile(None, False, project), project
        )
    except ProfileError:
        return "", None  # reported on testerkit.yaml
    return (name or ""), profile


def _stations_for_run(root: Path, selectable) -> list[StationDefinition]:
    """The station a run would select; every selectable station when none is chosen (Y96)."""
    from testerkit.copies import choose_station
    from testerkit.store import definition_files, find_definition_file, load_station
    from testerkit.utils.paths import get_station_paths

    def resolve(value: str):
        for folder in get_station_paths(root):
            hit = find_definition_file(folder, value)
            if hit is not None:
                return hit
        return None

    files = definition_files(root / "stations", project_root=root)
    try:
        choice = choose_station(files, resolve, assets=_loaded_assets(root), project_root=root)
        if choice is not None:
            return [load_station(choice.path)]
    except ValueError:
        pass  # nothing selects one station, so the sequence must fit each of them
    return [station for _, station, _ in selectable]


def _callable_check(root: Path) -> CallableCheck:
    """What says that a ``callable:`` names no function of its module.

    Only one module file of the project that the name can mean, and that imports, says so for
    certain: a run has its own import paths, and may find another.
    """
    from testerkit.execution.limits import callable_path, missing_function_error
    from testerkit.instruments.lifecycle import project_drivers

    @cache
    def check(name: str) -> ConfigError | None:
        path = callable_path(name)
        if path is None:
            return None
        found = _module_files(root, path[0])
        if len(found) != 1:
            return None
        with project_drivers(root):
            try:
                module = importlib.import_module(path[0])
            except KeyboardInterrupt:
                raise
            except BaseException:  # noqa: BLE001 - also pytest.importorskip and sys.exit
                return None
            source = getattr(module, "__file__", None)
            if not source or Path(source).resolve() != found[0] or hasattr(module, path[1]):
                return None
        return missing_function_error(name)

    return check


def _module_files(root: Path, module: str) -> list[Path]:
    """The files under *root* that importing *module* could mean, from any import path."""
    *folders, name = module.split(".")
    wanted = {(*folders, f"{name}.py"), (*folders, name, "__init__.py")}
    found: list[Path] = []
    for folder, subfolders, files in os.walk(root.resolve()):
        subfolders[:] = [
            sub
            for sub in subfolders
            if not sub.startswith(".")
            and sub not in ("__pycache__", "site-packages", "node_modules")
            and not (Path(folder, sub) / "pyvenv.cfg").exists()
        ]
        parts = Path(folder).relative_to(root.resolve()).parts
        for file in files:
            if any((*parts, file)[-len(tail) :] == tail for tail in wanted):
                found.append(Path(folder, file))
    return found


def _parts_of(root: Path) -> list[PartDefinition]:
    """The parts a run can be of; none while a part does not load, since what one of them has
    is then not known."""
    from testerkit.store import scan_parts

    scan = scan_parts(project_root=root)
    return [] if scan.problems else scan.items


def _unused_param_warnings(
    shown: str,
    sequence: SequenceConfig,
    file: Path,
    profile: ProfileConfig | None,
    profile_name: str,
) -> list[FileWarning]:
    """The warnings a run of the sequence gives for params that nothing uses."""
    from testerkit.execution.profile_steps import Layer
    from testerkit.execution.sequence import unused_param_text, unused_params

    if profile is not None and profile.sequence == file.stem:
        try:
            sequence, _ = Layer(profile, profile_name).top(sequence)
        except ValueError:
            pass  # reported on the profile
    return [
        FileWarning(
            file=shown,
            field=f"params.{name}",
            problem=unused_param_text(name),
            fix="remove it from `params:`, or use it in a step",
        )
        for name in unused_params(sequence)
    ]


def _check_part(root: Path, file: Path) -> None:
    """Each characteristic's pins are under the part's ``pins:``, as a run checks them."""
    from testerkit.store import check_part_pins, load_part, scan_parts

    part = load_part(file)
    scan = scan_parts(project_root=root)
    if scan.problems or any(other.base == part.id for other in scan.items):
        return  # its pins may be only the common ones
    check_part_pins(part, file)


def _check_fixture_fits(root: Path, file: Path, selectable) -> None:
    """The fixture's pins are on its parts and its roles on its stations (Y69).

    Its stations are the selectable ones its ``stations:`` list names (a listed name also
    covers every station built on it), or every selectable station when it lists none.
    """
    from testerkit.store import check_fixture_against, load_fixture

    stations = [(station, chain) for _, station, chain in selectable]
    check_fixture_against(load_fixture(file), stations, project_root=root)


def _partly_connected_notes(shown: str, root: Path, file: Path) -> list[FileNote]:
    """The characteristics that the fixture connects at some of their pins and not at all of
    them: a loop over such a characteristic leaves the others out. The parts are the ones
    :func:`check_fixture_against` checks."""
    from testerkit.store import fixture_parts_to_check, load_fixture, scan_parts

    fixture = load_fixture(file)
    sites = [
        fixture.model_copy(update={"connections": fixture.site_connections(site)})
        for site in range(len(fixture.sites) or 1)
    ]
    parts = fixture_parts_to_check(fixture, None, project_root=root)
    if fixture.parts is None:
        wired = {c.uut_pin for s in sites for c in s.connections.values() if c.uut_pin}
        # Which part it is for is only known when exactly one has its pins.
        parts = [p for p in scan_parts(project_root=root).items if wired <= p.pins.keys()]
        if len(parts) != 1:
            return []

    # By characteristic and pins: the parts and sites that this holds for.
    found: dict[tuple[str, tuple[str, ...], tuple[str, ...]], tuple[dict, dict]] = {}
    for part in parts:
        for name, characteristic in part.characteristics.items():
            for index, site in enumerate(sites):
                connected: list[str] = []
                missing: list[str] = []
                for pin_id in characteristic.resolved_pins:
                    pin = part.pins.get(pin_id)
                    try:
                        connection = site.connection_for_pin(
                            pin_id, characteristic.function, pin.net if pin else None
                        )
                    except ConfigError:
                        connected.append(pin_id)  # by two: the loop says which to fix
                        continue
                    (connected if connection else missing).append(pin_id)
                if connected and missing:
                    of_parts, at_sites = found.setdefault(
                        (name, tuple(connected), tuple(missing)), ({}, {})
                    )
                    of_parts[part.id] = at_sites[index] = None

    notes = []
    for (name, wired_at, open_at), (of_parts, at_sites) in found.items():
        of = f" of part {_listed(list(of_parts))}" if len(parts) > 1 else ""
        where = ""
        if len(at_sites) < len(sites):
            numbers = _listed([str(i) for i in at_sites])
            where = f"at site{'s' if len(at_sites) > 1 else ''} {numbers}, "
        notes.append(
            FileNote(
                file=shown,
                field="connections",
                problem=(
                    f'{where}fixture "{file.stem}" connects {name}{of} at {_listed(wired_at)}, '
                    f"not at {_listed(open_at)}"
                ),
                fix=f"if that is not on purpose, connect {_listed(open_at)} under `connections:`",
            )
        )
    return notes


def _listed(names: Sequence[str]) -> str:
    """``a``, ``a and b`` or ``a, b and c``."""
    *first, last = names
    return f"{', '.join(first)} and {last}" if first else last


def _written_name_warnings(shown: str, kind: str | None, file: Path) -> list[FileWarning]:
    """The names *file* writes that are read as another, or are close to a declared one: a
    channel or pin name that looks like a range, an instrument type, and a condition name of
    a band's ``when:``. Read from the text, so a file that fails says them too. What a
    ``base:`` writes is the base's."""
    from testerkit.store import read_yaml

    try:
        content = read_yaml(file)
    except (OSError, ValueError):
        return []  # its error says so
    if not isinstance(content, dict):
        return []  # so does this one's
    said: list[tuple[str, tuple[str, str] | None]] = list(_range_like_names(kind, content))
    types: list[tuple[str, object]] = []
    if kind == "instrument":
        types = [("type", content.get("type"))]
    elif kind == "station" and isinstance(roles := content.get("instruments"), dict):
        types = [
            (f"instruments.{role}.type", entry.get("type"))
            for role, entry in roles.items()
            if isinstance(entry, dict)
        ]
    said += [(where, instrument_type_synonym(raw)) for where, raw in types if isinstance(raw, str)]
    said += [
        (where, near_condition_name(name))
        for where, name in _band_condition_names(content, step_lists=kind == "sequence")
    ]
    return [
        FileWarning(file=shown, field=where, problem=text[0], fix=text[1])
        for where, text in dict.fromkeys(said)
        if text
    ]


def _range_like_names(
    kind: str | None, content: dict[str, Any]
) -> Iterator[tuple[str, tuple[str, str]]]:
    """Each channel or pin name in *content* that looks like a range, with its key and what is
    said of it."""
    written: list[tuple[str, str, object]] = []
    if kind == "part" and isinstance(characteristics := content.get("characteristics"), dict):
        written = [
            (f"characteristics.{name}.pins", "pins", entry.get("pins"))
            for name, entry in characteristics.items()
            if isinstance(entry, dict)
        ]
    elif kind == "instrument" and isinstance(capabilities := content.get("capabilities"), list):
        written = [
            (
                f"capabilities.{entry.get('function')}.{entry.get('direction')}.channels",
                "channels",
                entry.get("channels"),
            )
            for entry in capabilities
            if isinstance(entry, dict)
        ]
    for where, key, value in written:
        for name in value if isinstance(value, list) else [value]:
            if isinstance(name, str) and (several := names_like_a_range(name)):
                fix = f"if you mean several, write the list: {key}: {several}"
                yield where, (f"{name!r} is read as one name", fix)


_STEP_LISTS = ("setup", "main", "steps", "cleanup")


def _band_condition_names(
    content: object, path: tuple[str, ...] = (), *, step_lists: bool = False
) -> Iterator[tuple[str, str]]:
    """Each name under the ``when:`` of a band in *content*, with the key that holds it. With
    *step_lists* (a sequence) a step is named by its name, as its errors name it."""
    if isinstance(content, dict):
        for key, value in content.items():
            if key == "when" and "bands" in path and isinstance(value, dict):
                for name in value:
                    yield ".".join([*path, key]), str(name)
            else:
                yield from _band_condition_names(value, (*path, str(key)), step_lists=step_lists)
    elif isinstance(content, list):
        steps = step_lists and len(path) == 1 and path[0] in _STEP_LISTS
        for index, item in enumerate(content):
            name = item.get("name") if steps and isinstance(item, dict) else None
            entry = name if isinstance(name, str) else str(index)
            yield from _band_condition_names(item, (*path, entry), step_lists=step_lists)


def _test_loader(root, import_step_test, code_layers):
    """A step's test and the configuration its markers carry, for ``check_sequence``."""
    from testerkit.execution.test_source import (
        limit_names,
        module_file,
        read_source,
        visible_fixtures,
    )
    from testerkit.models.sequence import ActionStep
    from testerkit.pytest_plugin.step_code import marks_of

    def load(step):
        func, marks = import_step_test(step.test, root, action=isinstance(step, ActionStep))
        code = code_layers(marks, step.test)
        # What the module or the class states and the test itself does not.
        code.shared_limits = limit_names(marks) - limit_names(marks_of(func))
        target, _, rest = step.test.partition("::")
        names = rest.split("::")
        try:
            file = module_file(target, root)
            if file is not None:
                owner = names[0] if len(names) == 2 else None
                code.fixtures = visible_fixtures(read_source(file), owner, root)
        except (LookupError, OSError, SyntaxError, ValueError):
            pass  # it imported: only its fixtures are not listed
        return func, code

    return load


def _check_default_profile(root, project_errors):
    """``default_profile`` in ``testerkit.yaml`` names a profile file."""
    from testerkit.execution.profiles import ProfileError, resolve_active_profile

    project = _project_config(root)
    if project is None:
        return  # the project file itself does not load; validating testerkit.yaml reports that
    try:
        resolve_active_profile(project.default_profile, project)
    except ProfileError as exc:
        name = project.default_profile
        if any(p.stem == name for p in pending.rglob(root / "profiles", "*.yaml")):
            return  # its own file says why it does not load
        error = ConfigError(
            file=root / "testerkit.yaml",
            field="default_profile",
            problem=str(exc),
            fix=f"name an existing profile, add profiles/{name}.yaml or remove `default_profile:`",
        )
        project_errors.setdefault((root / "testerkit.yaml").resolve(), []).append(error)


def _check_default_definitions(root: Path, project_errors: dict[Path, list[Exception]]) -> None:
    """``default_station`` and ``default_fixture`` name a definition, as a run resolves them."""
    from testerkit.copies import no_such_fixture, no_such_station
    from testerkit.store import definition_files, find_definition_file, load_project_file

    try:
        project = load_project_file(root)
    except ValueError:
        return  # the project file itself does not load; validating testerkit.yaml reports that
    for setting, kind, name, missing in (
        ("default_station", "stations", project.default_station, no_such_station),
        ("default_fixture", "fixtures", project.default_fixture, no_such_fixture),
    ):
        if not name:
            continue
        # A run resolves default_station as an id or as a path (resolve_id_or_path).
        path_shaped = "/" in name or name.endswith((".yaml", ".yml"))
        if setting == "default_station" and path_shaped:
            if (root / name).is_file():
                continue
        try:
            known = find_definition_file(root / kind, name) is not None
        except ConfigError:
            continue  # one id in two files: those files report it
        if known:
            continue
        files = definition_files(root / kind, project_root=root)
        error = with_file(missing(setting, name, files), root / "testerkit.yaml")
        project_errors.setdefault((root / "testerkit.yaml").resolve(), []).append(error)


def _fixture_connections(root: Path) -> list[dict[str, FixtureConnection]] | None:
    """The connections of each fixture, one set per site; ``None`` when a fixture does not
    load."""
    from testerkit.store import scan_fixtures

    scan = scan_fixtures(project_root=root)
    if scan.problems:
        return None
    try:
        return [
            fixture.site_connections(site)
            for fixture in scan.items
            for site in range(len(fixture.sites) or 1)
        ]
    except ConfigError:
        return None


def _check_default_sequence(root, project_errors):
    """``default_sequence`` in ``testerkit.yaml`` names a sequence file that exists."""
    from testerkit.store import load_project_file

    try:
        default = load_project_file(root).default_sequence
    except ValueError:
        return  # the project file itself does not load; validating testerkit.yaml reports that
    if not default:
        return
    found = [path.stem for path in pending.rglob(root / "sequences", "*.yaml")]
    if default in found:
        return
    error = ConfigError(
        file=root / "testerkit.yaml",
        field="default_sequence",
        problem=f"default_sequence {default!r} matches no sequence",
        fix=f"name an existing sequence ({', '.join(sorted(found)) or 'none found'}) "
        f"or add sequences/{default}.yaml",
    )
    project_errors.setdefault((root / "testerkit.yaml").resolve(), []).append(error)
