"""YAML validation command."""

from __future__ import annotations

import json
from pathlib import Path

import click

from testerkit.cli.root import main


@main.command()
@click.argument("paths", nargs=-1, type=click.Path(exists=True))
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
    from testerkit.config_errors import ConfigError
    from testerkit.execution.profile_steps import check_profile
    from testerkit.execution.sequence import check_sequence
    from testerkit.pytest_plugin.step_code import code_layers, import_step_test
    from testerkit.store import (
        definition_files,
        detect_file_type,
        get_station,
        load_profile,
        load_project_config,
        load_sequence,
        scan_catalog_entries,
        scan_fixtures,
        scan_instrument_assets,
        scan_parts,
        scan_stations,
    )
    from testerkit.validation import validate_yaml

    root = Path.cwd()
    files: list[Path] = []
    if paths:
        for p in paths:
            p = Path(p)
            if p.is_dir():
                files.extend(definition_files(p, project_root=root))
            else:
                files.append(p)
    else:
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
        if project_yaml.exists():
            files.append(project_yaml)

    # Project-level checks: one id in two files, a project file shadowing a
    # shipped definition. Profile checks run when testerkit.yaml loads.
    project_errors: dict[Path, list[str]] = {}
    if not paths or any(Path(p).is_dir() for p in paths):
        for scan in (
            scan_stations(project_root=root),
            scan_fixtures(project_root=root),
            scan_parts(project_root=root),
            scan_instrument_assets(project_root=root),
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
                    project_errors.setdefault(file, []).append(str(error))

    if not paths or any(Path(p).is_dir() for p in paths):
        _check_default_sequence(root, project_errors)

    if not files:
        if as_json:
            click.echo(json.dumps({"files": [], "passed": 0, "failed": 0}))
        else:
            click.echo("No YAML files found.")
        return

    passed = 0
    failed = 0
    json_results = []

    for f in files:
        rel = f.relative_to(Path.cwd()) if f.is_relative_to(Path.cwd()) else f
        errors = validate_yaml(f, file_type=file_type)
        previews: list[str] = []
        if not errors and (file_type or detect_file_type(f)) == "sequence":
            try:
                station_id, station_roles = _station_roles(root, get_station, load_project_config)
                previews = check_sequence(
                    load_sequence(f),
                    f,
                    _test_loader(root, import_step_test, code_layers),
                    station_roles,
                    station_id,
                )
            except ValueError as exc:
                errors = [str(exc)]
        if not errors and (file_type or detect_file_type(f)) == "profile":
            try:
                check_profile(f.stem, load_profile(f), root)
            except (ConfigError, ValueError) as exc:
                errors = [str(exc)]
        if not errors:
            errors = project_errors.get(f.resolve(), [])
        if errors:
            if as_json:
                json_results.append({"file": str(rel), "status": "FAIL", "errors": errors})
            else:
                click.echo(click.style(f"{rel} FAIL", fg="red"))
                for err in errors:
                    click.echo(err)
            failed += 1
        else:
            if as_json:
                json_results.append({"file": str(rel), "status": "OK", "errors": []})
            else:
                click.echo(click.style(f"{rel} OK", fg="green"))
                for line in previews:
                    click.echo(f"  {line}")
            passed += 1

    if as_json:
        data = {"files": json_results, "passed": passed, "failed": failed}
        click.echo(json.dumps(data, indent=2))
    else:
        click.echo(f"\n{passed} passed, {failed} failed")
    if failed:
        raise SystemExit(1)


def _test_loader(root, import_step_test, code_layers):
    """A step's test and the configuration its markers carry, for ``check_sequence``."""

    def load(step):
        func, marks = import_step_test(step.test, root)
        return func, code_layers(marks, step.test)

    return load


def _station_roles(root, get_station, load_project_config):
    """The id and instrument roles of the project's default station; no roles when it has none."""
    try:
        station_id = load_project_config(root).default_station
    except ValueError:
        return "", None
    station = get_station(station_id, project_root=root) if station_id else None
    return (station_id or ""), (set(station.instruments) if station is not None else None)


def _check_default_sequence(root, project_errors):
    """``default_sequence`` in ``testerkit.yaml`` names a sequence file that exists."""
    from testerkit.config_errors import ConfigError
    from testerkit.store import load_project_config

    try:
        default = load_project_config(root).default_sequence
    except ValueError:
        return  # the project file itself does not load; validating testerkit.yaml reports that
    if not default:
        return
    found = [path.stem for path in (root / "sequences").glob("**/*.yaml")]
    if default in found:
        return
    error = ConfigError(
        file=root / "testerkit.yaml",
        field="default_sequence",
        problem=f"default_sequence {default!r} matches no sequence",
        fix=f"name an existing sequence ({', '.join(sorted(found)) or 'none found'}) "
        f"or add sequences/{default}.yaml",
    )
    project_errors.setdefault((root / "testerkit.yaml").resolve(), []).append(str(error))
