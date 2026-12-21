"""Fixtures the instrument tests share."""

from __future__ import annotations

import multiprocessing
from collections.abc import Iterator

import pytest

from tests.test_instruments.switch_children import Workers, use


@pytest.fixture(scope="module")
def route_workers() -> Iterator[None]:
    """The module's child processes for the switch tests, started as a test needs them."""
    workers = Workers(multiprocessing.get_context("spawn"))
    use(workers)
    yield
    use(None)
    workers.stop()
