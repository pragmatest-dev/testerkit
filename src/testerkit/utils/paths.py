"""Centralized search path management for TesterKit resources.

This module provides a single source of truth for where different
resource types (parts, stations, instruments, etc.) are located.

All paths are relative to the project folder: the one holding ``testerkit.yaml``, at or
above the current folder (a run keeps the one it started with).
"""

from __future__ import annotations

import sys
from enum import StrEnum
from pathlib import Path

from testerkit.utils import pending


class ResourceType(StrEnum):
    """Types of resources in the TesterKit ecosystem."""

    PARTS = "parts"  # Part YAML files
    STATIONS = "stations"  # Station configurations
    INSTRUMENTS = "instruments"  # Instrument definitions
    ASSETS = "assets"  # Physical-unit asset files
    FIXTURES = "fixtures"  # Test fixture definitions
    TESTS = "tests"  # Test configurations
    SEQUENCES = "sequences"  # Sequence files


def _resolve_root(project_root: Path | None = None) -> Path:
    """*project_root*, else the project folder, else (no ``testerkit.yaml``) the current one."""
    if project_root is not None:
        return project_root
    # Lazy: the models package imports this module.
    from testerkit.models.names_and_units import project_folder

    return project_folder() or Path.cwd()


def make_importable(folder: Path) -> bool:
    """Put *folder* last in ``sys.path``, unless it is already in it. Says whether it was added.

    Last, so that no module in it hides one of pytest's ``pythonpath`` setting, an installed
    package or the standard library."""
    if str(folder) in sys.path:
        return False
    sys.path.append(str(folder))
    return True


def get_search_paths(
    resource_type: ResourceType,
    project_root: Path | None = None,
) -> list[Path]:
    """Get search paths for a resource type.

    Args:
        resource_type: Type of resource to find paths for.
        project_root: Project root directory. Defaults to the project folder.

    Returns:
        List containing the single path for this resource type, if it exists.
    """
    path = _resolve_root(project_root) / resource_type.value
    if pending.is_dir(path):
        return [path]
    return []


def get_all_search_paths(
    project_root: Path | None = None,
) -> dict[ResourceType, list[Path]]:
    """Get search paths for all resource types."""
    return {rt: get_search_paths(rt, project_root) for rt in ResourceType}


# Convenience aliases
def get_part_paths(project_root: Path | None = None) -> list[Path]:
    """Get search paths for part folders."""
    return get_search_paths(ResourceType.PARTS, project_root)


def get_station_paths(project_root: Path | None = None) -> list[Path]:
    """Get search paths for station configurations."""
    return get_search_paths(ResourceType.STATIONS, project_root)


def get_asset_paths(project_root: Path | None = None) -> list[Path]:
    """Get search paths for instrument asset files."""
    return get_search_paths(ResourceType.ASSETS, project_root)


def get_sequence_paths(project_root: Path | None = None) -> list[Path]:
    """Get search paths for sequence files."""
    return get_search_paths(ResourceType.SEQUENCES, project_root)


def get_fixture_paths(project_root: Path | None = None) -> list[Path]:
    """Get search paths for test fixtures."""
    return get_search_paths(ResourceType.FIXTURES, project_root)
