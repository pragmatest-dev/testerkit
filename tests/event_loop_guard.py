"""Give the main thread an event loop the test session owns, so none leaks.

pytest-asyncio's first async test finds no current loop in the main thread, creates one
with ``asyncio.get_event_loop()`` and parks it there; nothing closes it. The next
``asyncio.run(...)`` in the main thread (or any code that replaces the current loop) drops
the last reference, and the garbage collector reports ``ResourceWarning: unclosed event
loop`` plus the loop's self-pipe sockets inside whichever unrelated test is running.

Installing a loop here, before any test, makes pytest-asyncio restore *this* loop instead of
creating its own. The session keeps a reference to it and closes it at the end, so replacing
the current loop mid-run drops nothing.
"""

from __future__ import annotations

import asyncio

import pytest

_LOOP_KEY: pytest.StashKey[asyncio.AbstractEventLoop] = pytest.StashKey()


def pytest_configure(config: pytest.Config) -> None:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    config.stash[_LOOP_KEY] = loop


def pytest_unconfigure(config: pytest.Config) -> None:
    loop = config.stash.get(_LOOP_KEY, None)
    if loop is not None and not loop.is_closed():
        loop.close()
