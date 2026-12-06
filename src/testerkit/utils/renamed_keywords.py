"""Decorator that turns a renamed keyword into a pointed ``TypeError``.

The wrapped function keeps its real signature (the old keyword is not a
parameter), so IDEs, type checkers and generated docs never see it. At runtime
an old keyword raises a message naming the new one instead of Python's generic
"unexpected keyword argument".
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Mapping
from typing import ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")


def renamed_keywords(renames: Mapping[str, str]) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Reject each old keyword in ``renames`` with a message naming its replacement."""

    def decorate(fn: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(fn)
        def call(*args: P.args, **kwargs: P.kwargs) -> R:
            for old, new in renames.items():
                if old in kwargs:
                    raise TypeError(f"{fn.__name__}() no longer takes '{old}'; use '{new}'")
            return fn(*args, **kwargs)

        return call

    return decorate
