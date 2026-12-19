"""The rule for a run an agent started: auto-confirm never goes with real instruments (E5).

People keep auto-confirm on real hardware; an agent does not get it from any source the run
reads. One function holds the rule, the sources and the fixes. Two places ask it, each with
what it can see:

* the launch (``api/runner.py``), before it starts a process, with the sources it can see
  without running pytest; what it cannot see it passes as unknown, and the run decides;
* the run itself (``pytest_plugin/hooks.py``), with the settings as pytest resolved them.

The launch tells the run it was started by an agent through :data:`STARTED_BY_ENV`.
"""

from __future__ import annotations

from testerkit.config_errors import ConfigError

#: Internal carrier of who started the run (``agent``); not user-facing, not a CLI flag.
STARTED_BY_ENV = "_TESTERKIT_STARTED_BY"

#: The variable's value for a run an agent started.
STARTED_BY_AGENT = "agent"

#: The start of the refusal's problem text; the launch finds it in the run's output.
REFUSAL_PROBLEM = "an agent-started run with real instruments cannot auto-confirm"

_UNMOCK = "pass mock_instruments=true"
_ASK = "ask a person to start the run"


def agent_auto_confirm_refusal(
    *,
    mocked: bool | None,
    request_flag: bool = False,
    env_name: str | None = None,
    addopts_flag: bool = False,
    profile_name: str | None = None,
    profile_auto_confirm: bool = False,
) -> ConfigError | None:
    """The refusal of an agent-started run that turns auto-confirm on with real instruments.

    Args:
        mocked: Whether the run uses mock instruments; ``None`` when the caller cannot tell
            (the run decides). Mock instruments lift the refusal.
        request_flag: The request's ``auto_confirm`` (``--auto-confirm`` on the command line).
        env_name: The name of the environment variable that turns it on, when it is on.
        addopts_flag: ``--auto-confirm`` in pytest's ``addopts`` or ``PYTEST_ADDOPTS``.
        profile_name: The profile the run uses, when known.
        profile_auto_confirm: The profile's ``auto_confirm``.

    Returns:
        The error to raise, or ``None`` when there is nothing to refuse (or not enough is
        known to refuse).
    """
    if mocked is not False:
        return None
    if request_flag:
        source = "the request's `auto_confirm`"
        fix = f"leave `auto_confirm` out, {_UNMOCK}, or {_ASK}"
    elif env_name:
        source = f"the `{env_name}` environment variable"
        fix = f"unset `{env_name}` where the server runs, {_UNMOCK}, or {_ASK}"
    elif addopts_flag:
        source = "`--auto-confirm` in pytest's `addopts` or `PYTEST_ADDOPTS`"
        fix = f"remove it from `addopts` / `PYTEST_ADDOPTS`, {_UNMOCK}, or {_ASK}"
    elif profile_auto_confirm:
        source = f"the profile's `auto_confirm` (profile {profile_name!r})"
        fix = (
            f"choose a profile without `auto_confirm` (or `no_test_profile`), {_UNMOCK}, or {_ASK}"
        )
    else:
        return None
    return ConfigError(
        field="auto_confirm",
        problem=f"{REFUSAL_PROBLEM} ({source})",
        fix=fix,
    )
