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
When None (the default), the project folder (``testerkit.yaml`` at or above the current
folder), else the current folder.

Carve-outs from the four-verb pattern:

* ``load_project_config`` returns a default ``ProjectConfig(name="testerkit")``
  if ``testerkit.yaml`` is missing instead of raising; use ``load_project``
  for strict file-must-exist semantics.
* ``save_asset`` finds the file of an existing asset by definition + serial, and accepts
  an explicit ``target_path=`` for a new one.

File name is the id: the loaders for stations, fixtures, parts and catalog
entries take the filename stem as the entity id. A definition file with an
``id:`` key raises ``ConfigError``.
"""

from __future__ import annotations

import copy
import os
import re
import time
from collections.abc import Callable, Container, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager, nullcontext, suppress
from contextvars import ContextVar
from io import StringIO
from pathlib import Path
from typing import Any, Literal, Protocol, TypeVar

import yaml
from pydantic import BaseModel, ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.representer import RoundTripRepresenter
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

from testerkit.config_errors import (
    ConfigError,
    ImpossibleValue,
    did_you_mean,
    raise_all,
    warn,
)
from testerkit.models.asset import (
    Asset,
    AssetKind,
    FixtureAsset,
    InstrumentAsset,
    StationAsset,
    asset_definition,
    asset_kind,
    kind_of_asset,
)
from testerkit.models.capability import ChannelTopology, band_nesting_notes
from testerkit.models.catalog import InstrumentDefinition
from testerkit.models.config_problem import (
    ConfigProblem,
    DefinitionScan,
    config_error_from_validation,
)
from testerkit.models.definition_files import DefinitionFile, DefinitionFiles, SaveResult
from testerkit.models.enums import InstrumentType
from testerkit.models.global_config import GlobalConfig
from testerkit.models.local_state import LocalState
from testerkit.models.names_and_units import (
    NamesAndUnits,
    get_project_root,
    project_folder,
    project_root_for,
)
from testerkit.models.part import PartDefinition
from testerkit.models.project import ProfileConfig, ProfileEntry, ProjectConfig
from testerkit.models.sequence import CLEARABLE_KEYS, SECTIONS, SequenceConfig
from testerkit.models.station import StationDefinition, StationInstrumentConfig
from testerkit.models.test_config import FixtureDefinition, is_param_ref
from testerkit.utils import pending
from testerkit.utils.generators import GENERATORS, OLD_GENERATOR_FIXES, generate
from testerkit.utils.paths import (
    _resolve_root,
    get_asset_paths,
    get_fixture_paths,
    get_part_paths,
    get_sequence_paths,
    get_station_paths,
)
from testerkit.utils.pending import pending_texts
from testerkit.yaml_save import (
    EXPONENT_NUMBER,
    NEW_FILE,
    NumberDumper,
    NumberLoader,
    StaleVersionError,
    UnwritableChangeError,
    YamlText,
    check_definition_id,
    check_version,
    check_writable,
    comment_texts,
    dump_facts,
    file_version,
    move_link_and_write,
    patch_yaml,
    rename_key,
    save_text,
    text_diff,
    version_of,
    with_line_endings,
    write_atomic,
    write_differences,
)


class _HasId(Protocol):
    @property
    def id(self) -> str: ...


_T = TypeVar("_T", bound=_HasId)

_YAML_LOAD_ERRORS = (yaml.YAMLError, ValidationError, OSError, ValueError)


_M = TypeVar("_M", bound=BaseModel)
_E = TypeVar("_E", bound=ConfigError)
_L = TypeVar("_L")


def id_key_error(entity_id: str, file: Path | None = None) -> ConfigError:
    """The error for a definition that carries an ``id:`` key; the file name is the id."""
    return ConfigError(
        file=file,
        field="id",
        problem="definitions have no id key; the file name is the id",
        fix=f"delete the 'id:' line — this file's id is '{entity_id}'",
    )


def _require_mapping(data: Any, path: Path) -> None:
    if not isinstance(data, dict):
        raise ConfigError(
            file=path,
            problem=f"the file's top level is a {type(data).__name__}, not a mapping of fields",
            fix="write `field: value` lines at the top level, with no leading `-`",
        )


def _validate_with_filename_id(model_cls: type[_M], data: dict[str, Any], path: Path) -> _M:
    """Validate a definition; its id is the file name stem and an ``id:`` key is an error."""
    _require_mapping(data, path)
    if "id" in data:
        raise id_key_error(path.stem, path)
    given = {"id": path.stem} | data
    try:
        with project_root_for(path):
            return model_cls.model_validate(given)
    except ValidationError as exc:
        raise config_error_from_validation(exc, path, given) from exc


__all__ = [
    "load_strict",
    # Browsing scans
    "scan_catalog_entries",
    "scan_fixtures",
    "scan_assets",
    "scan_parts",
    "scan_profiles",
    "scan_stations",
    # Catalog
    "copy_instrument_template",
    "find_by_model",
    "find_catalog_dirs",
    "instrument_templates",
    "get_catalog_entry",
    "list_catalog_entries",
    "load_catalog_entry",
    "load_catalog_from_directory",
    "resolve_catalog_ref",
    "save_catalog_entry",
    # Fixture
    "check_fixture_fit",
    "check_part_pins",
    "channel_problem",
    "fixture_channel_errors",
    "selectable_stations",
    "fixture_fits_station",
    "fixture_parts_to_check",
    "check_part_listed",
    "listed_parts",
    "get_fixture",
    "list_fixtures",
    "load_fixture",
    "save_fixture",
    # Assets
    "asset_file_stem",
    "check_assets",
    "find_asset",
    "find_instrument_asset",
    "overlay_station_asset",
    "station_address_error",
    "overlay_fixture_asset",
    "fixture_base_chain",
    "fixture_roles",
    "station_with_fixture",
    "instrument_definition_chain",
    "get_asset",
    "list_assets",
    "load_asset",
    "save_asset",
    # Part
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
    "load_project_data_dir",
    "load_names_and_units",
    # Sequence
    "get_sequence",
    "list_sequences",
    "load_sequence",
    # Station
    "find_station_config",
    "get_station",
    "list_stations",
    "load_station",
    "station_base_chain",
    "part_base_chain",
    "station_templates",
    "merge_definition",
    "save_station",
    "NEW_FILE",
    "StaleVersionError",
    "check_writable",
    "version_of",
    "definition_file",
    "save_target",
    "definition_snapshot",
    "UnwritableChangeError",
    "file_version",
    "file_content",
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
    "merged_definition_files",
    "kind_yaml_files",
    "reading_saved_config",
    "check_instrument_types",
    # A file's own text (testerkit.editing)
    "pending_texts",
    "check_definition_loads",
    "check_version",
    "definition_diff",
    "definition_path",
    "definition_text",
    "delete_definition_file",
    "merged_content",
    "new_definition_text",
    "parse_definition_text",
    "patched_definition_text",
    "read_definition_bytes",
    "write_definition_text",
]

# =============================================================================
# Internal helpers
# =============================================================================


class _StrictLoader(NumberLoader):
    """The loader of definition files: it rejects a map key repeated at one level."""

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


def _file_text(path: Path) -> str:
    if not pending.is_pending(path):
        return path.read_text()
    text = pending.pending_text(path)
    if text is None:
        raise FileNotFoundError(f"No such file: {path}")
    return text


@contextmanager
def _one_read(path: Path) -> Iterator[str]:
    """Read *path* once: its version, with the loaders reading those very bytes inside.

    Text already pending for *path* stays; the version is the file's on disk, or the text's
    when there is no file yet. A file that cannot be decoded is left to the loader, which
    names it in its error.
    """
    if pending.is_pending(path):
        yield file_version(path) or version_of(_file_text(path).encode("utf-8"))
        return
    data = path.read_bytes()
    text = None
    with suppress(UnicodeDecodeError):
        text = data.decode("utf-8").replace("\r\n", "\n")
    with pending_texts({path: text}) if text is not None else nullcontext():
        yield version_of(data)


def _not_readable(exc: Exception, path: Path) -> ConfigError:
    """The error for text that is not YAML (or not text): the line, not the parser's words."""
    mark = getattr(exc, "problem_mark", None)
    if mark is None:
        return ConfigError(file=path, problem=str(exc))
    line = mark.line + 1
    return ConfigError(file=path, line=line, problem=f"line {line} is not valid YAML")


def read_yaml(path: Path, *, hold_sweeps: bool = False) -> dict[str, Any]:
    """Read a YAML file and return parsed dict (or empty dict).

    A map key repeated at one level raises :class:`ConfigError` with the
    file, line and key. Generator mappings (``{linear: {...}}`` and
    friends) are expanded in place before the result is handed to callers;
    with ``hold_sweeps`` the ones under a ``sweeps`` key stay as written.
    See :func:`expand_ranges` below for the supported keys. A ``testerkit.yaml``
    inside a kind folder raises :class:`ConfigError`.
    """
    if is_misplaced_project_file(path, get_project_root()):
        folder = path.resolve().parent.name
        raise ConfigError(
            file=path,
            problem=(
                f"`testerkit.yaml` is the name of the project file, which is not read in "
                f"the folder `{folder}/`"
            ),
            fix="rename this file",
        )
    try:
        loaded = _load_yaml_text(_file_text(path), path) or {}
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        raise _not_readable(exc, path) from exc
    return expand_ranges(loaded, path, hold_sweeps=hold_sweeps)


def read_yaml_line(path: Path, key_path: list[str | int]) -> int | None:
    """Return the 1-based line of the node at ``key_path``, or ``None``.

    ``key_path`` is a list of mapping keys and list indexes, e.g.
    ``["phases", "production", "require", 2]``. The file is composed with the
    strict loader's node tree, so no values are constructed.
    """
    loader = _StrictLoader(_file_text(path))
    try:
        node = loader.get_single_node()
    finally:
        loader.dispose()
    line: int | None = None
    for step in key_path:
        if node is None:
            return None
        if isinstance(node, yaml.MappingNode) and isinstance(step, str):
            found = None
            for key_node, value_node in node.value:
                if key_node.value == step:
                    found = value_node
                    line = key_node.start_mark.line + 1
            node = found
        elif isinstance(node, yaml.SequenceNode) and isinstance(step, int):
            node = node.value[step] if 0 <= step < len(node.value) else None
            line = None if node is None else node.start_mark.line + 1
        else:
            return None
    if node is None:
        return None
    return line if key_path else node.start_mark.line + 1


_KIND_FOLDERS: dict[str, str] = {
    "instruments": "instrument",
    "parts": "part",
    "stations": "station",
    "fixtures": "fixture",
    "assets": "asset",
    "profiles": "profile",
    "sequences": "sequence",
}


def is_misplaced_project_file(path: Path, project_root: Path | None = None) -> bool:
    """Whether *path* is a ``testerkit.yaml`` inside a kind folder: of *project_root*, or of
    the nearest project above the folder that holds it. One elsewhere below a project is a
    project of its own."""
    if path.name != "testerkit.yaml":
        return False
    resolved = path.resolve()
    above = next(
        (f for f in resolved.parent.parents if pending.is_file(f / "testerkit.yaml")), None
    )
    for root in (project_root, above):
        if root is not None and resolved.is_relative_to(root.resolve()):
            inside = resolved.relative_to(root.resolve()).parts
            if len(inside) > 1 and inside[0] in _KIND_FOLDERS:
                return True
    return False


def _is_skipped(inside: tuple[str, ...]) -> bool:
    """Whether the loaders skip a file at *inside* (its path below the kind folder).

    ``_``-prefixed files are never definitions.
    """
    return inside[-1].startswith("_")


# Set while the files of a saved run configuration are read, which do use the reserved folders.
_SAVED_CONFIG: ContextVar[bool] = ContextVar("testerkit_saved_config", default=False)


@contextmanager
def reading_saved_config() -> Iterator[None]:
    """Read definitions from a project rebuilt from a run's ``run_config.yaml``."""
    token = _SAVED_CONFIG.set(True)
    try:
        yield
    finally:
        _SAVED_CONFIG.reset(token)


def kind_yaml_files(kind_dir: Path) -> Iterator[Path]:
    """Iterate the definition files below one kind folder, sorted, subfolders included.

    The one walk behind every list, get, scan, run lookup and ``validate``.
    Yields nothing if *kind_dir* does not exist.
    """
    if not pending.is_dir(kind_dir):
        return
    if kind_dir.name == "stations" and pending.glob(kind_dir / "types", "*.yaml"):
        raise ConfigError(
            file=kind_dir / "types",
            problem="station types were removed",
            fix=(
                "move the shared roles into a station definition and use `base:`; "
                "delete stations/types/"
            ),
        )
    for yaml_file in pending.rglob(kind_dir, "*.yaml"):
        inside = yaml_file.relative_to(kind_dir).parts
        reserved = next((name for name in ("_inline", "_outside") if name in inside[:-1]), None)
        if reserved and not _SAVED_CONFIG.get():
            raise ConfigError(
                file=yaml_file,
                problem=f"the folder name `{reserved}` is reserved",
                fix="move the file, or rename the folder",
            )
        if not _is_skipped(inside):
            yield yaml_file


def definition_files(directory: Path, *, project_root: Path | None = None) -> list[Path]:
    """The YAML files below *directory* that the loaders would read.

    Files outside every kind folder of the project are kept: ``validate``
    reports each of them as having no kind.
    """
    root = _resolve_root(project_root).resolve()
    files: list[Path] = []
    for yaml_file in pending.rglob(directory, "*.yaml"):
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
    ``profiles`` or ``sequences``); a file named ``testerkit.yaml`` is the ``project``, unless it
    is in one of those folders. A file outside the project root or outside those folders
    returns ``None``. The result is a :data:`FILE_LOADERS` key.
    """
    resolved = path.resolve()
    root = _resolve_root(project_root)
    if resolved.name == "testerkit.yaml" and not is_misplaced_project_file(resolved, root):
        return "project"
    try:
        parts = resolved.relative_to(root.resolve()).parts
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
    """The entity's file, or where a new one goes (the writer makes the folder)."""
    check_definition_id(entity_id)
    # 1. Find existing file
    existing = _unique_hit(search_paths, entity_id, default_dir_name.removesuffix("s"))
    if existing is not None:
        return existing

    # 2. Use first existing directory
    for search_dir in search_paths:
        if pending.exists(search_dir):
            return search_dir / f"{entity_id}.yaml"

    # 3. The default directory
    return _resolve_root(project_root) / default_dir_name / f"{entity_id}.yaml"


def _write_model(path: Path, model_data: dict[str, Any]) -> None:
    """Write a model dict to YAML using TesterKit formatting conventions."""
    write_atomic(path, dump_yaml(model_data).encode("utf-8"), create=True)


def sparse_dump(model: SequenceConfig | ProfileConfig) -> dict[str, Any]:
    """*model* as it is written: the fields that differ from defaults, and every clear.

    A ``null`` that clears an inherited setting equals the field's default, and leaving it
    out would bring the inherited value back, so it is kept.
    """
    data = model.model_dump(exclude_defaults=True)
    _keep_all_clears(model, data)
    return data


def _keep_all_clears(model: SequenceConfig | ProfileConfig, data: dict[str, Any]) -> None:
    _keep_clears(model, data)
    if isinstance(model, ProfileConfig):
        for key, entry in model.steps.items():
            _keep_clears(entry, data["steps"][key])
    else:
        for section in SECTIONS:
            written_list = data.get(model.keyed_word(section), [])
            for step, written in zip(getattr(model, section), written_list, strict=True):
                _keep_clears(step, written)


def _keep_clears(model: BaseModel, written: dict[str, Any]) -> None:
    for key in CLEARABLE_KEYS:
        if key in model.model_fields_set and getattr(model, key) is None:
            written[key] = None


_DUPLICATE_FIX = "rename one of the files, the file name is the id"


def load_strict(loader: Callable[[Path], _L], path: Path) -> _L:
    """Load one definition file; any failure is a ``ConfigError`` naming the file."""
    try:
        return loader(path)
    except ConfigError:
        raise
    except ValidationError as exc:
        try:
            data = read_yaml(path)
        except _YAML_LOAD_ERRORS:
            data = None
        raise config_error_from_validation(exc, path, data) from exc
    except _YAML_LOAD_ERRORS as exc:
        raise ConfigError(problem=str(exc), file=path) from exc


def _validate_yaml_file(model_cls: type[_M], path: Path) -> _M:
    """Read *path* and validate it as *model_cls*; a schema or syntax error is a ``ConfigError``."""
    data: object = None
    try:
        with project_root_for(path):
            data = read_yaml(path)
            return model_cls.model_validate(data)
    except ValidationError as exc:
        raise config_error_from_validation(exc, path, data) from exc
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
    The kinds are the folders of ``_KIND_FOLDERS`` that hold one definition per file.
    """
    for folder, kind in _KIND_FOLDERS.items():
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
    naming both. Runs use it to resolve ``--station-definition`` / ``--fixture-definition``.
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


def _profile_files(project_root: Path) -> list[Path]:
    """The ``profiles/<name>.yaml`` files of a project (subfolders included)."""
    return list(kind_yaml_files(project_root / "profiles"))


def save_profile(
    name: str,
    profile: ProfileConfig,
    *,
    project_root: Path | None = None,
    version: str | None = None,
    preview: bool = False,
) -> SaveResult:
    """Save a profile to ``profiles/<name>.yaml``; see :func:`save_station`."""
    check_definition_id(name)
    folder = _resolve_root(project_root) / "profiles"
    hit = _unique_hit([folder], name, "profile")
    return _save_definition(
        hit or folder / f"{name}.yaml",
        profile,
        load_profile,
        lambda: sparse_dump(profile),
        version=version,
        preview=preview,
    )


def load_project(path: Path) -> ProjectConfig:
    """Load and validate a testerkit.yaml project config file.

    Fills ``project.profiles`` from the ``profiles/`` folder beside it, keyed by file
    stem. Every profile is loaded, selected or not; two files with one stem, or a file
    that does not load, raise :class:`ConfigError`.
    """
    project = _validate_yaml_file(ProjectConfig, path)
    seen: dict[str, Path] = {}
    for yaml_path in _profile_files(path.parent):
        name = yaml_path.stem
        if name in seen:
            raise _duplicate_error("profile", name, seen[name], yaml_path)
        seen[name] = yaml_path
        project.profiles[name] = load_profile(yaml_path)
    return project


def load_project_data_dir(project_root: Path) -> Path | None:
    """The folder ``testerkit.yaml`` names as ``data_dir`` (resolved against the project
    root), or ``None`` when the file is absent or names none.

    Reads the project file alone: a broken profile, station or part elsewhere in the project
    never changes where its data lives.

    Raises:
        ConfigError: ``testerkit.yaml`` itself does not load.
    """
    data_dir = load_project_file(project_root).data_dir
    return project_root / data_dir if data_dir else None


def load_project_file(project_root: Path) -> ProjectConfig:
    """``testerkit.yaml`` of a project root read alone: no ``profiles/`` folder, no stations,
    no parts. A default ``ProjectConfig(name="testerkit")`` when the file is absent.

    Use it for settings that must not depend on anything else in the project loading
    (``server.url``, ``files.backend``, ``data_dir``, ``default_station``, retention).

    Raises:
        ConfigError: ``testerkit.yaml`` itself does not load.
    """
    path = project_root / "testerkit.yaml"
    if not pending.exists(path):
        return ProjectConfig(name="testerkit")
    return _validate_yaml_file(ProjectConfig, path)


def profile_file(project_root: Path, name: str) -> Path:
    """The file that states the profile *name*: its own under ``profiles/``, else
    ``testerkit.yaml``."""
    own = (path for path in _profile_files(project_root) if path.stem == name)
    return next(own, project_root / "testerkit.yaml")


def load_profile(path: Path) -> ProfileConfig:
    """Load and validate one ``profiles/<name>.yaml`` file."""
    return _validate_yaml_file(ProfileConfig, path)


def load_project_config(project_root: Path | None = None) -> ProjectConfig:
    """Load ``testerkit.yaml`` from a project root.

    Args:
        project_root: Project root directory. If None, defaults to cwd.

    Returns:
        Validated ProjectConfig model, or a default ``ProjectConfig(name="testerkit")``
        if ``testerkit.yaml`` is not present in the resolved root.
    """
    path = _resolve_root(project_root) / "testerkit.yaml"
    if not pending.exists(path):
        return ProjectConfig(name="testerkit")
    return load_project(path)


LOCAL_STATE_FILE = Path(".testerkit") / "local.yaml"


def load_local_state(project_root: Path) -> LocalState:
    """Load ``.testerkit/local.yaml`` (the recent prompted values); empty when absent.

    Tool state, not a definition: no file kind, no schema entry.
    """
    path = project_root / LOCAL_STATE_FILE
    if not pending.is_file(path):
        return LocalState()
    return _validate_yaml_file(LocalState, path)


def save_local_state(project_root: Path, state: LocalState) -> Path:
    """Write ``.testerkit/local.yaml``, creating the folder.

    ``.testerkit/`` is TesterKit's own state folder: it gets a ``.gitignore`` of ``*`` (as
    ``.venv`` and ``.pytest_cache`` do), so a project never sees an untracked file from it
    and a production run is never refused for an untracked file in it. The file is replaced
    atomically; of two sessions writing at once the last one wins.
    """
    path = project_root / LOCAL_STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    ignore = path.parent / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n")
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temp.write_text(dump_yaml(state.model_dump(exclude_defaults=True)))
    os.replace(temp, path)
    return path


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
    if not pending.exists(path):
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
    a name the base lacks is a ``ConfigError``, except under ``limits``, where ``null``
    also means "do not judge" and needs nothing to remove, Y124). Every other key the variant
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
            elif key != "limits":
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


def _read_station_data(
    path: Path, *, chain: list[str], files: list[Path] | None = None
) -> dict[str, Any]:
    """The station file's data with its ``base:`` chain merged; *chain* collects the ids."""
    return _read_based_data(
        path,
        folder_name="stations",
        label="Station",
        keyed_maps=_STATION_KEYED_MAPS,
        chain=chain,
        files=files,
    )


def _read_based_data(
    path: Path,
    *,
    folder_name: str,
    label: str,
    keyed_maps: tuple[str, ...],
    chain: list[str],
    files: list[Path] | None = None,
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
        files=files,
    )


def load_station(path: Path) -> StationDefinition:
    """Load and validate a station YAML file, resolving ``base:`` (Y78).

    The file name stem is the id; an ``id:`` key is an error.
    """
    data = _read_station_data(path, chain=[])
    try:
        _check_role_definitions(data, path, "stations")
        _fill_role_types(data, path)
        return _validate_with_filename_id(StationDefinition, data, path)
    except ConfigError as exc:
        blamed = _blame_base_file(path, exc, "stations", _STATION_KEYED_MAPS)
        if blamed is exc:
            raise
        raise blamed from exc


def _check_role_definitions(data: dict[str, Any], path: Path, folder_name: str) -> None:
    """Every role ``definition:`` names a definition in the project (Y41, Y171)."""
    roles = data.get("instruments")
    if not isinstance(roles, dict):
        return
    project_root = _kind_folder(path, folder_name).parent
    for role, config in roles.items():
        ref = config.get("definition") if isinstance(config, dict) else None
        if ref and resolve_catalog_ref(ref, project_root=project_root) is None:
            raise ConfigError(
                file=path,
                field=f"instruments.{role}.definition",
                problem=f"there is no instrument definition {ref!r}",
                fix="name a file in the project's instruments/ (its file name without .yaml)",
            )


def _fill_role_types(data: dict[str, Any], path: Path) -> None:
    """Give every role that names no ``type`` the type of its ``definition``.

    A role with neither a ``type`` nor a definition that gives one is a ``ConfigError``.
    The role's own ``type`` always wins: types are advisory.
    """
    roles = data.get("instruments")
    if not isinstance(roles, dict):
        return
    stations_dir = next(
        (folder for folder in path.parents if folder.name == "stations"), path.parent
    )
    for role, config in roles.items():
        if not isinstance(config, dict) or config.get("type"):
            continue
        ref = config.get("definition")
        definition = resolve_catalog_ref(ref, project_root=stations_dir.parent) if ref else None
        if definition is None:
            raise ConfigError(
                file=path,
                field=f"instruments.{role}.type",
                problem="a role needs `type`, or a `definition` that gives one",
                fix=(
                    f"add `type:` to the {role!r} role, or name an existing instrument "
                    "definition in `definition:`"
                ),
            )
        config["type"] = definition.type


def _blame_base_file(path: Path, exc: _E, folder_name: str, keyed_maps: tuple[str, ...]) -> _E:
    """:func:`_blame_one` for *exc* and for every other problem it carries."""
    found = _blame_one(path, exc, folder_name, keyed_maps)
    also, listed = (
        tuple(_blame_one(path, e, folder_name, keyed_maps) for e in kept)
        for kept in (exc.also, exc.listed)
    )
    found.also, found.listed = also, listed
    return found


def _blame_one(path: Path, exc: _E, folder_name: str, keyed_maps: tuple[str, ...]) -> _E:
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
    return exc.relocated(file=current)


def station_base_chain(path: Path, *, files: list[Path] | None = None) -> list[str]:
    """The station's id followed by each definition it builds on with ``base:``.

    Bases are found in the station file's own ``stations/`` folder, wherever that is.
    """
    chain: list[str] = []
    _read_station_data(path, chain=chain, files=files)
    return chain


def declaring_file(path: Path, role: str, *, kind: Literal["station", "fixture"]) -> Path:
    """The file in *path*'s ``base:`` chain whose own ``instruments:`` declares *role*.

    Nearest first; *path* when none does (Y218 (43)(c)).
    """
    files: list[Path] = []
    if kind == "station":
        _read_station_data(path, chain=[], files=files)
    else:
        _read_fixture_data(path, chain=[], files=files)
    for file in files:
        if role in (read_yaml(file).get("instruments") or {}):
            return file
    return path


_BASE_LINE = re.compile(r"""^base:[ \t]*["']?([^\s"'#]+)""", re.MULTILINE)


def declared_bases(path: Path) -> list[str]:
    """The `base:` a definition file that does not load declares, read from its text."""
    try:
        if pending.is_pending(path):
            return _BASE_LINE.findall(_file_text(path))
        return _BASE_LINE.findall(path.read_text(errors="replace"))
    except OSError:
        return []


def station_templates(
    paths: Sequence[Path],
    *,
    assets: Sequence[Asset] | None = None,
    also_built_on: Iterable[str] = (),
    project_root: Path | None = None,
) -> set[Path]:
    """The files among *paths* that are station templates (Y167).

    A template has no instance facts (no ``hostname``, ``location``, role ``resource_name`` or
    role ``serial_number``) and another file among *paths* builds on it with ``base:``. A
    definition with instance facts stays selectable even when it is also a base. *assets* are
    the project's assets when the caller already loaded them; otherwise they are read from
    *project_root*. *also_built_on* names bases declared by files that are not in *paths*.
    """
    stations = {path: load_station(path) for path in paths}
    built_on = {station.base for station in stations.values() if station.base}
    built_on.update(also_built_on)
    # A station copy names its definition: that definition is run on a real machine.
    if assets is None:
        assets = list_assets(project_root=project_root)
    with_a_copy = {asset.station for asset in assets if isinstance(asset, StationAsset)}
    return {
        path
        for path, station in stations.items()
        if path.stem in built_on
        and path.stem not in with_a_copy
        and station.hostname is None
        and station.location is None
        and all(
            role.resource_name is None and role.serial_number is None
            for role in station.instruments.values()
        )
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
    version: str | None = None,
    preview: bool = False,
) -> SaveResult:
    """Save station configuration to YAML file.

    An existing file is changed only where *station* differs from it: comments, key order
    and untouched lines stay as written. A station with ``base:`` is written sparse, so
    inherited roles and values stay inherited.

    Args:
        station: The station to save.
        project_root: The project; the current one when left out.
        version: The :func:`file_version` the caller read. When given, a file that
            differs or is gone is not written. ``NEW_FILE`` when the caller found no
            file: one that is there now is not written.
        preview: Return the diff without writing.

    Raises:
        StaleVersionError: *version* is not the file's.
        ConfigError: the existing file, or what would be written, does not load.
    """
    target_file = _resolve_save_path(
        station.id,
        get_station_paths(project_root),
        "stations",
        project_root,
    )

    def load_base(ref: str) -> StationDefinition | None:
        return get_station(ref, project_root=project_root)

    def new_file() -> dict[str, Any]:
        data = _facts(station, defaults=True)
        if station.base:
            return _sparse_definition_data(
                data, target_file, load_base(station.base), _STATION_KEYED_MAPS
            )
        _drop_default_labels(data, station.id)
        return data

    return _save_definition(
        target_file,
        station,
        load_station,
        new_file,
        keyed_maps=_STATION_KEYED_MAPS,
        load_base=load_base,
        version=version,
        preview=preview,
    )


def _sparse_definition_data(
    new: dict[str, Any],
    target_file: Path,
    inherited: BaseModel | None,
    keyed_maps: tuple[str, ...],
    *,
    exclude: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """What a ``base:`` file should hold: its own content updated with the model *new*.

    The one sparse save of every definition built on ``base:`` (station, part, fixture,
    instrument): the file keeps only its own values, so what it inherits stays inherited
    and later edits of the base keep flowing in.

    - A plain key is written when the file already held it or its value differs from
      what is inherited; a key the model no longer has is dropped, or written ``key: null``
      when the base holds it (the clear survives a reload).
    - A key in *keyed_maps* merges by entry name: an entry the file already held is
      rewritten, one it did not hold is written only when it differs from the base's, and
      an inherited entry the model no longer has is written ``name: null``.

    An entry the file holds replaces the base's whole: a key inside it that the model no
    longer has is dropped from the entry, and the base's value for that key does not flow in.

    Raises:
        ConfigError: *inherited* is ``None``; the file's ``base:`` names no definition.
    """
    own: dict[str, Any] = read_yaml(target_file) if pending.exists(target_file) else {}
    if inherited is None:
        raise _base_not_found(target_file, new.get("base") or own.get("base"))
    base_data = dump_facts(inherited, exclude=exclude)
    for key, value in new.items():
        if key in keyed_maps:
            continue
        if key in own or value != base_data.get(key):
            own[key] = value
    for key in (*own, *base_data):
        if key in keyed_maps or key in new:
            continue
        if base_data.get(key) is not None:
            own[key] = None
        else:
            own.pop(key, None)
    for key in keyed_maps:
        own_entries: dict[str, Any] = dict(own.get(key) or {})
        base_entries: dict[str, Any] = base_data.get(key) or {}
        now: dict[str, Any] = new.get(key) or {}
        entries: dict[str, Any] = {
            name: entry
            for name, entry in now.items()
            if name in own_entries or base_entries.get(name) != entry
        }
        for name in base_entries:
            if name not in now:
                entries[name] = None
        if entries:
            own[key] = entries
        else:
            own.pop(key, None)
    return own


def _parses_as(snippet: str, data: Any) -> bool:
    try:
        return yaml.load(snippet, Loader=NumberLoader) == data
    except yaml.YAMLError:
        return False


@contextmanager
def definition_snapshot(
    folder: str, entity_id: str, *, project_root: Path | None = None
) -> Iterator[str | None]:
    """The version of ``<folder>/**/<entity_id>.yaml``, as a save takes it; ``None`` without one.

    Inside the block the loaders read the very bytes the version is a hash of, so the
    content and the version come from one read.
    """
    path = find_definition_file(_resolve_root(project_root) / folder, entity_id)
    if path is None:
        yield None
        return
    with _one_read(path) as version:
        yield version


def definition_file(
    folder: str, entity_id: str, *, project_root: Path | None = None
) -> Path | None:
    """The file a save of *entity_id* changes, ``None`` for a new one.

    Raises:
        UnwritableChangeError: *entity_id* is not a plain file name.
    """
    check_definition_id(entity_id)
    return find_definition_file(_resolve_root(project_root) / folder, entity_id)


def save_target(
    folder: Literal["stations", "fixtures"], entity_id: str, *, project_root: Path | None = None
) -> Path:
    """The file a save of a station or fixture writes, new or not."""
    search = {"stations": get_station_paths, "fixtures": get_fixture_paths}[folder]
    return _resolve_save_path(entity_id, search(project_root), folder, project_root)


def file_content(definition: BaseModel) -> dict[str, Any]:
    """A loaded definition as the content that would save it unchanged: set values only."""
    exclude = None
    if isinstance(definition, PartDefinition):
        exclude = _PART_COMPUTED
    elif isinstance(definition, InstrumentDefinition):
        exclude = _CATALOG_COMPUTED
    data = dump_facts(definition, mode="json", exclude_defaults=True, exclude=exclude)
    if isinstance(definition, (SequenceConfig, ProfileConfig)):
        _keep_all_clears(definition, data)  # or a save that leaves them out would drop them
    data.pop("id", None)
    return data


def _facts(model: BaseModel, exclude: Any = None, *, defaults: bool = False) -> dict[str, Any]:
    """The keys a definition file holds: set values only (with *defaults*, every value)."""
    if not defaults and isinstance(model, (SequenceConfig, ProfileConfig)):
        return sparse_dump(model)  # a ``null`` that clears is a key the file holds
    return dump_facts(model, exclude_defaults=not defaults, exclude=exclude)


def _save_definition(
    path: Path,
    model: BaseModel,
    loader: Callable[[Path], Any],
    new_file: Callable[[], dict[str, Any]],
    *,
    keyed_maps: tuple[str, ...] = (),
    load_base: Callable[[str], BaseModel | None] | None = None,
    exclude: Any = None,
    version: str | None,
    preview: bool,
) -> SaveResult:
    """The one write of a definition, profile or asset file.

    A new file is written whole from *new_file*. An existing one is changed in place,
    only where *model* differs from what it loads as now. The result is loaded through
    *loader* before it reaches *path*, and replaces the file in one step.

    Raises:
        StaleVersionError: *version* is given and is not the file's.
        UnwritableChangeError: the change cannot be written into the file.
        ConfigError: the existing file, or the result, does not load.
    """

    def change(before: str) -> str:
        with pending_texts({path: before}):
            current = load_strict(loader, path)
        doc: dict[str, Any] = _load_yaml_text(before, path) or {}
        new = model
        if isinstance(new, SequenceConfig):
            new = new.with_main_word_of(current)  # a save keeps the file's word
        if keyed_maps and getattr(new, "base", None) != doc.get("base"):
            doc = _rebased_data(
                path, doc, current, new, load_base, keyed_maps=keyed_maps, exclude=exclude
            )
        else:
            write_differences(
                doc,
                _facts(current, exclude),
                _facts(new, exclude),
                keyed_maps=keyed_maps,
                base=_base_facts(doc.get("base"), load_base, path) if load_base else None,
                full=dump_facts(new, exclude_unset=True, exclude=exclude),
            )
        if isinstance(new, (StationDefinition, PartDefinition)) and not doc.get("base"):
            # Only a label that just went back to its default: a stated one stays.
            stated = [x for x in _DEFAULT_LABELS if getattr(current, x, path.stem) == path.stem]
            _drop_default_labels(doc, path.stem, keep=stated)
        return patch_yaml(before, doc, path, _YAML_TEXT)

    def check(after: str) -> None:
        with pending_texts({path: after}):
            load_strict(loader, path)

    return save_text(
        path,
        change,
        lambda: dump_yaml(new_file()),
        check,
        version=version,
        preview=preview,
    )


# A definition's labels that default to its id, the file name.
_DEFAULT_LABELS = ("name", "part_number")


def _drop_default_labels(data: dict[str, Any], entity_id: str, keep: Container[str] = ()) -> None:
    """A label that equals its default, the id, has no line in a file; *keep* names
    the labels to leave as they are."""
    for label in _DEFAULT_LABELS:
        if label not in keep and data.get(label) == entity_id:
            del data[label]


def _rebased_data(
    path: Path,
    own: dict[str, Any],
    current: BaseModel,
    model: BaseModel,
    load_base: Callable[[str], BaseModel | None] | None,
    *,
    keyed_maps: tuple[str, ...],
    exclude: Any,
) -> dict[str, Any]:
    """What a file should hold after its ``base:`` changed, which changes what every
    inherited value is. What the file states and did not change stays as written."""
    base_ref = getattr(model, "base", None)
    if base_ref and load_base is not None:
        data = _sparse_definition_data(
            _facts(model, exclude, defaults=True),
            path,
            load_base(base_ref),
            keyed_maps,
            exclude=exclude,
        )
    else:
        data = _facts(model, exclude)
        _drop_default_labels(data, path.stem, keep=own)
    was, now = _facts(current, exclude), _facts(model, exclude)
    for key, held in own.items():
        if key == "base":
            continue
        if key in keyed_maps and isinstance(held, dict):
            for name, entry in held.items():
                stated = (now.get(key) or {}).get(name)
                if stated is not None and stated == (was.get(key) or {}).get(name):
                    data.setdefault(key, {})[name] = entry
        elif key in now and was.get(key) == now[key]:
            data[key] = held
    return data


def _base_not_found(path: Path, base_ref: object) -> ConfigError:
    """The error for a file whose ``base:`` names no definition."""
    return ConfigError(
        file=path,
        field="base",
        problem=f"base {base_ref!r} not found",
        fix="name an existing definition in `base:`, or remove it",
    )


def _base_facts(
    base_ref: str | None, load_base: Callable[[str], BaseModel | None], path: Path
) -> dict[str, Any] | None:
    """The keys the definition a file builds on holds; ``None`` for a file with no ``base:``."""
    if not base_ref:
        return None
    base = load_base(str(base_ref))
    if base is None:
        raise _base_not_found(path, base_ref)
    return _facts(base)


def find_station_config(
    station_id: str,
    *,
    project_root: Path | None = None,
) -> StationDefinition:
    """Find and load station config by ID.

    A station is a project definition: ``./stations/{station_id}.yaml`` (or a
    subfolder of ``stations/``). There is no machine-wide station file.

    Raises:
        FileNotFoundError: If the project has no such station.
    """
    result = get_station(station_id, project_root=project_root)
    if result is not None:
        return result

    raise FileNotFoundError(
        f"Station {station_id!r} not found. Searched:\n  - ./stations/{station_id}.yaml (project)"
    )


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


def find_sequence_file(sequence_id: str, *, project_root: Path | None = None) -> Path | None:
    """The file ``sequences/**/<sequence_id>.yaml``, or ``None``; two such files raise."""
    return _unique_hit(get_sequence_paths(project_root), sequence_id, "sequence")


def list_sequences(*, project_root: Path | None = None) -> list[SequenceConfig]:
    """List all sequences."""
    return _list_all(load_sequence, get_sequence_paths(project_root), "sequence")


def save_sequence(
    sequence: SequenceConfig,
    *,
    project_root: Path | None = None,
    version: str | None = None,
    preview: bool = False,
) -> SaveResult:
    """Save a sequence to ``sequences/<id>.yaml``; see :func:`save_station`."""
    target_file = _resolve_save_path(
        sequence.id,
        get_sequence_paths(project_root),
        "sequences",
        project_root,
    )
    return _save_definition(
        target_file,
        sequence,
        load_sequence,
        lambda: sparse_dump(sequence),
        version=version,
        preview=preview,
    )


# =============================================================================
# Fixture: load / get / list / save / create
# =============================================================================


_FIXTURE_KEYED_MAPS = ("connections", "instruments")


def _read_fixture_data(
    path: Path, *, chain: list[str], files: list[Path] | None = None
) -> dict[str, Any]:
    return _read_based_data(
        path,
        folder_name="fixtures",
        label="Fixture",
        keyed_maps=_FIXTURE_KEYED_MAPS,
        chain=chain,
        files=files,
    )


def _check_fixture_stations(fixture: FixtureDefinition, path: Path) -> None:
    """Every name in a fixture's ``stations:`` is a station definition id (Y217)."""
    if not fixture.stations:
        return
    project_root = _kind_folder(path, "fixtures").parent
    known = {file.stem for file in _find_yaml_files(get_station_paths(project_root))}
    for name in fixture.stations:
        if name not in known:
            raise ConfigError(
                file=path,
                field="stations",
                problem=(
                    f"fixture `{fixture.id}` lists station `{name}`, "
                    "but no station definition has that id"
                ),
                fix="fix the name, or add the station definition",
            )


def load_fixture(path: Path) -> FixtureDefinition:
    """Load and validate a fixture YAML file, resolving ``base:`` (Y78).

    The file name stem is the id; an ``id:`` key is an error.
    """
    data = _read_fixture_data(path, chain=[])
    try:
        _check_role_definitions(data, path, "fixtures")
        fixture = _validate_with_filename_id(FixtureDefinition, data, path)
        _check_fixture_stations(fixture, path)
        return fixture
    except ConfigError as exc:
        raise _blame_base_file(path, exc, "fixtures", _FIXTURE_KEYED_MAPS) from exc


def fixture_fits_station(fixture: FixtureDefinition, station_chain: Sequence[str]) -> bool:
    """Whether *fixture* is for the station with this ``base:`` chain: it lists no stations,
    or one of the chain."""
    return fixture.stations is None or any(name in fixture.stations for name in station_chain)


def channel_problem(
    role: str,
    definition: str,
    channels: Mapping[str, ChannelTopology],
    *,
    channel: str | None = None,
    terminal: str | None = None,
) -> tuple[str, str] | None:
    """What an instrument of *definition* lacks: the channel, or the terminal of the channel
    (of any channel, when none is named). Returns ``(problem, fix)``, or ``None`` when it has
    them or the definition states none to compare with."""
    if not channels:
        return None
    what = f"`{role}` ({definition})"
    if channel is not None and channel not in channels:
        has = ", ".join(channels)
        return f"{what} has no channel {channel!r}; it has {has}", f"write one of: {has}"
    if terminal is None:
        return None
    looked = [channels[channel]] if channel is not None else list(channels.values())
    found = list(dict.fromkeys(str(t) for topology in looked for t in topology.terminals))
    if not found or terminal in found:
        return None
    where = f"channel {channel!r} of {what}" if channel is not None else what
    has = ", ".join(found)
    return f"{where} has no terminal {terminal!r}; it has {has}", f"write one of: {has}"


def fixture_channel_errors(
    fixture: FixtureDefinition,
    station: StationDefinition | None = None,
    *,
    project_root: Path | None = None,
    path: Path | None = None,
) -> list[ImpossibleValue]:
    """Each switch channel, instrument channel and terminal the fixture names that the
    instrument does not have, when its definition is loaded and states them.

    The roles are the station's and the fixture's own. *path* is the fixture's file, found
    by its id when not given; an inherited connection names the file that states it.
    """
    roles = (
        station_with_fixture(station, fixture).instruments
        if station is not None
        else fixture.instruments
    )
    definitions: dict[str, InstrumentDefinition | None] = {}

    def channels_of(role: str) -> tuple[str, Mapping[str, ChannelTopology]]:
        config = roles.get(role)
        name = config.definition if config is not None else None
        if not name:
            return "", {}
        if name not in definitions:
            try:
                definitions[name] = resolve_catalog_ref(name, project_root=project_root)
            except ValueError:
                definitions[name] = None  # its own load reports it
        found = definitions[name]
        return name, found.channels if found is not None else {}

    if path is None:
        path = _unique_hit(get_fixture_paths(project_root), fixture.id, "fixture")
    errors: dict[tuple[str, str], ImpossibleValue] = {}

    def add(field: str, found: tuple[str, str] | None) -> None:
        if found is None:
            return
        error = ImpossibleValue(file=path, field=field, problem=found[0], fix=found[1])
        if path is not None and pending.is_file(path):
            error = _blame_base_file(path, error, "fixtures", _FIXTURE_KEYED_MAPS)
        errors.setdefault((field, found[0]), error)

    for site_index in range(len(fixture.sites) or 1):
        own = fixture.sites[site_index].connections if fixture.sites else {}
        for key, connection in fixture.site_connections(site_index).items():
            at = f"sites.{site_index}.connections.{key}" if key in own else f"connections.{key}"
            role = connection.instrument_role
            name, channels = channels_of(role)
            channel = connection.instrument_channel
            add(f"{at}.instrument_channel", channel_problem(role, name, channels, channel=channel))
            if channel is None or channel in channels:
                terminal = connection.instrument_terminal
                add(
                    f"{at}.instrument_terminal",
                    channel_problem(role, name, channels, channel=channel, terminal=terminal),
                )
            if connection.route is None:
                continue
            switch = connection.route.switch_role
            name, channels = channels_of(switch)
            for one in connection.route.channels:
                add(f"{at}.route.channels", channel_problem(switch, name, channels, channel=one))
    found = list(errors.values())
    if found:
        found[0].every = list(found)
    return found


def selectable_stations(
    project_root: Path | None = None,
) -> list[tuple[StationDefinition, list[str]]]:
    """Each station that loads and a run could select, with its ``base:`` chain."""
    files = definition_files(_resolve_root(project_root) / "stations", project_root=project_root)
    loaded: dict[Path, StationDefinition] = {}
    for path in files:
        with suppress(ValueError):
            loaded[path] = load_station(path)
    assets = scan_assets(project_root=project_root, skip_broken_definitions=True).items
    templates = station_templates(list(loaded), assets=assets, project_root=project_root)
    return [
        (station, station_base_chain(path))
        for path, station in loaded.items()
        if path not in templates
    ]


def _check_connection_nets(fixture: FixtureDefinition, parts: Sequence[PartDefinition]) -> None:
    """Raise a ``ConfigError`` when a connection states a ``net`` that its ``uut_pin`` is not on
    (Y27). Nothing is said when one of *parts* states no net for the pin, or agrees."""
    for site_index in range(len(fixture.sites) or 1):
        for key, connection in fixture.site_connections(site_index).items():
            pin = connection.uut_pin
            if not pin or not connection.net:
                continue
            stated = [(part.id, part.pins[pin].net) for part in parts if pin in part.pins]
            nets = [net for _, net in stated]
            if not stated or None in nets or connection.net in nets:
                continue
            part_id, net = stated[0]
            raise ConfigError(
                field=f"fixture {fixture.id!r} connection {key!r}",
                problem=(
                    f"`net: {connection.net}` is not the net of `uut_pin: {pin}`, which part "
                    f"{part_id!r} puts on net {net!r}"
                ),
                fix=f"write `net: {net}`, or correct the pin's `net:` in the part",
            )


def check_fixture_fit(
    fixture: FixtureDefinition,
    parts: Sequence[PartDefinition],
    station: StationDefinition | None = None,
    *,
    part_chain: Sequence[str] | None = None,
    project_root: Path | None = None,
) -> None:
    """Raise a ``ConfigError`` when *fixture* does not fit the parts and the station (Y69, Y100).

    - Every ``uut_pin`` a connection names exists on every part in *parts* (a part's
      pins include those inherited through ``base:``). A connection wired by ``net``
      alone has no pin to check.
    - A connection that states a ``net`` states the one its pin is on.
    - Every ``instrument_role`` and ``switch_role`` exists on *station*.
    - Every channel and terminal named is one the instrument definition states, where it
      states any (:func:`fixture_channel_errors`).
    - When the fixture lists ``parts:`` and *part_chain* (the chosen part's id followed by
      each definition it builds on) is given, one of them must be listed.

    Errors name the fixture, the connection and the missing pin or role.
    """
    if part_chain:
        check_part_listed(fixture.parts, part_chain, kind="fixture", id=fixture.id)
    roles = set(station_with_fixture(station, fixture).instruments) if station is not None else None
    for site_index in range(len(fixture.sites) or 1):
        for key, connection in fixture.site_connections(site_index).items():
            if connection.uut_pin:
                for part in parts:
                    if connection.uut_pin not in part.pins:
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
    _check_connection_nets(fixture, parts)
    errors = fixture_channel_errors(fixture, station, project_root=project_root)
    if errors:
        raise errors[0]


def check_part_listed(
    listed: Sequence[str] | None, part_chain: Sequence[str], *, kind: str, id: str
) -> None:
    """Raise a ``ConfigError`` when the fixture or sequence lists ``parts:`` and neither the
    chosen part (the first of *part_chain*) nor a definition it builds on is one of them."""
    if listed is None or any(name in listed for name in part_chain):
        return
    raise ConfigError(
        field="parts",
        problem=(
            f"part {part_chain[0]!r} is not in the `parts:` list of {kind} {id!r}: {list(listed)}"
        ),
        fix=f"add {part_chain[0]!r} to the {kind}'s `parts:`, or choose another {kind}",
    )


def listed_parts(
    listed: Sequence[str], *, field: str, project_root: Path | None = None
) -> list[PartDefinition]:
    """The part definitions a ``parts:`` list names; a name no file defines is a
    ``ConfigError`` under *field*."""
    loaded: list[PartDefinition] = []
    for part_id in listed:
        part = get_part(part_id, project_root=project_root)
        if part is None:
            raise ConfigError(
                field=field,
                problem=f"part {part_id!r} is listed but no part definition has that id",
                fix="fix the name, or add the part definition",
            )
        loaded.append(part)
    return loaded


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
    return listed_parts(
        fixture.parts, field=f"fixture {fixture.id!r} parts", project_root=project_root
    )


def check_fixture_against(
    fixture: FixtureDefinition,
    selectable: Sequence[tuple[StationDefinition, Sequence[str]]],
    *,
    project_root: Path | None = None,
) -> None:
    """Raise a ``ConfigError`` when *fixture* does not fit its parts and the stations a run could
    select, each with its ``base:`` chain."""
    parts = fixture_parts_to_check(fixture, None, project_root=project_root)
    fitting = [station for station, chain in selectable if fixture_fits_station(fixture, chain)]
    for station in fitting or [None]:
        check_fixture_fit(fixture, parts, station, project_root=project_root)
    if fixture.parts is None:
        # A run checks the nets against the part it selects: here, any part with all the pins.
        pins = {
            connection.uut_pin
            for site in range(len(fixture.sites) or 1)
            for connection in fixture.site_connections(site).values()
            if connection.uut_pin
        }
        scan = scan_parts(project_root=project_root)
        # While a part does not load, which nets the pins can be on is not known.
        if pins and not scan.problems:
            _check_connection_nets(fixture, [p for p in scan.items if pins <= p.pins.keys()])


def check_part_pins(part: PartDefinition, path: Path) -> None:
    """Raise a ``ConfigError`` for a characteristic on a pin that the part's ``pins:`` does not
    list (Y233). A part that lists no pins at all is not checked."""
    if not part.pins:
        return
    found: list[ConfigError] = []
    for name, characteristic in part.characteristics.items():
        for pin in characteristic.resolved_pins:
            if pin in part.pins:
                continue
            close = did_you_mean(pin, part.pins)
            listed = ", ".join(sorted(part.pins))
            key = "pin" if characteristic.pin else "pins"
            suggestion = f"did you mean {close!r}? " if close else ""
            error = ConfigError(
                file=path,
                field=f"characteristics.{name}.{key}",
                problem=f"pin {pin!r} is not under the part's `pins:`",
                fix=f"{suggestion}write one of the part's pins ({listed}), or add it under `pins:`",
            )
            found.append(_blame_base_file(path, error, "parts", _PART_KEYED_MAPS))
    raise_all(found)


def part_base_chain(path: Path, *, files: list[Path] | None = None) -> list[str]:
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
        files=files,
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
    version: str | None = None,
    preview: bool = False,
) -> SaveResult:
    """Save fixture configuration to YAML file; see :func:`save_station`."""
    target_file = _resolve_save_path(
        fixture.id,
        get_fixture_paths(project_root),
        "fixtures",
        project_root,
    )
    fitting = [
        station
        for station, chain in selectable_stations(project_root)
        if fixture_fits_station(fixture, chain)
    ]
    for station in fitting or [None]:
        errors = fixture_channel_errors(
            fixture, station, project_root=project_root, path=target_file
        )
        if errors:
            raise errors[0]

    def load_base(ref: str) -> FixtureDefinition | None:
        return get_fixture(ref, project_root=project_root)

    def new_file() -> dict[str, Any]:
        data = _facts(fixture, defaults=True)
        if not fixture.base:
            return data
        return _sparse_definition_data(
            data, target_file, load_base(fixture.base), _FIXTURE_KEYED_MAPS
        )

    return _save_definition(
        target_file,
        fixture,
        load_fixture,
        new_file,
        keyed_maps=_FIXTURE_KEYED_MAPS,
        load_base=load_base,
        version=version,
        preview=preview,
    )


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
    files: list[Path] | None = None,
    read: Callable[[Path], Any] | None = None,
) -> dict[str, Any]:
    """Recursive ``base:``-resolving YAML loader.

    Shared by :func:`load_part`, :func:`load_catalog_entry` and
    :func:`load_station` — all walk the same scaffolding (cycle guard, recurse, merge) but
    differ on how to find a base file and how to merge the raw data.
    ``find_base(base_ref, current_path)`` returns the resolved base path or ``None``;
    ``merge(base, variant)``
    returns the merged dict. *seen* is the chain of ids visited so far; a
    ``base:`` that loops back is a ``ConfigError`` naming the chain. *files*, when given,
    collects each file visited, the definition first.
    """
    data = (read or read_yaml)(path)
    _require_mapping(data, path)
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
    if files is not None:
        files.append(path)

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

    try:
        base_data = _load_with_inheritance(
            base_path,
            label=label,
            find_base=find_base,
            merge=merge,
            seen=seen,
            files=files,
            read=read,
        )
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        # Name the base: the caller only knows the file that builds on it.
        mark = getattr(exc, "problem_mark", None)
        line = None if mark is None else mark.line + 1
        raise ConfigError(file=base_path, line=line, problem=str(exc)) from exc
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
    try:
        return _validate_with_filename_id(PartDefinition, data, path)
    except ImpossibleValue as exc:  # one inherited through `base:` names the file to edit
        raise _blame_base_file(path, exc, "parts", _PART_KEYED_MAPS) from exc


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
    version: str | None = None,
    preview: bool = False,
) -> SaveResult:
    """Save part specification to YAML file; see :func:`save_station`."""
    # An existing file keeps its location (flat or nested).
    target_file = _resolve_save_path(part.id, get_part_paths(project_root), "parts", project_root)

    def load_base(ref: str) -> PartDefinition | None:
        return get_part(ref, project_root=project_root)

    def new_file() -> dict[str, Any]:
        data = _facts(part, _PART_COMPUTED, defaults=True)
        if part.base:
            return _sparse_definition_data(
                data,
                target_file,
                load_base(part.base),
                _PART_KEYED_MAPS,
                exclude=_PART_COMPUTED,
            )
        _drop_default_labels(data, part.id)
        return data

    return _save_definition(
        target_file,
        part,
        load_part,
        new_file,
        keyed_maps=_PART_KEYED_MAPS,
        load_base=load_base,
        exclude=_PART_COMPUTED,
        version=version,
        preview=preview,
    )


_PART_COMPUTED: Any = {"characteristics": {"__all__": {"resolved_pins"}}}


# =============================================================================
# Catalog: load / get / list / save / create  (+ helpers)
# =============================================================================


_INSTRUMENT_TEMPLATES_DIR = Path(__file__).parent / "instruments"


def _catalog_base_finder(catalog_dir: Path) -> Callable[[str, Path], Path | None]:
    """The ``find_base`` of an instrument definition: a base resolves only inside the project's
    ``instruments/`` folder *catalog_dir*; the shipped generics are templates."""

    def find_base(base_ref: str, _current: Path) -> Path | None:
        hits = _catalog_id_hits(base_ref, [catalog_dir])
        if len(hits) > 1:
            raise _duplicate_error("catalog entry", base_ref, hits[0][1], hits[1][1])
        return hits[0][1] if hits else None

    return find_base


def load_catalog_entry(
    path: Path,
    catalog_dir: Path | None = None,
) -> InstrumentDefinition:
    """Load a single catalog entry from a YAML file, resolving inheritance."""
    data = _read_catalog_data(path, catalog_dir)
    try:
        return _validate_with_filename_id(InstrumentDefinition, _with_catalog_defaults(data), path)
    except ImpossibleValue as exc:  # one inherited through `base:` names the file to edit
        raise _blame_base_file(path, exc, "instruments", ("channels", "attributes")) from exc


def _read_catalog_data(
    path: Path, catalog_dir: Path | None = None, *, files: list[Path] | None = None
) -> dict[str, Any]:
    """A catalog file's data with its ``extends`` chain merged; *files* collects the chain."""
    resolved_catalog_dir = (
        catalog_dir
        if catalog_dir is not None
        else next((folder for folder in path.parents if folder.name == "instruments"), path.parent)
    )
    return _load_with_inheritance(
        path,
        label="Instrument definition",
        find_base=_catalog_base_finder(resolved_catalog_dir),
        merge=lambda base, variant: merge_definition(base, variant, _CATALOG_KEYED_MAPS),
        seen=[],
        files=files,
    )


_CATALOG_KEYED_MAPS = ("channels", "attributes")
_CATALOG_COMPUTED: Any = {"capabilities": {"__all__": {"resolved_channels"}}}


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
        if not pending.exists(cat_dir):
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
    if not pending.exists(cat_dir):
        return
    for path in pending.rglob(cat_dir, "*.yaml"):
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
    for candidate in pending.glob(base_path.parent, "*.yaml"):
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
    so `instruments/` resolves to that project's definitions. The generic definitions
    shipped in the package are templates, copied into a project, never looked up here.
    """
    catalog_dir = _resolve_root(project_root) / "instruments"
    return [catalog_dir] if pending.is_dir(catalog_dir) else []


def _catalog_file_candidates(cat_dir: Path, name: str) -> list[Path]:
    """Return candidate paths for a catalog entry by filename stem.

    Direct match is tried first; rglob finds subdirectory hits. Paths are
    deduplicated so a file at ``cat_dir/{name}.yaml`` never appears twice.
    """
    seen: set[Path] = set()
    results: list[Path] = []

    direct = cat_dir / f"{name}.yaml"
    if pending.exists(direct):
        seen.add(direct.resolve())
        results.append(direct)

    for path in pending.rglob(cat_dir, f"{name}.yaml"):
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


def instrument_templates() -> dict[str, Path]:
    """The generic instrument definitions shipped as templates, by id.

    Templates are not looked up at run time: a project copies the ones it uses into its own
    ``instruments/`` folder (``testerkit instrument new --from``, ``testerkit init``).
    """
    return {path.stem: path for path in sorted(_INSTRUMENT_TEMPLATES_DIR.glob("generic_*.yaml"))}


_BARE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


def copy_instrument_template(
    template: str,
    name: str | None = None,
    *,
    project_root: Path | None = None,
) -> Path:
    """Copy the shipped template *template* to ``instruments/<name>.yaml``; return the new file.

    *name* defaults to the template id. A template that does not exist, or a target that
    already exists, is a ``ConfigError``.
    """
    templates = instrument_templates()
    if template not in templates:
        raise ConfigError(
            field="from",
            problem=f"no instrument template {template!r}",
            fix=f"use one of: {', '.join(templates)}",
        )
    stem = name or template
    if not _BARE_ID.fullmatch(stem):
        raise ConfigError(
            field="name",
            problem=f"{stem!r} is not a plain instrument id",
            fix="use letters, digits, '_' and '-' only (it becomes instruments/<name>.yaml)",
        )
    target = _resolve_root(project_root) / "instruments" / f"{stem}.yaml"
    if target.exists():
        raise ConfigError(
            file=target,
            problem="the instrument definition already exists",
            fix="pick another name, or edit the existing file",
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(templates[template].read_text())
    return target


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

    A broken file, or the same id twice in the project's definitions, raises
    ``ConfigError``.
    """
    pairs = list(_iter_loaded_catalog_entries(find_catalog_dirs(project_root=project_root)))
    return _unique_or_raise(pairs, "catalog entry")


def save_catalog_entry(
    entry: InstrumentDefinition,
    *,
    project_root: Path | None = None,
    version: str | None = None,
    preview: bool = False,
) -> SaveResult:
    """Save a catalog entry to instruments/; see :func:`save_station`."""
    check_definition_id(entry.id)
    catalog_dir = _resolve_root(project_root) / "instruments"
    hit = _unique_hit([catalog_dir], entry.id, "catalog entry")
    target_file = hit or catalog_dir / f"{entry.id}.yaml"

    def load_base(ref: str) -> InstrumentDefinition | None:
        return get_catalog_entry(ref, project_root=project_root)

    def new_file() -> dict[str, Any]:
        data = _facts(entry, _CATALOG_COMPUTED, defaults=True)
        if not entry.base:
            return data
        return _sparse_definition_data(
            data,
            target_file,
            load_base(entry.base),
            _CATALOG_KEYED_MAPS,
            exclude=_CATALOG_COMPUTED,
        )

    return _save_definition(
        target_file,
        entry,
        load_catalog_entry,
        new_file,
        keyed_maps=_CATALOG_KEYED_MAPS,
        load_base=load_base,
        exclude=_CATALOG_COMPUTED,
        version=version,
        preview=preview,
    )


# =============================================================================
# Assets: load / get / list / save / cross-file checks
# =============================================================================

ASSET_MODELS: dict[str, type[Asset]] = {
    "instrument": InstrumentAsset,
    "fixture": FixtureAsset,
    "station": StationAsset,
}


def load_asset(path: Path) -> Asset:
    """Load one asset file; the kind is whichever of ``instrument:``, ``fixture:``,
    ``station:`` it holds. The file name stem is the id and an ``id:`` key is an error."""
    data = read_yaml(path)
    try:
        kind = asset_kind(data)
    except ConfigError as exc:
        raise ConfigError(file=path, field=exc.field, problem=exc.problem, fix=exc.fix) from exc
    return _validate_with_filename_id(ASSET_MODELS[kind], data, path)


def same_serial(a: str, b: str) -> bool:
    """Serials are free text (a barcode, an asset tag): they compare as written, trimming
    surrounding whitespace only."""
    return a.strip() == b.strip()


def same_hostname(a: str, b: str) -> bool:
    """Host names are case-insensitive."""
    return a.strip().casefold() == b.strip().casefold()


def _asset_identity(asset: Asset) -> tuple[str, str, str]:
    return (kind_of_asset(asset), asset_definition(asset), asset.serial_number.strip())


def asset_file_stem(definition: str, serial_number: str) -> str:
    """The file name a new asset gets: ``<definition>_<serial>``, unsafe characters as ``_``."""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", serial_number.strip())
    return f"{definition}_{safe}"


def _asset_cross_errors(
    pairs: Sequence[tuple[Asset, Path]],
    project_root: Path | None,
    *,
    skip_broken_definitions: bool = False,
) -> list[ConfigError]:
    """The cross-file checks: the definition exists, definition + serial is unique,
    station roles are roles of the definition, one hostname names one station asset."""
    errors: list[ConfigError] = []
    seen: dict[tuple[str, str, str], Path] = {}
    hostnames: dict[str, Path] = {}
    for asset, path in pairs:
        kind, definition = kind_of_asset(asset), asset_definition(asset)
        identity = _asset_identity(asset)
        if identity in seen:
            errors.append(
                ConfigError(
                    file=path,
                    field="serial_number",
                    problem=(
                        f"{kind} {definition!r} with serial {asset.serial_number!r} "
                        f"is also in {seen[identity]}"
                    ),
                    fix="one physical copy is one file; delete or correct one of them",
                )
            )
        seen.setdefault(identity, path)
        try:
            error = _asset_definition_error(asset, path, project_root)
        except _YAML_LOAD_ERRORS:
            if not skip_broken_definitions:
                raise
            error = None  # nothing to check against; the definition's own scan reports it
        if error is not None:
            errors.append(error)
        if isinstance(asset, StationAsset) and asset.hostname:
            other = hostnames.setdefault(asset.hostname.strip().casefold(), path)
            if other != path:
                errors.append(
                    ConfigError(
                        file=path,
                        field="hostname",
                        problem=f"hostname {asset.hostname!r} is also named by {other}",
                        fix="one machine is one station copy; remove the hostname from one file",
                    )
                )
    return errors


def _asset_definition_error(
    asset: Asset, path: Path, project_root: Path | None
) -> ConfigError | None:
    """The error when the asset's definition is missing or the asset names a role it lacks."""
    if isinstance(asset, InstrumentAsset):
        if resolve_catalog_ref(asset.instrument, project_root=project_root) is None:
            return ConfigError(
                file=path,
                field="instrument",
                problem=f"there is no instrument definition {asset.instrument!r}",
                fix="name a file in instruments/ (its file name without .yaml)",
            )
        return None
    if isinstance(asset, StationAsset):
        station_file = _unique_hit(get_station_paths(project_root), asset.station, "station")
        if station_file is None:
            return ConfigError(
                file=path,
                field="station",
                problem=f"there is no station definition {asset.station!r}",
                fix="name a file in stations/ (its file name without .yaml)",
            )
        roles = load_station(station_file).instruments
        unknown = [role for role in asset.instruments if role not in roles]
        if unknown:
            return ConfigError(
                file=path,
                field=f"instruments.{unknown[0]}",
                problem=f"{unknown[0]!r} is not a role of station {asset.station!r}",
                fix=f"an asset cannot add a role; the roles are {sorted(roles)}",
            )
        return None
    fixture_file = _unique_hit(get_fixture_paths(project_root), asset.fixture, "fixture")
    if fixture_file is None:
        return ConfigError(
            file=path,
            field="fixture",
            problem=f"there is no fixture definition {asset.fixture!r}",
            fix="name a file in fixtures/ (its file name without .yaml)",
        )
    definition = load_fixture(fixture_file)
    if asset.resource_name and not definition.driver:
        return ConfigError(
            file=path,
            field="resource_name",
            problem=f"fixture {asset.fixture!r} has no `driver:`, so it has no address to set",
            fix="remove `resource_name`, or add `driver:` to the fixture definition "
            "(a passive fixture has nothing to connect)",
        )
    roles = definition.instruments
    unknown = [role for role in asset.instruments if role not in roles]
    if unknown:
        return ConfigError(
            file=path,
            field=f"instruments.{unknown[0]}",
            problem=f"{unknown[0]!r} is not a role of fixture {asset.fixture!r}",
            fix=f"an asset cannot add a role; the roles are {sorted(roles)}",
        )
    known = sorted(site.name for site in definition.sites if site.name is not None)
    unknown = [site for site in asset.sites if site not in known]
    if unknown:
        return ConfigError(
            file=path,
            field=f"sites.{unknown[0]}",
            problem=f"{unknown[0]!r} is not a site of fixture {asset.fixture!r}",
            fix=f"use one of its site names: {', '.join(known) or 'none'}",
        )
    return None


def _load_asset_pairs(project_root: Path | None) -> list[tuple[Asset, Path]]:
    """Every asset file, loaded strictly; a broken file raises ``ConfigError``."""
    files = _find_yaml_files(get_asset_paths(project_root))
    pairs = [(load_strict(load_asset, path), path) for path in files]
    _unique_or_raise(pairs, "asset")
    return pairs


# The loaded and cross-checked assets of one project, reused while no asset, station,
# fixture or instrument definition file changes: a run asks for them at station selection,
# template detection, the fixture copy and every role's connect, and loading is the cost.
_AssetSet = tuple[list[tuple[Asset, Path]], list[ConfigError]]
_ASSET_CACHE: dict[Path, tuple[tuple[tuple[str, int, int], ...], _AssetSet]] = {}
# A file written this recently may be rewritten within the clock's granularity with the same
# size, which the signature cannot tell apart: such a set is not kept.
_ASSET_CACHE_SETTLE_NS = 2_000_000_000


def _asset_signature(project_root: Path | None) -> tuple[tuple[str, int, int], ...]:
    folders = [
        *get_asset_paths(project_root),
        *get_station_paths(project_root),
        *get_fixture_paths(project_root),
        *find_catalog_dirs(project_root=project_root),
    ]
    signature: list[tuple[str, int, int]] = []
    for path in _find_yaml_files(folders):
        stat = path.stat()
        signature.append((str(path), stat.st_mtime_ns, stat.st_size))
    return tuple(signature)


def _checked_assets(project_root: Path | None) -> _AssetSet:
    """Every asset with its file, and the cross-file errors; a broken file raises."""
    if pending.any_pending():
        # Unsaved text has no file time: nothing kept is served, and nothing is kept.
        pairs = _load_asset_pairs(project_root)
        return pairs, _asset_cross_errors(pairs, project_root)
    key = _resolve_root(project_root).resolve()
    signature = _asset_signature(project_root)
    cached = _ASSET_CACHE.get(key)
    if cached is not None and cached[0] == signature:
        return cached[1]
    pairs = _load_asset_pairs(project_root)
    checked: _AssetSet = (pairs, _asset_cross_errors(pairs, project_root))
    newest = max((mtime for _, mtime, _ in signature), default=0)
    if time.time_ns() - newest > _ASSET_CACHE_SETTLE_NS:
        _ASSET_CACHE[key] = (signature, checked)
    return checked


def check_assets(project_root: Path | None = None) -> None:
    """Raise the first ``ConfigError`` among the assets' cross-file checks."""
    _, errors = _checked_assets(project_root)
    if errors:
        raise errors[0]


def list_assets(*, project_root: Path | None = None) -> list[Asset]:
    """Every asset of every kind. A broken file or a failed cross-file check raises
    ``ConfigError``. The set is loaded and checked once while the files do not change."""
    pairs, errors = _checked_assets(project_root)
    if errors:
        raise errors[0]
    return [asset.model_copy(deep=True) for asset, _ in pairs]


def get_asset(ref: str, *, project_root: Path | None = None) -> Asset | None:
    """One asset by file-name id, or else by serial number when exactly one asset has it.

    A serial that more than one asset has raises ``ConfigError`` listing them.
    """
    assets = list_assets(project_root=project_root)
    for asset in assets:
        if asset.id == ref:
            return asset
    by_serial = [asset for asset in assets if same_serial(asset.serial_number, ref)]
    if len(by_serial) > 1:
        raise ConfigError(
            problem=f"serial {ref!r} is on more than one asset: "
            + ", ".join(f"{a.id} ({kind_of_asset(a)} {asset_definition(a)})" for a in by_serial),
            fix="give the asset file name instead",
        )
    return by_serial[0] if by_serial else None


def find_asset(
    kind: AssetKind,
    definitions: Sequence[str],
    serial_number: str,
    *,
    project_root: Path | None = None,
) -> Asset | None:
    """The asset of *kind* whose definition is the first of *definitions* that has one for
    *serial_number* (the nearest in a ``base:`` chain first); ``None`` when there is none."""
    return find_asset_in(list_assets(project_root=project_root), kind, definitions, serial_number)


def find_asset_in(
    assets: Sequence[Asset], kind: AssetKind, definitions: Sequence[str], serial_number: str
) -> Asset | None:
    """:func:`find_asset` over assets already loaded."""
    assets = [
        asset
        for asset in assets
        if kind_of_asset(asset) == kind and same_serial(asset.serial_number, serial_number)
    ]
    for definition in definitions:
        for asset in assets:
            if asset_definition(asset) == definition:
                return asset
    return None


def instrument_definition_chain(definition: str, *, project_root: Path | None = None) -> list[str]:
    """The definition id followed by each definition it builds on with ``base:``."""
    chain: list[str] = []
    current: str | None = definition
    while current and current not in chain:
        chain.append(current)
        entry = resolve_catalog_ref(current, project_root=project_root)
        current = entry.base if entry else None
    return chain


def find_instrument_asset(
    definition: str, serial_number: str, *, project_root: Path | None = None
) -> InstrumentAsset | None:
    """The instrument asset for *serial_number* whose ``instrument:`` is *definition* or one it
    builds on; the nearest definition wins."""
    found = find_asset(
        "instrument",
        instrument_definition_chain(definition, project_root=project_root),
        serial_number,
        project_root=project_root,
    )
    return found if isinstance(found, InstrumentAsset) else None


def overlay_station_asset(station: StationDefinition, asset: StationAsset) -> StationDefinition:
    """The station as run on this copy: the asset's ``resource_name`` / ``serial_number`` per
    role and its ``location`` replace the definition's. An asset never adds a role."""
    roles = dict(station.instruments)
    for role, facts in asset.instruments.items():
        if role not in roles:
            raise ConfigError(
                field=f"instruments.{role}",
                problem=f"station asset {asset.id!r} names role {role!r}, "
                f"which station {station.id!r} does not have",
                fix="an asset changes a role's resource_name or serial_number; "
                "add the role to the station definition",
            )
        roles[role] = roles[role].model_copy(update=facts.model_dump(exclude_none=True))
    return station.model_copy(
        update={"instruments": roles, "location": asset.location or station.location}
    )


def station_address_error(
    asset: StationAsset, *, station_file: Path | None = None, project_root: Path | None = None
) -> ConfigError | None:
    """The error when *asset* gives no address for a role that has one in the station file.

    The kept address is another bench's instrument, unless the asset and the station file
    name one ``hostname``. *station_file* is the station the run chose; left out, the one
    the asset names. ``None`` too when that file is missing or does not load (it is
    reported itself).
    """
    root = _resolve_root(project_root).resolve()
    try:
        own_file = _unique_hit(get_station_paths(project_root), asset.station, "station")
        station_file = station_file or own_file
        if station_file is None or own_file is None:
            return None
        station = load_station(station_file)
        can_name = load_station(own_file).instruments
    except _YAML_LOAD_ERRORS:
        return None
    if asset.hostname and station.hostname and same_hostname(asset.hostname, station.hostname):
        return None
    roles = [
        role
        for role, config in station.instruments.items()
        if config.resource_name
        and not ((facts := asset.instruments.get(role)) and facts.resource_name)
    ]
    if not roles:
        return None

    def shown(path: Path) -> str:
        path = path.resolve()
        return (path.relative_to(root) if path.is_relative_to(root) else path).as_posix()

    missing = ", ".join(f"`{role}`" for role in roles)
    fix = (
        f"add `resource_name:` for {missing} under `instruments:`. If both benches use "
        "the same entry, such as an alias, repeat it here"
    )
    # A station that builds on the asset's own can have roles the asset cannot name.
    added = ", ".join(f"`{role}`" for role in roles if role not in can_name)
    if added:
        fix += (
            f". This asset is for station `{asset.station}`, which has no {added}: first add "
            f"the role to {shown(own_file)}"
        )
    asset_file = next(
        path for path in _find_yaml_files(get_asset_paths(project_root)) if path.stem == asset.id
    )
    return ConfigError(
        file=asset_file,
        problem=f"no address for {missing}; the one in {shown(station_file)} "
        "belongs to the first bench",
        fix=fix,
    )


def fixture_base_chain(path: Path, *, files: list[Path] | None = None) -> list[str]:
    """The fixture's id followed by each definition it builds on with ``base:``."""
    chain: list[str] = []
    _read_fixture_data(path, chain=chain, files=files)
    return chain


def fixture_roles(
    fixture: FixtureDefinition, *, serial: str | None = None
) -> dict[str, StationInstrumentConfig]:
    """The roles an active fixture adds: its built-in instruments, and its own driver as a
    role named by the fixture id (*serial* is the copy's serial, pinned on that role)."""
    roles = dict(fixture.instruments)
    if fixture.driver:
        roles[fixture.id] = StationInstrumentConfig(
            type="other",
            driver=fixture.driver,
            resource_name=fixture.resource_name,
            serial_number=serial,
        )
    return roles


def station_with_fixture(
    station: StationDefinition, fixture: FixtureDefinition, *, serial: str | None = None
) -> StationDefinition:
    """The station with the fixture's roles added: station and fixture roles share one
    namespace, so a role on both is a load error naming both."""
    added = fixture_roles(fixture, serial=serial)
    for role in added:
        if role in station.instruments:
            raise ConfigError(
                field=f"instruments.{role}",
                problem=f"role {role!r} is on both station {station.id!r} "
                f"(stations/{station.id}.yaml) and fixture {fixture.id!r} "
                f"(fixtures/{fixture.id}.yaml)",
                fix="station and fixture roles share one namespace; rename one",
            )
    if not added:
        return station
    return station.model_copy(update={"instruments": {**station.instruments, **added}})


def overlay_fixture_asset(fixture: FixtureDefinition, asset: FixtureAsset) -> FixtureDefinition:
    """The fixture as run on this copy: the asset's ``uut_resource_name`` and per-site
    ``uut_resource_name`` (keyed by site name), its ``resource_name`` and its built-in
    instruments' ``resource_name`` / ``serial_number`` replace the definition's."""
    for role in asset.instruments:
        if role not in fixture.instruments:
            raise ConfigError(
                field=f"instruments.{role}",
                problem=f"fixture asset {asset.id!r} names role {role!r}, "
                f"which fixture {fixture.id!r} does not have",
                fix="an asset changes a role's resource_name or serial_number; "
                "add the role to the fixture definition",
            )
    instruments = {
        role: config.model_copy(update=asset.instruments[role].model_dump(exclude_none=True))
        if role in asset.instruments
        else config
        for role, config in fixture.instruments.items()
    }
    known = {site.name for site in fixture.sites if site.name is not None}
    for name in asset.sites:
        if name not in known:
            raise ConfigError(
                field=f"sites.{name}",
                problem=f"fixture asset {asset.id!r} names site {name!r}, "
                f"which fixture {fixture.id!r} does not have",
                fix=f"use one of the definition's site names: {', '.join(sorted(known)) or 'none'}",
            )
    sites = [
        site.model_copy(update={"uut_resource_name": over.uut_resource_name})
        if site.name in asset.sites and (over := asset.sites[site.name]).uut_resource_name
        else site
        for site in fixture.sites
    ]
    return fixture.model_copy(
        update={
            "uut_resource_name": asset.uut_resource_name or fixture.uut_resource_name,
            "resource_name": asset.resource_name or fixture.resource_name,
            "instruments": instruments,
            "sites": sites,
        }
    )


def check_asset_save(asset: Asset, *, project_root: Path | None = None) -> None:
    """Raise the ``ConfigError`` that saving *asset* would cause: its definition missing, a
    role it does not have, a hostname another asset names. One bad record would fail every
    run through the project, so a save checks first."""
    target = _resolve_root(project_root) / "assets" / f"{asset.id}.yaml"
    others = [
        (existing, path)
        for existing, path in _load_asset_pairs(project_root)
        if _asset_identity(existing) != _asset_identity(asset)
    ]
    for error in _asset_cross_errors([*others, (asset, target)], project_root):
        if error.file == target:
            raise error


def save_asset(
    asset: Asset,
    *,
    target_path: Path | None = None,
    project_root: Path | None = None,
    version: str | None = None,
    preview: bool = False,
) -> SaveResult:
    """Save an asset; the result names the file.

    An asset already on disk for the same definition and serial is updated in place; a new
    one is written to ``assets/<asset.id>.yaml`` (build the id with :func:`asset_file_stem`)
    unless *target_path* is given. See :func:`save_station` for the rest.
    """
    check_definition_id(asset.id)
    target_file = target_path
    if target_file is None:
        for existing, path in _load_asset_pairs(project_root):
            if _asset_identity(existing) == _asset_identity(asset):
                target_file = path
                break
    if target_file is None:
        target_file = _resolve_save_path(
            asset.id,
            get_asset_paths(project_root),
            "assets",
            project_root,
        )
    return _save_definition(
        target_file,
        asset,
        load_asset,
        lambda: _facts(asset, defaults=True),
        version=version,
        preview=preview,
    )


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
    versions: dict[Path, str] = {}
    for path in files:
        try:
            with _one_read(path) as versions[path]:
                loaded.append((loader(path), path))
        except _YAML_LOAD_ERRORS as exc:
            problems.append(ConfigProblem.from_error(exc, path))
    paths_by_id: dict[str, list[Path]] = {}
    for entity, path in loaded:
        paths_by_id.setdefault(entity.id, []).append(path)
    items: list[_T] = []
    found: dict[str, str] = {}
    for entity, path in loaded:
        same_id = paths_by_id[entity.id]
        if len(same_id) == 1:
            items.append(entity)
            found[entity.id] = versions[path]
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
    return DefinitionScan(items=items, problems=problems, versions=found)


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


def scan_assets(
    *, project_root: Path | None = None, skip_broken_definitions: bool = False
) -> DefinitionScan[Asset]:
    """Every asset file: the assets that loaded and one problem per file that did not,
    including the cross-file checks.

    A definition file that does not load raises, unless *skip_broken_definitions*: then the
    assets naming it go unchecked and the caller reports the definition."""
    files = sorted(_find_yaml_files(get_asset_paths(project_root)))
    scan = _scan_files(files, load_asset, "asset")
    paths = {path.stem: path for path in files}
    pairs = [(asset, paths[asset.id]) for asset in scan.items]
    for error in _asset_cross_errors(
        pairs, project_root, skip_broken_definitions=skip_broken_definitions
    ):
        assert error.file is not None
        scan.problems.append(ConfigProblem.from_error(error, error.file))
    return scan


def scan_catalog_entries(
    *, project_root: Path | None = None
) -> DefinitionScan[InstrumentDefinition]:
    """Every definition file in instruments/: entries that loaded, files that did not."""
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
    """Every file under ``profiles/``: the profiles that loaded and the files that did not."""
    root = _resolve_root(project_root)
    return _scan_files(
        _profile_files(root),
        lambda path: ProfileEntry(id=path.stem, config=load_profile(path)),
        "profile",
    )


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
# A file's own text, for the editors (testerkit.editing)
# =============================================================================

_KIND_DIRS = {kind: folder for folder, kind in _KIND_FOLDERS.items()}

_BASED_KINDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "part": ("Part", _PART_KEYED_MAPS),
    "station": ("Station", _STATION_KEYED_MAPS),
    "fixture": ("Fixture", _FIXTURE_KEYED_MAPS),
    "instrument": ("Instrument definition", _CATALOG_KEYED_MAPS),
}


def definition_path(kind: str, entity_id: str, project_root: Path) -> tuple[Path, bool]:
    """The file of a definition of *kind* (or the project file) and whether it exists;
    without one, where a new file goes.

    Raises:
        UnwritableChangeError: *entity_id* cannot name a file of this kind.
        ConfigError: two files have the id.
    """
    check_definition_id(entity_id)
    if kind == "project":
        if entity_id != "testerkit":
            raise UnwritableChangeError(
                problem=f"the project file's id is 'testerkit', not {entity_id!r}",
                fix="open ('project', 'testerkit')",
            )
        path = project_root / "testerkit.yaml"
        return path, pending.is_file(path)
    folder = project_root / _KIND_DIRS[kind]
    found = find_definition_file(folder, entity_id)
    return found or folder / f"{entity_id}.yaml", found is not None


def read_definition_bytes(path: Path) -> bytes | None:
    """A file's bytes, ``None`` when there is none."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def definition_text(data: bytes, path: Path) -> str:
    """A file's bytes as text with LF line ends, the form pending and patched text takes."""
    try:
        return data.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError as exc:
        raise ConfigError(problem=str(exc), file=path) from exc


def parse_definition_text(text: str, path: Path) -> dict[str, Any]:
    """What *text* itself states: no ``base:`` merged, generators as written."""
    try:
        data = _load_yaml_text(text, path) or {}
    except yaml.YAMLError as exc:
        raise _not_readable(exc, path) from exc
    _require_mapping(data, path)
    return data


def merged_content(kind: str, path: Path) -> dict[str, Any]:
    """What the file at *path* states with its ``base:`` chain merged, generators as written."""

    def read(file: Path) -> dict[str, Any]:
        return parse_definition_text(_file_text(file), file)

    if kind not in _BASED_KINDS:
        return read(path)
    label, keyed_maps = _BASED_KINDS[kind]
    folder = _kind_folder(path, _KIND_DIRS[kind])
    find_base = (
        _catalog_base_finder(folder)
        if kind == "instrument"
        else lambda ref, _: find_definition_file(folder, ref)
    )
    return _load_with_inheritance(
        path,
        label=label,
        find_base=find_base,
        merge=lambda base, variant: merge_definition(base, variant, keyed_maps),
        seen=[],
        read=read,
    )


def new_definition_text(content: dict[str, Any]) -> str:
    """The text of a new file holding *content*."""
    return dump_yaml(content) if content else ""


def definition_comments(text: str) -> list[str]:
    """The comments of a definition's *text*, in order."""
    return comment_texts(text)


def patched_definition_text(text: str, content: dict[str, Any], path: Path) -> str:
    """*text* changed only where it must be to state *content*; see :func:`patch_yaml`."""
    return patch_yaml(text, content, path, _YAML_TEXT)


def renamed_key_text(text: str, key_path: Sequence[str | int], name: str, path: Path) -> str:
    """*text* with the key at *key_path* written as *name*; see :func:`rename_key`."""
    return rename_key(text, key_path, name, path, _YAML_TEXT)


def check_definition_loads(kind: str, path: Path) -> None:
    """Load the file at *path* as a save of *kind* does; the project file is read alone, not
    its profiles.

    Raises:
        ConfigError: it does not load.
    """
    if kind == "project":
        load_strict(lambda file: _validate_yaml_file(ProjectConfig, file), path)
    else:
        load_strict(FILE_LOADERS[kind], path)


def write_renamed_definition(
    path: Path, text: str, source_path: Path, source: bytes, *, moved: bool
) -> bytes:
    """Write a renamed file, which must not exist, as the file it was: with the line ends of
    *source*, the bytes it was read as (text that did not change is those bytes), with the
    permissions of *source_path*. When that one is a link and is *moved* (not staying as
    another file), the link itself takes the new name and *source_path* is gone."""
    same = definition_text(source, path) == text
    data = source if same else with_line_endings(source.decode("utf-8"), text).encode("utf-8")
    if moved and source_path.is_symlink():
        move_link_and_write(path, data, source_path, source)
    else:
        write_atomic(path, data, create=True, like=source_path)
    return data


def definition_diff(path: Path, before: str, after: str) -> str:
    """The change to *path* as a unified diff, as a save preview shows it."""
    return text_diff(path, before, after)


def write_definition_text(path: Path, text: str, *, original: bytes | None) -> bytes:
    """Write *text* to *path* in one step and return the bytes written.

    *original* is what the caller read: a file that differs or is gone is not written, and
    its line ends are kept. ``None`` for a new file, which must not exist.

    Raises:
        StaleVersionError, UnwritableChangeError, OSError
    """
    if original is None:
        data = text.encode("utf-8")
        write_atomic(path, data, create=True)
    else:
        data = with_line_endings(original.decode("utf-8"), text).encode("utf-8")
        write_atomic(path, data, version=version_of(original))
    return data


def delete_definition_file(path: Path, *, version: str) -> None:
    """Delete *path*, unless it is no longer at *version*."""
    check_version(path, version)
    path.unlink()


# =============================================================================
# Loader registry (single source of truth for validation.py)
# =============================================================================

FILE_LOADERS: dict[str, Callable[[Path], object]] = {
    "station": load_station,
    "sequence": load_sequence,
    "fixture": load_fixture,
    "asset": load_asset,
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
    "main",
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


def _fmt_flow_row(data: Any) -> Any:
    """A band row: one flow mapping on one line, nested mappings and lists flowed inside."""
    if isinstance(data, dict):
        cm = CommentedMap()
        for k, v in data.items():
            cm[k] = _fmt_flow_row(v)
        cm.fa.set_flow_style()
        return cm
    if isinstance(data, list):
        cs = CommentedSeq(_fmt_flow_row(v) for v in data)
        cs.fa.set_flow_style()
        return cs
    return _fmt_quote_if_needed(data)


def _fmt_apply_style(data: Any, key: str | None = None) -> Any:
    """Recursively apply TesterKit YAML style rules."""
    if key == "bands" and isinstance(data, list) and all(isinstance(v, dict) for v in data):
        cs = CommentedSeq(_fmt_flow_row(v) for v in data)
        cs.fa.set_block_style()
        return cs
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


_NOTE_COLUMN = 40


class _Representer(RoundTripRepresenter):
    """How a written file spells values our own loader must read back.

    A number is spelled as PyYAML spells it (``5.0e-06``), which every YAML reader
    takes as a number. ``None`` is ``null``, not a key with nothing after it.
    """


_Representer.add_representer(
    float,
    lambda self, value: self.represent_scalar(
        "tag:yaml.org,2002:float", yaml.safe_dump(value).partition("\n")[0]
    ),
)
_Representer.add_representer(
    type(None), lambda self, _: self.represent_scalar("tag:yaml.org,2002:null", "null")
)


def _represent_text(self: RoundTripRepresenter, value: str) -> Any:
    """A text that our loader would read as a number is written in quotes."""
    style = '"' if EXPONENT_NUMBER.match(value) else None
    return self.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Representer.add_representer(str, _represent_text)


class _FileMapDumper(yaml.SafeDumper):
    """Writes each file's text as a block where YAML can hold it exactly, else quoted."""


# Line breaks that a block would read back as ``\n``; only a double-quoted text keeps them.
_OTHER_BREAKS = ("\x85", "\u2028", "\u2029")


def _file_text_style(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    if any(mark in value for mark in _OTHER_BREAKS):
        style = '"'
    else:
        style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_FileMapDumper.add_representer(str, _file_text_style)


def dump_file_map(files: Mapping[str, str]) -> str:
    """The text of ``run_config.yaml``: each project path, in order, with that file's text."""
    if not files:
        return "{}\n"
    return yaml.dump(
        dict(sorted(files.items())), Dumper=_FileMapDumper, allow_unicode=True, width=1000
    )


def parse_file_map(text: str) -> dict[str, str]:
    """The files a ``run_config.yaml`` holds, by project path.

    Raises:
        ValueError: it is not a map of paths to texts.
    """
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError("not YAML") from exc
    if not isinstance(data, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in data.items()
    ):
        raise ValueError("not a map of paths to file texts")
    return data


def dump_yaml(
    data: dict[str, Any], *, notes: Mapping[tuple[str | int, ...], str] | None = None
) -> str:
    """Dump a dict to a YAML string with TesterKit conventions.

    *notes* adds comments: a path (keys and list indexes) to a mapping key puts the text on
    the line above that key; a path to a list item puts it at the end of the item's line
    (and writes that list in block style so each item has a line).
    """
    styled = _fmt_apply_style(data)
    for path, text in (notes or {}).items():
        node = styled
        for step in path[:-1]:
            node = node[step]
        if isinstance(node, CommentedSeq):
            node.fa.set_block_style()
            node.yaml_add_eol_comment(text, path[-1], column=_NOTE_COLUMN)
        else:
            node.fa.set_block_style()
            node.yaml_set_comment_before_after_key(
                path[-1], before=text, indent=2 * (len(path) - 1)
            )
    ry = YAML()
    ry.Representer = _Representer
    ry.default_flow_style = False
    ry.width = 120
    ry.indent(mapping=2, sequence=2, offset=0)
    buf = StringIO()
    ry.dump(styled, buf)
    return buf.getvalue()


_YAML_TEXT = YamlText(
    load=_load_yaml_text,
    parses_as=_parses_as,
    dump_scalar=lambda value: (
        yaml.dump([value], Dumper=NumberDumper, default_flow_style=True, width=10**6).strip()[1:-1]
    ),
    block_keys=frozenset(_FMT_BLOCK_KEYS),
    dump_document=lambda data: dump_yaml(data),
)


def _has_path(data: Any, path: tuple[str | int, ...]) -> bool:
    """Whether *path* (keys and list indexes) leads somewhere in *data*."""
    for step in path:
        try:
            data = data[step]
        except (KeyError, IndexError, TypeError):
            return False
    return True


def authoring_dump(model: BaseModel) -> str:
    """The definition as YAML in authoring syntax: what you would have written in the file.

    Defaults, empty fields and computed fields are left out, as are an ``id`` and a ``name``
    or ``part_number`` that equals it. A band row with rows nested inside it carries a
    ``# minus bands[N]`` note (Y217). ``base:`` is left out: the definition is shown merged, and
    ``show`` names the chain in a comment line above it (Y218 (34)).
    """
    data = model.model_dump(
        mode="json", exclude_defaults=True, exclude_none=True, exclude_computed_fields=True
    )
    if isinstance(model, (SequenceConfig, ProfileConfig)):
        _keep_all_clears(model, data)
    data.pop("base", None)
    identity = data.pop("id", None) or getattr(model, "id", None)
    if identity is not None:
        _drop_default_labels(data, identity)
    notes = {
        path: note for path, note in band_nesting_notes(model).items() if _has_path(data, path)
    }
    return dump_yaml(data, notes=notes)


def _shown_root(project_root: Path | None) -> tuple[Path, bool]:
    """The folder ``show`` names paths against, and whether it is a project folder (Y218 (46))."""
    if project_root is not None:
        return project_root.resolve(), True
    found = project_folder()
    return (found, True) if found is not None else (Path.cwd().resolve(), False)


def _shown_path(file: Path, root: Path) -> str:
    """*file* relative to *root*, or its full path when it lies outside *root*."""
    resolved = file.resolve()
    if resolved.is_relative_to(root):
        return resolved.relative_to(root).as_posix()
    return resolved.as_posix()


def _definition_chain_files(kind: str, entity_id: str, project_root: Path | None) -> list[Path]:
    """The definition's file first, then each base it was merged from; ``[]`` when no such
    definition exists."""
    files: list[Path] = []
    if kind == "station":
        path = _unique_hit(get_station_paths(project_root), entity_id, "station")
        if path is None:
            return []
        _read_station_data(path, chain=[], files=files)
    elif kind == "fixture":
        path = _unique_hit(get_fixture_paths(project_root), entity_id, "fixture")
        if path is None:
            return []
        _read_fixture_data(path, chain=[], files=files)
    elif kind == "part":
        path = _unique_hit(get_part_paths(project_root), entity_id, "part")
        if path is None:
            return []
        part_base_chain(path, files=files)
    elif kind == "instrument":
        hits = _catalog_id_hits(entity_id, find_catalog_dirs(project_root=project_root))
        if len(hits) > 1:
            raise _duplicate_error("catalog entry", entity_id, hits[0][1], hits[1][1])
        if not hits:
            return []
        cat_dir, path = hits[0]
        _read_catalog_data(path, cat_dir, files=files)
    else:
        raise ValueError(f"unknown definition kind {kind!r}")
    return files


def _merged_files_and_scope(
    kind: str, entity_id: str, project_root: Path | None
) -> tuple[DefinitionFiles, bool]:
    """The definition's files, and whether their paths are relative to a project folder."""
    files = _definition_chain_files(kind, entity_id, project_root)
    root, is_project = _shown_root(project_root)
    chain = [DefinitionFile(id=file.stem, path=_shown_path(file, root)) for file in files]
    return DefinitionFiles(relative_to=root.as_posix(), chain=chain), is_project


def merged_definition_files(
    kind: str, entity_id: str, *, project_root: Path | None = None
) -> DefinitionFiles:
    """The files a loaded definition was merged from and the folder their paths are relative
    to (Y218 (48)). The chain is empty when no file is found under *entity_id*."""
    return _merged_files_and_scope(kind, entity_id, project_root)[0]


def base_chain_comment(
    kind: str, entity_id: str, *, project_root: Path | None = None
) -> str | None:
    """``# a (stations/a.yaml), built on b (stations/b.yaml)``: the line ``show`` prints above a
    definition built on others (Y218 (34)); ``None`` for one built on nothing. A second line
    names the folder the paths are relative to (Y218 (46))."""
    found, is_project = _merged_files_and_scope(kind, entity_id, project_root)
    if len(found.chain) < 2:
        return None
    first = "# " + ", built on ".join(f"{file.id} ({file.path})" for file in found.chain)
    if is_project:
        second = f"# paths relative to the project folder {found.relative_to}"
    else:
        second = (
            f"# paths relative to {found.relative_to} "
            "(no testerkit.yaml found; searched the current folder)"
        )
    return f"{first}\n{second}"


# =============================================================================
# Instrument-type advisory
# =============================================================================
#
# `type:` is advisory and a synonym is canonicalised when the model loads
# (`canonical_instrument_type`). An unknown type is allowed (custom types are
# fine) but typos get surfaced here.


_KNOWN_INSTRUMENT_TYPES = {t.value for t in InstrumentType}


def check_instrument_types(
    instruments: Mapping[str, StationInstrumentConfig],
    *,
    project_root: Path | None = None,
) -> list[str]:
    """Notes for role types that are neither an ``InstrumentType`` nor a definition's type.

    Args:
        instruments: Role name → config. A role without a ``type`` is skipped.
        project_root: Project root for definition discovery; defaults to cwd.
    """
    unknown = {
        name: config.type
        for name, config in instruments.items()
        if config.type and config.type not in _KNOWN_INSTRUMENT_TYPES
    }
    if not unknown:
        return []
    known = _known_catalog_types(project_root=project_root)
    return [
        f"instruments.{name}: Type '{type_name}' "
        "not in InstrumentType enum or any instrument definition — "
        "this is fine for custom types, but check for typos."
        for name, type_name in unknown.items()
        if type_name not in known
    ]


def _known_catalog_types(*, project_root: Path | None = None) -> set[str]:
    """Collect instrument types present in loaded catalog entries."""
    try:
        types: set[str] = set()
        for entry, _ in _iter_loaded_catalog_entries(find_catalog_dirs(project_root=project_root)):
            if entry.type:
                types.add(entry.type.lower())
        return types | _KNOWN_INSTRUMENT_TYPES
    except OSError as exc:
        warn(
            f"Could not load instrument catalog: {exc}",
            RuntimeWarning,
            stacklevel=2,
        )
        return _KNOWN_INSTRUMENT_TYPES
