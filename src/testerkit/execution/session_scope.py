"""Process-local producer-session primitive.

A *session* is a correlation root on the event spine (OpenTelemetry-trace-shaped):
a client-minted ``session_id`` bracketed by ``SessionStarted`` / ``SessionEnded``.
It holds no scarce resource. Opening one ensures an :class:`EventStore` +
:class:`EventLog` and wires the session-level ``EventStore`` ContextVar; the
returned :class:`SessionScope` brackets the lifecycle.

**Context-local, N-per-process.** A process may hold many concurrent sessions —
e.g. a multiplexing server (``testerkit serve``) with one session per client context.
This is NOT a process singleton: :func:`open_session` returns a per-call scope and
the ContextVar isolates them.

**The opener's explicit close is the close** of a session (sole producer, or an
orchestrator post-join). The reaper only cleans up after processes that died without
it: every process that opens or attaches holds a member lock until it dies
(:mod:`testerkit.data._session_members`).

This is the shared core that ``connect()``, the pytest plugin, and the site runner
build on; the public ``Session`` rename lands in a later phase.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

from testerkit.data._session_members import join_session, leave_session
from testerkit.data.data_dir import get_or_create_machine_id
from testerkit.execution._state import (
    get_event_store,
    push_channel_store,
    push_event_store,
    reset_channel_store,
    reset_event_store,
)
from testerkit.models.data_options import SessionOptions

if TYPE_CHECKING:
    from testerkit.data.event_log import EventLog
    from testerkit.data.event_store import EventStore
    from testerkit.data.events import SessionStarted
    from testerkit.models.station import StationDefinition


@dataclass
class SessionScope:
    """Handle to an open producer session: its id, stores, and lifecycle brackets.

    Brackets are split into :meth:`emit_ended` (the lifecycle event) and
    :meth:`close_stores` (store teardown) so callers control ordering relative to
    their own capability teardown (e.g. closing a ChannelStore so its subscribers
    see the final flush before the event log shuts down).
    """

    session_id: UUID
    event_store: EventStore
    event_log: EventLog
    owns_event_store: bool
    emit_lifecycle: bool
    # The session's machine identity — the SOURCE OF TRUTH capture point (a
    # session can exist with no run, so this must not depend on a run ever
    # opening). Sourced from the emitted ``SessionStarted.machine_id`` when one
    # was built (the ``started`` argument to :func:`open_session`), else read
    # directly through :func:`get_or_create_machine_id` (the attach-only /
    # ``emit_lifecycle=False`` case, e.g. a multi-site worker). Callers that
    # construct a run (RunScope) or a session-scoped ChannelStore inherit this
    # value rather than re-deriving it independently.
    machine_id: str = ""
    # ContextVar tokens (not the store objects) — token discipline so a nested
    # session's close restores the outer binding instead of clobbering it to None.
    _event_store_token: Any = None
    _channel_store_token: Any = None
    _ended: bool = False

    def attach_channel_store(self, store: Any) -> None:
        """Wire this session's ChannelStore into the ContextVar, token-managed.

        The store object's lifecycle (close) stays with the caller; the scope owns
        only the ContextVar token, so :meth:`close_stores` restores the outer
        session's binding rather than nulling it.
        """
        self._channel_store_token = push_channel_store(store)

    def emit_ended(self) -> None:
        """Emit ``SessionEnded``: the close of the session.

        No-op for attach-only scopes (``emit_lifecycle=False`` — e.g. a multi-site
        worker attached to the orchestrator's session), which do not end it.
        """
        from testerkit.data.events import SessionEnded

        if self.emit_lifecycle and self.event_log is not None:
            self.event_log.emit(SessionEnded(session_id=self.session_id))
            self._ended = True

    def _leave_if_ended(self) -> None:
        """Drop the member lock once the end is flushed. Without an end, it is held until
        this process dies."""
        if self._ended:
            self.event_store.flush()
            leave_session(self.event_store.events_dir, self.session_id)

    def close_for_exit(self) -> None:
        """Close the event log and the EventStore this scope owns, for a process about to exit:
        the same as :meth:`close_stores` without resetting the ContextVars, so any thread may
        call it."""
        if self.event_log is not None:
            self._leave_if_ended()
            self.event_log.close()
        if self.owns_event_store and self.event_store is not None:
            self.event_store.close()

    def close_stores(self) -> None:
        """Close the event log and, if this scope created it, the EventStore.

        Resets the ContextVar tokens (restoring the outer session's bindings) rather
        than nulling them, so an attached/reused store isn't torn out from under
        another scope. The ChannelStore *object* is closed by the caller before this
        (so its subscribers flush ahead of the event log); here we only release its
        ContextVar token.
        """
        if self.event_log is not None:
            self._leave_if_ended()
            self.event_log.close()
        if self.owns_event_store and self.event_store is not None:
            self.event_store.close()
        # A web page's server starts and stops a station in different contexts, and a token
        # resets only where it was set. Nothing to restore then: that context's binding is its own.
        if self._channel_store_token is not None:
            with contextlib.suppress(ValueError):
                reset_channel_store(self._channel_store_token)
            self._channel_store_token = None
        if self._event_store_token is not None:
            with contextlib.suppress(ValueError):
                reset_event_store(self._event_store_token)
            self._event_store_token = None


def build_session_started(
    config: StationDefinition | None,
    *,
    session_id: UUID,
    session_type: str = "test_run",
    operator_id: str | None = None,
    station_definition: str | None = None,
    session_options: SessionOptions | None = None,
) -> SessionStarted:
    """Build SessionStarted from a resolved StationDefinition (runner-neutral).

    The single station->session-event mapping shared by every producer
    (connect, pytest, future producer-UIs). Degrades gracefully when no
    station config loaded: falls back to the explicit ``station_definition`` (which
    may itself be None for a bare bringup run). This is the growth point for
    richer auto-captured station context at session creation (task #35).

    ``session_options`` is the owner's resolved will (per-``session_type``
    caller override of the ``ProjectConfig`` default); its fields are stamped
    onto the event so the reaper reads them off the spine. Defaults to the
    platform ``SessionOptions`` when the caller passes none.
    """
    from testerkit.data.events import SessionStarted

    opts = session_options or SessionOptions()
    return SessionStarted.from_station(
        session_id=session_id,
        station_definition=config.id if config is not None else station_definition,
        station_name=config.name if config is not None else None,
        station_location=config.location if config is not None else None,
        operator_id=operator_id,
        session_type=session_type,
        idle_lease_seconds=opts.idle_lease_seconds,
        abandon_grace_seconds=opts.abandon_grace_seconds,
        abandon_reason=opts.abandon_reason,
    )


def open_session(
    started: SessionStarted | None,
    *,
    session_id: UUID,
    data_dir: Path | None = None,
    reuse_existing: bool = False,
    emit_lifecycle: bool = True,
) -> SessionScope:
    """Open (or attach to) a producer session.

    Ensures an :class:`EventStore` + :class:`EventLog` for ``session_id``, wires the
    session-level ContextVar, and (when ``emit_lifecycle``) emits ``started``.

    Args:
        started: The pre-built ``SessionStarted`` to emit (carries station identity
            + the will). Caller-built so each entry point supplies its own fields.
            Ignored when ``emit_lifecycle`` is False.
        session_id: The session's correlation id (client-minted, or injected for a
            multi-site worker attaching to the orchestrator's session).
        data_dir: Where a freshly-created EventStore writes. Ignored when reusing.
        reuse_existing: Reuse an EventStore already in the ContextVar if present
            (the pytest setup path); otherwise always create a fresh one (connect).
            Ownership — and thus who closes it — follows from whether we created it.
        emit_lifecycle: Emit ``SessionStarted``/``SessionEnded``. False for a
            multi-site worker that attaches to the orchestrator's injected session,
            or an xdist worker of a launched run (its controller owns the session).

    Returns:
        A :class:`SessionScope` handle. Caller brackets the end with
        :meth:`SessionScope.emit_ended` + :meth:`SessionScope.close_stores`.
    """
    from testerkit.data.event_store import EventStore

    event_store = get_event_store() if reuse_existing else None
    owns_event_store = event_store is None
    event_store_token = None
    if owns_event_store:
        event_store = EventStore(_data_dir=data_dir)
        # Token discipline: a nested connect()/session restores the outer
        # EventStore on close instead of clobbering the ContextVar to None.
        event_store_token = push_event_store(event_store)
    event_log = event_store.get_event_log(session_id)
    # Before the start is emitted: an open session always has its member on record.
    join_session(event_store.events_dir, session_id)
    if emit_lifecycle and started is not None:
        event_log.emit(started)
    # Inherit the session's machine identity from the emitted SessionStarted
    # when there is one; otherwise (an attach-only scope with no ``started``,
    # e.g. a multi-site worker attaching to the orchestrator's session) read
    # the same chokepoint directly — same accessor, same on-disk value either
    # way, so there is no divergence between the two paths.
    machine_id = started.machine_id if started is not None else None
    if not machine_id:
        machine_id = get_or_create_machine_id()
    return SessionScope(
        session_id=session_id,
        event_store=event_store,
        event_log=event_log,
        owns_event_store=owns_event_store,
        emit_lifecycle=emit_lifecycle,
        machine_id=machine_id,
        _event_store_token=event_store_token,
    )
