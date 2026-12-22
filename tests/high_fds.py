"""A process that already holds many descriptors, as a long-lived one does."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager

import pytest


@contextmanager
def descriptors_past_1024() -> Iterator[None]:
    """Every descriptor opened inside is numbered 1024 or higher (POSIX)."""
    resource = pytest.importorskip("resource")
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    held: list[int] = []
    try:
        resource.setrlimit(resource.RLIMIT_NOFILE, (max(soft, min(hard, 2048)), hard))
        held = [os.open(os.devnull, os.O_RDONLY) for _ in range(1024)]
        yield
    finally:
        for fd in held:
            os.close(fd)
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))
