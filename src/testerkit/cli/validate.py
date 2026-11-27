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
    from testerkit.execution.sequence import check_sequence
    from testerkit.store import (
        definition_files,
        detect_file_type,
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
        for dirname in ("instruments", "assets", "parts", "stations", "fixtures", "sequences"):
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
                previews = check_sequence(load_sequence(f), f)
            except ValueError as exc:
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
