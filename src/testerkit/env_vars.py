"""The environment variables that say yes or no: one reader, the same words for each."""

from __future__ import annotations

import os

from testerkit.config_errors import ConfigError

YES_WORDS = ("1", "true", "yes", "on")
NO_WORDS = ("0", "false", "no", "off")

# The yes/no variables that a run or a connection reads. TESTERKIT_USE_AUTO_ANSWERS has these
# words and ``stop``, and TESTERKIT_UTC belongs to the commands.
_RUN_VARIABLES = ("TESTERKIT_MOCK_INSTRUMENTS", "TESTERKIT_CHANNELS_SYNC_PUSH")


def read_yes_or_no(name: str) -> bool | None:
    """What the variable *name* says: ``1``, ``true``, ``yes`` and ``on`` are yes; ``0``,
    ``false``, ``no`` and ``off`` are no; ``None`` when it is not set or empty. Case does
    not count.

    Raises:
        ConfigError: any other word.
    """
    value = os.environ.get(name, "")
    word = value.strip().lower()
    if not word:
        return None
    if word in YES_WORDS:
        return True
    if word in NO_WORDS:
        return False
    raise ConfigError(
        field=name,
        problem=f"{value!r} is not one of its values",
        fix="use 1, true, yes or on; or 0, false, no or off",
    )


def check_yes_no_variables() -> None:
    """Refuse a word that a variable of a run does not know, before anything connects, also
    when an option or an argument replaces the variable.

    Raises:
        ConfigError: naming the variable.
    """
    for name in _RUN_VARIABLES:
        read_yes_or_no(name)
