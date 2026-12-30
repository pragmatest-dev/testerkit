"""Profile resolution.

Load the project's ``profiles/``, resolve the active profile from the command line,
environment or project, and install the :class:`ProfileConfig` on the ``_active_profile``
ContextVar.

Errors raise :class:`ProfileError` — the runner adapter wraps that to
its host's user-error type (e.g. ``ProfileError`` in
:mod:`testerkit.pytest_plugin`).
"""

from __future__ import annotations

import getpass
import math
import os
from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from testerkit.config_errors import ConfigError
from testerkit.env_vars import read_yes_or_no
from testerkit.execution._state import (
    SessionInput,
    get_resolved_session_inputs,
    set_active_profile,
    set_active_profile_name,
    set_session_inputs,
)
from testerkit.execution.inline import INLINE_NAME, inline_profile_path, load_inline_bodies
from testerkit.execution.phase_policy import policy_in_force
from testerkit.execution.value_sources import SourceWord
from testerkit.models.project import DEVELOPMENT, ProfileConfig, ProjectConfig
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import UnansweredInCIError
from testerkit.prompts import ask as ask_prompt
from testerkit.prompts.core import answered_by, in_ci
from testerkit.store import load_profile, load_project_config

if TYPE_CHECKING:
    from testerkit.execution.run_scope import RunScope


class ProfileError(Exception):
    """Raised when profile resolution / runner-block validation fails.

    Runner-neutral: the pytest adapter catches this and re-raises as
    ``pytest.UsageError`` at the hook boundary; other runners adapt
    to their own user-error type.
    """


def load_project_defaults(project_root: Path | None = None) -> ProjectConfig:
    """Load :class:`ProjectConfig` from ``testerkit.yaml``; defaults when the file is absent.

    *project_root* defaults to the current folder.

    A broken ``testerkit.yaml`` or profile file raises :class:`ConfigError`.
    """
    return load_project_config(project_root)


def resolve_active_profile(
    profile_name: str | None, project: ProjectConfig
) -> tuple[str | None, ProfileConfig | None]:
    """Look up the profile *profile_name* names in the project's ``profiles/`` folder.

    Returns ``(name, profile)``; ``(None, None)`` when no name is given. An unknown name
    raises :class:`ProfileError` listing the known profiles.
    """
    if not profile_name:
        return None, None
    profile = project.profiles.get(profile_name)
    if profile is None:
        known = ", ".join(sorted(project.profiles)) or "(none defined)"
        raise ProfileError(f"Unknown --test-profile={profile_name!r}; known profiles: {known}")
    return profile_name, profile


def validate_phase_wiring(
    profile: ProfileConfig | None,
    station_chain: list[str] | None,
    fixture_config: Any | None,
) -> None:
    """Cross-check the chosen station against the ``stations:`` lists at session start.

    *station_chain* is the chosen station's id followed by each definition it builds on
    with ``base:`` (``store.station_base_chain``). The chosen station, or any definition
    it builds on, must
    appear in the profile's ``stations:`` when the profile lists them, and in
    the fixture's ``stations:`` when the fixture lists them. Otherwise raises
    :class:`ConfigError` naming the station and the list. A list that is
    omitted allows any station; no chosen station means nothing to check.
    """
    if not station_chain:
        return
    allowed: list[tuple[str, list[str]]] = []
    if profile is not None and profile.stations is not None:
        allowed.append(("the profile", profile.stations))
    if fixture_config is not None and fixture_config.stations is not None:
        allowed.append((f"fixture {fixture_config.id!r}", fixture_config.stations))
    if not allowed:
        return
    for owner, listed in allowed:
        if not any(name in listed for name in station_chain):
            raise ConfigError(
                field="stations",
                problem=(
                    f"station {station_chain[0]!r} is not in the `stations:` list of "
                    f"{owner}: {listed}"
                ),
                fix=(
                    f"choose one of those stations (--station-definition <id>), or add "
                    f"{station_chain[0]!r} to {owner}'s `stations:`"
                ),
            )


def install_active_profile(config) -> None:
    """Resolve the profile (command line, environment, project) and install it.

    A launch that carries an inline profile (E1) installs that one, named ``inline``;
    ``--test-profile`` or ``--no-test-profile`` beside it is an error.
    """
    profile_name = config.getoption("--test-profile", default=None)
    no_profile = config.getoption("--no-test-profile", default=False)
    if profile_name is not None and no_profile:
        raise ProfileError("--test-profile and --no-test-profile cannot be used together")
    if profile_name is None:
        profile_name = os.environ.get("TESTERKIT_TEST_PROFILE")
    inline = inline_profile_path()
    load_inline_bodies()  # refuses `marks:` in a body a launch did not check
    if inline is not None:
        if profile_name or no_profile:
            raise ProfileError(
                "an inline profile cannot be combined with --test-profile or --no-test-profile"
            )
        set_active_profile(load_profile(inline))
        set_active_profile_name(INLINE_NAME)
        return
    project = load_project_defaults()
    profile_name = resolve_default_profile(profile_name, no_profile, project)
    resolved_name, profile = resolve_active_profile(profile_name, project)
    set_active_profile(profile)
    set_active_profile_name(resolved_name)


def parse_flag_from_args(args, flag: str) -> str | None:
    """Scan ``args`` for ``--flag value`` or ``--flag=value`` and return the value."""
    for i, tok in enumerate(args):
        if tok == flag and i + 1 < len(args):
            return args[i + 1]
        if tok.startswith(f"{flag}="):
            return tok.split("=", 1)[1]
    return None


# A ``required_inputs`` key named like a run column fills that column (Y180): the key is
# the column name, the value the ``config.option`` attribute of the flag that also sets it.
RUN_COLUMN_OPTIONS = {"operator_id": "operator", "uut_lot_number": "uut_lot_number"}


def required_input_key_to_cli_flag(key: str) -> str:
    """Map a required-input key to its CLI flag form (``serial_number`` → ``--serial-number``)."""
    return f"--{key.replace('_', '-')}"


def required_input_key_to_env_var(key: str) -> str:
    """Map a required-input key to its env-var form.

    Example: ``serial_number`` → ``TESTERKIT_SERIAL_NUMBER``.
    """
    return f"TESTERKIT_{key.upper()}"


def required_input_stages(project: ProjectConfig) -> tuple[list[str], list[str]]:
    """The declared ``required_inputs`` keys in the order they are asked (Y32): the operator
    first, then the lot, then the others in the order they are declared. The part number
    and revision are asked between the two lists; the serial comes last."""
    keys = list(project.required_inputs)
    first = [key for key in keys if key == "operator_id"]
    lot = [key for key in keys if key == "uut_lot_number"]
    rest = [key for key in keys if key not in ("operator_id", "uut_lot_number")]
    return first, lot + rest


def resolve_required_inputs(
    project: ProjectConfig,
    config,
    *,
    phase: str = "production",
    asker: Callable[..., Any] = ask_prompt,
    keys: Collection[str] | None = None,
    carried: Mapping[str, SourceWord] | None = None,
) -> dict[str, SessionInput]:
    """Resolve every declared ``required_inputs`` value at session start.

    For each declared key, the first source that yields a value wins:

    1. CLI flag ``--<key>`` (already registered by ``pytest_addoption``).
    2. Env var ``TESTERKIT_<KEY>``.
    3. Operator prompt via *asker* (default :func:`testerkit.prompts.ask`; called as
       ``asker(prompt, field=<key>)``), using the declared :class:`PromptConfig` (handler /
       auto answers / tty fall-through, then ``PromptUnavailableError``). The last values
       answered for the key are offered.

    A value not given by flag or environment is asked only when the run's phase requires
    ``require_inputs`` (Y202); otherwise it is left out, with no warning. When
    required, a value that cannot be had stops the session with a :class:`ConfigError` naming
    the flag, the environment variable and the requirement's line.

    Each value comes with who or what gave it (Y280). A flag or environment value is the
    operator's, or ``config`` in a CI job; *carried* names, for a flag, who else gave it (an
    agent's launch, or the run that started this site). A prompt's answer is its answerer's.
    """
    if not project.required_inputs:
        return {}

    launch_source: SourceWord = "config" if in_ci() else "operator"

    requirement = policy_in_force("require_inputs", phase, project)

    resolved: dict[str, SessionInput] = {}
    for key, prompt_config in project.required_inputs.items():
        if keys is not None and key not in keys:
            continue
        flag = required_input_key_to_cli_flag(key)
        cli_value = config.getoption(flag, default=None)
        flag_given = flag
        if not cli_value and key in RUN_COLUMN_OPTIONS:
            # A key named like a run column is already answered by that column's flag.
            flag_given = required_input_key_to_cli_flag(RUN_COLUMN_OPTIONS[key])
            cli_value = config.getoption(flag_given, None)
        if cli_value:
            resolved[key] = SessionInput(
                _checked_input(key, prompt_config, str(cli_value), flag_given),
                (carried or {}).get(key, launch_source),
            )
            continue

        env_var = required_input_key_to_env_var(key)
        env_value = os.environ.get(env_var)
        if env_value:
            resolved[key] = SessionInput(
                _checked_input(key, prompt_config, env_value, env_var), launch_source
            )
            continue

        if requirement is None:
            continue  # not required: never asked, never warned (Y202)

        try:
            value = asker(prompt_config, field=key)
        except Exception as exc:
            why = str(exc)
            if isinstance(exc, UnansweredInCIError):
                why = "CI is set, so nothing would answer its prompt"
            raise ConfigError(
                file=requirement.file,
                line=requirement.line,
                field=requirement.describe(),
                problem=f"required input {key!r} was not supplied ({why})",
                fix=f"pass {flag}=<value>, set {env_var}, or run interactively",
            ) from exc
        if value is None or value == "":
            raise ConfigError(
                file=requirement.file,
                line=requirement.line,
                field=requirement.describe(),
                problem=f"required input {key!r}: the prompt returned no value",
                fix=f"pass {flag}=<value> or set {env_var}",
            )
        resolved[key] = SessionInput(str(value), cast(SourceWord, answered_by()))

    return resolved


def _checked_input(key: str, prompt: PromptConfig, text: str, given_by: str) -> str:
    """*text*, given by the flag or variable *given_by*; an error when *prompt* asks for a
    number and it is not one, or for a choice and it is not one of them, as a typed answer is
    refused."""
    if prompt.prompt_type == "choice" and text not in (choices := prompt.choices or []):
        raise ConfigError(
            field=f"required_inputs.{key}",
            problem=f"asks for one of its choices, and {given_by} gives {text!r}",
            fix=f"give one of: {', '.join(choices)}",
        )
    if prompt.prompt_type == "number":
        try:
            number = float(text)
        except ValueError:
            number = math.nan
        if not math.isfinite(number):
            raise ConfigError(
                field=f"required_inputs.{key}",
                problem=f"asks for a number, and {given_by} gives {text!r}",
                fix=f"give a number, such as {given_by}=23.4",
            )
    return text


def record_required_inputs(run_scope: RunScope, project: ProjectConfig) -> None:
    """Save the session's ``required_inputs`` values as inputs of the run itself: a number
    where one is asked for, with the prompt's unit. A key that fills a run column (Y180) is
    already saved there."""
    for key, (text, source) in get_resolved_session_inputs().items():
        prompt = project.required_inputs.get(key)
        if prompt is None or key in RUN_COLUMN_OPTIONS:
            continue
        run_scope.record_run_input(
            key,
            float(text) if prompt.prompt_type == "number" else text,
            unit=prompt.unit,
            source_method=source,
        )


def install_session_inputs(
    project: ProjectConfig,
    config,
    *,
    phase: str = "production",
    asker: Callable[..., Any] = ask_prompt,
    keys: Collection[str] | None = None,
    merge: bool = False,
    carried: Mapping[str, SourceWord] | None = None,
) -> dict[str, SessionInput]:
    """Resolve ``required_inputs`` (only *keys* when given), stash them in the session
    ContextVar (added to the ones already there when *merge*) and fill the run column a
    key is named after (Y180)."""
    inputs = resolve_required_inputs(
        project, config, phase=phase, asker=asker, keys=keys, carried=carried
    )
    set_session_inputs({**get_resolved_session_inputs(), **inputs} if merge else inputs)
    for key, option in RUN_COLUMN_OPTIONS.items():
        if key in inputs and not getattr(config.option, option, None):
            setattr(config.option, option, inputs[key].value)
    return inputs


def os_login_user() -> str | None:
    """The OS login user, or ``None`` when it cannot be determined."""
    try:
        return getpass.getuser() or None
    except Exception:  # noqa: BLE001 — getuser raises OSError/KeyError/ImportError by platform
        return None


def fill_operator(config) -> str | None:
    """Settle the run's ``operator_id`` (Y181): ``--operator`` / launch field, else the
    ``operator_id`` required input (already placed on ``--operator`` by
    :func:`install_session_inputs`), else the OS login user. Returns what the run records."""
    if not config.option.operator:
        config.option.operator = os_login_user()
    return config.option.operator


def fill_lot_number(config) -> None:
    """Settle the run's lot number, once at its start: ``--uut-lot-number`` / launch field,
    else ``TESTERKIT_UUT_LOT_NUMBER``."""
    if not config.option.uut_lot_number:
        lot = os.environ.get("TESTERKIT_UUT_LOT_NUMBER", "").strip()
        config.option.uut_lot_number = lot or None


def resolve_default_profile(
    profile_name: str | None,
    no_profile: bool,
    project: ProjectConfig,
) -> str | None:
    """Apply ``default_profile`` semantics for bare-``pytest`` invocations.

    Returns the profile name to use, or ``None`` when no profile applies
    (including profiles declared but none selected and no
    ``default_profile`` set — the report header then shows a tip).
    """
    if no_profile:
        return None
    if profile_name:
        return profile_name
    if not project.profiles:
        return None
    if project.default_profile:
        return project.default_profile
    return None


# The value of the execution this process belongs to, for the processes it starts.
MOCK_INSTRUMENTS_ENV = "_TESTERKIT_MOCK_INSTRUMENTS"


def execution_mock_instruments() -> bool | None:
    """The ``mock_instruments`` value of the execution this process belongs to, or
    ``None`` outside one. Settled when the execution's session opened (Y283): nothing in
    the execution reads the settings again."""
    passed = os.environ.get(MOCK_INSTRUMENTS_ENV)
    return None if passed is None else passed == "1"


def mock_instruments_setting(test_profile: str | None, project: ProjectConfig) -> bool:
    """The settings' mock value for a session that no run opened: the chosen profile's
    (else ``default_profile``'s), in :func:`mock_instruments_default`'s order.

    *project* carries the ``profiles/`` folder. An unknown profile raises
    :class:`ProfileError`.
    """
    name = resolve_default_profile(test_profile, False, project)
    _, profile = resolve_active_profile(name, project)
    return mock_instruments_default(profile, project)


def mock_instruments_default(profile: ProfileConfig | None, project: ProjectConfig) -> bool:
    """The mock value when no CLI flag is given (Y73, after the flag): env, profile, project, off.

    The ``TESTERKIT_MOCK_INSTRUMENTS`` variable wins (:func:`~testerkit.env_vars.read_yes_or_no`),
    then the profile's ``mock_instruments``, then ``testerkit.yaml``'s, then off.

    Raises:
        ConfigError: the variable has a word that it does not know.
    """
    env = read_yes_or_no("TESTERKIT_MOCK_INSTRUMENTS")
    if env is not None:
        return env
    if profile is not None and profile.mock_instruments is not None:
        return profile.mock_instruments
    return project.mock_instruments


def launch_rules_phase(
    project: ProjectConfig, test_profile: str, development: bool, *, no_profile: bool = False
) -> str:
    """The phase whose policies a launch would be held to, from what the server sees: the
    chosen profile (else ``TESTERKIT_TEST_PROFILE``, else ``default_profile``) picks its phase,
    else ``TESTERKIT_TEST_PHASE``, else ``development``. A rehearsal keeps that phase's policies."""
    if development:
        return DEVELOPMENT
    chosen = test_profile or os.environ.get("TESTERKIT_TEST_PROFILE") or None
    name = resolve_default_profile(chosen, no_profile, project)
    profile = project.profiles.get(name) if name else None
    phase = profile.test_phase if profile is not None else None
    return phase or os.environ.get("TESTERKIT_TEST_PHASE") or DEVELOPMENT
