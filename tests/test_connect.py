"""Tests for StationConnection and testerkit.connect().

Storage is the canonical singleton data_dir — every test writes
events to the same shared events daemon. Per-test isolation is by
``session_id`` (the per-process EventStore stamps a unique session
on each ``StationConnection``), not by directory. Tests read back
through the IPC file at ``conn.event_log.path``, which is keyed
by session+pid so tests never see each other's events.

Locks and station/instrument config still use ``tmp_path`` via
the ``TESTERKIT_HOME`` redirect in ``_use_tmp_dirs`` — those don't
spawn daemons.
"""

import json
from collections.abc import Iterator
from contextvars import Context
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit import channels, files
from testerkit.connect import StationConnection
from testerkit.data.channels.models import StreamKey
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import Waveform
from testerkit.instruments.lifecycle import IdentityMismatch
from testerkit.instruments.locks import ResourceInUse
from testerkit.models.station import StationDefinition, StationInstrumentConfig

# Canonical data dir — resolved through the project's
# ``testerkit.yaml`` (at repo root) so storage stays project-local
# (``<repo>/data``) instead of polluting the global
# ``~/.local/share/testerkit/data`` store. ``resolve_data_dir``
# walks CWD ancestors for ``testerkit.yaml`` and returns its
# ``data_dir`` field; here CWD is the repo root because pytest
# is invoked from there.
_CANONICAL_DATA = resolve_data_dir()


def _read_events_from_ipc(path: Path) -> list[dict]:
    """Read all events from an Arrow IPC stream, parsing the json column."""
    reader = ipc.open_stream(pa.OSFile(str(path), "rb"))
    table = reader.read_all()
    events: list[dict] = []
    json_col = table.column("json")
    for j in range(len(table)):
        events.append(json.loads(json_col[j].as_py()))
    return events


def _make_station(**instruments) -> StationDefinition:
    inst_configs = {}
    for role, resource in instruments.items():
        inst_configs[role] = StationInstrumentConfig(
            type="generic",
            resource_name=resource,
            mock=True,
        )
    return StationDefinition(id="test-station", name="Test Station", instruments=inst_configs)


@pytest.fixture(autouse=True)
def _use_tmp_dirs(tmp_path, monkeypatch):
    """autouse — pyright can't see fixture wiring, but pytest does."""
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "testerkit_home"))


# Re-export so pyright sees the autouse fixture as referenced. Pytest
# resolves fixtures by collection-time discovery, not by name binding,
# so this is purely a static-analysis appeasement.
_ = _use_tmp_dirs


class TestStationConnection:
    def test_context_manager(self):
        station = _make_station(dmm="GPIB::16::INSTR")
        with StationConnection(station, data_dir=_CANONICAL_DATA, mock=True) as conn:
            assert conn.session_id is not None
            assert isinstance(conn.session_id, UUID)

    def test_start_stop(self):
        station = _make_station(dmm="GPIB::16::INSTR")
        conn = StationConnection(station, data_dir=_CANONICAL_DATA, mock=True)
        conn.start()
        assert conn.event_log is not None
        conn.stop()
        assert conn.event_log is None

    def test_instrument_connect_release(self):
        station = _make_station(dmm="GPIB::16::INSTR")
        conn = StationConnection(station, data_dir=_CANONICAL_DATA, mock=True)
        conn.start()

        dmm = conn.instrument("dmm")
        assert dmm is not None
        assert "dmm" in conn.instruments

        conn.disconnect("dmm")
        assert "dmm" not in conn.instruments
        conn.stop()

    def test_instrument_not_found(self):
        station = _make_station(dmm="GPIB::16::INSTR")
        conn = StationConnection(station, data_dir=_CANONICAL_DATA, mock=True)
        conn.start()

        with pytest.raises(KeyError, match="psu"):
            conn.instrument("psu")

        conn.stop()

    def test_events_emitted(self):
        station = _make_station(dmm="GPIB::16::INSTR")
        with StationConnection(station, data_dir=_CANONICAL_DATA, mock=True) as conn:
            conn.instrument("dmm")
            conn.disconnect("dmm")
            assert conn.event_log is not None
            log_path = conn.event_log.path

        events = _read_events_from_ipc(log_path)
        event_types = [e["event_type"] for e in events]
        assert "session.started" in event_types
        assert "fixture.instrument_connected" in event_types
        assert "fixture.instrument_disconnected" in event_types
        assert "session.ended" in event_types

    def test_stop_releases_all_instruments(self):
        station = _make_station(dmm="GPIB::16::INSTR", psu="GPIB::17::INSTR")
        conn = StationConnection(station, data_dir=_CANONICAL_DATA, mock=True)
        conn.start()
        conn.instrument("dmm")
        conn.instrument("psu")
        assert len(conn.instruments) == 2
        conn.stop()
        assert len(conn.instruments) == 0

    def test_auto_start_on_instrument(self):
        station = _make_station(dmm="GPIB::16::INSTR")
        conn = StationConnection(station, data_dir=_CANONICAL_DATA, mock=True)
        # Don't call start() explicitly
        dmm = conn.instrument("dmm")
        assert dmm is not None
        assert conn.event_log is not None
        conn.stop()

    def test_context_manager_emits_session_ended_on_error(self):
        station = _make_station()
        log_path = None
        with pytest.raises(ValueError):
            with StationConnection(
                station,
                data_dir=_CANONICAL_DATA,
                mock=True,
            ) as conn:
                assert conn.event_log is not None
                log_path = conn.event_log.path
                raise ValueError("test error")

        assert log_path is not None
        events = _read_events_from_ipc(log_path)
        ended = [e for e in events if e["event_type"] == "session.ended"]
        assert len(ended) == 1


class TestSessionStartedFields:
    def test_pid_field(self):
        import os

        station = _make_station()
        with StationConnection(
            station,
            data_dir=_CANONICAL_DATA,
            mock=True,
        ) as conn:
            assert conn.event_log is not None
            log_path = conn.event_log.path

        events = _read_events_from_ipc(log_path)
        started = events[0]
        assert started["pid"] == os.getpid()

    def test_session_type_interactive(self):
        station = _make_station()
        with StationConnection(
            station,
            data_dir=_CANONICAL_DATA,
            mock=True,
        ) as conn:
            assert conn.event_log is not None
            log_path = conn.event_log.path

        events = _read_events_from_ipc(log_path)
        started = events[0]
        assert started["session_type"] == "interactive"

    def test_interactive_session_stamps_patient_will(self):
        from testerkit.data._process import process_uuid

        station = _make_station()
        with StationConnection(
            station,
            data_dir=_CANONICAL_DATA,
            mock=True,
        ) as conn:
            assert conn.event_log is not None
            log_path = conn.event_log.path

        started = _read_events_from_ipc(log_path)[0]
        # The owner stamps its will; an interactive owner declares a patient
        # lease (>= the interactive floor) so a human pause isn't reaped.
        assert started["process_uuid"] == process_uuid()
        assert started["idle_lease_seconds"] >= 3600.0
        assert started["abandon_reason"] == "abandoned"

    def test_session_started_no_run_id(self):
        station = _make_station()
        with StationConnection(
            station,
            data_dir=_CANONICAL_DATA,
            mock=True,
        ) as conn:
            assert conn.event_log is not None
            log_path = conn.event_log.path

        events = _read_events_from_ipc(log_path)
        started = events[0]
        assert started.get("run_id") is None

    def test_session_ended_no_run_id(self):
        station = _make_station()
        with StationConnection(
            station,
            data_dir=_CANONICAL_DATA,
            mock=True,
        ) as conn:
            assert conn.event_log is not None
            log_path = conn.event_log.path

        events = _read_events_from_ipc(log_path)
        ended = [e for e in events if e["event_type"] == "session.ended"]
        assert ended[0].get("run_id") is None

    def test_interactive_no_run_events(self):
        """Interactive sessions emit session events but no run events."""
        station = _make_station(dmm="GPIB::16::INSTR")
        with StationConnection(
            station,
            data_dir=_CANONICAL_DATA,
            mock=True,
        ) as conn:
            conn.instrument("dmm")
            assert conn.event_log is not None
            log_path = conn.event_log.path

        events = _read_events_from_ipc(log_path)
        event_types = {e["event_type"] for e in events}
        assert "session.started" in event_types
        assert "session.ended" in event_types
        assert "run.started" not in event_types
        assert "run.ended" not in event_types


def _make_station_locking(**instruments) -> StationDefinition:
    """Station with non-mocked instruments for lock-behaviour tests."""
    inst_configs = {}
    for role, resource in instruments.items():
        inst_configs[role] = StationInstrumentConfig(
            type="generic",
            resource_name=resource,
            mock=False,
        )
    return StationDefinition(id="test-station", name="Test Station", instruments=inst_configs)


@pytest.fixture()
def _patch_driver_loading(monkeypatch):
    """Replace load_and_connect + verify_and_wrap to avoid real hardware."""
    monkeypatch.setattr(
        "testerkit.instruments.pool.load_and_connect",
        lambda *a, **kw: object(),
    )
    monkeypatch.setattr(
        "testerkit.instruments.pool.verify_and_wrap",
        lambda driver, *a, **kw: driver,
    )


class TestReservationAPI:
    """Phase 2a: reserve/release_reservation/reservation on StationConnection."""

    def test_instrument_reserve_false_attaches_without_lock(self):
        """instrument(role, reserve=False) attaches but does not hold a lock."""
        station = _make_station(dmm="GPIB::16::INSTR")
        with StationConnection(station, data_dir=_CANONICAL_DATA, mock=True) as conn:
            dmm = conn.instrument("dmm", reserve=False)
            assert dmm is not None
            assert "dmm" in conn.instruments

    def test_instrument_reserve_true_default(self):
        """instrument(role) with default reserve=True attaches and is callable."""
        station = _make_station(dmm="GPIB::16::INSTR")
        with StationConnection(station, data_dir=_CANONICAL_DATA, mock=True) as conn:
            dmm = conn.instrument("dmm")
            assert dmm is not None

    def test_explicit_reserve_and_release_reservation(self):
        """conn.reserve() and conn.release_reservation() are directly callable."""
        station = _make_station(dmm="GPIB::16::INSTR")
        with StationConnection(station, data_dir=_CANONICAL_DATA, mock=True) as conn:
            conn.instrument("dmm", reserve=False)
            conn.reserve("dmm")
            conn.release_reservation("dmm")
            assert "dmm" in conn.instruments

    def test_reservation_context_manager(self):
        """with conn.reservation(role): enters and exits without error."""
        station = _make_station(dmm="GPIB::16::INSTR")
        with StationConnection(station, data_dir=_CANONICAL_DATA, mock=True) as conn:
            conn.instrument("dmm", reserve=False)
            with conn.reservation("dmm"):
                assert "dmm" in conn.instruments
            assert "dmm" in conn.instruments

    def test_reservation_releases_on_exception(self):
        """reservation() releases even when the body raises."""
        station = _make_station(dmm="GPIB::16::INSTR")
        with StationConnection(station, data_dir=_CANONICAL_DATA, mock=True) as conn:
            conn.instrument("dmm", reserve=False)
            with pytest.raises(ValueError):
                with conn.reservation("dmm"):
                    raise ValueError("test")
            assert "dmm" in conn.instruments

    def test_release_frees_reservation_and_disconnects(self):
        """disconnect() disconnects the driver (reservation is freed as part of this)."""
        station = _make_station(dmm="GPIB::16::INSTR")
        with StationConnection(station, data_dir=_CANONICAL_DATA, mock=True) as conn:
            conn.instrument("dmm")
            conn.disconnect("dmm")
            assert "dmm" not in conn.instruments

    def test_release_all_via_stop(self):
        """stop() calls disconnect_all() which frees all instruments and reservations."""
        station = _make_station(dmm="GPIB::16::INSTR", psu="GPIB::17::INSTR")
        conn = StationConnection(station, data_dir=_CANONICAL_DATA, mock=True)
        conn.start()
        conn.instrument("dmm")
        conn.instrument("psu")
        conn.stop()
        assert len(conn.instruments) == 0


class TestReservationLocking:
    """Phase 2a lock-behaviour tests using real file locks (driver loading patched)."""

    def test_instrument_reserves_by_default(self, _patch_driver_loading):
        """instrument(role) with default reserve=True holds a file lock."""
        station = _make_station_locking(dmm="GPIB::16::INSTR")
        with StationConnection(station, data_dir=_CANONICAL_DATA, mock=False) as conn:
            conn.instrument("dmm")
            assert conn._pool is not None
            assert "dmm" in conn._pool._locks

    def test_instrument_reserve_false_holds_no_lock(self, _patch_driver_loading):
        """instrument(role, reserve=False) does not acquire a file lock."""
        station = _make_station_locking(dmm="GPIB::16::INSTR")
        with StationConnection(station, data_dir=_CANONICAL_DATA, mock=False) as conn:
            conn.instrument("dmm", reserve=False)
            assert conn._pool is not None
            assert "dmm" not in conn._pool._locks

    def test_reservation_context_manager_acquires_and_releases_lock(self, _patch_driver_loading):
        """reservation() acquires the lock on enter and releases on exit."""
        station = _make_station_locking(dmm="GPIB::16::INSTR")
        with StationConnection(station, data_dir=_CANONICAL_DATA, mock=False) as conn:
            conn.instrument("dmm", reserve=False)
            assert conn._pool is not None

            with conn.reservation("dmm"):
                assert "dmm" in conn._pool._locks

            assert "dmm" not in conn._pool._locks

    def test_two_connections_contend_on_same_resource(self, _patch_driver_loading):
        """A second connection cannot reserve a resource already held by a first."""
        station = _make_station_locking(dmm="GPIB::16::INSTR")
        conn1 = StationConnection(station, data_dir=_CANONICAL_DATA, mock=False)
        conn2 = StationConnection(station, data_dir=_CANONICAL_DATA, mock=False)
        conn1.start()
        conn2.start()
        try:
            conn1.instrument("dmm")
            with pytest.raises(ResourceInUse):
                conn2.instrument("dmm", timeout=0)
        finally:
            conn1.stop()
            conn2.stop()

    def test_reentrant_reserve_via_context_manager(self, _patch_driver_loading):
        """Nested reservation() calls do not deadlock; outer release restores state."""
        station = _make_station_locking(dmm="GPIB::16::INSTR")
        with StationConnection(station, data_dir=_CANONICAL_DATA, mock=False) as conn:
            conn.instrument("dmm", reserve=False)
            assert conn._pool is not None

            with conn.reservation("dmm"):
                with conn.reservation("dmm"):
                    assert "dmm" in conn._pool._locks

                assert "dmm" in conn._pool._locks

            assert "dmm" not in conn._pool._locks

    def test_station_connection_checks_identity_before_serving(self, monkeypatch):
        """A role that is not the pinned instrument stops the server before it starts."""

        class _Reporting:
            manufacturer = "Acme"
            model = "M1"
            serial = "SN-OTHER"

            def disconnect(self) -> None:
                pass

        monkeypatch.setattr(
            "testerkit.instruments.pool.load_and_connect", lambda *a, **kw: _Reporting()
        )
        monkeypatch.setattr(
            "testerkit.instruments.pool.verify_and_wrap", lambda driver, *a, **kw: driver
        )
        station = StationDefinition(
            id="test-station",
            name="Test Station",
            instruments={
                "dmm": StationInstrumentConfig(
                    type="generic",
                    resource_name="GPIB::17::INSTR",
                    serial_number="SN-0042",
                    mock=False,
                )
            },
        )
        conn = StationConnection(station, data_dir=_CANONICAL_DATA, mock=False)
        try:
            with pytest.raises(IdentityMismatch):
                conn.start_instrument_server({"dmm"})
            assert conn.instrument_server_address is None
        finally:
            conn.stop()


class TestReserveThenConnect:
    """A refused reservation opens no driver, every time (#259, Y294)."""

    @pytest.fixture
    def opened(self, monkeypatch) -> list[str]:
        roles: list[str] = []

        def load(record, **kwargs):
            roles.append(record.role)
            return object()

        monkeypatch.setattr("testerkit.instruments.pool.load_and_connect", load)
        monkeypatch.setattr(
            "testerkit.instruments.pool.verify_and_wrap", lambda driver, *a, **kw: driver
        )
        return roles

    @pytest.fixture
    def two(self) -> Iterator[tuple[StationConnection, StationConnection]]:
        station = StationDefinition(
            id="test-station",
            name="Test Station",
            instruments={"dmm": StationInstrumentConfig(type="dmm", resource_name="GPIB::16")},
        )
        first, second = (
            StationConnection(station, data_dir=_CANONICAL_DATA, mock=False) for _ in range(2)
        )
        yield first, second
        second.stop()
        first.stop()

    def test_refused_every_time_until_the_holder_lets_go(self, opened, two):
        holder, other = two
        holder.instrument("dmm")

        for _ in range(2):
            with pytest.raises(ResourceInUse):
                other.instrument("dmm")
        assert opened == ["dmm"]
        assert other.instruments == {}

        holder.disconnect("dmm")
        other.instrument("dmm")
        assert opened == ["dmm", "dmm"]

    def test_connected_unreserved_takes_it_or_is_refused_and_stays_connected(self, opened, two):
        holder, other = two
        driver = other.instrument("dmm", reserve=False)
        holder.instrument("dmm")

        with pytest.raises(ResourceInUse):
            other.instrument("dmm")
        assert other.instruments == {"dmm": driver}
        assert other.instrument("dmm", reserve=False) is driver

        holder.disconnect("dmm")
        assert other.instrument("dmm") is driver
        with pytest.raises(ResourceInUse):
            holder.instrument("dmm")

    def test_a_plain_call_on_a_held_instrument_reserves_nothing_more(self, opened, two):
        holder, other = two
        holder.instrument("dmm")
        holder.instrument("dmm")

        holder.release_reservation("dmm")

        other.instrument("dmm")


def test_a_file_written_in_a_connect_block_belongs_to_its_session():
    def check():
        with StationConnection(_make_station(), data_dir=_CANONICAL_DATA, mock=True) as conn:
            written = files.write("note", b"x")
            with files.stream("log", format="raw") as sink:
                sink.write(b"x")
            assert str(conn.session_id) in written
            assert str(conn.session_id) in sink.uri
        with pytest.raises(RuntimeError, match="connect(.|\n)*session_id"):
            files.write("note", b"x")

    Context().run(check)  # this suite's own session must not be current


def test_stations_stopped_in_the_order_they_started_leave_no_session_behind():
    def check():
        a = StationConnection(_make_station(), data_dir=_CANONICAL_DATA, mock=True)
        b = StationConnection(_make_station(), data_dir=_CANONICAL_DATA, mock=True)
        a.start()
        b.start()
        a.stop()
        assert str(b.session_id) in files.write("between", b"x")
        b.stop()
        with pytest.raises(RuntimeError, match="No active session_id"):
            files.write("after", b"x")

    Context().run(check)


class TestObserveOnAStation:
    def test_a_waveform_is_saved_as_observe_saves_it_in_a_test(self):
        name = f"scope.{uuid4().hex}"
        start = datetime(2026, 6, 3, 12, 0, tzinfo=UTC)
        wave = Waveform(t0=start, dt=1e-3, Y=[1.0, 2.0], attributes={"probe": "ch1"})
        with StationConnection(_make_station(), data_dir=_CANONICAL_DATA, mock=True) as conn:
            uri = conn.observe(name, wave, unit="V")
            assert uri.startswith("channel://")
            store = conn.channel_store
            assert store is not None
            saved = store.query(name)
            assert saved.column("value")[0].as_py() == [1.0, 2.0]
            assert saved.column("sample_interval")[0].as_py() == 1e-3
            assert saved.column("sampled_at")[0].as_py() == start
            assert store.channel_unit(name) == "V"
            descriptor = store.descriptor(StreamKey(name))
            assert descriptor is not None and descriptor.attributes == {"probe": "ch1"}

    def test_a_unit_that_contradicts_the_waveforms_is_refused(self):
        wave = Waveform(dt=1e-3, Y=[1.0], attributes={"unit": "A"})
        with StationConnection(_make_station(), data_dir=_CANONICAL_DATA, mock=True) as conn:
            with pytest.raises(ValueError, match="pass only one"):
                conn.observe(f"scope.{uuid4().hex}", wave, unit="V")

    def test_sample_interval_with_a_waveform_is_refused_and_says_why(self):
        wave = Waveform(dt=1e-3, Y=[1.0])
        with StationConnection(_make_station(), data_dir=_CANONICAL_DATA, mock=True) as conn:
            with pytest.raises(ValueError, match="carries its own dt, so leave"):
                conn.observe(f"scope.{uuid4().hex}", wave, sample_interval=1e-3)

    @pytest.mark.parametrize("kind", ["bytes", "a file", "an image"])
    def test_a_value_that_is_a_file_is_refused_with_what_saves_it(self, kind):
        if kind == "an image":
            value = pytest.importorskip("PIL.Image").new("RGB", (2, 2))
        else:
            value = b"\x89PNG" if kind == "bytes" else Path(__file__)
        name = f"photo.{uuid4().hex}"
        with StationConnection(_make_station(), data_dir=_CANONICAL_DATA, mock=True) as conn:
            with pytest.raises(ValueError) as refused:
                conn.observe(name, value)
            printed = str(refused.value).split("Save it as a file: ")[1]
            given = {"name": name, "value": value}  # nothing imported: the text brings it
            exec(printed, given)
            exec(f"uri = {printed.split('; ')[1]}", given)
            assert given["uri"].startswith("file://")

    @pytest.mark.parametrize("writer", ["write", "stream"])
    def test_a_waveform_given_to_a_channel_writer_is_sent_to_observe(self, writer):
        name = f"scope.{uuid4().hex}"
        wave = Waveform(dt=1e-3, Y=[1.0, 2.0])
        with StationConnection(_make_station(), data_dir=_CANONICAL_DATA, mock=True) as conn:
            with pytest.raises(ValueError) as refused:
                if writer == "write":
                    channels.write(name, wave)
                else:
                    with channels.stream(name) as sink:
                        sink.write(wave)
            message = str(refused.value)
            assert "from testerkit import observe; observe(name, value)" in message
            assert "files" not in message
            printed = "station.observe(name, value)"
            assert printed in message
            exec(f"uri = {printed}", given := {"station": conn, "name": name, "value": wave})
            assert given["uri"].startswith("channel://")

    @pytest.mark.parametrize(
        "value",
        [[], (), Decimal("1.5"), datetime(2026, 1, 1, tzinfo=UTC), {1, 2}, 1j],
        ids=["list", "tuple", "decimal", "datetime", "set", "complex"],
    )
    def test_another_value_is_refused_without_advice_to_save_a_file(self, value):
        with StationConnection(_make_station(), data_dir=_CANONICAL_DATA, mock=True) as conn:
            with pytest.raises(ValueError, match=r"Use file:// refs for non-numeric data\.$"):
                conn.observe(f"odd.{uuid4().hex}", value)
