"""Per-process identity — a uuid minted once per process.

Pairs with ``pid`` + ``hostname`` to form the producer's identity on the will
(``SessionStarted``) and names its member lock (:mod:`testerkit.data._session_members`).
The uuid disambiguates a *restarted* producer that the OS
handed a recycled pid: same host+pid, different process_uuid ⇒ a new process,
not the original one.
"""

from __future__ import annotations

import os
from uuid import uuid4

from testerkit.config_errors import ConfigError

_PROCESS_UUID = str(uuid4())
SITE_COUNT_ENV = "_TESTERKIT_SITE_COUNT"


def process_uuid() -> str:
    """The current process's stable uuid (minted once at import)."""
    return _PROCESS_UUID


def site_count() -> int:
    """How many sites the launch runs: the orchestrator tells each worker in
    ``_TESTERKIT_SITE_COUNT``; 1 when it is unset (the one reader of that variable).

    Raises:
        ConfigError: the variable is set to something that is not a positive whole number
            (only a launcher writes it, so a bad value is an environment fault, never guessed).
    """
    raw = os.environ.get(SITE_COUNT_ENV)
    if raw is None:
        return 1
    try:
        count = int(raw)
    except ValueError:
        count = 0
    if count < 1:
        raise ConfigError(
            field=SITE_COUNT_ENV,
            problem=f"{raw!r} is not a positive whole number of sites",
            fix=f"unset {SITE_COUNT_ENV} (a launch with several sites sets it itself)",
        )
    return count
