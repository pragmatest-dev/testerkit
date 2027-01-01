"""The configuration files of this session's run: the pytest adapter of ``run_config.yaml``.

Collected at run start from what the plugin already resolved: the project file, the active
profile, the selected station, part, fixture and sequence (with the sequences it calls), and
the instrument definitions the run's roles name, each with the files it builds on.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest

from testerkit.execution._state import get_active_profile, get_active_profile_name
from testerkit.execution.inline import inline_profile_path
from testerkit.execution.run_config import config_files, file_text, inline_key
from testerkit.execution.sequence import sequence_files
from testerkit.models.run_config import SectionKind
from testerkit.pytest_plugin.helpers import (
    PROJECT_FILE_KEY,
    select_fixture,
    select_sequence,
    select_station,
)
from testerkit.store import (
    fixture_base_chain,
    kind_yaml_files,
    load_sequence,
    merged_definition_files,
    station_base_chain,
)


def chain_files(kind: str, entity_id: str, project_dir: Path) -> list[Path]:
    """The definition's file first, then each base, as absolute paths."""
    found = merged_definition_files(kind, entity_id, project_root=project_dir)
    root = Path(found.relative_to)
    return [root / file.path for file in found.chain]


def _used_files(
    choice: tuple[Path, str] | None, content: Any, base_chain: Callable[..., list[str]]
) -> list[Path]:
    """The chosen definition file, which may be given by path from anywhere, then each base.
    Empty when *content* is not that file's, such as from a project's own fixture."""
    if choice is None or content is None or choice[0].stem != content.id:
        return []
    files: list[Path] = []
    base_chain(choice[0], files=files)
    return files


def _definition(
    kind: str,
    content: Any,
    project_dir: Path,
    used: list[Path] | None = None,
) -> list[Path]:
    """The files of a loaded definition: the ones the run read, else those of its id."""
    entity_id = getattr(content, "id", None)
    if entity_id is None:
        return []
    return used or chain_files(kind, entity_id, project_dir)


def build_run_config(
    config: pytest.Config,
    *,
    project_dir: Path,
    station_config: Any | None,
    fixture_config: Any | None,
    part: Any | None,
    instrument_definitions: Iterable[str],
) -> dict[str, str]:
    """The text of each configuration file this run used, by project path.

    Raises:
        ConfigError: two files outside the project cannot be told apart once saved.
    """
    files: dict[SectionKind, list[Path]] = defaultdict(list)
    project: list[Path] = []
    inline: dict[str, str] = {}

    project_file = config.stash.get(PROJECT_FILE_KEY, None)
    if project_file is not None:
        project.append(project_file)

    profile_name = get_active_profile_name()
    if profile_name and get_active_profile() is not None:
        if (launched := inline_profile_path()) is not None:
            inline[inline_key("profile")] = file_text(launched)
        else:
            files["profile"] += [
                f for f in kind_yaml_files(project_dir / "profiles") if f.stem == profile_name
            ][:1]

    files["station"] += _definition(
        "station",
        station_config,
        project_dir,
        _used_files(select_station(config), station_config, station_base_chain),
    )
    files["part"] += _definition("part", part, project_dir)
    files["fixture"] += _definition(
        "fixture",
        fixture_config,
        project_dir,
        _used_files(select_fixture(config), fixture_config, fixture_base_chain),
    )
    for definition in sorted(set(instrument_definitions)):
        files["instrument"] += chain_files("instrument", definition, project_dir)

    chosen = select_sequence(config)
    if chosen is not None:
        sequence_file, why = chosen
        if why == "inline":
            inline[inline_key("sequence")] = file_text(sequence_file)
        else:
            files["sequence"] += sequence_files(load_sequence(sequence_file), sequence_file)

    saved = config_files(project, project_dir)
    for kind, of_kind in files.items():
        saved |= config_files(of_kind, project_dir, kind)
    return {**saved, **inline}
