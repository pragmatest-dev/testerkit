"""No readings while a pytest fixture is set up or torn down: a fixture isn't a test.

The pytest plugin marks those stretches with :func:`in_fixtures`, and every way of taking a
reading calls :func:`refuse_in_fixture` first. The count is one for the process, so an async
fixture, which runs on the event loop of the main thread, is inside it too.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

_depth = 0


class FixtureReadingError(RuntimeError):
    """A reading was taken while a fixture was set up or torn down."""


@contextmanager
def in_fixtures() -> Iterator[None]:
    """Mark that pytest is setting up or tearing down fixtures."""
    global _depth
    _depth += 1
    try:
        yield
    finally:
        _depth -= 1


def a_fixture_runs() -> bool:
    """Whether pytest is setting up or tearing down a fixture now."""
    return _depth > 0


def refuse_in_fixture(name: str, namespace: str | None = None) -> None:
    """Raise :class:`FixtureReadingError` if the reading *name* is taken in a fixture."""
    __tracebackhide__ = True
    if _depth:
        if namespace:
            name = f"{namespace}.{name}"
        raise FixtureReadingError(
            f"{name!r} can't be measured in a fixture: a fixture isn't a test. "
            "Take the reading in the test."
        )
