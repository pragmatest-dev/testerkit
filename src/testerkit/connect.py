"""Unified instrument connection API.

``testerkit.connect()`` is the main entry point for non-pytest instrument access.
Scripts, Jupyter notebooks, the NiceGUI operator panel, and background
monitoring all use this to connect to a test station.

Usage::

    import testerkit

    with testerkit.connect("cell-7") as station:
        dmm = station.instrument("dmm")
        v = dmm.measure_voltage()

    # Or explicit lifecycle for UIs:
    station = testerkit.connect("cell-7")
    station.start()
    dmm = station.instrument("dmm")
    station.disconnect("dmm")
    station.stop()
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from testerkit.config_errors import ConfigError
from testerkit.copies import choose_project_station, station_on_copy
from testerkit.data.channels.models import waveform_channel_fields
from testerkit.data.channels.store import ChannelStore
from testerkit.data.event_log import EventLog
from testerkit.data.event_store import EventStore
from testerkit.data.events import InstrumentConnected
from testerkit.data.models import Waveform
from testerkit.env_vars import check_yes_no_variables
from testerkit.execution._state import (
    get_current_run_scope,
    get_current_step,
    refuse_mock_in_run,
)
from testerkit.execution.profiles import (
    execution_mock_instruments,
    load_project_defaults,
    mock_instruments_setting,
)
from testerkit.execution.session_scope import SessionScope, build_session_started, open_session
from testerkit.instruments.loader import check_identical_models_are_pinned
from testerkit.instruments.pool import InstrumentPool
from testerkit.models.data_options import SessionOptions, StreamTuning
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.names_and_units import project_folder
from testerkit.models.project import ProjectConfig
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import is_switch
from testerkit.signals import deregister_cleanup, register_cleanup
from testerkit.store import find_station_config, load_project_file
from testerkit.utils.renamed_keywords import renamed_keywords

# Interactive sessions outlive long human pauses at the bench, so the owner
# declares a patient lease floor — never shorter than this, though a project
# that configured an even longer ``session.idle_lease_seconds`` keeps it.
_INTERACTIVE_IDLE_LEASE_SECONDS = 3600.0


def _current_execution_key() -> tuple[int | None, int | None]:
    step = get_current_step()
    run_scope = get_current_run_scope()
    if step is None or run_scope is None:
        return None, None
    return run_scope._current_step_index, step.retry


class StationConnection:
    """Connection to a test station with instrument access and event logging.

    Owns: station config, EventLog, subscribers, instrument locks, proxying.
    Supports context manager (scripts) and explicit start/stop (UI).
    """

    def __init__(
        self,
        station_config: StationDefinition,
        *,
        data_dir: Path | None = None,
        mock: bool | None = None,
    ) -> None:
        self._config = station_config
        self._station_file: Path | None = None
        self._data_dir = data_dir
        self._asked_mock = mock
        self._mock = bool(mock)  # settled when the session opens (start)
        self._session_id = uuid4()
        self._scope: SessionScope | None = None
        self._event_store: EventStore | None = None
        self._event_log: EventLog | None = None
        self._pool: InstrumentPool | None = None
        self._channel_store: ChannelStore | None = None
        self._instrument_server: Any = None
        self._started = False
        self._mocks_told: set[tuple[UUID, str]] = set()  # (run, role) the run knows of

    def start(self) -> None:
        """Open the session (emit SessionStarted, wire ContextVars) + connect capabilities."""
        if self._started:
            return

        check_yes_no_variables()
        # First: a mock value that the execution doesn't share is refused before anything
        # connects (Y283).
        self._mock = _session_mock_instruments(self._asked_mock)
        check_identical_models_are_pinned(self._config, self._mock)

        # Open the producer session via the shared primitive: it creates the
        # EventStore + EventLog, wires the EventStore ContextVar, and emits
        # SessionStarted. connect always owns its EventStore (reuse_existing=False).
        # Resolve the will from the project's session options (testerkit.yaml
        # ``session:``), then apply the interactive lease floor — the owner-side
        # per-session_type override the design routes through the caller.
        _proj = _find_project_config()
        _base_session = _proj[1].session if _proj else SessionOptions()
        _session_opts = _base_session.model_copy(
            update={
                "idle_lease_seconds": max(
                    _base_session.idle_lease_seconds, _INTERACTIVE_IDLE_LEASE_SECONDS
                )
            }
        )
        started = build_session_started(
            self._config,
            session_id=self._session_id,
            mock_instruments=self._mock,
            session_type="interactive",
            session_options=_session_opts,
        )
        self._scope = open_session(
            started,
            session_id=self._session_id,
            data_dir=self._data_dir,
            reuse_existing=False,
            emit_lifecycle=True,
        )
        self._event_store = self._scope.event_store
        self._event_log = self._scope.event_log

        # ChannelStore is constructed now but opens lazily on first channel write
        # (no daemon spin for a zero-channel session). Pass event_log so it can
        # emit ChannelStarted / ChannelEnded. Channel data options come from the
        # project config (testerkit.yaml channels:), not the station config; absent →
        # ChannelOptions defaults.
        _stream_tuning = _proj[1].stream if _proj else StreamTuning()
        self._channel_store = ChannelStore(
            self._event_store._data_dir,
            self._session_id,
            options=_proj[1].channels if _proj else None,
            serve=True,
            event_log=self._event_log,
            checkpoint_interval_seconds=_stream_tuning.resolve_cadence(
                _session_opts.idle_lease_seconds
            ),
        )

        # Wire the ChannelStore ContextVar (open_session wired the EventStore) so
        # module-level surfaces (``testerkit.channels.stream``, ``testerkit.files.write``)
        # resolve to this session's stores. Token-managed via the scope so a nested
        # connect()/session restores the outer binding on close.
        self._scope.attach_channel_store(self._channel_store)

        self._pool = InstrumentPool(
            session_id=self._session_id,
            event_log=self._event_log,
            channel_store=self._channel_store,
            mock_all=self._mock,
            station_definition=self._config.id,
        )

        # Closes a session the script never stopped, at exit; ``kill`` gets there as Ctrl-C does.
        cleanup_key = str(self._session_id)
        register_cleanup(cleanup_key, self._emergency_stop)

        self._started = True

    @property
    def instrument_server_address(self) -> str | None:
        """Address of the instrument server, if running."""
        if self._instrument_server is not None:
            return self._instrument_server.address_str
        return None

    def start_instrument_server(
        self,
        roles: set[str] | None = None,
    ) -> str:
        """Start an instrument server for shared instruments.

        Connects the specified instruments (or all instruments if no roles
        given) and exposes them via IPC. Workers can use the returned
        address to get remote proxies. Each role is connected and identity-checked first, as
        ``instrument()`` does; a mismatch raises before the server starts.

        Args:
            roles: Instrument roles to serve. If None, serves all instruments.

        Returns:
            Server address as ``host:port`` string.
        """
        if self._instrument_server is not None:
            return self._instrument_server.address_str

        if not self._started:
            self.start()

        assert self._pool is not None

        from testerkit.execution.sites import roles_to_serve
        from testerkit.instruments.server import InstrumentServer

        inst_configs = self._config.instruments or {}
        serve_roles = roles if roles is not None else set(inst_configs.keys())

        if not serve_roles:
            raise ValueError("No instruments to serve")

        # Connect instruments if not already connected
        drivers: dict[str, Any] = {}
        resources: dict[str, str] = {}
        concurrent_roles: set[str] = set()
        mocked_roles: set[str] = set()
        serve_roles = roles_to_serve(serve_roles, inst_configs)
        for role in serve_roles:
            inst = self.instrument(role, reserve=False)
            # Unwrap proxy to get the raw driver for the server
            raw = getattr(inst, "_driver", inst)
            drivers[role] = raw
            cfg = inst_configs.get(role)
            if cfg.is_mocked(self._mock) if cfg else self._mock:
                mocked_roles.add(role)
            if cfg:
                if cfg.resource_name:
                    resources[role] = cfg.resource_name
                if is_switch(role, cfg):
                    concurrent_roles.add(role)

        server = InstrumentServer(
            drivers,
            resources=resources,
            concurrent_roles=concurrent_roles,
            mocked_roles=mocked_roles,
            standing_roles=serve_roles - mocked_roles,
        )
        # The lock files this session holds are never let go: the server takes them over, and
        # when it cannot start the session still has them.
        held = self._pool.own_locks(serve_roles)
        server.start(held)
        try:
            assert server.address is not None
            proxies = self._pool.connect_proxies(serve_roles, server.address)
        except BaseException:
            server.give_back(held)
            raise
        # From here only assignments. Interrupted between them, a role still reserves either
        # through the server or with the lock this session has.
        self._instrument_server = server
        self._pool.hand_over(proxies)
        return server.address_str

    def stop(self, outcome: str = "passed") -> None:
        """Release instruments, then close the session (SessionEnded + store teardown)."""
        if not self._started:
            return

        # Stop instrument server before releasing instruments
        if self._instrument_server is not None:
            self._instrument_server.stop(force=True)
            self._instrument_server = None

        # Release all instruments
        if self._pool:
            self._pool.disconnect_all()

        # End the session via the primitive: close the ChannelStore, emit SessionEnded (the
        # close of the session — connect is the sole producer of its session), then close
        # stores. The ChannelStore closes BEFORE the end: closing emits ``channel.ended``,
        # and an event after the session's end is dropped.
        if self._channel_store:
            self._channel_store.close()
            self._channel_store = None

        if self._scope is not None:
            self._scope.emit_ended()
            # Resets both store ContextVar tokens (restoring any outer session's
            # bindings) + closes the owned EventStore.
            self._scope.close_stores()
            self._scope = None
        self._event_store = None
        self._event_log = None

        deregister_cleanup(str(self._session_id))
        self._started = False

    def instrument(self, role: str, *, reserve: bool = True, timeout: float = 0) -> Any:
        """Reserve an instrument by role, then connect it.

        Args:
            role: Instrument role name from station config.
            reserve: If ``True`` (default), hold the exclusive file lock before the
                driver opens, and on every later call that finds the role connected
                without it. Pass ``reserve=False`` to connect outside the lock and
                negotiate access in the program.
            timeout: Seconds to wait for the lock. ``0`` = fail immediately;
                ``-1`` = wait indefinitely for a live holder. Ignored when
                ``reserve=False``.

        Returns:
            Proxied driver instance.

        Raises:
            ResourceInUse: If ``reserve=True`` and the resource is locked by
                another process and ``timeout`` expires. The driver is not opened;
                an instrument connected earlier stays connected.
            KeyError: If the role is not in the station config.
        """
        if not self._started:
            self.start()

        assert self._pool is not None

        # In a run, the phase's rule on real hardware holds for this connection too.
        declared = (self._config.instruments or {}).get(role)
        if declared is not None and declared.is_mocked(self._mock):
            refuse_mock_in_run(role, self._station_file)

        step_index, step_retry = _current_execution_key()
        if role in self._pool.active:
            # Connected with reserve=False, or released since: a plain call takes it now,
            # or is refused and leaves it connected.
            if reserve and not self._pool.holds_reservation(role):
                self._pool.reserve(
                    role, timeout=timeout, step_index=step_index, step_retry=step_retry
                )
            self._tell_run_of_mock(role)
            return self._pool.active[role]

        inst_configs = self._config.instruments or {}
        if role not in inst_configs:
            raise KeyError(
                f"Instrument role {role!r} not found in station {self._config.id!r}. "
                f"Available: {list(inst_configs)}"
            )

        inst_config = inst_configs[role]
        record = InstrumentRecord(
            role=role,
            resource_name=inst_config.resource_name or "",
            driver=inst_config.driver,
            definition=inst_config.definition,
            serial_number=inst_config.serial_number,
            mocked=inst_config.is_mocked(self._mock),
        )

        if not reserve:
            driver = self._pool.connect(role, record, inst_config)
        else:
            driver = self._pool.acquire(
                role,
                record,
                inst_config,
                timeout,
                step_index=step_index,
                step_retry=step_retry,
            )
        self._tell_run_of_mock(role)
        return driver

    def __getattr__(self, name: str) -> Any:
        if name == "configure":
            raise AttributeError(
                "station.configure was removed: it sent nothing to the instrument. Call the "
                'driver, as in station.instrument("psu").set_current_limit(0.5)'
            )
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")

    def _tell_run_of_mock(self, role: str) -> None:
        """A mock used through this connection during a run is a mock that run used: record it
        in the run, whose own instruments this connection's session is no part of."""
        run_scope = get_current_run_scope()
        assert self._pool is not None
        record = self._pool.records.get(role)
        if run_scope is None or run_scope.event_log is None or record is None or not record.mocked:
            return
        run_id = run_scope.test_run.run_id
        if (run_id, role) in self._mocks_told:
            return
        self._mocks_told.add((run_id, role))
        run_scope.event_log.emit(
            InstrumentConnected(
                # The run's session: the run is not taken for one of this connection's.
                session_id=run_scope.session_id,
                run_id=run_id,
                instrument_role=role,
                # Empty: what the run recorded of the role stays.
                resource_name="",
                protocol="",
                mocked=True,
                connected=True,
            )
        )

    def reserve(self, role: str, *, timeout: float = 0) -> None:
        """Acquire the exclusive file lock for a connected instrument.

        The common interactive path gets the lock implicitly via
        ``instrument(role)`` (default ``reserve=True``). Call this only for
        explicit grain management: e.g., a UI "take control" action, or when
        connecting once and reserving per command.

        Re-entrant for the same holder (``viLock``-style refcount). Each
        ``reserve`` call must be paired with a ``release_reservation``.

        Args:
            role: Instrument role already connected via ``instrument(role, ...)``.
            timeout: Seconds to wait. ``0`` = fail immediately; ``-1`` = wait
                forever for a live holder.

        Raises:
            ResourceInUse: If the resource is held by another process.
        """
        if self._pool:
            step_index, step_retry = _current_execution_key()
            self._pool.reserve(
                role,
                timeout=timeout,
                step_index=step_index,
                step_retry=step_retry,
            )

    def release_reservation(self, role: str) -> None:
        """Release one refcount of the file lock, leaving the driver connected.

        Pair with ``reserve``. The driver remains in ``instruments`` after
        this call; only the exclusive lock is freed. Use ``disconnect(role)`` to
        both free all lock refcounts and disconnect the driver.
        """
        if self._pool:
            step_index, step_retry = _current_execution_key()
            self._pool.release_reservation(
                role,
                step_index=step_index,
                step_retry=step_retry,
            )

    @contextmanager
    def reservation(self, role: str, *, timeout: float = 0) -> Iterator[None]:
        """Context manager: reserve on entry, release on exit (leak-proof).

        Matches PyVISA's ``lock_context()``. Use for RAII-style grain control
        when the session manages explicit reservation boundaries.

        The instrument must already be connected before entering the block.
        The reservation is released even if an exception is raised.

        Args:
            role: Instrument role already connected via
                ``instrument(role, reserve=False)`` or the pytest fixture.
            timeout: Seconds to wait on entry.

        Raises:
            ResourceInUse: On entry, if the resource is held by another process.
        """
        self.reserve(role, timeout=timeout)
        try:
            yield
        finally:
            self.release_reservation(role)

    def disconnect(self, role: str) -> None:
        """Disconnect and unlock a single instrument.

        Emits InstrumentDisconnected, disconnects driver, releases lock.
        """
        if self._pool:
            self._pool.disconnect(role)

    @renamed_keywords({"role": "instrument_role"})
    def events(
        self,
        *,
        event_type: str | None = None,
        instrument_role: str | None = None,
    ) -> list[dict]:
        """Read events from this session's log.

        Args:
            event_type: Filter by event_type (e.g. "channel.started").
            instrument_role: Only the events of the instrument with this role.

        Returns:
            List of event dicts, oldest first.
        """
        if self._event_store is None:
            return []
        return self._event_store.events(
            session_id=self._session_id,
            event_type=event_type,
            instrument_role=instrument_role,
        )

    @renamed_keywords({"role": "instrument_role"})
    def on_event(
        self,
        callback: Callable[[dict], None],
        *,
        event_type: str | None = None,
        instrument_role: str | None = None,
        since: datetime | None = None,
    ) -> Callable[[], None]:
        """Subscribe to events from this session.

        Replays matching events, then pushes new ones as they arrive.
        Returns an unsubscribe callable.
        """
        if self._event_store is None:
            raise RuntimeError("Station not started")
        return self._event_store.on_event(
            callback,
            event_type=event_type,
            instrument_role=instrument_role,
            session_id=self._session_id,
            since=since,
        )

    @renamed_keywords({"sample_interval": "sample_interval_seconds"})
    def observe(
        self,
        key: str,
        value: object,
        *,
        unit: str | None = None,
        sample_interval_seconds: float | None = None,
    ) -> str:
        """Write an output to the ChannelStore.

        Interactive equivalent of ``context.observe(key, value)`` in pytest.

        Args:
            key: Channel name (e.g. "scope.ch1_waveform", "temp_reading").
            value: Scalar, numeric array or ``Waveform``. A waveform is saved with its
                sample interval, start time, unit and attributes.
            unit: Optional unit string.
            sample_interval_seconds: For array data, seconds between samples.

        Returns:
            ``channel://`` URI pointing to the stored data.

        Raises:
            RuntimeError: If station not started or ChannelStore unavailable.
        """
        if not self._started:
            self.start()
        if self._channel_store is None:
            raise RuntimeError("ChannelStore not available")
        if isinstance(value, Waveform):
            if sample_interval_seconds is not None:
                raise ValueError(
                    f"observe({key!r}): the Waveform carries its own dt, "
                    "so leave sample_interval_seconds out."
                )
            fields = waveform_channel_fields(value, observe_key=key, unit=unit)
            return self._channel_store.write(key, **fields)
        return self._channel_store.write(
            key,
            value,
            unit=unit,
            sample_interval_seconds=sample_interval_seconds,
        )

    @property
    def instruments(self) -> dict[str, Any]:
        """Currently connected instruments by role."""
        if self._pool:
            return dict(self._pool.active)
        return {}

    @property
    def event_log(self) -> EventLog | None:
        return self._event_log

    @property
    def session_id(self) -> UUID:
        return self._session_id

    @property
    def config(self) -> StationDefinition:
        return self._config

    @property
    def event_store(self) -> EventStore | None:
        return self._event_store

    @property
    def channel_store(self) -> ChannelStore | None:
        return self._channel_store

    def _emergency_stop(self) -> None:
        """Best-effort cleanup at exit.

        ``stop()`` runs the full cleanup chain (instruments to safe
        state, channel/event store close, parquet finalize) — the
        TestStand definition of TERMINATED. We only fall back to
        ABORTED if ``stop()`` itself blows up partway, signaling the
        rig is in an unknown state.
        """
        try:
            self.stop(outcome="terminated")
        except Exception:
            try:
                self.stop(outcome="aborted")
            except Exception:
                pass

    def __enter__(self) -> StationConnection:
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> None:
        # Operator-initiated stops (Ctrl-C, ``kill <pid>``, pytest's
        # KeyboardInterrupt → SystemExit) reach the context manager
        # via this exit path, which means we ARE running cleanup
        # (``stop()`` below). That's TestStand-Terminated, not
        # Errored, and not Aborted.
        if exc_type is None:
            outcome = "passed"
        elif issubclass(exc_type, KeyboardInterrupt | SystemExit):
            outcome = "terminated"
        else:
            outcome = "errored"
        self.stop(outcome=outcome)


def _find_project_config() -> tuple[Path, ProjectConfig] | None:
    """The project's testerkit.yaml. Returns (project_root, ProjectConfig) or None.

    Reads ``testerkit.yaml`` alone (never the ``profiles/`` folder), as the data folder does: a
    broken profile, station or part elsewhere in the project changes none of its settings.

    Raises:
        ConfigError: the ``testerkit.yaml`` found does not load (nothing is guessed from it).
    """
    root = project_folder()
    return (root, load_project_file(root)) if root is not None else None


def _session_mock_instruments(asked: bool | None) -> bool:
    """The ``mock_instruments`` value of a session that ``connect()`` opens.

    Inside an execution it is the execution's value, and asking for another is refused.
    Outside one it is *asked*, else the settings, read here once (Y283).

    Raises:
        ConfigError: *asked* differs from the execution's value.
    """
    run_value = execution_mock_instruments()
    if run_value is not None:
        if asked is not None and asked != run_value:
            raise ConfigError(
                field="connect(mock=...)",
                problem=f"mock={asked} differs from this run's mock_instruments, {run_value}",
                fix="leave `mock` out: a connection in a run uses the run's value",
            )
        return run_value
    if asked is not None:
        return asked
    found = _find_project_config()
    project = found[1] if found else load_project_defaults()
    test_profile = os.environ.get("TESTERKIT_TEST_PROFILE") or None
    if found and (test_profile or project.default_profile):
        project = load_project_defaults(found[0])  # with profiles/
    return mock_instruments_setting(test_profile, project)


def connect(
    station: str | None = None,
    *,
    data_dir: Path | None = None,
    mock: bool | None = None,
) -> StationConnection:
    """Connect to a test station. The main entry point for non-pytest usage.

    The station and the addresses are those a run on this computer uses: a station asset
    with this computer's ``hostname`` replaces the addresses of the station file.

    Args:
        station: Station ID. If None, the station a run without ``--station-definition`` chooses.
        data_dir: Where to write events. Falls back to testerkit.yaml → TESTERKIT_HOME.
        mock: ``True`` uses mocks, ``False`` the real instruments. Left out: in a run, what
            the run uses; else what ``testerkit.yaml``, its profile and
            ``TESTERKIT_MOCK_INSTRUMENTS`` say. A role with ``mock: true`` is always a mock.
            In a run, a value that differs from the run's raises ``ConfigError`` when the
            connection starts.

    Returns:
        A ``StationConnection`` (usable as context manager or via start/stop).

    Raises:
        FileNotFoundError: If the project has no station *station*.
        ConfigError: If no station can be chosen, or the station asset leaves out an address.
    """
    if station is not None:
        find_station_config(station)  # an unknown name raises FileNotFoundError
    choice = choose_project_station(station)
    config = station_on_copy(choice.path, choice.copy.asset)
    connection = StationConnection(config, data_dir=data_dir, mock=mock)
    connection._station_file = choice.path
    return connection
