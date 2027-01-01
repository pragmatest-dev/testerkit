"""YAML file validation for all TesterKit config types."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import yaml
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.schema_export import FileType
from testerkit.store import FILE_LOADERS, detect_file_type, load_catalog_entry
from testerkit.utils import pending


def validate_yaml(
    path: Path,
    *,
    file_type: FileType | None = None,
    catalog_dir: Path | None = None,
    project_root: Path | None = None,
) -> list[str]:
    """Validate a single YAML file against its TesterKit schema.

    Args:
        path: Path to the YAML file.
        file_type: Explicit type to validate as. If None, auto-detects
            from the file's folder.
        catalog_dir: Root catalog directory (needed for catalog inheritance).
        project_root: The project the file belongs to (default: the working directory).

    Returns:
        List of error strings (empty means valid).
    """
    errors = yaml_errors(
        path, file_type=file_type, catalog_dir=catalog_dir, project_root=project_root
    )
    return [line for error in errors for line in error_lines(error)]


def yaml_errors(
    path: Path,
    *,
    file_type: FileType | None = None,
    catalog_dir: Path | None = None,
    project_root: Path | None = None,
) -> list[Exception]:
    """:func:`validate_yaml`, giving each failure as the exception raised."""
    resolved_type = file_type or detect_file_type(path, project_root=project_root)

    if resolved_type is None:
        if not pending.exists(path):
            return [ValueError(f"File not found: {path}")]
        return [
            ValueError(
                "Could not determine the file type: place the file under "
                "instruments/, parts/, stations/, fixtures/, assets/, profiles/ or sequences/"
            )
        ]

    if resolved_type == "instrument":
        return _run_loader(lambda p: load_catalog_entry(p, catalog_dir=catalog_dir), path)

    loader = FILE_LOADERS.get(resolved_type)
    if loader is None:
        return [ValueError(f"Unknown file type: {resolved_type!r}")]
    return _run_loader(loader, path)


def error_lines(exc: Exception) -> list[str]:
    """A failure as ``validate`` prints it."""
    if isinstance(exc, ValidationError):
        return _format_validation_error(exc)
    return [str(exc)]


def every_error(exc: Exception) -> list[Exception]:
    """Every problem behind *exc*."""
    if not isinstance(exc, ConfigError):
        return [exc]
    if exc.listed:
        return list(exc.listed)
    return [exc, *exc.also]


def _run_loader(loader: Callable, path: Path) -> list[Exception]:
    """Run a loader and return its failures."""
    try:
        loader(path)
        return []
    except (yaml.YAMLError, OSError, ValueError) as exc:
        return every_error(exc)


def _format_validation_error(exc: ValidationError) -> list[str]:
    """Format Pydantic ValidationError into readable strings."""
    errors = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e["loc"])
        msg = e["msg"]
        typ = e["type"]
        inp = e.get("input")
        inp_str = f", input_value={inp!r}" if inp is not None else ""
        errors.append(f"  {loc}\n    {msg} [type={typ}{inp_str}]")
    return errors
