"""Phase policy: what a run of each phase requires.

A phase is a stage in a product's testing plus the policies a run must meet to count as that
stage. Any name runs. ``testerkit.yaml`` ``phases.<phase>`` turns policies on or off for a
name; ``development`` has none by default, every other name the default ones.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, get_args

from pydantic import BaseModel

from testerkit.config_errors import ConfigError, ConfigWarning, did_you_mean, warn
from testerkit.instruments.lifecycle import calibration_problems
from testerkit.matching.service import MatchResult
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.names_and_units import get_project_root
from testerkit.models.project import (
    DEVELOPMENT,
    PhasePolicy,
    ProjectConfig,
    Requirement,
    defaults_for,
)
from testerkit.store import load_project_config, read_yaml_line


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
        """``policy 'name' (testerkit.yaml:12)`` — the form every error uses."""
        return f"policy '{self.name}' ({self.source})"


def project_file() -> Path | None:
    """The ``testerkit.yaml`` of the project in use, if it has one."""
    root = get_project_root()
    path = root / "testerkit.yaml" if root is not None else Path("testerkit.yaml")
    return path if path.is_file() else None


def active_project() -> ProjectConfig:
    """The ``testerkit.yaml`` of the project in use (the run's project root, else the cwd)."""
    return load_project_config(get_project_root())


def policy_for(phase: str, project: ProjectConfig) -> PhasePolicy:
    """The settings written for *phase* (empty when nothing is)."""
    return project.phases.get(phase) or PhasePolicy()


def rehearsal_line(phase: str) -> str:
    """What a rehearsal of *phase* is called wherever its run is shown."""
    return f"Rehearsal of {phase}"


def phase_label(test_phase: str | None, run_rehearsal: bool | None) -> str:
    """A run's phase as a list of runs shows it, a rehearsal marked."""
    if run_rehearsal and test_phase:
        return rehearsal_line(test_phase)
    return test_phase or ""


class PhaseRules(BaseModel):
    """The phase decision of one launch, made once and held for the whole run.

    ``phase`` is the run's phase: where it is saved and whose requirements apply. A
    ``run_rehearsal`` meets all of them and does not count. ``requested`` is the phase asked
    for, ``None`` when nobody asked.
    """

    requested: str | None = None
    phase: str = DEVELOPMENT
    run_rehearsal: bool = False
    requirements: list[RequirementInForce] = []
    committed: bool = True

    def requirement(self, name: Requirement) -> RequirementInForce | None:
        """The in-force entry for *name*, or ``None`` when the rules do not require it."""
        return next((r for r in self.requirements if r.name == name), None)


def requirements_for(
    phase: str, project: ProjectConfig, file: Path | None = None
) -> list[RequirementInForce]:
    """The requirements in force for *phase*, each with the line that turned it on.

    *file* is the ``testerkit.yaml`` the policy was read from (default: the project in
    use); without it a written requirement has no line.
    """
    policy = policy_for(phase, project)
    if phase in project.phases:
        file = file if file is not None else project_file()
    in_force: list[RequirementInForce] = []
    for name in get_args(Requirement):
        if not policy.setting(name, phase):
            continue
        if getattr(policy, name) is None:
            in_force.append(RequirementInForce(name=name))
            continue
        line = read_yaml_line(file, ["phases", phase, name]) if file else None
        in_force.append(RequirementInForce(name=name, file=file, line=line))
    return in_force


def unlisted_phase_line(phase: str, project: ProjectConfig) -> str | None:
    """What is said about a phase that ``phases:`` does not list, else ``None``.

    Any name runs: an unlisted one gets the default policies of every phase but
    ``development`` (Y245).
    """
    if phase == DEVELOPMENT or phase in project.phases:
        return None
    hint = did_you_mean(phase, [DEVELOPMENT, *project.phases])
    near = f" (did you mean {hint!r}?)" if hint else ""
    return f"phase {phase!r} is not in testerkit.yaml: default policies apply{near}"


def requirement_in_force(
    name: Requirement, phase: str, project: ProjectConfig, file: Path | None = None
) -> RequirementInForce | None:
    """The in-force entry for *name* in *phase*, or ``None`` when the phase does not require it."""
    for requirement in requirements_for(phase, project, file):
        if requirement.name == name:
            return requirement
    return None


def run_requirement(run_scope: Any, name: Requirement) -> RequirementInForce | None:
    """The requirement *name* as *run_scope*'s run is held to it: by the decision made at
    launch, else (a run no launch check covered) by the run's phase."""
    rules: PhaseRules | None = run_scope.phase_rules
    if rules is not None:
        return rules.requirement(name)
    phase = run_scope.test_run.test_phase or DEVELOPMENT
    return requirement_in_force(name, phase, active_project())


def enforce_band_coverage(match: MatchResult, requirement: RequirementInForce) -> None:
    """Stop the run on a band gap; warn on a point the bands can't be checked at (Y207)."""
    for text in match.unchecked:
        warn(text, ConfigWarning, stacklevel=2)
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
    records: Mapping[str, InstrumentRecord], requirement: RequirementInForce, phase: str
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
        "is not a record), pin or report its serial, or set "
        f"`{requirement.name}: false` under phases.{phase} in testerkit.yaml",
    )


# What a policy that is turned off allows, said after its line at the start of a run.
_ALLOWED = {
    "require_real_hardware": ": mocks are allowed",
    "require_operator_answers": ": auto answers are allowed",
}


def turned_off(phase: str, project: ProjectConfig) -> list[Requirement]:
    """Requirements *phase* would have by default that a setting turns off."""
    policy = policy_for(phase, project)
    return [name for name in defaults_for(phase) if not policy.setting(name, phase)]


def banner_lines(phase: str, project: ProjectConfig, file: Path | None = None) -> list[str]:
    """The start-banner lines: an unlisted phase, one line per policy in force, one per default
    turned off."""
    unlisted = unlisted_phase_line(phase, project)
    lines = [f"testerkit: {unlisted}"] if unlisted else []
    lines.extend(
        f"testerkit: requires {requirement.name} ({requirement.source})"
        for requirement in requirements_for(phase, project, file)
    )
    lines.extend(
        f"testerkit: {name} is off for {phase!r} (phases.{phase}.{name}){_ALLOWED.get(name, '')}"
        for name in turned_off(phase, project)
    )
    return lines
