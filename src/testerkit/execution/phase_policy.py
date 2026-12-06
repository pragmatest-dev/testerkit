"""Phase policy: what a run of each phase requires.

``testerkit.yaml`` ``phases.<phase>.require`` lists the requirements of a phase; a phase
with no entry uses the built-in list. Only ``development`` has its own built-in list; every
other phase name shares one (Y185). Requirements follow the phase the run is *stamped*
with (after demotion to ``development``), never the requested one.
"""

from __future__ import annotations

import warnings
from collections.abc import Mapping
from pathlib import Path

from pydantic import BaseModel

from testerkit.config_errors import ConfigError, ConfigWarning
from testerkit.instruments.lifecycle import calibration_problems
from testerkit.matching.service import MatchResult
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.names_and_units import get_project_root
from testerkit.models.project import ProjectConfig, Requirement
from testerkit.store import load_project_config, read_yaml_line

_BUILT_IN: dict[str, list[Requirement]] = {"development": ["verify_limit_configured"]}
_BUILT_IN_OTHER: list[Requirement] = [
    "unit_serial_recorded",
    "verify_limit_configured",
    "required_inputs_recorded",
]


class RequirementInForce(BaseModel):
    """One requirement a run is held to, and where it came from.

    ``line`` is the line of its entry in ``file`` (``testerkit.yaml``); both are ``None``
    for a built-in requirement.
    """

    name: Requirement
    file: Path | None = None
    line: int | None = None

    @property
    def source(self) -> str:
        """``testerkit.yaml:<line>`` for a written requirement, ``built in`` otherwise."""
        if self.file is None:
            return "built in"
        return f"{self.file.name}:{self.line}" if self.line else self.file.name

    def describe(self) -> str:
        """``requirement 'name' (testerkit.yaml:12)`` — the form every error uses."""
        return f"requirement '{self.name}' ({self.source})"


def built_in_requirements(phase: str) -> list[Requirement]:
    """The built-in list for *phase*."""
    return list(_BUILT_IN.get(phase, _BUILT_IN_OTHER))


def project_file() -> Path | None:
    """The ``testerkit.yaml`` of the project in use, if it has one."""
    root = get_project_root()
    path = root / "testerkit.yaml" if root is not None else Path("testerkit.yaml")
    return path if path.is_file() else None


def active_project() -> ProjectConfig:
    """The ``testerkit.yaml`` of the project in use (the run's project root, else the cwd)."""
    return load_project_config(get_project_root())


def requirements_for(
    phase: str, project: ProjectConfig, file: Path | None = None
) -> list[RequirementInForce]:
    """The requirements in force for *phase*, each with the line that turned it on.

    A list written under ``phases.<phase>.require`` replaces the built-in one.
    *file* is the ``testerkit.yaml`` the policy was read from (default: the project in
    use); without it a written requirement has no line.
    """
    policy = project.phases.get(phase)
    if policy is None:
        return [RequirementInForce(name=name) for name in built_in_requirements(phase)]
    file = file if file is not None else project_file()
    forced: dict[str, RequirementInForce] = {}
    for index, name in enumerate(policy.require):
        if name in forced:  # a repeated name counts once, at its first line
            continue
        line = read_yaml_line(file, ["phases", phase, "require", index]) if file else None
        forced[name] = RequirementInForce(name=name, file=file, line=line)
    return list(forced.values())


def requirement_in_force(
    name: Requirement, phase: str, project: ProjectConfig, file: Path | None = None
) -> RequirementInForce | None:
    """The in-force entry for *name* in *phase*, or ``None`` when the phase does not require it."""
    for requirement in requirements_for(phase, project, file):
        if requirement.name == name:
            return requirement
    return None


def enforce_band_coverage(match: MatchResult, requirement: RequirementInForce) -> None:
    """Stop the run on a band gap; warn on a point the bands can't be checked at (Y207)."""
    for text in match.unchecked:
        warnings.warn(text, ConfigWarning, stacklevel=2)
    if match.problems:
        raise ConfigError(
            file=requirement.file,
            line=requirement.line,
            field=requirement.describe(),
            problem="the part needs points the station's instruments do not cover:\n"
            + "\n".join(f"  {text}" for text in match.problems),
            fix="add a band for that point, or a top-level value the bands fall back to",
        )


def enforce_calibration(
    records: Mapping[str, InstrumentRecord], requirement: RequirementInForce
) -> None:
    """Stop the run when a connected role is not known to be in calibration.

    Raises:
        ConfigError: listing every failing role with its reasons, the requirement and its
            line. (A phase that does not require calibration only warns, per role, as each
            instrument connects.)
    """
    failing = {role: calibration_problems(record) for role, record in records.items()}
    lines = [f"  {role}: {'; '.join(why)}" for role, why in failing.items() if why]
    if not lines:
        return
    raise ConfigError(
        file=requirement.file,
        line=requirement.line,
        field=requirement.describe(),
        problem="instruments are not in calibration:\n" + "\n".join(lines),
        fix="record a calibration due date for each (an asset file; a date the driver reports "
        "is not a record), pin or report its serial, or remove the requirement from testerkit.yaml",
    )


def left_out(phase: str, project: ProjectConfig) -> list[Requirement]:
    """Built-in requirements of *phase* that a written list leaves out."""
    if phase not in project.phases:
        return []
    written = set(project.phases[phase].require)
    return [name for name in built_in_requirements(phase) if name not in written]


def banner_lines(phase: str, project: ProjectConfig, file: Path | None = None) -> list[str]:
    """The start-banner lines: one per requirement in force, one per built-in left out."""
    lines = [
        f"testerkit: requires {requirement.name} ({requirement.source})"
        for requirement in requirements_for(phase, project, file)
    ]
    lines.extend(
        f"testerkit: {name} is built in for {phase!r} but not in phases.{phase}.require"
        for name in left_out(phase, project)
    )
    return lines
