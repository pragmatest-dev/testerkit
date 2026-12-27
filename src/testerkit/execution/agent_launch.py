"""The rule for a run an agent started: auto answers never go with real instruments (E5).

People keep auto answers on real hardware; an agent does not get them from any source the run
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
REFUSAL_PROBLEM = "an agent-started run with real instruments cannot use auto answers"

_UNMOCK = "pass mock_instruments=true"
_ASK = "ask a person to start the run"


def agent_auto_answers_refusal(
    *,
    mocked: bool | None,
    request_flag: bool = False,
    env_name: str | None = None,
    addopts_flag: bool = False,
    profile_name: str | None = None,
    profile_use_auto_answers: bool = False,
) -> ConfigError | None:
    """The refusal of an agent-started run that turns auto answers on with real instruments.

    Args:
        mocked: Whether the run uses mock instruments; ``None`` when the caller cannot tell
            (the run decides). Mock instruments lift the refusal.
        request_flag: The request's ``use_auto_answers`` (``--use-auto-answers`` on the command
            line).
        env_name: The name of the environment variable that turns it on, when it is on.
        addopts_flag: ``--use-auto-answers`` in pytest's ``addopts`` or ``PYTEST_ADDOPTS``.
        profile_name: The profile the run uses, when known.
        profile_use_auto_answers: The profile's ``use_auto_answers``.

    Returns:
        The error to raise, or ``None`` when there is nothing to refuse (or not enough is
        known to refuse).
    """
    if mocked is not False:
        return None
    if request_flag:
        source = "the request's `use_auto_answers`"
        fix = f"leave `use_auto_answers` out, {_UNMOCK}, or {_ASK}"
    elif env_name:
        source = f"the `{env_name}` environment variable"
        fix = f"unset `{env_name}` where the server runs, {_UNMOCK}, or {_ASK}"
    elif addopts_flag:
        source = "`--use-auto-answers` in pytest's `addopts` or `PYTEST_ADDOPTS`"
        fix = f"remove it from `addopts` / `PYTEST_ADDOPTS`, {_UNMOCK}, or {_ASK}"
    elif profile_use_auto_answers:
        source = f"the profile's `use_auto_answers` (profile {profile_name!r})"
        fix = (
            "choose a profile without `use_auto_answers` (or `no_test_profile`), "
            f"{_UNMOCK}, or {_ASK}"
        )
    else:
        return None
    return ConfigError(
        field="use_auto_answers",
        problem=f"{REFUSAL_PROBLEM} ({source})",
        fix=fix,
    )
