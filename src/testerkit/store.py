"""Centralized persistence for all TesterKit YAML config files.

Every consumer should call these functions instead of raw yaml.safe_load.
ONE module for all load/save/list/get/create operations.

Public interface — four verbs per entity:
    get_*(id) → Model | None       # Lookup by ID across search paths
    list_*() → list[Model]         # Discover all across search paths
    save_*(model) → None           # Write model to YAML (raises on error)
    create_*(...) → Model | None   # Create new, None if exists

Plus low-level load_*(path) for callers that already have a file path.

All public functions accept an optional `project_root: Path | None` parameter.
When None (the default), falls back to Path.cwd() for backwards compatibility.

Carve-outs from the four-verb pattern:

* ``load_project_config`` returns a default ``ProjectConfig(name="testerkit")``
  if ``testerkit.yaml`` is missing instead of raising; use ``load_project``
  for strict file-must-exist semantics.
* ``save_instrument_asset`` accepts an explicit ``target_path=`` so callers
  (CLI / MCP) can place files into typed subdirectories.

File name is the id: the loaders for stations, fixtures, parts and catalog
entries take the filename stem as the entity id. A definition file with an
``id:`` key raises ``ConfigError``.
"""

from __future__ import annotations

import copy
import os
import warnings
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from typing import Any, Protocol, TypeVar

import platformdirs
import yaml
from pydantic import BaseModel, ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

from testerkit.config_errors import (
    PROFILE_ADDOPTS_FIX,
    PROFILE_ADDOPTS_PROBLEM,
    PROFILE_CYCLE_FIX,
    PROFILE_UNKNOWN_PARENT_FIX,
    ConfigError,
    check_no_config_usefixtures,
    profile_cycle_problem,
    profile_unknown_parent_problem,
)
from testerkit.models.catalog import InstrumentDefinition
from testerkit.models.config_problem import (
    ConfigProblem,
    DefinitionScan,
    config_error_from_validation,
)
from testerkit.models.enums import InstrumentType
from testerkit.models.global_config import GlobalConfig
from testerkit.models.instrument_asset import InstrumentAssetFile
from testerkit.models.names_and_units import (
    NamesAndUnits,
    project_root_for,
)
from testerkit.models.part import PartDefinition
from testerkit.models.project import ProfileConfig, ProfileEntry, ProjectConfig
from testerkit.models.sequence import SequenceConfig
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition, is_param_ref
from testerkit.utils.generators import GENERATORS, OLD_GENERATOR_FIXES, generate
from testerkit.utils.paths import (
    _resolve_root,
    get_asset_paths,
    get_fixture_paths,
    get_part_paths,
    get_sequence_paths,
    get_station_paths,
)


class _HasId(Protocol):
    @property
    def id(self) -> str: ...


_T = TypeVar("_T", bound=_HasId)

_YAML_LOAD_ERRORS = (yaml.YAMLError, ValidationError, OSError, ValueError)


def _check_id_matches_filename(entity_id: str, path: Path) -> None:
    """Raise if the entity id disagrees with the YAML file's stem.

    Filename and id are required to agree so users can navigate the
    config directory without opening every file. Loaders fill the id
    from the stem when YAML omits ``id:``, so this check only fires when
    the user typed an explicit id that disagrees with the filename. If
    the schema ever moves to a database the filename layer goes away
    and this check becomes a no-op (no callers).
    """
    if entity_id != path.stem:
        raise ValueError(
            f"id mismatch in {path}: file declares id={entity_id!r} "
            f"but filename stem is {path.stem!r}. "
            f"Rename the file or fix the id field so they agree."
        )


_M = TypeVar("_M", bound=BaseModel)


def id_key_error(entity_id: str, file: Path | None = None) -> ConfigError:
    """The error for a definition that carries an ``id:`` key; the file name is the id."""
    return ConfigError(
        file=file,
        field="id",
        problem="definitions have no id key; the file name is the id",
        fix=f"delete the 'id:' line — this file's id is '{entity_id}'",
    )


def _validate_with_filename_id(model_cls: type[_M], data: dict[str, Any], path: Path) -> _M:
    """Validate a definition; its id is the file name stem and an ``id:`` key is an error."""
    if "id" in data:
        raise id_key_error(path.stem, path)
    try:
        with project_root_for(path):
            return model_cls.model_validate({"id": path.stem} | data)
    except ValidationError as exc:
        raise config_error_from_validation(exc, path) from exc


def _validate_with_declared_id(model_cls: type[_M], data: dict[str, Any], path: Path) -> _M:
    """Fill ``id`` from the file name stem if absent, validate, then assert agreement."""
    with project_root_for(path):
        entity = model_cls.model_validate({"id": path.stem} | data)
    entity_id = entity.id  # type: ignore[attr-defined]
    _check_id_matches_filename(entity_id, path)
    return entity


__all__ = [
    "load_strict",
    # Browsing scans
    "scan_catalog_entries",
    "scan_fixtures",
    "scan_instrument_assets",
    "scan_parts",
    "scan_profiles",
    "scan_stations",
    # Catalog
    "create_catalog_entry",
    "find_by_model",
    "find_catalog_dirs",
    "get_catalog_entry",
    "list_catalog_entries",
    "load_catalog_entry",
    "load_catalog_from_directory",
    "resolve_catalog_ref",
    "save_catalog_entry",
    # Fixture
    "check_fixture_fit",
    "fixture_parts_to_check",
    "create_fixture",
    "get_fixture",
    "list_fixtures",
    "load_fixture",
    "save_fixture",
    # Instrument asset
    "get_instrument_asset",
    "list_instrument_assets",
    "load_instrument_asset",
    "load_instrument_files",
    "save_instrument_asset",
    # Part
    "create_part",
    "find_part",
    "get_part",
    "list_parts",
    "load_part",
    "load_profile",
    "save_part",
    "select_part_file",
    # Project
    "load_project",
    "load_project_config",
    "load_names_and_units",
    # Sequence
    "get_sequence",
    "list_sequences",
    "load_sequence",
    # Station
    "create_station",
    "find_station_config",
    "get_station",
    "list_stations",
    "load_station",
    "station_base_chain",
    "part_base_chain",
    "station_templates",
    "merge_definition",
    "save_station",
    # YAML formatting
    "dump_yaml",
    "format_file",
    "format_file_inplace",
    "read_yaml",
    "read_yaml_line",
    "remove_project_key",
    # Generic helpers
    "check_definition_ids",
    "definition_files",
    "detect_file_type",
    "expand_ranges",
    "find_definition_file",
    "id_key_error",
    "kind_yaml_files",
    "normalize_and_check_instrument_types",
]

# =============================================================================
# Internal helpers
# =============================================================================


class _StrictLoader(yaml.SafeLoader):
    """``SafeLoader`` that rejects a map key repeated at one level."""

    config_file: Path | None = None

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen: set[Any] = set()
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                continue
            try:
                key = self.construct_object(key_node, deep=True)
                hash(key)
            except TypeError:
                continue
            if key in seen:
                raise ConfigError(
                    file=self.config_file,
                    line=key_node.start_mark.line + 1,
                    field=str(key),
                    problem="duplicate key",
                    fix=f"keep one '{key}:' entry",
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def _load_yaml_text(text: str, file: Path) -> Any:
    """Parse YAML text with the strict loader."""
    loader = _StrictLoader(text)
    loader.config_file = file
    try:
        return loader.get_single_data()
    finally:
        loader.dispose()


def read_yaml(path: Path, *, hold_sweeps: bool = False) -> dict[str, Any]:
    """Read a YAML file and return parsed dict (or empty dict).

    A map key repeated at one level raises :class:`ConfigError` with the
    file, line and key. Generator mappings (``{linear: {...}}`` and
    friends) are expanded in place before the result is handed to callers;
    with ``hold_sweeps`` the ones under a ``sweeps`` key stay as written.
    See :func:`expand_ranges` below for the supported keys.
    """
    loaded = _load_yaml_text(path.read_text(), path) or {}
    return expand_ranges(loaded, path, hold_sweeps=hold_sweeps)


def read_yaml_line(path: Path, key_path: list[str | int]) -> int | None:
    """Return the 1-based line of the node at ``key_path``, or ``None``.

    ``key_path`` is a list of mapping keys and list indexes, e.g.
    ``["phases", "production", "require", 2]``. The file is composed with the
    strict loader's node tree, so no values are constructed.
    """
    loader = _StrictLoader(path.read_text())
    try:
        node = loader.get_single_node()
    finally:
        loader.dispose()
    for step in key_path:
        if node is None:
            return None
        if isinstance(node, yaml.MappingNode) and isinstance(step, str):
            found = None
            for key_node, value_node in node.value:
                if key_node.value == step:
                    found = value_node
            node = found
        elif isinstance(node, yaml.SequenceNode) and isinstance(step, int):
            node = node.value[step] if 0 <= step < len(node.value) else None
        else:
            return None
    return None if node is None else node.start_mark.line + 1


_KIND_FOLDERS: dict[str, str] = {
    "instruments": "instrument",
    "parts": "part",
    "stations": "station",
    "fixtures": "fixture",
    "assets": "asset",
    "profiles": "profile",
    "sequences": "sequence",
}


def _is_skipped(inside: tuple[str, ...]) -> bool:
    """Whether the loaders skip a file at *inside* (its path below the kind folder).

    ``_``-prefixed files are never definitions.
    """
    return inside[-1].startswith("_")


def kind_yaml_files(kind_dir: Path) -> Iterator[Path]:
    """Iterate the definition files below one kind folder, sorted, subfolders included.

    The one walk behind every list, get, scan, run lookup and ``validate``.
    Yields nothing if *kind_dir* does not exist.
    """
    if not kind_dir.is_dir():
        return
    if kind_dir.name == "stations" and any((kind_dir / "types").glob("*.yaml")):
        raise ConfigError(
            file=kind_dir / "types",
            problem="station types were removed",
            fix=(
                "move the shared roles into a station definition and use `base:`; "
                "delete stations/types/"
            ),
        )
    for yaml_file in sorted(kind_dir.rglob("*.yaml")):
        if not _is_skipped(yaml_file.relative_to(kind_dir).parts):
            yield yaml_file


def definition_files(directory: Path, *, project_root: Path | None = None) -> list[Path]:
    """The YAML files below *directory* that the loaders would read.

    Files outside every kind folder of the project are kept: ``validate``
    reports each of them as having no kind.
    """
    root = _resolve_root(project_root).resolve()
    files: list[Path] = []
    for yaml_file in sorted(directory.rglob("*.yaml")):
        try:
            parts = yaml_file.resolve().relative_to(root).parts
        except ValueError:
            files.append(yaml_file)
            continue
        if parts[0] in _KIND_FOLDERS and _is_skipped(parts[1:]):
            continue
        files.append(yaml_file)
    return files


def detect_file_type(path: Path, *, project_root: Path | None = None) -> str | None:
    """Return the file's kind, decided by its folder and never by its content.

    The kind is that of the folder directly under the project root
    (``instruments``, ``parts``, ``stations``, ``fixtures``, ``assets``,
    ``profiles`` or ``sequences``); a file named ``testerkit.yaml`` is the ``project``. A file
    outside the project root or outside those folders returns ``None``. The result is a
    :data:`FILE_LOADERS` key.
    """
    resolved = path.resolve()
    if resolved.name == "testerkit.yaml":
        return "project"
    try:
        parts = resolved.relative_to(_resolve_root(project_root).resolve()).parts
    except ValueError:
        return None
    if len(parts) < 2:
        return None
    return _KIND_FOLDERS.get(parts[0])


def _find_yaml_files(search_paths: list[Path]) -> Iterator[Path]:
    """Iterate the definition files of every kind folder in *search_paths*."""
    for search_dir in search_paths:
        yield from kind_yaml_files(search_dir)


def _resolve_save_path(
    entity_id: str,
    search_paths: list[Path],
    default_dir_name: str,
    project_root: Path | None,
) -> Path:
    """Find existing file for entity, or pick a writable directory, or create default."""
    # 1. Find existing file
    for existing in _find_yaml_files(search_paths):
        if existing.stem == entity_id:
            return existing

    # 2. Use first existing directory
    for search_dir in search_paths:
        if search_dir.exists():
            return search_dir / f"{entity_id}.yaml"

    # 3. Create default directory
    root = _resolve_root(project_root)
    default_dir = root / default_dir_name
    default_dir.mkdir(exist_ok=True)
    return default_dir / f"{entity_id}.yaml"


def _write_model(path: Path, model_data: dict[str, Any]) -> None:
    """Write a model dict to YAML using TesterKit formatting conventions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_yaml(model_data))


_DUPLICATE_FIX = (
    "rename one file; to vary a shipped definition give it a new file name and `base: <id>`"
)


def load_strict(loader: Callable[[Path], _T], path: Path) -> _T:
    """Load one definition file; any failure is a ``ConfigError`` naming the file."""
    try:
        return loader(path)
    except ConfigError:
        raise
    except ValidationError as exc:
        raise config_error_from_validation(exc, path) from exc
    except _YAML_LOAD_ERRORS as exc:
        raise ConfigError(problem=str(exc), file=path) from exc


def _validate_yaml_file(model_cls: type[_M], path: Path) -> _M:
    """Read *path* and validate it as *model_cls*; a schema or syntax error is a ``ConfigError``."""
    try:
        with project_root_for(path):
            return model_cls.model_validate(read_yaml(path))
    except ValidationError as exc:
        raise config_error_from_validation(exc, path) from exc
    except yaml.YAMLError as exc:
        raise ConfigError(problem=str(exc), file=path) from exc


def _duplicate_error(kind: str, entity_id: str, first: Path, second: Path) -> ConfigError:
    return ConfigError(
        problem=f"{kind} id {entity_id!r} is also defined in {second}",
        file=first,
        fix=_DUPLICATE_FIX,
    )


def _unique_or_raise(pairs: list[tuple[_T, Path]], kind: str) -> list[_T]:
    """Return the entities; raise when two files resolve to one id."""
    first_seen: dict[str, Path] = {}
    for entity, path in pairs:
        if entity.id in first_seen:
            raise _duplicate_error(kind, entity.id, first_seen[entity.id], path)
        first_seen[entity.id] = path
    return [entity for entity, _ in pairs]


def check_definition_ids(project_root: Path) -> None:
    """Raise ``ConfigError`` when two definition files of one kind share an id.

    The file name is the id, so the check reads file names only: nothing is loaded.
    The kinds are the folders of ``_KIND_FOLDERS`` that hold one definition per file
    (assets are instrument asset files, checked by their own loaders).
    """
    for folder, kind in _KIND_FOLDERS.items():
        if folder == "assets":
            continue
        first_seen: dict[str, Path] = {}
        for path in kind_yaml_files(project_root / folder):
            if path.stem in first_seen:
                raise _duplicate_error(kind, path.stem, first_seen[path.stem], path)
            first_seen[path.stem] = path


def _unique_hit(search_paths: list[Path], entity_id: str, kind: str) -> Path | None:
    """The one file ``<dir>/**/<entity_id>.yaml`` in *search_paths*; two raise ``ConfigError``."""
    hits = [f for f in _find_yaml_files(search_paths) if f.stem == entity_id]
    if len(hits) > 1:
        raise _duplicate_error(kind, entity_id, hits[0], hits[1])
    return hits[0] if hits else None


def find_definition_file(kind_dir: Path, entity_id: str) -> Path | None:
    """Return the file ``<kind_dir>/**/<entity_id>.yaml``, or ``None``.

    The file name is the id. The same id in two files raises ``ConfigError``
    naming both. Runs use it to resolve ``--station`` / ``--fixture``.
    """
    return _unique_hit([kind_dir], entity_id, _KIND_FOLDERS.get(kind_dir.name, "definition"))


def _get_by_id(
    entity_id: str,
    loader: Callable[[Path], _T],
    search_paths: list[Path],
    kind: str,
) -> _T | None:
    """Look up a YAML-backed entity by id.

    A file that fails to load raises ``ConfigError``; the same id in two files
    raises ``ConfigError`` naming both.
    """
    hit = _unique_hit(search_paths, entity_id, kind)
    return load_strict(loader, hit) if hit else None


def _find_existing_path(
    entity_id: str,
    loader: Callable[[Path], _T],
    yaml_files: Iterator[Path],
) -> Path | None:
    """Find the YAML file whose loaded entity matches ``entity_id``.

    Used by save_* functions that need to overwrite the existing on-disk
    file for an entity rather than creating a new one. Accepts an explicit
    iterator so callers using nested layouts (e.g. parts) can supply
    rglob output.
    """
    for yaml_file in yaml_files:
        try:
            if loader(yaml_file).id == entity_id:
                return yaml_file
        except _YAML_LOAD_ERRORS:
            continue
    return None


def _list_all(
    loader: Callable[[Path], _T],
    search_paths: list[Path],
    kind: str,
) -> list[_T]:
    """Discover all entities across *search_paths*; any broken file or duplicate id raises."""
    pairs = [(load_strict(loader, f), f) for f in _find_yaml_files(search_paths)]
    return _unique_or_raise(pairs, kind)


# =============================================================================
# Project
# =============================================================================


@dataclass
class _MergedProfiles:
    """The profiles of one project: inline and per file, with the files that did not merge."""

    profiles: dict[str, ProfileConfig]
    files: dict[str, Path]
    errors: list[ConfigError]


def _merge_profiles(project_file: Path, inline: Mapping[str, ProfileConfig]) -> _MergedProfiles:
    """Merge the *inline* profiles of ``testerkit.yaml`` with ``profiles/<name>.yaml`` beside it.

    A profile file that does not load, or whose name an inline profile already
    has, is an error and is left out of the merge.
    """
    merged = _MergedProfiles(dict(inline), dict.fromkeys(inline, project_file), [])
    profiles_dir = project_file.parent / "profiles"
    if not profiles_dir.is_dir():
        return merged
    for yaml_path in sorted(profiles_dir.glob("*.yaml")):
        name = yaml_path.stem
        if name in inline:
            merged.errors.append(
                ConfigError(
                    file=yaml_path,
                    field="profiles",
                    problem=f"profile {name!r} is also declared in {project_file}",
                    fix=_DUPLICATE_FIX,
                )
            )
            continue
        try:
            merged.profiles[name] = _validate_yaml_file(ProfileConfig, yaml_path)
        except _YAML_LOAD_ERRORS as exc:
            merged.errors.append(
                exc
                if isinstance(exc, ConfigError)
                else ConfigError(problem=str(exc), file=yaml_path)
            )
            continue
        merged.files[name] = yaml_path
    return merged


def load_project(path: Path) -> ProjectConfig:
    """Load and validate a testerkit.yaml project config file.

    Also discovers one-file-per-profile YAMLs under ``<project_root>/profiles/``
    and merges them into ``project.profiles`` keyed by filename stem. Every
    profile is checked, selected or not: a name conflict between an inline
    ``testerkit.yaml: profiles:`` entry and a ``profiles/*.yaml`` file, an
    ``addopts:`` key, an ``extends:`` cycle, or an unknown parent each raise
    :class:`ConfigError`.
    """
    project = _validate_yaml_file(ProjectConfig, path)
    merged = _merge_profiles(path, project.profiles)
    if merged.errors:
        raise merged.errors[0]
    project.profiles.update(merged.profiles)
    _check_profiles(project.profiles, merged.files)
    return project


def load_profile(path: Path) -> ProfileConfig:
    """Load and validate one ``profiles/<name>.yaml`` file, with the project's profile checks.

    The profile joins the profiles of the ``testerkit.yaml`` next to its
    ``profiles/`` folder. Only this file's problems are raised: a name
    conflict, a schema or syntax error, ``addopts:``, config ``usefixtures``,
    or an ``extends:`` cycle or unknown parent on its own chain.
    """
    project_file = path.parent.parent / "testerkit.yaml"
    inline = (
        _validate_yaml_file(ProjectConfig, project_file).profiles if project_file.exists() else {}
    )
    merged = _merge_profiles(project_file, inline)
    resolved = path.resolve()
    for error in merged.errors:
        if error.file is not None and error.file.resolve() == resolved:
            raise error
    profile = merged.profiles.get(path.stem) or _validate_yaml_file(ProfileConfig, path)
    profiles = {**merged.profiles, path.stem: profile}
    files = {**merged.files, path.stem: path}
    error = _own_profile_error(path.stem, profile, path) or _profile_chain_error(
        path.stem, profiles, files
    )
    if error is not None:
        raise error
    return profile


def _own_profile_error(name: str, profile: ProfileConfig, file: Path | None) -> ConfigError | None:
    """The ``addopts:`` or config ``usefixtures`` error of one profile, if it has one."""
    try:
        if "addopts" in profile.runner:
            raise ConfigError(
                file=file,
                field="runner.addopts",
                problem=PROFILE_ADDOPTS_PROBLEM,
                fix=PROFILE_ADDOPTS_FIX,
            )
        check_no_config_usefixtures(profile, file)
    except ConfigError as exc:
        return exc
    return None


def _profile_chain_error(
    name: str, profiles: Mapping[str, ProfileConfig], files: Mapping[str, Path]
) -> ConfigError | None:
    """The cycle or unknown-parent error on the ``extends`` chain starting at *name*."""
    visited: list[str] = []
    current: str | None = name
    while current is not None:
        if current in visited:
            return ConfigError(
                file=files.get(visited[-1]),
                field="extends",
                problem=profile_cycle_problem(visited + [current]),
                fix=PROFILE_CYCLE_FIX,
            )
        visited.append(current)
        parent = profiles[current].extends
        if parent is not None and parent not in profiles:
            return ConfigError(
                file=files.get(current),
                field="extends",
                problem=profile_unknown_parent_problem(current, parent),
                fix=PROFILE_UNKNOWN_PARENT_FIX,
            )
        current = parent
    return None


def _check_profiles(
    profiles: Mapping[str, ProfileConfig], files: Mapping[str, Path] | None = None
) -> None:
    """Raise :class:`ConfigError` for a profile with ``addopts:``, a cycle or an unknown parent."""
    files = files or {}
    for name, profile in profiles.items():
        error = _own_profile_error(name, profile, files.get(name))
        if error is not None:
            raise error
    for name in profiles:
        error = _profile_chain_error(name, profiles, files)
        if error is not None:
            raise error


def load_project_config(project_root: Path | None = None) -> ProjectConfig:
    """Load ``testerkit.yaml`` from a project root.

    Args:
        project_root: Project root directory. If None, defaults to cwd.

    Returns:
        Validated ProjectConfig model, or a default ``ProjectConfig(name="testerkit")``
        if ``testerkit.yaml`` is not present in the resolved root.
    """
    path = _resolve_root(project_root) / "testerkit.yaml"
    if not path.exists():
        return ProjectConfig(name="testerkit")
    return load_project(path)


def load_names_and_units() -> NamesAndUnits:
    """Load the shipped units file."""
    return _validate_yaml_file(
        NamesAndUnits, Path(__file__).parent / "models" / "names_and_units.yaml"
    )


# =============================================================================
# Global config: load / save (singleton file at <global-home>/config.yaml)
# =============================================================================


def load_global_config(path: Path) -> GlobalConfig:
    """Load the global ``config.yaml``, or a default ``GlobalConfig()`` if absent.

    Callers resolve ``path`` themselves (``<global-home>/config.yaml`` —
    see ``testerkit.data.data_dir``) rather than this module knowing about
    the global home, mirroring the low-level ``load_*(path)`` carve-out
    documented above.
    """
    if not path.exists():
        return GlobalConfig()
    return _validate_yaml_file(GlobalConfig, path)


def save_global_config(config: GlobalConfig, path: Path) -> None:
    """Write the global config YAML, creating parent dirs as needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_yaml(config.model_dump(mode="json", exclude_none=True)))


# =============================================================================
# Station: load / get / list / save / create
# =============================================================================


_STATION_KEYED_MAPS = ("instruments",)


def merge_definition(
    base: dict[str, Any],
    variant: dict[str, Any],
    keyed_maps: tuple[str, ...],
) -> dict[str, Any]:
    """The one ``base:`` merge rule (Y78): *variant* applied on top of *base*.

    Each key in *keyed_maps* merges by entry name: the same name replaces the
    inherited entry whole, a new name adds, and ``name: null`` removes (removing
    a name the base lacks is a ``ConfigError``). Every other key the variant
    states — plain values and lists — replaces the base's whole; keys it does
    not state are inherited. A keyed map the variant writes as something other
    than a mapping is left for the model to reject.
    """
    merged = {**copy.deepcopy(base), **copy.deepcopy(variant)}
    for key in keyed_maps:
        variant_map = variant.get(key)
        if not isinstance(variant_map, dict):
            continue
        base_map = base.get(key)
        entries = copy.deepcopy(base_map) if isinstance(base_map, dict) else {}
        for name, entry in variant_map.items():
            if entry is not None:
                entries[name] = copy.deepcopy(entry)
            elif name in entries:
                del entries[name]
            else:
                raise ConfigError(
                    field=f"{key}.{name}",
                    problem=f"`{name}: null` removes an entry but the base has no {name!r}",
                    fix=f"delete the `{name}: null` line, or name an entry the base has",
                )
        merged[key] = entries
    return merged


def _kind_folder(path: Path, folder_name: str) -> Path:
    """The kind folder (``stations``, ``fixtures``) holding *path*, wherever it is."""
    return next((folder for folder in path.parents if folder.name == folder_name), path.parent)


def _read_station_data(path: Path, *, chain: list[str]) -> dict[str, Any]:
    """The station file's data with its ``base:`` chain merged; *chain* collects the ids."""
    return _read_based_data(
        path, folder_name="stations", label="Station", keyed_maps=_STATION_KEYED_MAPS, chain=chain
    )


def _read_based_data(
    path: Path,
    *,
    folder_name: str,
    label: str,
    keyed_maps: tuple[str, ...],
    chain: list[str],
) -> dict[str, Any]:
    """A definition file's data with its ``base:`` chain merged; *chain* collects the ids."""
    kind_dir = _kind_folder(path, folder_name)

    def find_base(base_ref: str, _current: Path) -> Path | None:
        return find_definition_file(kind_dir, base_ref)

    return _load_with_inheritance(
        path,
        label=label,
        find_base=find_base,
        merge=lambda base, variant: merge_definition(base, variant, keyed_maps),
        seen=chain,
    )


def load_station(path: Path) -> StationDefinition:
    """Load and validate a station YAML file, resolving ``base:`` (Y78).

    The file name stem is the id; an ``id:`` key is an error.
    """
    data = _read_station_data(path, chain=[])
    try:
        return _validate_with_filename_id(StationDefinition, data, path)
    except ConfigError as exc:
        raise _blame_base_file(path, exc, "stations", _STATION_KEYED_MAPS) from exc


def _blame_base_file(
    path: Path, exc: ConfigError, folder_name: str, keyed_maps: tuple[str, ...]
) -> ConfigError:
    """Re-point *exc* from the variant *path* to the nearest file in its chain that holds the field.

    The merged data is validated, so a mistake inherited from a base file surfaces against
    the variant; the error should name the file a person has to edit.
    """
    if exc.file != path or not exc.field:
        return exc
    kind_dir = _kind_folder(path, folder_name)
    key, _, rest = exc.field.partition(".")
    entry = rest.partition(".")[0] if key in keyed_maps else None
    current = path
    while True:
        data = read_yaml(current)
        own = data.get(key)
        holds = (
            key in data if entry is None else isinstance(own, dict) and own.get(entry) is not None
        )
        base_ref = data.get("base")
        if holds or not base_ref:
            break
        base_path = find_definition_file(kind_dir, base_ref)
        if base_path is None:
            break
        current = base_path
    return ConfigError(
        file=current, line=exc.line, field=exc.field, problem=exc.problem, fix=exc.fix
    )


def station_base_chain(path: Path) -> list[str]:
    """The station's id followed by each definition it builds on with ``base:``.

    Bases are found in the station file's own ``stations/`` folder, wherever that is.
    """
    chain: list[str] = []
    _read_station_data(path, chain=chain)
    return chain


def station_templates(paths: Sequence[Path]) -> set[Path]:
    """The files among *paths* that are station templates (Y167).

    A template has no instance facts (no ``hostname`` and no ``resource_name`` on any role)
    and another file among *paths* builds on it with ``base:``. A definition with instance
    facts stays selectable even when it is also a base.
    """
    stations = {path: load_station(path) for path in paths}
    built_on = {station.base for station in stations.values() if station.base}
    return {
        path
        for path, station in stations.items()
        if path.stem in built_on
        and station.hostname is None
        and all(role.resource_name is None for role in station.instruments.values())
    }


def get_station(
    station_id: str,
    *,
    project_root: Path | None = None,
) -> StationDefinition | None:
    """Load station configuration by ID."""
    return _get_by_id(station_id, load_station, get_station_paths(project_root), "station")


def list_stations(*, project_root: Path | None = None) -> list[StationDefinition]:
    """List all available stations."""
    return _list_all(load_station, get_station_paths(project_root), "station")


def save_station(
    station: StationDefinition,
    *,
    project_root: Path | None = None,
) -> None:
    """Save station configuration to YAML file.

    A station with ``base:`` is written sparse: the file keeps only what it already held
    plus what now differs from the base, so inherited roles and values stay inherited.
    """
    target_file = _resolve_save_path(
        station.id,
        get_station_paths(project_root),
        "stations",
        project_root,
    )
    data = station.model_dump(exclude_none=True)
    if station.base:
        data = _sparse_station_data(station, target_file, project_root)
    _write_model(target_file, data)


def _sparse_station_data(
    station: StationDefinition, target_file: Path, project_root: Path | None
) -> dict[str, Any]:
    """What a ``base:`` child file should hold: its own content updated with *station*."""
    own = read_yaml(target_file) if target_file.exists() else {}
    inherited = get_station(station.base, project_root=project_root) if station.base else None
    new = station.model_dump(exclude_none=True)
    for key in ("name", "base", "hostname", "location", "timezone", "description"):
        value = new.get(key)
        if value is None:
            own.pop(key, None)
        elif key in own or inherited is None or value != getattr(inherited, key):
            own[key] = value
    own_roles: dict[str, Any] = dict(own.get("instruments") or {})
    base_roles = inherited.instruments if inherited else {}
    roles: dict[str, Any] = {}
    for name, role in station.instruments.items():
        if name in own_roles or base_roles.get(name) != role:
            roles[name] = new["instruments"][name]
    for name in base_roles:
        if name not in station.instruments:
            roles[name] = None
    if roles:
        own["instruments"] = roles
    else:
        own.pop("instruments", None)
    return own


def find_station_config(
    station_id: str,
    *,
    project_root: Path | None = None,
) -> StationDefinition:
    """Find and load station config by ID.

    Search order:
    1. ``./stations/{station_id}.yaml`` (project-local, via ``get_station``)
    2. ``~/.local/share/testerkit/stations/{station_id}.yaml`` (machine-global)

    Raises:
        FileNotFoundError: If station not found in any location.
    """
    # 1. Project-local search
    result = get_station(station_id, project_root=project_root)
    if result is not None:
        return result

    # 2. Machine-global fallback
    home = Path(os.environ.get("TESTERKIT_HOME", platformdirs.user_data_dir("testerkit")))
    global_path = home / "stations" / f"{station_id}.yaml"
    if global_path.exists():
        try:
            return load_station(global_path)
        except _YAML_LOAD_ERRORS:
            pass

    raise FileNotFoundError(
        f"Station {station_id!r} not found. Searched:\n"
        f"  - ./stations/{station_id}.yaml (project-local)\n"
        f"  - {global_path} (machine-global)"
    )


def create_station(
    station_id: str,
    name: str,
    location: str = "",
    description: str = "",
    *,
    project_root: Path | None = None,
) -> StationDefinition | None:
    """Create a new station configuration file.

    Returns StationDefinition if successful, None if station already exists.
    """
    root = _resolve_root(project_root)
    stations_dir = root / "stations"
    stations_dir.mkdir(exist_ok=True)

    station_file = stations_dir / f"{station_id}.yaml"
    if station_file.exists():
        return None

    station = StationDefinition(
        id=station_id,
        name=name,
        location=location or None,
        description=description or None,
    )
    _write_model(station_file, station.model_dump(exclude_none=True))
    return station


# =============================================================================
# Sequence: load / get / list
# =============================================================================


def load_sequence(path: Path) -> SequenceConfig:
    """Load and validate a ``sequences/<id>.yaml`` file; the id is the file name stem.

    Generator mappings and ``{param: ...}`` sweep values stay unexpanded.
    """
    return _validate_with_filename_id(SequenceConfig, read_yaml(path, hold_sweeps=True), path)


def get_sequence(sequence_id: str, *, project_root: Path | None = None) -> SequenceConfig | None:
    """Load a sequence by id."""
    return _get_by_id(sequence_id, load_sequence, get_sequence_paths(project_root), "sequence")


def list_sequences(*, project_root: Path | None = None) -> list[SequenceConfig]:
    """List all sequences."""
    return _list_all(load_sequence, get_sequence_paths(project_root), "sequence")


def save_sequence(
    sequence: SequenceConfig,
    *,
    project_root: Path | None = None,
) -> None:
    """Save a sequence to ``sequences/<id>.yaml``; only the fields that differ from defaults."""
    target_file = _resolve_save_path(
        sequence.id,
        get_sequence_paths(project_root),
        "sequences",
        project_root,
    )
    _write_model(target_file, sequence.model_dump(exclude_defaults=True))


# =============================================================================
# Fixture: load / get / list / save / create
# =============================================================================


_FIXTURE_KEYED_MAPS = ("connections",)


def _read_fixture_data(path: Path, *, chain: list[str]) -> dict[str, Any]:
    return _read_based_data(
        path, folder_name="fixtures", label="Fixture", keyed_maps=_FIXTURE_KEYED_MAPS, chain=chain
    )


def load_fixture(path: Path) -> FixtureDefinition:
    """Load and validate a fixture YAML file, resolving ``base:`` (Y78).

    The file name stem is the id; an ``id:`` key is an error.
    """
    data = _read_fixture_data(path, chain=[])
    try:
        return _validate_with_filename_id(FixtureDefinition, data, path)
    except ConfigError as exc:
        raise _blame_base_file(path, exc, "fixtures", _FIXTURE_KEYED_MAPS) from exc


def check_fixture_fit(
    fixture: FixtureDefinition,
    parts: Sequence[PartDefinition],
    station: StationDefinition | None = None,
    *,
    part_chain: Sequence[str] | None = None,
) -> None:
    """Raise a ``ConfigError`` when *fixture* does not fit the parts and the station (Y69, Y100).

    - Every ``uut_pin`` a connection names exists on every part in *parts* (a part's
      pins include those inherited through ``base:``). A connection wired by ``net``
      alone has no pin to check.
    - Every ``instrument_role`` and ``switch_role`` exists on *station*.
    - When the fixture lists ``parts:`` and *part_chain* (the chosen part's id followed by
      each definition it builds on) is given, one of them must be listed.

    Errors name the fixture, the connection and the missing pin or role.
    """
    if fixture.parts is not None and part_chain and not any(n in fixture.parts for n in part_chain):
        raise ConfigError(
            field="parts",
            problem=(
                f"part {part_chain[0]!r} is not in the `parts:` list of fixture "
                f"{fixture.id!r}: {fixture.parts}"
            ),
            fix=f"add {part_chain[0]!r} to the fixture's `parts:`, or choose another fixture",
        )
    roles = set(station.instruments) if station is not None else None
    seen: set[tuple[str, str]] = set()
    for site_index in range(len(fixture.sites) or 1):
        for key, connection in fixture.site_connections(site_index).items():
            if connection.uut_pin:
                for part in parts:
                    if connection.uut_pin not in part.pins and (key, part.id) not in seen:
                        seen.add((key, part.id))
                        raise ConfigError(
                            field=f"fixture {fixture.id!r} connection {key!r}",
                            problem=(
                                f"`uut_pin: {connection.uut_pin}` is not a pin of part "
                                f"{part.id!r} (its pins: {', '.join(sorted(part.pins)) or 'none'})"
                            ),
                            fix=f"use one of the part's pins, or remove {part.id!r} from "
                            "the fixture's `parts:`",
                        )
            if roles is None:
                continue
            wanted = [("instrument_role", connection.instrument_role)]
            if connection.route is not None:
                wanted.append(("route.switch_role", connection.route.switch_role))
            for field_name, role in wanted:
                if role not in roles:
                    assert station is not None
                    raise ConfigError(
                        field=f"fixture {fixture.id!r} connection {key!r}",
                        problem=(
                            f"`{field_name}: {role}` is not a role of station {station.id!r} "
                            f"(its roles: {', '.join(sorted(roles)) or 'none'})"
                        ),
                        fix="use one of the station's roles, or add the role to the station",
                    )


def fixture_parts_to_check(
    fixture: FixtureDefinition,
    selected: PartDefinition | None,
    *,
    project_root: Path | None = None,
) -> list[PartDefinition]:
    """The parts whose pins a fixture is checked against: its ``parts:``, else the selected part.

    A listed part no file defines is a ``ConfigError`` naming the fixture.
    """
    if fixture.parts is None:
        return [selected] if selected is not None else []
    loaded: list[PartDefinition] = []
    for part_id in fixture.parts:
        part = get_part(part_id, project_root=project_root)
        if part is None:
            raise ConfigError(
                field=f"fixture {fixture.id!r} parts",
                problem=f"part {part_id!r} is listed but no part definition has that id",
                fix="fix the name, or add the part definition",
            )
        loaded.append(part)
    return loaded


def part_base_chain(path: Path) -> list[str]:
    """The part's id followed by each definition it builds on with ``base:``."""
    chain: list[str] = []
    parts_dir = next((folder for folder in path.parents if folder.name == "parts"), path.parent)

    def find_base(base_ref: str, _current: Path) -> Path | None:
        return find_definition_file(parts_dir, base_ref)

    _load_with_inheritance(
        path,
        label="Part",
        find_base=find_base,
        merge=lambda base, variant: merge_definition(base, variant, _PART_KEYED_MAPS),
        seen=chain,
    )
    return chain


def get_fixture(
    fixture_id: str,
    *,
    project_root: Path | None = None,
) -> FixtureDefinition | None:
    """Load fixture configuration by ID."""
    return _get_by_id(fixture_id, load_fixture, get_fixture_paths(project_root), "fixture")


def list_fixtures(*, project_root: Path | None = None) -> list[FixtureDefinition]:
    """List all available fixtures."""
    return _list_all(load_fixture, get_fixture_paths(project_root), "fixture")


def save_fixture(
    fixture: FixtureDefinition,
    *,
    project_root: Path | None = None,
) -> None:
    """Save fixture configuration to YAML file."""
    target_file = _resolve_save_path(
        fixture.id,
        get_fixture_paths(project_root),
        "fixtures",
        project_root,
    )
    _write_model(target_file, fixture.model_dump(exclude_none=True))


def create_fixture(
    fixture_id: str,
    name: str,
    parts: list[str] | None = None,
    description: str = "",
    *,
    project_root: Path | None = None,
) -> FixtureDefinition | None:
    """Create a new fixture configuration file.

    Returns FixtureDefinition if successful, None if fixture already exists.
    """
    root = _resolve_root(project_root)
    fixtures_dir = root / "fixtures"
    fixtures_dir.mkdir(exist_ok=True)

    fixture_file = fixtures_dir / f"{fixture_id}.yaml"
    if fixture_file.exists():
        return None

    fixture = FixtureDefinition(
        id=fixture_id,
        name=name,
        parts=parts or None,
        description=description or None,
    )
    _write_model(fixture_file, fixture.model_dump(exclude_none=True))
    return fixture


# =============================================================================
# Part: load / get / list / save / create
# =============================================================================


def _load_with_inheritance(
    path: Path,
    *,
    label: str,
    find_base: Callable[[str, Path], Path | None],
    merge: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]],
    seen: list[str],
) -> dict[str, Any]:
    """Recursive ``base:``-resolving YAML loader.

    Shared by :func:`load_part`, :func:`load_catalog_entry` and
    :func:`load_station` — all walk the same scaffolding (cycle guard, recurse, merge) but
    differ on how to find a base file and how to merge the raw data.
    ``find_base(base_ref, current_path)`` returns the resolved base path or ``None``;
    ``merge(base, variant)``
    returns the merged dict. *seen* is the chain of ids visited so far; a
    ``base:`` that loops back is a ``ConfigError`` naming the chain.
    """
    data = read_yaml(path)
    entity_id = path.stem
    base_ref = data.get("base")

    if entity_id in seen:
        chain = " -> ".join([*seen, entity_id])
        raise ConfigError(
            file=path,
            field="base",
            problem=f"Circular {label.lower()} `base:` chain: {chain}",
            fix="change one `base:` in the chain so it ends at a definition with no `base:`",
        )
    seen.append(entity_id)

    if not base_ref:
        return data

    base_path = find_base(base_ref, path)
    if base_path is None:
        raise ConfigError(
            file=path,
            field="base",
            problem=(f"Base {label.lower()} {base_ref!r} not found (referenced by {entity_id!r})"),
            fix=f"name an existing {label.lower()} in `base:`, or remove it",
        )

    base_data = _load_with_inheritance(
        base_path,
        label=label,
        find_base=find_base,
        merge=merge,
        seen=seen,
    )
    try:
        return merge(base_data, data)
    except ConfigError as exc:
        if exc.file is not None:
            raise
        raise ConfigError(
            file=path, field=exc.field, problem=exc.problem, line=exc.line, fix=exc.fix
        ) from exc


def load_part(path: Path, parts_dir: Path | None = None) -> PartDefinition:
    """Load a part specification from YAML, resolving inheritance.

    Args:
        path: Path to the part YAML file.
        parts_dir: Directory to search for base parts.
    """
    if parts_dir is None:
        parts_dir = next((folder for folder in path.parents if folder.name == "parts"), path.parent)

    def find_base(base_ref: str, _current: Path) -> Path | None:
        return find_definition_file(parts_dir, base_ref)

    data = _load_with_inheritance(
        path,
        label="Part",
        find_base=find_base,
        merge=lambda base, variant: merge_definition(base, variant, _PART_KEYED_MAPS),
        seen=[],
    )
    return _validate_with_filename_id(PartDefinition, data, path)


def _merge_dicts_with_sections(
    base: dict[str, Any],
    variant: dict[str, Any],
    scalar_keys: tuple[str, ...],
    section_keys: tuple[str, ...],
) -> dict[str, Any]:
    """Inheritance merge for ``base:``-style YAML refs.

    Scalars from *scalar_keys* default from *base* and are overridden by
    *variant*; any other variant keys carry through unchanged. Sections in
    *section_keys* are taken whole from variant if present, else from base,
    and deep-copied so callers can mutate without leaking back into base.
    """
    merged: dict[str, Any] = {}
    for key in scalar_keys:
        if key in base:
            merged[key] = base[key]
    merged.update(variant)
    for section in section_keys:
        if section in variant:
            merged[section] = copy.deepcopy(variant[section])
        elif section in base:
            merged[section] = copy.deepcopy(base[section])
    return merged


_PART_KEYED_MAPS = ("pins", "signal_groups", "characteristics")


def get_part(
    part_id: str,
    *,
    project_root: Path | None = None,
) -> PartDefinition | None:
    """Load a Part model by ID.

    A part file that fails to load raises ``ConfigError``; the same id in two
    files (flat and nested layout) raises ``ConfigError`` naming both.
    """
    return _get_by_id(part_id, load_part, get_part_paths(project_root), "part")


def find_part(
    part_number: str,
    revision: str | None = None,
    *,
    project_root: Path | None = None,
) -> Path | None:
    """The part file for a part number (and revision), or ``None`` when no file claims it.

    Reads every part file once and chooses with :func:`select_part_file`.
    """
    candidates = [
        (path, load_strict(load_part, path))
        for path in _find_yaml_files(get_part_paths(project_root))
    ]
    return select_part_file(candidates, part_number, revision)


def select_part_file(
    candidates: Sequence[tuple[Path, PartDefinition]],
    part_number: str,
    revision: str | None = None,
) -> Path | None:
    """The file among *candidates* that claims *part_number* (and *revision*), else ``None``.

    The part number matches case-insensitively. A file with ``revision:`` serves only
    that revision; a file without it serves every revision. With a revision given, a
    file stating exactly that revision wins over a file serving every revision. Two
    files claiming one (part number, revision), several revisions with none asked for,
    and a revision no file serves each raise ``ConfigError``.
    """
    claims = [
        (path, definition)
        for path, definition in candidates
        if (definition.part_number or "").lower() == part_number.lower()
    ]
    if not claims:
        return None
    if revision is None:
        chosen = claims
    else:
        chosen = [item for item in claims if item[1].revision == revision]
        if not chosen:
            chosen = [item for item in claims if item[1].revision is None]
        if not chosen:
            found = ", ".join(sorted({d.revision or "" for _, d in claims}))
            raise ConfigError(
                file=claims[0][0],
                field="--uut-revision",
                problem=(
                    f"part number {part_number!r} has no revision {revision!r} "
                    f"(revisions found: {found})"
                ),
                fix="pass one of the revisions found as --uut-revision, or add a part file "
                f"with `revision: {revision}`",
            )
    if len(chosen) == 1:
        return chosen[0][0]
    revisions = [definition.revision for _, definition in chosen]
    if revision is None and len(set(revisions)) == len(revisions):
        listed = ", ".join(
            f"{path.name} (revision {definition.revision or 'any'})" for path, definition in chosen
        )
        raise ConfigError(
            file=chosen[0][0],
            field="--uut-revision",
            problem=f"part number {part_number!r} has several revisions: {listed}",
            fix="pass --uut-revision <rev> to choose one",
        )
    raise ConfigError(
        file=chosen[0][0],
        field="part_number",
        problem=(
            f"part number {part_number!r}"
            + (f" revision {revision!r}" if revision is not None else "")
            + f" is also claimed by {chosen[1][0]}"
        ),
        fix="give each part file its own part number, or its own `revision:`",
    )


def list_parts(*, project_root: Path | None = None) -> list[PartDefinition]:
    """List all available parts as Part models.

    A part file that fails to load, or two files with one id, raises ``ConfigError``.
    """
    return _list_all(load_part, get_part_paths(project_root), "part")


def save_part(
    part: PartDefinition,
    *,
    project_root: Path | None = None,
) -> None:
    """Save part specification to YAML file."""
    target_file: Path | None = None
    for parts_dir in get_part_paths(project_root):
        if not parts_dir.exists():
            continue
        # Preserve existing file location (flat or nested) by matching id.
        target_file = _find_existing_path(part.id, load_part, kind_yaml_files(parts_dir))
        if target_file is not None:
            break

    if target_file is None:
        root = _resolve_root(project_root)
        parts_dir = root / "parts"
        parts_dir.mkdir(exist_ok=True)
        target_file = parts_dir / f"{part.id}.yaml"

    data = part.model_dump(exclude_none=True, exclude=_PART_COMPUTED)
    if part.base:
        data = _sparse_part_data(part, data, target_file, project_root)
    elif target_file.exists():
        held = load_strict(load_part, target_file).model_dump(
            exclude_none=True, exclude=_PART_COMPUTED
        )
        data = _apply_changes(read_yaml(target_file), data, held)
    _write_model(target_file, data)


_PART_COMPUTED: Any = {"characteristics": {"__all__": {"resolved_pins"}}}


def _apply_changes(own: Any, new: Any, held: Any) -> Any:
    """*own* (what a file says) updated with what differs between *held* and *new*.

    *held* is the model as loaded from the file; *new* is the model being saved. A value
    that did not change keeps the file's own spelling; a key the file did not hold is
    written only when it changed, so defaults the model adds are not frozen into the file.
    """
    if isinstance(own, dict) and isinstance(new, dict) and isinstance(held, dict):
        result = dict(own)
        for key, value in new.items():
            if key in own:
                result[key] = _apply_changes(own[key], value, held.get(key))
            elif value != held.get(key):
                result[key] = value
        for key in held:
            if key not in new:
                result.pop(key, None)
        return result
    if (
        isinstance(own, list)
        and isinstance(new, list)
        and isinstance(held, list)
        and len(own) == len(new) == len(held)
    ):
        return [_apply_changes(o, n, h) for o, n, h in zip(own, new, held, strict=True)]
    return own if new == held else new


def _sparse_part_data(
    part: PartDefinition,
    new: dict[str, Any],
    target_file: Path,
    project_root: Path | None,
) -> dict[str, Any]:
    """What a ``base:`` part file should hold: its own content updated with *part*.

    A keyed entry the file already held is rewritten; one it did not hold is written
    only when it differs from the base's; an entry the base has and *part* lacks
    becomes ``name: null``. Every other key is written when the file held it or it
    differs from the base's.
    """
    own = read_yaml(target_file) if target_file.exists() else {}
    inherited = get_part(part.base, project_root=project_root) if part.base else None
    inherited_data = (
        inherited.model_dump(exclude_none=True, exclude=_PART_COMPUTED) if inherited else {}
    )
    for key in new:
        if key in _PART_KEYED_MAPS:
            continue
        value = new[key]
        if key in own or inherited is None or value != inherited_data.get(key):
            own[key] = value
    for key in tuple(own):
        if key not in _PART_KEYED_MAPS and key not in new:
            del own[key]
    for key in _PART_KEYED_MAPS:
        own_entries: dict[str, Any] = dict(own.get(key) or {})
        base_entries: dict[str, Any] = inherited_data.get(key) or {}
        entries: dict[str, Any] = {}
        for name, entry in (new.get(key) or {}).items():
            if name in own_entries or base_entries.get(name) != entry:
                entries[name] = entry
        for name in base_entries:
            if name not in (new.get(key) or {}):
                entries[name] = None
        if entries:
            own[key] = entries
        else:
            own.pop(key, None)
    return own


def create_part(
    part_id: str,
    name: str,
    description: str = "",
    *,
    project_root: Path | None = None,
) -> PartDefinition | None:
    """Create a new part YAML file.

    Returns Part if successful, None if part already exists.
    """
    root = _resolve_root(project_root)
    parts_dir = root / "parts"
    parts_dir.mkdir(exist_ok=True)

    target_file = parts_dir / f"{part_id}.yaml"
    if target_file.exists():
        return None

    part = PartDefinition(id=part_id, name=name, description=description or None)
    _write_model(target_file, part.model_dump(exclude_none=True))
    return part


# =============================================================================
# Catalog: load / get / list / save / create  (+ helpers)
# =============================================================================


_SHIPPED_CATALOG_DIR = Path(__file__).parent / "instruments"


def load_catalog_entry(
    path: Path,
    catalog_dir: Path | None = None,
) -> InstrumentDefinition:
    """Load a single catalog entry from a YAML file, resolving inheritance."""
    resolved_catalog_dir = (
        catalog_dir
        if catalog_dir is not None
        else next((folder for folder in path.parents if folder.name == "instruments"), path.parent)
    )

    def find_base(base_ref: str, _current: Path) -> Path | None:
        hits = _catalog_id_hits(
            base_ref, list(dict.fromkeys([resolved_catalog_dir, _SHIPPED_CATALOG_DIR]))
        )
        if len(hits) > 1:
            raise _duplicate_error("catalog entry", base_ref, hits[0][1], hits[1][1])
        return hits[0][1] if hits else None

    data = _load_with_inheritance(
        path,
        label="Catalog",
        find_base=find_base,
        merge=_merge_catalog_data,
        seen=[],
    )
    return _validate_with_filename_id(InstrumentDefinition, _with_catalog_defaults(data), path)


_CATALOG_SCALAR_KEYS = ("manufacturer", "type", "name", "description")
_CATALOG_SECTION_KEYS = ("channels", "attributes", "interfaces")


def _merge_catalog_data(
    base: dict[str, Any],
    variant: dict[str, Any],
) -> dict[str, Any]:
    """Merge base and variant catalog YAML dicts.

    Capabilities are merged by ``(function, direction)`` rather than
    overridden whole — that's catalog-specific, so it lives here rather
    than in :func:`_merge_dicts_with_sections`.
    """
    merged_entry = _merge_dicts_with_sections(
        base, variant, _CATALOG_SCALAR_KEYS, _CATALOG_SECTION_KEYS
    )

    base_caps = base.get("capabilities") or []
    variant_caps = variant.get("capabilities") or []

    if variant_caps and base_caps:
        merged_entry["capabilities"] = _merge_capabilities(base_caps, variant_caps)
    elif variant_caps:
        merged_entry["capabilities"] = variant_caps
    elif base_caps:
        merged_entry["capabilities"] = base_caps

    return merged_entry


def _cap_key(cap: dict[str, Any]) -> tuple[str, str]:
    return (cap.get("function", ""), cap.get("direction", ""))


def _merge_capabilities(
    base_caps: list[dict[str, Any]],
    variant_caps: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge variant capabilities into base capabilities by (function, direction).

    When function+direction keys match: signals/conditions/controls/attributes
    are deep-merged at the parameter level. Other fields (channels, modes,
    readback) are overwritten by the variant. New capabilities in the variant
    are appended.
    """
    merged: list[dict[str, Any]] = [copy.deepcopy(c) for c in base_caps]
    base_index: dict[tuple[str, str], int] = {_cap_key(cap): i for i, cap in enumerate(base_caps)}

    for vcap in variant_caps:
        key = _cap_key(vcap)
        if key in base_index:
            _deep_merge_cap(merged[base_index[key]], vcap)
        else:
            merged.append(copy.deepcopy(vcap))

    return merged


def _deep_merge_cap(base_cap: dict[str, Any], variant_cap: dict[str, Any]) -> None:
    """Deep-merge a variant capability into a base capability in place."""
    for section in ("signals", "conditions", "controls", "attributes"):
        v_section = variant_cap.get(section)
        if not v_section or not isinstance(v_section, dict):
            continue

        if section not in base_cap or not isinstance(base_cap.get(section), dict):
            base_cap[section] = copy.deepcopy(v_section)
            continue

        b_section = base_cap[section]
        for param_name, v_param in v_section.items():
            if param_name not in b_section:
                b_section[param_name] = copy.deepcopy(v_param)
                continue

            if isinstance(v_param, dict) and "bands" in v_param:
                b_param = b_section[param_name]
                if not isinstance(b_param, dict):
                    b_section[param_name] = copy.deepcopy(v_param)
                    continue
                b_bands = b_param.get("bands", [])
                b_param["bands"] = b_bands + copy.deepcopy(v_param["bands"])
                for k, v in v_param.items():
                    if k != "bands":
                        b_param[k] = copy.deepcopy(v)
            else:
                b_section[param_name] = copy.deepcopy(v_param)


def _with_catalog_defaults(data: dict[str, Any]) -> dict[str, Any]:
    """Inject derived defaults for a catalog entry's display ``name``.

    The display ``name`` falls back to ``"{manufacturer} {model}"`` when
    omitted, since that's a derivable label, not an identity. Returns a
    new dict so the caller can pass it to ``_validate_with_filename_id``.
    """
    if data.get("name"):
        return data
    mfr = data.get("manufacturer", "")
    model = data.get("model", "")
    derived = f"{mfr} {model}".strip()
    if not derived:
        return data
    return {"name": derived} | data


def _load_catalog_file(path: Path, cat_dir: Path) -> InstrumentDefinition:
    """Load a catalog entry; any failure is a ``ConfigError`` naming the file."""
    return load_strict(lambda p: load_catalog_entry(p, catalog_dir=cat_dir), path)


def _iter_loaded_catalog_entries(
    cat_dirs: list[Path],
) -> Iterator[tuple[InstrumentDefinition, Path]]:
    """Yield ``(entry, path)`` for every catalog YAML across *cat_dirs*.

    A file that fails to load raises ``ConfigError``. No deduplication — callers
    check duplicate ids with ``_unique_or_raise`` when they need to.
    """
    for cat_dir in cat_dirs:
        if not cat_dir.exists():
            continue
        for path in _iter_catalog_files(cat_dir):
            yield _load_catalog_file(path, cat_dir), path


def load_catalog_from_directory(catalog_dir: Path) -> dict[str, InstrumentDefinition]:
    """Load all catalog entries from a directory keyed by entry id.

    A broken file or a duplicate id raises ``ConfigError``.
    """
    pairs = list(_iter_loaded_catalog_entries([catalog_dir]))
    return {entry.id: entry for entry in _unique_or_raise(pairs, "catalog entry")}


def _skip_catalog_file(path: Path) -> bool:
    """Return True for catalog YAML files that should never be loaded directly."""
    return path.name.startswith("_") or ".variants." in path.name


def _iter_catalog_files(cat_dir: Path) -> Iterator[Path]:
    """Yield all loadable catalog YAML files in a directory tree, sorted.

    Yields nothing if *cat_dir* does not exist. Folders below *cat_dir* that
    hold Python code (an ``__init__.py``) are not descended into.
    """
    if not cat_dir.exists():
        return
    for path in sorted(cat_dir.rglob("*.yaml")):
        if _skip_catalog_file(path):
            continue
        folders = path.relative_to(cat_dir).parents
        if any((cat_dir / folder / "__init__.py").exists() for folder in folders if folder.parts):
            continue
        yield path


def _find_catalog_variants(base_path: Path) -> list[Path]:
    """Find catalog YAML files that inherit from the given base entry."""
    base_id = base_path.stem
    variants = []
    for candidate in sorted(base_path.parent.glob("*.yaml")):
        if candidate == base_path or ".variants." in candidate.name:
            continue
        try:
            data = read_yaml(candidate)
            if data.get("base") == base_id:
                variants.append(candidate)
        except (yaml.YAMLError, OSError, ConfigError):
            continue
    return variants


def find_catalog_dirs(*, project_root: Path | None = None) -> list[Path]:
    """Find instrument-definition directories relative to project root.

    Server should be run from the project root (e.g., `cd demo && testerkit serve`),
    so `instruments/` resolves to that project's definitions.

    Also includes the definitions shipped in the testerkit package.
    """
    dirs: list[Path] = []
    root = _resolve_root(project_root)

    # Project-local definitions (takes precedence)
    catalog_dir = root / "instruments"
    if catalog_dir.is_dir():
        dirs.append(catalog_dir)

    # Shipped definitions from site-packages
    if _SHIPPED_CATALOG_DIR.is_dir():
        dirs.append(_SHIPPED_CATALOG_DIR)

    return dirs


def _catalog_file_candidates(cat_dir: Path, name: str) -> list[Path]:
    """Return candidate paths for a catalog entry by filename stem.

    Direct match is tried first; rglob finds subdirectory hits. Paths are
    deduplicated so a file at ``cat_dir/{name}.yaml`` never appears twice.
    """
    seen: set[Path] = set()
    results: list[Path] = []

    direct = cat_dir / f"{name}.yaml"
    if direct.exists():
        seen.add(direct.resolve())
        results.append(direct)

    for path in cat_dir.rglob(f"{name}.yaml"):
        if _skip_catalog_file(path):
            continue
        if path.resolve() not in seen:
            seen.add(path.resolve())
            results.append(path)

    return results


def _catalog_id_hits(catalog_id: str, cat_dirs: list[Path]) -> list[tuple[Path, Path]]:
    """Return ``(cat_dir, path)`` for every catalog file named *catalog_id* in *cat_dirs*."""
    return [
        (cat_dir, path)
        for cat_dir in cat_dirs
        for path in _catalog_file_candidates(cat_dir, catalog_id)
    ]


def _load_unique_catalog_hit(
    catalog_id: str, hits: list[tuple[Path, Path]]
) -> InstrumentDefinition | None:
    if len(hits) > 1:
        raise _duplicate_error("catalog entry", catalog_id, hits[0][1], hits[1][1])
    if not hits:
        return None
    cat_dir, path = hits[0]
    return _load_catalog_file(path, cat_dir)


def resolve_catalog_ref(
    definition: str,
    *,
    project_root: Path | None = None,
) -> InstrumentDefinition | None:
    """Resolve a station role ``definition:`` value to its catalog entry.

    Lookup is **id-only** — matches a catalog file by id (filename stem).
    Use :func:`get_catalog_entry` if you also want a fallback to type-id
    matching (e.g. ``"dmm"`` resolving to the first DMM entry).
    A broken file, or the same id in two files, raises ``ConfigError``.
    """
    hits = _catalog_id_hits(definition, find_catalog_dirs(project_root=project_root))
    return _load_unique_catalog_hit(definition, hits)


def find_by_model(
    manufacturer: str,
    model: str,
    *,
    project_root: Path | None = None,
) -> InstrumentDefinition | None:
    """Find a catalog entry by manufacturer and model name (case-insensitive)."""
    mfr_lower = manufacturer.lower()
    model_lower = model.lower()

    for entry, _ in _iter_loaded_catalog_entries(find_catalog_dirs(project_root=project_root)):
        if (
            entry.manufacturer
            and entry.manufacturer.lower() == mfr_lower
            and entry.model
            and entry.model.lower() == model_lower
        ):
            return entry

    return None


def get_catalog_entry(
    catalog_id: str,
    *,
    project_root: Path | None = None,
) -> InstrumentDefinition | None:
    """Get a catalog entry by id or by instrument type.

    Tries the filename match first (across all catalog directories). If no
    filename matches, falls back to a full directory scan and returns the first
    entry whose ``type`` equals *catalog_id* (so passing ``"dmm"`` returns the
    first DMM entry). Use :func:`resolve_catalog_ref` for id-only resolution.

    A broken file, or the same id in two files, raises ``ConfigError``.
    """
    cat_dirs = find_catalog_dirs(project_root=project_root)
    entry = _load_unique_catalog_hit(catalog_id, _catalog_id_hits(catalog_id, cat_dirs))
    if entry is not None:
        return entry
    for entry, _ in _iter_loaded_catalog_entries(cat_dirs):
        if entry.type == catalog_id:
            return entry
    return None


def list_catalog_entries(
    *,
    project_root: Path | None = None,
) -> list[InstrumentDefinition]:
    """List all catalog entries across all catalog directories.

    A broken file, or the same id in a project and a shipped catalog (or twice
    in one), raises ``ConfigError``.
    """
    pairs = list(_iter_loaded_catalog_entries(find_catalog_dirs(project_root=project_root)))
    return _unique_or_raise(pairs, "catalog entry")


def save_catalog_entry(
    entry: InstrumentDefinition,
    *,
    project_root: Path | None = None,
) -> None:
    """Save a catalog entry to instruments/."""
    root = _resolve_root(project_root)
    catalog_dir = root / "instruments"
    catalog_dir.mkdir(exist_ok=True)

    target_file = catalog_dir / f"{entry.id}.yaml"
    _write_model(target_file, entry.model_dump(exclude_none=True))


def create_catalog_entry(
    instrument_type: str,
    name: str,
    description: str = "",
    manufacturer: str = "User",
    *,
    project_root: Path | None = None,
) -> InstrumentDefinition | None:
    """Create a new catalog entry in instruments/.

    Returns InstrumentDefinition if successful, None if already exists.
    """
    root = _resolve_root(project_root)
    catalog_dir = root / "instruments"
    catalog_dir.mkdir(exist_ok=True)

    catalog_file = catalog_dir / f"{instrument_type}.yaml"
    if catalog_file.exists():
        return None

    entry = InstrumentDefinition.model_validate(
        {
            "id": instrument_type,
            "type": instrument_type,
            "manufacturer": manufacturer,
            "model": name,
            "name": name,
            "description": description or None,
            "capabilities": [],
        }
    )

    _write_model(catalog_file, entry.model_dump(exclude_none=True))
    return entry


# =============================================================================
# Instrument Asset: load / get / list / save
# =============================================================================


def load_instrument_asset(path: Path) -> InstrumentAssetFile:
    """Load and validate an instrument asset YAML file.

    The YAML's ``id`` field is filled from the filename stem if absent,
    and asserted equal to the stem otherwise.
    """
    return _validate_with_declared_id(InstrumentAssetFile, read_yaml(path), path)


def load_instrument_files(instruments_dir: Path) -> dict[str, InstrumentAssetFile]:
    """Load all instrument asset files from a directory, subfolders included.

    A broken file or a duplicate id raises ``ConfigError``.
    """
    if not instruments_dir.exists():
        return {}

    pairs = [
        (load_strict(load_instrument_asset, path), path)
        for path in kind_yaml_files(instruments_dir)
    ]
    return {asset.id: asset for asset in _unique_or_raise(pairs, "instrument")}


def get_instrument_asset(
    instrument_id: str,
    *,
    project_root: Path | None = None,
) -> InstrumentAssetFile | None:
    """Load a single instrument asset file by ID."""
    return _get_by_id(
        instrument_id, load_instrument_asset, get_asset_paths(project_root), "instrument"
    )


def list_instrument_assets(
    *,
    project_root: Path | None = None,
) -> list[InstrumentAssetFile]:
    """List all instrument asset files."""
    return _list_all(load_instrument_asset, get_asset_paths(project_root), "instrument")


def save_instrument_asset(
    asset: InstrumentAssetFile,
    *,
    target_path: Path | None = None,
    project_root: Path | None = None,
) -> None:
    """Save an instrument asset file.

    Unlike ``save_station`` / ``save_part`` / etc., this function accepts
    an explicit ``target_path``. Instrument assets are organized into typed
    subdirectories (``assets/<type>/<id>.yaml``) rather than the flat
    layout the other entities use, and CLI / MCP callers compute the
    subdir path themselves. When ``target_path`` is omitted we fall back to
    the standard discovery via ``_resolve_save_path``.

    Args:
        asset: The instrument asset to save.
        target_path: Exact file path to write. When provided, skip directory
            discovery and write directly to this path.
        project_root: Project root for directory discovery (ignored when
            *target_path* is given).
    """
    if target_path is not None:
        target_file = target_path
    else:
        target_file = _resolve_save_path(
            asset.id,
            get_asset_paths(project_root),
            "assets",
            project_root,
        )

    _write_model(target_file, asset.model_dump(exclude_none=True))


# =============================================================================
# Browsing scans — list pages and list endpoints only (Y143, Y144)
# =============================================================================
#
# Runs, ``testerkit validate`` and anything that uses a definition call the
# strict ``get_*`` / ``list_*`` above. A browsing view lists every file found:
# the entries that loaded plus one ``ConfigProblem`` per file that did not.


def _scan_files(
    files: Iterable[Path],
    loader: Callable[[Path], _T],
    kind: str,
) -> DefinitionScan[_T]:
    """Load every file; collect failures and flag every file of a duplicated id."""
    loaded: list[tuple[_T, Path]] = []
    problems: list[ConfigProblem] = []
    for path in files:
        try:
            loaded.append((loader(path), path))
        except _YAML_LOAD_ERRORS as exc:
            problems.append(ConfigProblem.from_error(exc, path))
    paths_by_id: dict[str, list[Path]] = {}
    for entity, path in loaded:
        paths_by_id.setdefault(entity.id, []).append(path)
    items: list[_T] = []
    for entity, path in loaded:
        same_id = paths_by_id[entity.id]
        if len(same_id) == 1:
            items.append(entity)
            continue
        others = ", ".join(str(other) for other in same_id if other != path)
        problems.append(
            ConfigProblem(
                id=path.stem,
                file=str(path),
                problem=f"{kind} id {entity.id!r} is also defined in {others}",
                fix=_DUPLICATE_FIX,
            )
        )
    return DefinitionScan(items=items, problems=problems)


def scan_stations(*, project_root: Path | None = None) -> DefinitionScan[StationDefinition]:
    """Every station file: the stations that loaded and the files that did not."""
    files = _find_yaml_files(get_station_paths(project_root))
    return _scan_files(sorted(files), load_station, "station")


def scan_sequences(*, project_root: Path | None = None) -> DefinitionScan[SequenceConfig]:
    """Every sequence file: the sequences that loaded and the files that did not."""
    files = _find_yaml_files(get_sequence_paths(project_root))
    return _scan_files(sorted(files), load_sequence, "sequence")


def scan_fixtures(*, project_root: Path | None = None) -> DefinitionScan[FixtureDefinition]:
    """Every fixture file: the fixtures that loaded and the files that did not."""
    files = _find_yaml_files(get_fixture_paths(project_root))
    return _scan_files(sorted(files), load_fixture, "fixture")


def scan_parts(*, project_root: Path | None = None) -> DefinitionScan[PartDefinition]:
    """Every part file: the parts that loaded and the files that did not."""
    files = _find_yaml_files(get_part_paths(project_root))
    return _scan_files(files, load_part, "part")


def scan_instrument_assets(
    *, project_root: Path | None = None
) -> DefinitionScan[InstrumentAssetFile]:
    """Every instrument file: the instruments that loaded and the files that did not."""
    files = _find_yaml_files(get_asset_paths(project_root))
    return _scan_files(sorted(files), load_instrument_asset, "instrument")


def scan_catalog_entries(
    *, project_root: Path | None = None
) -> DefinitionScan[InstrumentDefinition]:
    """Every catalog file, project and shipped: entries that loaded, files that did not."""
    dir_of: dict[Path, Path] = {}
    for cat_dir in find_catalog_dirs(project_root=project_root):
        for path in _iter_catalog_files(cat_dir):
            dir_of[path] = cat_dir
    return _scan_files(
        dir_of,
        lambda path: load_catalog_entry(path, catalog_dir=dir_of[path]),
        "catalog entry",
    )


def scan_profiles(*, project_root: Path | None = None) -> DefinitionScan[ProfileEntry]:
    """Every profile: inline in ``testerkit.yaml`` and one file each under ``profiles/``."""
    root = _resolve_root(project_root)
    project_file = root / "testerkit.yaml"
    inline: dict[str, ProfileConfig] = {}
    problems: list[ConfigProblem] = []
    if project_file.exists():
        try:
            inline = _validate_yaml_file(ProjectConfig, project_file).profiles
        except _YAML_LOAD_ERRORS as exc:
            problems.append(ConfigProblem.from_error(exc, project_file))
    merged = _merge_profiles(project_file, inline)
    problems.extend(
        ConfigProblem.from_error(error, error.file or project_file) for error in merged.errors
    )
    items = [ProfileEntry(id=name, config=cfg) for name, cfg in merged.profiles.items()]
    files = merged.files
    profiles = {entry.id: entry.config for entry in items}
    failed: set[str] = set()
    for entry in items:
        error = _own_profile_error(entry.id, entry.config, files[entry.id]) or _profile_chain_error(
            entry.id, profiles, files
        )
        if error is not None:
            failed.add(entry.id)
            problems.append(
                ConfigProblem(
                    id=entry.id,
                    file=str(error.file or files[entry.id]),
                    line=error.line,
                    field=error.field,
                    problem=error.problem,
                    fix=error.fix,
                )
            )
    items = [entry for entry in items if entry.id not in failed]
    return DefinitionScan(items=items, problems=problems)


# =============================================================================
# YAML formatting — file I/O wrappers around dump_yaml
# =============================================================================


def format_file(path: Path) -> str:
    """Load a YAML file and return it formatted with TesterKit conventions."""
    return dump_yaml(read_yaml(path))


def format_file_inplace(path: Path) -> bool:
    """Format a YAML file in-place with TesterKit conventions.

    Returns True if the file content changed.
    """
    original = path.read_text()
    formatted = dump_yaml(expand_ranges(_load_yaml_text(original, path) or {}, path))
    if formatted != original:
        path.write_text(formatted)
        return True
    return False


# =============================================================================
# Loader registry (single source of truth for validation.py)
# =============================================================================

FILE_LOADERS: dict[str, Callable[[Path], object]] = {
    "station": load_station,
    "sequence": load_sequence,
    "fixture": load_fixture,
    "asset": load_instrument_asset,
    "project": load_project,
    "profile": load_profile,
    "part": load_part,
    "instrument": load_catalog_entry,
}


# =============================================================================
# YAML range expanders — load-time
# =============================================================================
#
# Any list-producing position in a TesterKit YAML file accepts a single-key
# mapping whose key names a generator and whose value holds the named
# arguments. The loader walks the tree and replaces every such mapping with
# the expanded list *before* Pydantic validation — so schema shapes only ever
# see plain lists. A mapping with a ``{param: name}`` argument is left for the
# sequence's param resolver, which expands it after substitution.
#
# Generators (testerkit.utils.generators):
#     {linear: {start, stop, step | count}}   both ends included
#     {logarithmic: {start, stop, count}}     real values, both ends included
#     {repeat: {value, count}}


def _has_param_ref(args: Mapping[str, Any]) -> bool:
    return any(is_param_ref(v) for v in args.values())


def _under_sweeps(field: str) -> bool:
    return "sweeps" in field.replace("[", ".").split(".")


def expand_ranges(
    data: Any, file: Path | None = None, _field: str = "", *, hold_sweeps: bool = False
) -> Any:
    """Recursively replace ``{<generator>: {named args}}`` nodes with expanded lists.

    Returns a new object so the caller can reassign. Unknown dict shapes
    pass through unchanged; lists and nested dicts are walked. A bad generator
    call or an unsupported form raises :class:`ConfigError` naming the fix.
    With ``hold_sweeps`` a generator under a ``sweeps`` key is left as written (the
    plan keeps definitions, and the model checks the call).
    """
    if isinstance(data, dict):
        if len(data) == 1:
            (key, value) = next(iter(data.items()))
            if key in OLD_GENERATOR_FIXES and isinstance(value, list):
                raise ConfigError(
                    file=file,
                    field=_field or None,
                    problem=f"'{key}' was removed",
                    fix=f"use {OLD_GENERATOR_FIXES[key]}",
                )
            if key == "repeat" and isinstance(value, list):
                raise ConfigError(
                    file=file,
                    field=_field or None,
                    problem="'repeat' with a list was removed",
                    fix="use {repeat: {value, count}}",
                )
            if (
                key in GENERATORS
                and isinstance(value, dict)
                and not _has_param_ref(value)
                and not (hold_sweeps and _under_sweeps(_field))
            ):
                try:
                    return generate(key, value)
                except ConfigError as exc:
                    raise ConfigError(
                        file=file, field=_field or None, problem=exc.problem, fix=exc.fix
                    ) from exc
            if key in GENERATORS and isinstance(value, list):
                raise ConfigError(
                    file=file,
                    field=_field or None,
                    problem=f"generator '{key}' takes named arguments",
                    fix=f"use {{{key}: {{...}}}} with named arguments",
                )
        return {
            k: expand_ranges(
                v, file, f"{_field}.{k}" if _field else str(k), hold_sweeps=hold_sweeps
            )
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [
            expand_ranges(item, file, f"{_field}[{i}]", hold_sweeps=hold_sweeps)
            for i, item in enumerate(data)
        ]
    return data


# =============================================================================
# YAML output formatter — write-time
# =============================================================================
#
# Block-style for structural keys, flow-style for compact leaf dicts and
# short scalar lists. Strings are double-quoted to dodge YAML's reserved
# words (on/off/yes/no).
#
# All ``_fmt_*`` helpers below are private implementation detail of
# :func:`dump_yaml`; nothing else in the module imports them.


_FMT_BLOCK_KEYS = {
    # Catalog
    "when",
    "signals",
    "conditions",
    "controls",
    "attributes",
    "capabilities",
    "channels",
    "catalog_entry",
    "specs",
    # Parts
    "characteristics",
    "vectors",
    "limits",
    # Steps (execution grain)
    "steps",
    # Station / fixture
    "instruments",
    "roles",
    "pins",
}


def _fmt_is_scalar(v: Any) -> bool:
    return isinstance(v, (str, int, float, bool, type(None)))


def _fmt_quote_if_needed(v: Any) -> Any:
    """Quote all string values for safe, unambiguous YAML output."""
    if isinstance(v, str):
        return DoubleQuotedScalarString(v)
    return v


def _fmt_apply_style(data: Any, key: str | None = None) -> Any:
    """Recursively apply TesterKit YAML style rules."""
    if isinstance(data, dict):
        cm = CommentedMap()
        for k, v in data.items():
            cm[k] = _fmt_apply_style(v, key=k)
        # key is None only at the document root (the initial call from
        # dump_yaml). Never flow-style the whole document onto one
        # line — that used to be unreachable (every generated file had
        # at least one non-scalar block-key field), but a trimmed
        # testerkit.yaml (exclude_defaults) can legitimately be all-scalar
        # at the root, and human-editable config should stay block.
        if (
            key is not None
            and key not in _FMT_BLOCK_KEYS
            and all(_fmt_is_scalar(v) for v in data.values())
        ):
            cm.fa.set_flow_style()
        return cm
    if isinstance(data, list):
        cs = CommentedSeq()
        for item in data:
            cs.append(_fmt_apply_style(_fmt_quote_if_needed(item)))
        if all(_fmt_is_scalar(v) for v in data) and len(data) <= 8:
            cs.fa.set_flow_style()
        return cs
    return _fmt_quote_if_needed(data)


def remove_project_key(path: Path, key: str) -> bool:
    """Remove a top-level ``key`` from a project YAML file, keeping comments.

    Returns True if the key was present (and the file was rewritten).
    """
    ry = YAML()
    ry.preserve_quotes = True
    with path.open() as f:
        doc = ry.load(f)
    if key not in doc:
        return False
    del doc[key]
    with path.open("w") as f:
        ry.dump(doc, f)
    return True


def dump_yaml(data: dict[str, Any]) -> str:
    """Dump a dict to a YAML string with TesterKit conventions."""
    styled = _fmt_apply_style(data)
    ry = YAML()
    ry.default_flow_style = False
    ry.width = 120
    ry.indent(mapping=2, sequence=2, offset=0)
    buf = StringIO()
    ry.dump(styled, buf)
    return buf.getvalue()


# =============================================================================
# Instrument-type normalization — load-time
# =============================================================================
#
# `type:` values get lowercased and aliased to canonical InstrumentType
# vocabulary. Unknown types soft-warn (custom types are fine) but typos
# get surfaced.


_INSTRUMENT_TYPE_ALIASES: dict[str, str] = {
    "digital_multimeter": InstrumentType.DMM,
    "scope": InstrumentType.OSCILLOSCOPE,
    "power_supply": InstrumentType.PSU,
    "dc_power_supply": InstrumentType.PSU,
    "fgen": InstrumentType.FUNCTION_GENERATOR,
    "eload": InstrumentType.ELECTRONIC_LOAD,
    "rf_siggen": InstrumentType.RF_SIGNAL_GENERATOR,
    "signal_generator": InstrumentType.RF_SIGNAL_GENERATOR,
    "picoammeter": InstrumentType.ELECTROMETER,
    "optical_power_meter": InstrumentType.POWER_METER,
}

_KNOWN_INSTRUMENT_TYPES = {t.value for t in InstrumentType}


def _normalize_instrument_type(raw: str) -> str:
    """Lowercase, strip, and resolve aliases to canonical type."""
    normalized = raw.strip().lower()
    return _INSTRUMENT_TYPE_ALIASES.get(normalized, normalized)


def normalize_and_check_instrument_types(
    instruments: dict[str, dict],
    *,
    project_root: Path | None = None,
) -> tuple[dict[str, dict], list[str]]:
    """Normalize instrument types and warn about unknown ones.

    Args:
        instruments: Dict of instrument name → config dict. Each config
            must have a ``type`` key.
        project_root: Project root for catalog discovery; defaults to cwd.

    Returns:
        ``(instruments with normalized types, list of warning strings)``
    """
    msgs: list[str] = []
    for name, config in instruments.items():
        if "type" not in config:
            continue
        original = config["type"]
        config["type"] = _normalize_instrument_type(original)
        if config["type"] != original:
            msgs.append(f"instruments.{name}: Normalized type '{original}' → '{config['type']}'")
        if config["type"] not in _KNOWN_INSTRUMENT_TYPES:
            known = _known_catalog_types(project_root=project_root)
            if known and config["type"] not in known:
                msgs.append(
                    f"instruments.{name}: Type '{config['type']}' "
                    "not in InstrumentType enum or any catalog entry — "
                    "this is fine for custom types, but check for typos."
                )
    return instruments, msgs


def _known_catalog_types(*, project_root: Path | None = None) -> set[str]:
    """Collect instrument types present in loaded catalog entries."""
    try:
        types: set[str] = set()
        for entry, _ in _iter_loaded_catalog_entries(find_catalog_dirs(project_root=project_root)):
            if entry.type:
                types.add(entry.type.lower())
        return types | _KNOWN_INSTRUMENT_TYPES
    except OSError as exc:
        warnings.warn(
            f"Could not load instrument catalog: {exc}",
            RuntimeWarning,
            stacklevel=2,
        )
        return _KNOWN_INSTRUMENT_TYPES
