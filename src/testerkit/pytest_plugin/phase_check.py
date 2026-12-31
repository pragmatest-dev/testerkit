"""The one check at launch: does this run meet the rules of its phase?

Everything that can be known before anything connects is checked here, once for the launch,
and every problem is listed together with its fix.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError, ConfigWarning, warn
from testerkit.execution import _git
from testerkit.execution._state import get_active_profile, get_active_profile_name
from testerkit.execution.inline import inline_profile_path, load_inline_bodies
from testerkit.execution.phase_policy import PolicyInForce
from testerkit.execution.sequence import load_called
from testerkit.execution.site_runner import is_orchestrator_mode
from testerkit.execution.sites import resolve_fixture_sites, site_label
from testerkit.execution.uut_provider import CLIUUTProvider, UUTProviderError
from testerkit.matching.service import band_findings
from testerkit.models.project import PolicyName
from testerkit.models.sequence import SequenceStepConfig
from testerkit.prompts.core import auto_answers_active
from testerkit.pytest_plugin.helpers import (
    PROJECT_FILE_KEY,
    PROJECT_KEY,
    VALUE_SOURCES_KEY,
    load_chosen_fixture,
    load_run_station,
    mocks_active,
    phase_rules,
    run_folder,
    select_part,
    select_sequence,
)
from testerkit.pytest_plugin.markers import field_markers, mock_entries
from testerkit.pytest_plugin.run_config import chain_files
from testerkit.pytest_plugin.run_instruments import run_roles
from testerkit.store import (
    kind_yaml_files,
    load_part,
    load_sequence,
    load_strict,
    resolve_catalog_ref,
)
from testerkit.utils.paths import get_asset_paths


def check_launch(
    session: pytest.Session, running: Sequence[pytest.Item], left_out: Sequence[str]
) -> None:
    """Hold the launch to the requirements of its phase.

    *running* are the tests that will run, *left_out* the names of the sequence's steps
    this launch leaves out. Also settles whether the run's code is committed.

    Raises:
        ConfigError: the run does not start; every problem is listed with its fix.
    """
    config = session.config
    rules = phase_rules(config)
    uncommitted = _git.commit_problems(run_folder(config), _loaded_files(session))
    if inline_profile_path() is not None or load_inline_bodies()[0] is not None:
        uncommitted.append("the run uses an inline sequence or profile")
    rules.committed = not uncommitted

    problems = _serial_problems(config)

    def require(name: PolicyName, problem: str, fix: str) -> None:
        requirement = rules.requirement(name)
        if requirement is not None:
            problems.append(
                f"{requirement.describe()}: {problem}. Fix: {fix}, or set "
                f"`{name}: false` under phases.{rules.phase} in testerkit.yaml"
            )

    if rules.requirement("require_real_hardware") is not None:
        for mocked, fix in _mock_problems(session, running):
            require("require_real_hardware", mocked, fix)
    if auto_answers_active():
        require(
            "require_operator_answers",
            "auto answers are on",
            "drop --use-auto-answers / TESTERKIT_USE_AUTO_ANSWERS / the profile's use_auto_answers",
        )
    # A value an agent chose itself, given at the start (Y280): the same rule as at a prompt.
    for name, source in config.stash.get(VALUE_SOURCES_KEY, {}).items():
        if source == "agent":
            require(
                "require_operator_answers",
                f"an agent chose `{name}`",
                "ask the operator for it and list it in `relayed`",
            )
    if uncommitted:
        require(
            "require_committed_files",
            "the test files are not committed: " + _some(uncommitted),
            "commit them",
        )
    steps = _steps_left_out(config, left_out)
    if steps:
        require(
            "require_all_steps",
            f"steps were left out: {steps}",
            "run the whole sequence",
        )
    part = select_part(config)
    if part is None:
        for name in ("require_characteristics", "require_band_coverage"):
            require(name, "no part is selected, so it cannot be checked", "select a part")
    elif (bands := rules.requirement("require_band_coverage")) is not None:
        problems += _band_problems(config, part[0], bands)

    if problems:
        label = f"phase {rules.phase!r}"
        if rules.run_rehearsal:
            label = f"rehearsal of {rules.phase!r}"
        raise ConfigError(
            field=label,
            problem="the run does not start:\n" + "\n".join(f"  - {p}" for p in problems),
        )


_NAMED_AT_MOST = 10


def _some(problems: Sequence[str]) -> str:
    """*problems* on one line, the first few named and the rest counted."""
    more = len(problems) - _NAMED_AT_MOST
    named = "; ".join(problems[:_NAMED_AT_MOST])
    return f"{named}; and {more} more" if more > 0 else named


def _serial_problems(config: pytest.Config) -> list[str]:
    """Every site's serial in ``--uut-serial-numbers``, before any site starts."""
    raw = config.getoption("--uut-serial-numbers")
    if not raw or not is_orchestrator_mode(config):
        return []
    fixture = load_chosen_fixture(config)
    if fixture is None:
        return []
    sites = resolve_fixture_sites(fixture)
    try:
        serials = CLIUUTProvider.parse_serials(raw, sites)
    except UUTProviderError as exc:
        return [f"{exc}. Fix: correct --uut-serial-numbers"]
    required = phase_rules(config).requirement("require_uut_serial_number")
    problems = []
    for site in sites:
        label = site_label(site.site_name, site.site_index)
        if site.site_index not in serials:
            problems.append(
                f"--uut-serial-numbers names no serial for site {label}. "
                "Fix: add one for every site"
            )
        elif not serials[site.site_index] and required is not None:
            problems.append(
                f"{required.describe()}: the serial of site {label} is empty. Fix: give it in "
                "--uut-serial-numbers"
            )
    return problems


def _mock_problems(
    session: pytest.Session, running: Sequence[pytest.Item]
) -> list[tuple[str, str]]:
    """Every mock of the run, with its fix: the whole run, a station role, or a test's
    ``mocks:``."""
    config = session.config
    problems: list[tuple[str, str]] = []
    if mocks_active(config):
        problems.append(
            (f"mock instruments are on ({_mock_source(config)})", "turn them off for this run")
        )
    else:
        station = load_run_station(config)
        if station is not None:
            fixture = load_chosen_fixture(config)
            sites = [0]
            if fixture is not None and fixture.is_multi_site and fixture.sites:
                sites = [s.site_index for s in resolve_fixture_sites(fixture)]
            used: set[str] = set()
            for site in sites:
                used |= run_roles(session, station.instruments.keys(), fixture, site=site)
            mocked = sorted(
                r for r in used if r in station.instruments and station.instruments[r].mock
            )
            if mocked:
                problems.append(
                    (
                        f"mocked in station {station.id!r}: {', '.join(mocked)}",
                        "remove `mock: true` from those roles, or use a station with the real "
                        "instruments",
                    )
                )
    patched: dict[str, list[str]] = {}
    for item in running:
        for marker in field_markers(item, "testerkit_mocks"):
            try:
                targets = [entry.target for entry in mock_entries(marker)]
            except ValueError:
                continue  # the mock fixture reports a malformed entry at the step
            for target in targets:
                patched.setdefault(target, []).append(item.name)
    if patched:
        listed = "; ".join(f"{t} ({', '.join(dict.fromkeys(n))})" for t, n in patched.items())
        problems.append(
            (
                f"tests mock {listed}",
                "remove those `mocks:`, or clear them in the profile (`mocks: []`)",
            )
        )
    return problems


def _mock_source(config: pytest.Config) -> str:
    """The setting that turned the run's mocks on, in the order they win."""
    if config.getoption("mock_instruments", default=None):
        return "--mock-instruments, on the command line or in addopts"
    if os.environ.get("TESTERKIT_MOCK_INSTRUMENTS") is not None:
        return "TESTERKIT_MOCK_INSTRUMENTS"
    profile = get_active_profile()
    if profile is not None and profile.mock_instruments is not None:
        return f"mock_instruments in profile {get_active_profile_name()!r}"
    return "mock_instruments in testerkit.yaml"


def _steps_left_out(config: pytest.Config, left_out: Sequence[str]) -> str:
    """The steps this launch leaves out, named; empty when none."""
    if config.getoption("--no-sequence"):
        project = config.stash[PROJECT_KEY]
        profile = get_active_profile()
        plain = profile is not None and bool(profile.steps)
        if project.default_sequence and not plain:
            return f"every step of sequence {project.default_sequence!r} (--no-sequence)"
        return ""
    return ", ".join(dict.fromkeys(left_out))


def _band_problems(config: pytest.Config, part_file: Path, bands: PolicyInForce) -> list[str]:
    station = load_run_station(config)
    if station is None:
        return []
    match = band_findings(load_part(part_file), station)
    for text in match.unchecked:
        warn(text, ConfigWarning, stacklevel=2)
    if not match.problems:
        return []
    gaps = "\n".join(f"      {text}" for text in match.problems)
    return [
        f"{bands.describe()}: the part needs points the station's instruments do not cover:\n"
        f"{gaps}\n    Fix: for a gap, add a band or a top-level value the bands fall back to; "
        "for a point outside what the instrument states, use one that states it"
    ]


def _loaded_files(session: pytest.Session) -> set[Path]:
    """The files this launch has read or will read at the start: Python modules (virtual
    environments left out), the pytest ini file, the tests, the drivers and the
    definition files."""
    config = session.config
    root = config.rootpath.resolve()
    environments = [
        prefix
        for prefix in {Path(p).resolve() for p in (sys.prefix, sys.base_prefix)}
        if not root.is_relative_to(prefix)
    ]
    files: set[Path] = {item.path for item in session.items}
    for module in list(sys.modules.values()):
        source = getattr(module, "__file__", None)
        if source:
            files.add(Path(source))
    if config.inipath is not None:
        files.add(config.inipath)

    def definition(kind: str, entity_id: str | None) -> None:
        if not entity_id:
            return
        try:
            files.update(chain_files(kind, entity_id, run_folder(config)))
        except (ConfigError, LookupError, OSError):
            return  # not a file of this project; the run reports a missing one itself

    root = run_folder(config)
    drivers: list[str] = []
    station = load_run_station(config)
    if station is not None:
        definition("station", station.id)
        for instrument in station.instruments.values():
            definition("instrument", instrument.definition)
            drivers.append(instrument.driver or _definition_driver(instrument.definition, root))
        if not all(instrument.mock for instrument in station.instruments.values()):
            # A real instrument's calibration is looked up in every asset record.
            for folder in get_asset_paths(root):
                files.update(kind_yaml_files(folder))
    fixture = load_chosen_fixture(config)
    if fixture is not None:
        definition("fixture", fixture.id)
        drivers.append(fixture.driver or "")
    if (chosen := select_part(config)) is not None:
        part = load_part(chosen[0])
        files.add(chosen[0])
        definition("part", part.id)
        drivers.append(part.driver or "")
    for driver in drivers:
        files.update(_module_file(driver))
    project_file = config.stash.get(PROJECT_FILE_KEY, None)
    if project_file is not None:
        files.add(project_file)
    name = get_active_profile_name()
    if name:
        files.update(f for f in kind_yaml_files(root / "profiles") if f.stem == name)
    if (sequence := select_sequence(config)) is not None:
        files.update(_sequence_files(sequence[0]))
    # Not resolved: a link to outside the repository must still be seen as one.
    return {
        file
        for file in (Path(os.path.abspath(f)) for f in files)
        if not {"site-packages", "dist-packages"} & set(file.parts)
        and not any(file.is_relative_to(prefix) for prefix in environments)
    }


def _sequence_files(path: Path) -> set[Path]:
    """*path* and every sequence it calls, directly or through others."""
    files = {path}
    pending = [path]
    while pending:
        caller = pending.pop()
        try:
            for step in load_strict(load_sequence, caller).all_steps:
                if isinstance(step, SequenceStepConfig):
                    callee = load_called(step, caller)[1]
                    if callee not in files:
                        files.add(callee)
                        pending.append(callee)
        except ConfigError:
            continue  # collecting the sequence reports it
    return files


def _definition_driver(definition_id: str | None, root: Path) -> str:
    """The ``driver:`` an instrument definition names, empty when none."""
    if not definition_id:
        return ""
    try:
        definition = resolve_catalog_ref(definition_id, project_root=root)
    except ConfigError:
        return ""  # loading the station reports it
    return (definition.driver if definition else None) or ""


def _module_file(driver: str) -> list[Path]:
    """The source files of a ``driver:`` string (``pkg.module.Class``) that can be found:
    the module and the packages it is in."""
    module = driver.partition(":")[0] if ":" in driver else driver.rpartition(".")[0]
    parts = module.split(".") if module else []
    files: list[Path] = []
    for end in range(1, len(parts) + 1):
        try:
            spec = importlib.util.find_spec(".".join(parts[:end]))
        except (ImportError, ValueError, AttributeError):
            break  # connecting reports it
        if spec is not None and spec.has_location and spec.origin:
            files.append(Path(spec.origin))
    return files
