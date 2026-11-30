"""Inline list-builders for ``testerkit_sweeps`` and other list positions.

These are list-builders for sweep values written in Python. A sequence file builds
its lists with the ``linear`` / ``logarithmic`` / ``repeat`` generators (named arguments);
these helpers have their own signatures, and inline Python calls them directly so
users get IDE autocomplete + signature help::

    from testerkit import linspace

    @pytest.mark.testerkit_sweeps([
        {"vin": linspace(3.3, 5.5, 11)},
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

from typing import TypeVar

import numpy as np

T = TypeVar("T")


def linspace(start: float, stop: float, num: int) -> list[float]:
    """Evenly-spaced points from ``start`` to ``stop`` (inclusive)."""
    return np.linspace(start, stop, num).tolist()


def arange(start: float, stop: float, step: float = 1.0) -> list[float]:
    """Evenly-spaced points from ``start`` to ``stop`` (exclusive) by ``step``."""
    return np.arange(start, stop, step).tolist()


def logspace(start: float, stop: float, num: int) -> list[float]:
    """Log-spaced points (base 10) from ``10**start`` to ``10**stop``."""
    return np.logspace(start, stop, num).tolist()


def geomspace(start: float, stop: float, num: int) -> list[float]:
    """Geometrically-spaced points from ``start`` to ``stop``."""
    return np.geomspace(start, stop, num).tolist()


def repeat(value: T, n: int) -> list[T]:
    """A list of ``n`` copies of ``value``.

    Inline you can also write ``[value] * n`` directly.
    """
    return [value] * n
