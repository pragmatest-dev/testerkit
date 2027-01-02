"""A stream from a wired port carries instrument_channel + uut_pin (Y169), like a measurement."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit import channels
from testerkit.data.backends.parquet import load_ref
from testerkit.data.channels.models import SEGMENT_STEM_RE, StreamKey, WiringFilter, wiring_tag
from testerkit.data.channels.store import ChannelStore
from testerkit.data.event_log import EventLog
from testerkit.data.events import ChannelCheckpointed, ChannelEnded, ChannelStarted
from testerkit.data.live_channels import descriptor_from_registry
from testerkit.data.ref import make_channel_uri, parse_channel_uri
from testerkit.execution._state import push_active_connection, reset_active_connection
from testerkit.instruments.observer import InstrumentEventBuilder
from testerkit.models.test_config import FixtureConnection


class _Log(EventLog):
    def __init__(self) -> None:
        self.emitted: list[Any] = []
        self._writer_key = str(uuid4())

    def emit(self, event: Any) -> None:
        self.emitted.append(event)


def _started(log: _Log) -> list[ChannelStarted]:
    return [e for e in log.emitted if isinstance(e, ChannelStarted)]


def test_declare_stamps_the_wired_port_on_descriptor_and_event(tmp_path: Path) -> None:
    log = _Log()
    store = ChannelStore(tmp_path, uuid4(), event_log=log)
    store.open()
    store.declare("dmm.vout", instrument_role="dmm", instrument_channel="1", uut_pin="TP_VOUT")
    store.write("dmm.vout", 3.3, instrument_role="dmm", instrument_channel="1", uut_pin="TP_VOUT")
    store.close()
    (started,) = _started(log)
    assert (started.instrument_channel, started.uut_pin) == ("1", "TP_VOUT")
    descriptor = store.descriptor(StreamKey("dmm.vout", "dmm", "1", "TP_VOUT"))
    assert descriptor is not None
    assert (descriptor.instrument_channel, descriptor.uut_pin) == (
        "1",
        "TP_VOUT",
    )


def test_declare_records_instrument_resource_name(tmp_path: Path) -> None:
    store = ChannelStore(tmp_path, uuid4(), event_log=_Log())
    store.open()
    store.declare("dmm.v", instrument_role="dmm", instrument_resource_name="GPIB::16")
    store.close()
    descriptor = store.descriptor(StreamKey("dmm.v", "dmm", "", ""))
    assert descriptor is not None
    assert descriptor.instrument_resource_name == "GPIB::16"


def test_an_unwired_stream_carries_neither(tmp_path: Path) -> None:
    log = _Log()
    store = ChannelStore(tmp_path, uuid4(), event_log=log)
    store.open()
    store.write("dmm.free", 1.0)
    store.close()
    (started,) = _started(log)
    assert (started.instrument_channel, started.uut_pin) == (None, None)


@pytest.mark.parametrize(
    ("name", "call"),
    [
        pytest.param("declare", lambda store, **kw: store.declare("dmm.v", **kw), id="declare"),
        pytest.param("write", lambda store, **kw: store.write("dmm.v", 1.0, **kw), id="write"),
        pytest.param(
            "write_many", lambda store, **kw: store.write_many("dmm.v", [1.0], **kw), id="many"
        ),
        pytest.param("declare", lambda store, **kw: channels.declare("dmm.v", **kw), id="module"),
    ],
)
def test_the_old_resource_keyword_names_the_new_one(
    tmp_path: Path, name: str, call: Callable[..., Any]
) -> None:
    store = ChannelStore(tmp_path, uuid4())
    store.open()
    try:
        with pytest.raises(
            TypeError,
            match=re.escape(f"{name}() no longer takes 'resource'; use 'instrument_resource_name'"),
        ):
            call(store, resource="GPIB::16")
        with pytest.raises(TypeError, match="unexpected keyword argument 'nope'"):
            call(store, nope=1)
    finally:
        store.close()


def test_a_new_wiring_starts_a_second_stream(tmp_path: Path) -> None:
    log = _Log()
    sid = uuid4()
    store = ChannelStore(tmp_path, sid, event_log=log)
    store.open()
    store.write("dmm.vout", 3.3, instrument_role="dmm", instrument_channel="1", uut_pin="TP_VOUT")
    store.write("dmm.vout", 3.4, instrument_role="dmm", instrument_channel="2", uut_pin="TP_VIN")
    store.close()
    assert {(e.channel_id, e.uut_pin) for e in _started(log)} == {
        ("dmm.vout", "TP_VOUT"),
        ("dmm.vout", "TP_VIN"),
    }
    ended = [e for e in log.emitted if isinstance(e, ChannelEnded)]
    assert [e.channel_id for e in ended] == ["dmm.vout", "dmm.vout"]
    writer = f"{str(sid)[:8]}-{store.writer_key[:8]}"
    assert sorted(p.name for p in (tmp_path / "channels").glob("*/*.arrow")) == sorted(
        [
            f"dmm.vout~{wiring_tag('dmm', '1', 'TP_VOUT')}_{writer}_0.arrow",
            f"dmm.vout~{wiring_tag('dmm', '2', 'TP_VIN')}_{writer}_0.arrow",
        ]
    )
    assert {desc.stream_key for desc, _ in store.list_channel_info()} == {
        StreamKey("dmm.vout", "dmm", "1", "TP_VOUT"),
        StreamKey("dmm.vout", "dmm", "2", "TP_VIN"),
    }


def test_wiring_tag_is_sha256_of_the_three_fields() -> None:
    assert wiring_tag("", None, None) is None
    assert (
        wiring_tag("dmm", "1", "TP_VOUT") == hashlib.sha256(b"dmm\x1f1\x1fTP_VOUT").hexdigest()[:8]
    )
    assert wiring_tag("dmm", None, None) is not None


def test_segment_stem_regex() -> None:
    m = SEGMENT_STEM_RE.match("v_sense~0123abcd_89abcdef_002")
    assert m is not None
    assert (m["name"], m["wiring"], m["session"], m["seq"]) == (
        "v_sense",
        "0123abcd",
        "89abcdef",
        "002",
    )
    m = SEGMENT_STEM_RE.match("psu.voltage_a1b2c3d4")
    assert m is not None
    assert m["wiring"] is None
    m = SEGMENT_STEM_RE.match("a_12345678_11111111")
    assert m is not None
    assert (m["name"], m["session"]) == ("a_12345678", "11111111")


def test_a_tilde_in_a_channel_name_is_rejected(tmp_path: Path) -> None:
    store = ChannelStore(tmp_path, uuid4())
    store.open()
    try:
        with pytest.raises(ValueError, match="'~'"):
            store.write("a~b", 1.0)
        with pytest.raises(ValueError, match="'~'"):
            store.declare("a~b")
    finally:
        store.close()


def test_each_stream_counts_its_own_contiguous_offsets(tmp_path: Path) -> None:
    """Y218 (79): one sample_offset counter per stream (name + wiring), from 0."""
    store = ChannelStore(tmp_path, uuid4())
    store.open()
    try:
        uris = [
            store.write("dmm.vout", 1.0, instrument_role="dmm", uut_pin=pin)
            for pin in ("TP_VOUT", "TP_VOUT", "TP_VIN", "TP_VOUT", "TP_VIN")
        ]
        unwired = store.write("dmm.vout", 9.0)
    finally:
        store.close()
    tickets = [parse_channel_uri(u) for u in uris]
    assert [t.sample_offset for t in tickets] == [0, 1, 0, 2, 1]
    assert parse_channel_uri(unwired).sample_offset == 0


def test_sample_link_names_the_full_wiring_and_loads_one_sample(tmp_path: Path) -> None:
    """A sample link names role, channel and pin; load_ref resolves it to one sample."""
    producer = ChannelStore(tmp_path, uuid4())
    producer.open()
    uri_a = producer.write(
        "dmm.vout", 1.0, instrument_role="dmm", instrument_channel="1", uut_pin="TP_A"
    )
    producer.write("dmm.vout", 2.0, instrument_role="dmm", instrument_channel="1", uut_pin="TP_A")
    uri_b = producer.write(
        "dmm.vout", 10.0, instrument_role="dmm", instrument_channel="1", uut_pin="TP_B"
    )
    uri_none = producer.write("dmm.vout", 99.0)
    producer.close()
    assert "instrument_role=dmm" in uri_a
    assert "instrument_channel=1" in uri_a
    assert "uut_pin=TP_A" in uri_a
    assert "sample_offset=0" in uri_a
    assert "sample_offset=0" in uri_b and "uut_pin=TP_B" in uri_b
    # Y218 (103): an unwired sample link still lists all three fields, each empty.
    assert uri_none.endswith(
        "&sample_offset=0&instrument_role=&instrument_channel=&uut_pin="
        f"&writer_key={producer.writer_key[:8]}"
    )

    # Three streams each hold a sample at offset 0; the index keeps all of them and
    # each link resolves to exactly its own.
    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    try:
        assert reader.query("dmm.vout").num_rows == 4
        for uri, expected in ((uri_a, 1.0), (uri_b, 10.0), (uri_none, 99.0)):
            loaded = load_ref(uri, channel_store=reader)
            assert loaded.column("value").to_pylist() == [expected]
    finally:
        reader.close()


def test_make_channel_uri_uses_the_wiring_query_params() -> None:
    uri = make_channel_uri(
        "v", "s1", 4, instrument_role="dmm", instrument_channel="2", uut_pin="TP1"
    )
    assert uri == (
        "channel://v?session=s1&sample_offset=4&instrument_role=dmm"
        "&instrument_channel=2&uut_pin=TP1"
    )
    ticket = parse_channel_uri(uri)
    assert ticket.wiring == WiringFilter(
        instrument_role="dmm", instrument_channel="2", uut_pin="TP1", site_index=""
    )


def test_checkpoint_uri_names_the_stream_wiring(tmp_path: Path) -> None:
    log = _Log()
    store = ChannelStore(tmp_path, uuid4(), event_log=log, checkpoint_interval_seconds=0.0)
    store.open()
    try:
        store.write("dmm.vout", 1.0, instrument_role="dmm", uut_pin="TP_A")
        store.write("dmm.vout", 2.0, instrument_role="dmm", uut_pin="TP_B")
    finally:
        store.close()
    uris = [e.uri for e in log.emitted if isinstance(e, ChannelCheckpointed)]
    assert any("uut_pin=TP_A" in u and "instrument_role=dmm" in u for u in uris)
    assert any("uut_pin=TP_B" in u for u in uris)


def test_registry_row_carries_the_fields_onto_the_wire_descriptor() -> None:
    row = {
        "channel_id": "dmm.vout",
        "session_id": "s1",
        "value_type": "float",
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
        resource_name="FAKE::1::INSTR",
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
        role="dmm", event_log=log, session_id=uuid4(), channel_store=store, resource_name=""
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


def test_the_bringup_fallback_starts_one_stream_per_wiring() -> None:
    """With no store wired the observer emits ``ChannelStarted`` itself, once per
    stream (name plus wiring), like the store does."""
    log = _Log()
    builder = InstrumentEventBuilder(
        role="dmm", event_log=log, session_id=uuid4(), channel_store=None, resource_name=""
    )
    for pin in ("TP1", "TP1", "TP2"):
        connection = FixtureConnection(
            name=pin, instrument_role="dmm", instrument_channel="1", uut_pin=pin
        )
        token = push_active_connection(connection)
        try:
            builder.read("dmm.v", 1.0, "measure_voltage")
        finally:
            reset_active_connection(token)
    assert [e.uut_pin for e in _started(log)] == ["TP1", "TP2"]
