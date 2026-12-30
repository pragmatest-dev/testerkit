"""Run config provenance, pytest adapter: which config this session's run used.

Assembles the :class:`RunConfigManifest` at run start from what the plugin already resolved:
the project file, the active profile, the selected station, part, fixture and sequence, the
instrument definitions the run's roles name, the overrides given on the command line, and the
stamped phase decision.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest

from testerkit.execution._state import get_active_profile, get_active_profile_name
from testerkit.execution.inline import INLINE_NAME, inline_profile_path
from testerkit.execution.redaction import redact_value
from testerkit.execution.run_config import (
    build_section,
    inline_section,
    launch_env,
    project_section_content,
)
from testerkit.models.run_config import (
    ConfigSection,
    LaunchValue,
    PhaseDecision,
    RunConfigManifest,
    SectionKind,
)
from testerkit.pytest_plugin.helpers import (
    PROJECT_FILE_KEY,
    PROJECT_KEY,
    phase_rules,
    select_fixture,
    select_sequence,
    select_station,
)
from testerkit.store import (
    fixture_base_chain,
    kind_yaml_files,
    load_sequence,
    merged_definition_files,
    resolve_catalog_ref,
    station_base_chain,
)

# Command-line flags that choose or change config; a value a run was launched with is an
# override of what the project files would have picked.
_OVERRIDE_FLAGS = (
    "--station-definition",
    "--station-serial-number",
    "--part",
    "--uut-part-number",
    "--uut-revision",
    "--fixture-definition",
    "--fixture-serial-number",
    "--sequence",
    "--no-sequence",
    "--test-profile",
    "--no-test-profile",
    "--test-phase",
    "--mock-instruments",
    "--no-mock-instruments",
    "--use-auto-answers",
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


def _definition_section(
    kind: SectionKind,
    entity_id: str | None,
    content: Any,
    project_dir: Path,
    data_dir: Path | None,
    used: list[Path] | None = None,
) -> ConfigSection | None:
    if entity_id is None or content is None:
        return None
    files = used or chain_files(kind, entity_id, project_dir)
    if not files:
        return None
    return build_section(kind, entity_id, content, files, project_dir, data_dir)


def overrides_given(config: pytest.Config) -> list[LaunchValue]:
    """The config-choosing flags this launch gave, as name and value."""
    given: list[LaunchValue] = []
    for flag in _OVERRIDE_FLAGS:
        value = config.getoption(flag, default=None)
        # The two mock options share one value, and it says which one was given.
        if flag == "--mock-instruments" and value is False:
            continue
        if flag == "--no-mock-instruments":
            value = True if value is False else None
        if value is None or value is False:
            continue
        given.append(redact_value(flag, "true" if value is True else str(value)))
    return given


def build_run_config(
    config: pytest.Config,
    *,
    project_dir: Path,
    data_dir: Path | None = None,
    station_config: Any | None,
    fixture_config: Any | None,
    part: Any | None,
    instrument_definitions: Iterable[str],
) -> RunConfigManifest:
    """The manifest of the config this run used."""
    sections: list[ConfigSection | None] = []

    rules = phase_rules(config)
    project = config.stash.get(PROJECT_KEY, None)
    project_file = config.stash.get(PROJECT_FILE_KEY, None)
    if project is not None and project_file is not None:
        sections.append(
            build_section(
                "project",
                project.name,
                project_section_content(project, rules.phase),
                [project_file],
                project_dir,
                data_dir,
            )
        )

    profile_name = get_active_profile_name()
    profile = get_active_profile()
    if profile_name and profile is not None and inline_profile_path() is not None:
        sections.append(inline_section("profile", INLINE_NAME, profile, data_dir))
    elif profile_name and profile is not None:
        profile_file = next(
            (f for f in kind_yaml_files(project_dir / "profiles") if f.stem == profile_name), None
        )
        if profile_file is not None:
            sections.append(
                build_section(
                    "profile", profile_name, profile, [profile_file], project_dir, data_dir
                )
            )

    sections.append(
        _definition_section(
            "station",
            getattr(station_config, "id", None),
            station_config,
            project_dir,
            data_dir,
            _used_files(select_station(config), station_config, station_base_chain),
        )
    )
    sections.append(
        _definition_section("part", getattr(part, "id", None), part, project_dir, data_dir)
    )
    sections.append(
        _definition_section(
            "fixture",
            getattr(fixture_config, "id", None),
            fixture_config,
            project_dir,
            data_dir,
            _used_files(select_fixture(config), fixture_config, fixture_base_chain),
        )
    )
    for definition in sorted(set(instrument_definitions)):
        entry = resolve_catalog_ref(definition, project_root=project_dir)
        sections.append(_definition_section("instrument", definition, entry, project_dir, data_dir))

    chosen = select_sequence(config)
    if chosen is not None:
        sequence_file, why = chosen
        sequence = load_sequence(sequence_file)
        sections.append(
            inline_section("sequence", INLINE_NAME, sequence, data_dir)
            if why == "inline"
            else build_section(
                "sequence",
                sequence_file.stem,
                sequence,
                [sequence_file],
                project_dir,
                data_dir,
            )
        )

    return RunConfigManifest(
        sections=[s for s in sections if s is not None],
        env_launch=launch_env(),
        overrides=overrides_given(config),
        phase=PhaseDecision(requested=rules.requested, phase=rules.phase),
    )
