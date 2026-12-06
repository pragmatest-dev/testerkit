"""One poll helper for tests that wait on another thread, process or daemon."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


def wait_until(
    condition: Callable[[], T | None],
    *,
    timeout: float = 5.0,
    interval: float = 0.02,
    what: str = "",
) -> T:
    """Poll *condition* until it returns something other than ``None`` or ``False``; return it.

    Raises:
        AssertionError: No such value within *timeout* seconds (naming *what* was awaited).
    """
    deadline = time.monotonic() + timeout
    while True:
        value = condition()
        if value is not None and value is not False:
            return value
        if time.monotonic() >= deadline:
            raise AssertionError(f"timed out after {timeout:g} s waiting for {what or 'condition'}")
        time.sleep(interval)
