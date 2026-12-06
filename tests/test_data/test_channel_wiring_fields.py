"""A stream from a wired port carries instrument_channel + uut_pin (Y169), like a measurement."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

from testerkit.data.channels.store import ChannelStore
from testerkit.data.event_log import EventLog
from testerkit.data.events import ChannelStarted
from testerkit.data.live_channels import descriptor_from_registry
from testerkit.execution._state import push_active_connection, reset_active_connection
from testerkit.instruments.observer import InstrumentEventBuilder
from testerkit.models.test_config import FixtureConnection


class _Log(EventLog):
    def __init__(self) -> None:
        self.emitted: list[Any] = []

    def emit(self, event: Any) -> None:
        self.emitted.append(event)


def _started(log: _Log) -> list[ChannelStarted]:
    return [e for e in log.emitted if isinstance(e, ChannelStarted)]


def test_declare_stamps_the_wired_port_on_descriptor_and_event(tmp_path: Path) -> None:
    log = _Log()
    store = ChannelStore(tmp_path, uuid4(), event_log=log)
    store.open()
    store.declare("dmm.vout", instrument_role="dmm", instrument_channel="1", uut_pin="TP_VOUT")
    store.write("dmm.vout", 3.3)
    store.close()
    (started,) = _started(log)
    assert (started.instrument_channel, started.uut_pin) == ("1", "TP_VOUT")
    assert (
        store._registry["dmm.vout"].instrument_channel,
        store._registry["dmm.vout"].uut_pin,
    ) == (
        "1",
        "TP_VOUT",
    )


def test_declare_records_instrument_resource_name(tmp_path: Path) -> None:
    store = ChannelStore(tmp_path, uuid4(), event_log=_Log())
    store.open()
    store.declare("dmm.v", instrument_role="dmm", instrument_resource_name="GPIB::16")
    store.close()
    assert store._registry["dmm.v"].instrument_resource_name == "GPIB::16"


def test_an_unwired_stream_carries_neither(tmp_path: Path) -> None:
    log = _Log()
    store = ChannelStore(tmp_path, uuid4(), event_log=log)
    store.open()
    store.write("dmm.free", 1.0)
    store.close()
    (started,) = _started(log)
    assert (started.instrument_channel, started.uut_pin) == (None, None)


def test_first_registration_wins(tmp_path: Path) -> None:
    store = ChannelStore(tmp_path, uuid4())
    store.open()
    store.declare("dmm.vout", instrument_channel="1", uut_pin="TP_VOUT")
    store.declare("dmm.vout", instrument_channel="2", uut_pin="TP_VIN")
    store.close()
    descriptor = store._registry["dmm.vout"]
    assert (descriptor.instrument_channel, descriptor.uut_pin) == ("1", "TP_VOUT")


def test_registry_row_carries_the_fields_onto_the_wire_descriptor() -> None:
    row = {
        "channel_id": "dmm.vout",
        "session_id": "s1",
        "value_type": "scalar:float",
        "hostname": "bench",
        "instrument_role": "dmm",
        "instrument_channel": "1",
        "uut_pin": "TP_VOUT",
    }
    wire = descriptor_from_registry(row)
    assert (wire.instrument_channel, wire.uut_pin) == ("1", "TP_VOUT")
    bare = descriptor_from_registry({**row, "instrument_channel": None, "uut_pin": None})
    assert (bare.instrument_channel, bare.uut_pin) == (None, None)


def test_observer_stream_read_under_an_active_connection_is_wired(tmp_path: Path) -> None:
    log = _Log()
    store = ChannelStore(tmp_path, uuid4(), event_log=log)
    store.open()
    builder = InstrumentEventBuilder(
        role="dmm",
        event_log=log,
        session_id=uuid4(),
        channel_store=store,
        resource="FAKE::1::INSTR",
    )
    connection = FixtureConnection(
        name="vout",
        instrument_role="dmm",
        instrument_channel="1",
        uut_pin="TP_VOUT",
    )
    token = push_active_connection(connection)
    try:
        builder.read("dmm.wired", 3.3, "measure_voltage")
    finally:
        reset_active_connection(token)
    builder.read("dmm.loose", 3.3, "measure_voltage")
    store.close()
    started = {e.channel_id: e for e in _started(log)}
    assert (started["dmm.wired"].instrument_channel, started["dmm.wired"].uut_pin) == (
        "1",
        "TP_VOUT",
    )
    assert (started["dmm.loose"].instrument_channel, started["dmm.loose"].uut_pin) == (None, None)


def test_a_connection_of_another_role_does_not_wire_the_stream(tmp_path: Path) -> None:
    log = _Log()
    store = ChannelStore(tmp_path, uuid4(), event_log=log)
    store.open()
    builder = InstrumentEventBuilder(
        role="dmm", event_log=log, session_id=uuid4(), channel_store=store, resource=""
    )
    other = FixtureConnection(
        name="vin", instrument_role="psu", instrument_channel="1", uut_pin="TP_VIN"
    )
    token = push_active_connection(other)
    try:
        builder.read("dmm.stray", 1.0, "measure_voltage")
    finally:
        reset_active_connection(token)
    store.close()
    (started,) = _started(log)
    assert (started.instrument_channel, started.uut_pin) == (None, None)
