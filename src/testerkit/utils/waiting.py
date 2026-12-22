"""Waiting for a file descriptor."""

from __future__ import annotations

import selectors
from typing import Any


def readable(source: Any, wait: float) -> bool:
    """Whether *source* (a descriptor, or an object with ``fileno``) has something to read
    within *wait* seconds. POSIX only.

    Not ``select``, which refuses a descriptor of 1024 or higher; and ``poll`` rather than the
    default selector, which cannot wait on a regular file (input redirected from one).
    """
    with selectors.PollSelector() as selector:
        selector.register(source, selectors.EVENT_READ)
        return bool(selector.select(wait))
