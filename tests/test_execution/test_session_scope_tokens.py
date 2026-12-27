"""Token-discipline regression for the cross-session ContextVar clobber.

A nested session's close must RESTORE the outer session's store binding, not null
it. Before token discipline, ``set_event_store(None)`` / ``set_channel_store(None)``
on a nested close wiped the *outer* binding to ``None`` — producing order-dependent
"no active session" failures (a ``connect()`` inside the pytest session clobbered the
pytest session's binding for every test after it).
"""

from __future__ import annotations

import contextvars
from unittest.mock import Mock
from uuid import uuid4

import pytest

from testerkit.execution._state import (
    get_channel_store,
    get_event_store,
    push_channel_store,
    push_event_store,
    reset_channel_store,
    reset_event_store,
)
from testerkit.execution.session_scope import SessionScope
from testerkit.pytest_plugin.helpers import SESSION_SCOPE_KEY
from testerkit.pytest_plugin.hooks import _close_session_after_failed_start


def test_nested_push_reset_restores_outer_event_store():
    base = get_event_store()  # whatever the ambient pytest session holds
    outer = object()
    outer_tok = push_event_store(outer)
    try:
        assert get_event_store() is outer
        inner = object()
        inner_tok = push_event_store(inner)
        assert get_event_store() is inner
        reset_event_store(inner_tok)
        # The fix: the inner close RESTORES the outer binding, not None.
        assert get_event_store() is outer
    finally:
        reset_event_store(outer_tok)
    assert get_event_store() is base  # fully restored to the pre-test baseline


def test_nested_push_reset_restores_outer_channel_store():
    base = get_channel_store()
    outer = object()
    outer_tok = push_channel_store(outer)
    try:
        assert get_channel_store() is outer
        inner = object()
        inner_tok = push_channel_store(inner)
        assert get_channel_store() is inner
        reset_channel_store(inner_tok)
        assert get_channel_store() is outer
    finally:
        reset_channel_store(outer_tok)
    assert get_channel_store() is base


def test_a_scope_opened_in_another_context_still_closes_its_stores() -> None:
    """A web page's server starts and stops a station in different contexts."""
    log, store = Mock(), Mock()
    scope = SessionScope(uuid4(), store, log, owns_event_store=True, emit_lifecycle=True)

    def opened_elsewhere() -> None:
        scope._event_store_token = push_event_store(store)
        scope.attach_channel_store(Mock())

    contextvars.copy_context().run(opened_elsewhere)
    here = get_event_store(), get_channel_store()
    scope.close_stores()
    log.close.assert_called_once()
    store.close.assert_called_once()
    assert (get_event_store(), get_channel_store()) == here


def test_a_failed_start_closes_the_sessions_own_channel_store() -> None:
    """Not the newest one bound, which a ``connect()`` may have added since."""

    def check() -> None:
        own, later = Mock(), Mock()
        scope = SessionScope(uuid4(), Mock(), Mock(), owns_event_store=False, emit_lifecycle=False)
        scope.attach_channel_store(own)
        push_channel_store(later)
        session = Mock(stash=pytest.Stash())
        session.stash[SESSION_SCOPE_KEY] = scope

        _close_session_after_failed_start(session)

        own.close.assert_called_once()
        later.close.assert_not_called()

    contextvars.copy_context().run(check)
