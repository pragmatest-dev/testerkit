"""Inline list-builders for ``testerkit_sweeps`` and other list positions.

These are the same generators a sequence file uses (``linear`` / ``logarithmic`` /
``repeat``), with the same named arguments, written as Python calls so users get IDE
autocomplete + signature help::

    from testerkit import linear

    @pytest.mark.testerkit_sweeps([
        {"vin": linear(start=3.3, stop=5.5, count=11)},
    ])
    def test_x(vin): ...

For zipped (paired) axes, use a multi-key dict — the keys advance
together with one value-list each::

    @pytest.mark.testerkit_sweeps([
        {"vin": [3.3, 5.0], "vout": [3.30, 3.30]},
    ])
    def test_x(vin, vout): ...
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any, NoReturn, TypeVar, cast

from testerkit.utils.generators import generate

__all__ = ["linear", "logarithmic", "repeat"]

F = TypeVar("F", bound=Callable[..., Any])
T = TypeVar("T")


def _keywords_only(form: str) -> Callable[[F], F]:
    """Refuse positional arguments, naming the keyword form to use."""

    def wrap(fn: F) -> F:
        @functools.wraps(fn)
        def call(*args: Any, **kwargs: Any) -> Any:
            if args:
                raise TypeError(f"{fn.__name__}() takes keyword arguments only; use {form}")
            return fn(**kwargs)

        return cast(F, call)

    return wrap


@_keywords_only("linear(start=, stop=, count=) or linear(start=, stop=, step=)")
def linear(
    *, start: float, stop: float, step: float | None = None, count: int | None = None
) -> list[float] | list[int]:
    """Values from ``start`` to ``stop`` (both included), by ``step`` or ``count``.

    The same list the YAML ``linear:`` generator builds.
    """
    given = {"start": start, "stop": stop, "step": step, "count": count}
    return generate("linear", {key: value for key, value in given.items() if value is not None})


@_keywords_only("logarithmic(start=, stop=, count=)")
def logarithmic(*, start: float, stop: float, count: int) -> list[float]:
    """``count`` log-spaced values, ``start`` to ``stop`` (not exponents); YAML ``logarithmic``."""
    return generate("logarithmic", {"start": start, "stop": stop, "count": count})


@_keywords_only("repeat(value=, count=)")
def repeat(*, value: T, count: int) -> list[T]:
    """``value`` ``count`` times — YAML ``repeat``."""
    return generate("repeat", {"value": value, "count": count})


def linspace(*args: Any, **kwargs: Any) -> NoReturn:
    """Removed: use ``linear(start=, stop=, count=)``."""
    raise TypeError("linspace() was removed; use linear(start=, stop=, count=)")


def arange(*args: Any, **kwargs: Any) -> NoReturn:
    """Removed: use ``linear(start=, stop=, step=)``."""
    raise TypeError("arange() was removed; use linear(start=, stop=, step=)")


def logspace(*args: Any, **kwargs: Any) -> NoReturn:
    """Removed: use ``logarithmic(start=, stop=, count=)``."""
    raise TypeError("logspace() was removed; use logarithmic(start=, stop=, count=)")


def geomspace(*args: Any, **kwargs: Any) -> NoReturn:
    """Removed: use ``logarithmic(start=, stop=, count=)``."""
    raise TypeError("geomspace() was removed; use logarithmic(start=, stop=, count=)")
