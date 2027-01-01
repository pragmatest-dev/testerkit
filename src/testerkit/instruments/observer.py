"""Observer contract and InstrumentEventBuilder for instrument proxies.

The proxy delegates all interpretation to a ``DriverObserver`` subclass.
Each driver library gets its own observer that understands the library's
API conventions (descriptors, prefixes, SCPI, etc.).

``InstrumentEventBuilder`` encapsulates event construction, channel store writes,
and session plumbing so observers just call ``emit.read("voltage", 3.3)``.
"""

from __future__ import annotations

import re
import reprlib
from typing import Any, TypedDict
from uuid import UUID

from testerkit.config_errors import show_warning
from testerkit.data.channels.models import StreamKey, stream_key, waveform_channel_fields
from testerkit.data.event_log import EventLog
from testerkit.data.events import ChannelStarted, InstrumentConfigured, InstrumentSet
from testerkit.data.files import get_filestore
from testerkit.data.models import Waveform
from testerkit.data.ref import classify_value, make_channel_uri, parse_channel_uri
from testerkit.execution._state import get_active_connection, get_current_context


class _Wiring(TypedDict):
    """The signal-path fields a wired stream carries (Y169)."""

    instrument_channel: str | None
    uut_pin: str | None


LIFECYCLE_METHODS = frozenset(
    {
        "connect",
        "disconnect",
        "close",
        "shutdown",
        "reset",
        "__enter__",
        "__exit__",
        "__init__",
        "__del__",
        "__repr__",
        "__str__",
        "__hash__",
        "__eq__",
        "set_mock_value",
    }
)
"""Methods the observer should never emit events for."""


class InstrumentEventBuilder:
    """Passed to observers. Handles event log, channel store, session IDs."""

    def __init__(
        self,
        event_log: EventLog,
        session_id: UUID,
        role: str,
        run_id: UUID | None = None,
        resource_name: str = "",
        channel_store: Any | None = None,
    ) -> None:
        self._event_log = event_log
        self._session_id = session_id
        self._role = role
        self._run_id = run_id
        self._resource_name = resource_name
        self._channel_store = channel_store
        # Per-stream "started" tracking lives on :class:`ChannelStore` when one
        # is wired (item 4b consolidation) — the store emits ``ChannelStarted``
        # exactly once per stream (channel name plus wiring) in a session,
        # regardless of writer path. When no store is wired (bringup tier: driver
        # used outside a station / session), this set is the fallback tracker so
        # the event still fires, once per stream, for observability of the bare
        # interaction.
        self._fallback_started_streams: set[StreamKey] = set()
        # (channel, reason) pairs already warned about: one warning, not one per sample.
        self._store_failures: set[tuple[str, str]] = set()

    def _warn_not_stored(self, channel_id: str, value: Any, exc: Exception) -> None:
        """Say that a value was not stored, without letting anything reach the test."""
        # Digits stripped: a reason that quotes the value is still one reason.
        reason = (channel_id, re.sub(r"\d+", "", f"{type(exc).__name__}: {exc}"))
        if reason in self._store_failures:
            return
        self._store_failures.add(reason)
        message = (
            f"Channel '{channel_id}': value {reprlib.repr(value)} was not stored "
            f"({type(exc).__name__}: {exc}). Further failures of this kind are not reported."
        )
        show_warning(message, stacklevel=3)

    def _store_value(self, channel_id: str, value: Any, driver_method: str) -> Any:
        """Route a value to the right store; return URI or the raw value.

        - Blobs (PIL image, raw bytes, Path, Pydantic model, anything
          ``classify_value`` flags as ``"blob"``) route through
          :func:`FileStore.write` (build item 3b). The returned
          ``file://`` URI is written into ChannelStore as the channel's
          sample value — a ``str`` channel (relies on C2's typed
          leaf-types, build item 14) so the live channel timeline
          carries the claim-check. URI returned to the caller for
          stamping as an output.
        - A ``Waveform`` goes to ChannelStore as its samples, with its spacing,
          start time and unit, the same as ``observe`` stores it.
        - Channel-shaped numerics (scalar / list / numpy array / dict)
          go straight to ChannelStore as before; its ``write`` returns
          a ``channel://`` URI for downstream stamping.
        - When no ChannelStore is wired (driver outside a session), the
          raw value is returned unchanged — blobs are still dropped in
          that path because there's no session to scope a FileStore put
          to. This matches pre-3b behavior for the no-session case.

        ``ChannelStarted`` lifecycle event (Position 2) is emitted by
        :class:`ChannelStore.write` on its first per-stream (channel name
        plus wiring) write in a session — not here. ``instrument_role`` /
        ``resource_name`` / ``run_id`` are passed through so ChannelStore can populate the event.
        """
        if self._channel_store is None or value is None:
            return value

        stored = value
        try:
            wiring = self._wiring()
            blob = False
            if isinstance(value, Waveform):
                fields = waveform_channel_fields(value)
            else:
                blob = classify_value(value) == "blob"
                if blob:
                    stored = get_filestore().write(
                        channel_id, value, session_id=str(self._session_id)
                    )
                fields = {"value": stored}
            uri = self._channel_store.write(
                channel_id,
                driver_method=driver_method,
                instrument_role=self._role,
                instrument_resource_name=self._resource_name,
                run_id=self._run_id,
                **fields,
                **wiring,
            )
            return stored if blob else uri
        except Exception as exc:  # noqa: BLE001 — storing must never fail the driver call
            self._warn_not_stored(channel_id, value, exc)
        return stored

    def _wiring(self) -> _Wiring:
        """The signal path of the active fixture connection, when it is this instrument's.

        A stream read while a connection of this role is active (a ``connections``
        iteration) carries that connection's instrument
        channel and UUT pin, like a measurement does (Y169). Otherwise both are None.
        """
        connection = get_active_connection()
        if connection is None or connection.instrument_role != self._role:
            return {"instrument_channel": None, "uut_pin": None}
        return {
            "instrument_channel": connection.instrument_channel,
            "uut_pin": connection.uut_pin,
        }

    def read(self, channel: str, value: Any, method: str = "") -> None:
        """Record an instrument read.

        Under Position 2 (lifecycle-only channel events): the per-sample
        ``InstrumentRead`` event is retired. This method:

        1. Writes the value to ChannelStore (sample data lives there).
           ``ChannelStore.write`` emits ``ChannelStarted`` on the first
           per-stream (channel name plus wiring) write in a session; subsequent writes are silent
           on the event timeline. Subscribers wanting per-sample access
           subscribe to ChannelStore via Flight ``do_get``.
        2. Stamps the active harness Context's output ``<channel>`` with
           the channel URI on first write per (vector, channel). This
           lets ``verify`` measurement rows reference the channel via
           a denormalized column. A second write is idempotent, except one at
           a different UUT pin, which widens the link to the whole name.

        Bringup-tier fallback: when no ChannelStore is wired (driver
        used outside a station / session), this method emits
        ``ChannelStarted`` directly so the observability surface stays
        coherent for ad-hoc / interactive driver use.
        """
        stored_value = self._store_value(channel, value, method)

        # Bringup-tier fallback: no ChannelStore to own emission.
        wiring = self._wiring()
        fallback_key = stream_key(
            channel, self._role, wiring["instrument_channel"], wiring["uut_pin"]
        )
        if self._channel_store is None and fallback_key not in self._fallback_started_streams:
            self._fallback_started_streams.add(fallback_key)
            self._event_log.emit(
                ChannelStarted(
                    session_id=self._session_id,
                    run_id=self._run_id,
                    channel_id=channel,
                    instrument_role=self._role,
                    driver_method=method or None,
                    instrument_resource_name=self._resource_name,
                    **wiring,
                )
            )

        # Stamp active vector's output <channel> on first write per
        # (vector, channel).
        ctx = get_current_context()
        if ctx is not None and isinstance(stored_value, str):
            # Only stamp when we have a URI (channel store wrote and
            # returned channel://...). For inline scalars, the row's
            # measurement.value carries the data; no output needed.
            existing = ctx._observations.get(channel)
            if existing is None:
                ctx._observations[channel] = stored_value
            elif (
                isinstance(existing, str)
                and existing.startswith("channel://")
                and stored_value.startswith("channel://")
                and parse_channel_uri(existing).wiring != parse_channel_uri(stored_value).wiring
            ):
                # The row read the stream at more than one pin: link the name with
                # no pin and no sample, so it opens every wiring of this site only.
                first = parse_channel_uri(existing)
                ctx._observations[channel] = make_channel_uri(
                    first.channel_id,
                    first.session_id,
                    site_index=(
                        first.wiring.site_index
                        if isinstance(first.wiring.site_index, int)
                        else None
                    ),
                    writer_key=first.writer_key,
                )

    def set(self, channel: str, value: Any, attr: str = "") -> None:
        """Emit an InstrumentSet event."""
        event_value = self._store_value(channel, value, attr)
        self._event_log.emit(
            InstrumentSet(
                session_id=self._session_id,
                run_id=self._run_id,
                instrument_role=self._role,
                channel_id=channel,
                attribute=attr,
                value=event_value,
                resource_name=self._resource_name,
            )
        )

    def configure(self, method: str, parameters: dict[str, Any]) -> None:
        """Emit an InstrumentConfigured event."""
        self._event_log.emit(
            InstrumentConfigured(
                session_id=self._session_id,
                run_id=self._run_id,
                instrument_role=self._role,
                method=method,
                parameters=parameters,
                resource_name=self._resource_name,
            )
        )


class DriverObserver:
    """Observes driver interactions and emits events.

    The proxy calls these hooks on every interaction. The observer
    interprets what happened and emits appropriate events. Each driver
    library gets its own observer subclass.

    Subclasses set ``driver_libraries`` to auto-register::

        class MyObserver(DriverObserver):
            driver_libraries = ["mylib"]
    """

    driver_libraries: list[str] = []
    """Driver library names this observer handles. Set to auto-register."""

    _silent_methods: frozenset[str] = frozenset()
    """Per-subclass methods to skip (in addition to LIFECYCLE_METHODS)."""

    _registry: dict[str, type[DriverObserver]] = {}
    """Maps driver library name → observer class. Populated by __init_subclass__."""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        for name in cls.driver_libraries:
            DriverObserver._registry[name] = cls

    def __init__(
        self,
        driver_class: type,
        role: str,
        emit: InstrumentEventBuilder,
        driver_instance: Any = None,
    ) -> None:
        """Inspect driver_class once, build lookup tables."""
        self.role = role
        self.emit = emit

    def _should_skip(self, name: str) -> bool:
        """True for private, lifecycle, or observer-specific silent methods."""
        return name.startswith("_") or name in LIFECYCLE_METHODS or name in self._silent_methods

    def on_getattr(self, name: str, value: Any) -> Any:
        """Called on every non-callable attribute access.

        Default: return value unchanged (passthrough).
        """
        return value

    def on_setattr(self, name: str, value: Any) -> None:
        """Called on every attribute set.

        Default: no-op.
        """

    def on_call(
        self,
        name: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        result: Any,
    ) -> None:
        """Called after every method call with the result.

        Default: no-op.
        """
