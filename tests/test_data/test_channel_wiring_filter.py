"""The wiring filter, the stream key, and the places that apply them."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pyarrow as pa

from testerkit.data.channels.models import (
    SEGMENT_NOTIFY_KEY,
    ChannelDescriptor,
    ChannelQueryResult,
    ChannelSample,
    ChannelStreamData,
    StreamKey,
    WiringFilter,
    sample_schema,
    sample_to_batch,
    stream_key,
    wiring_tag,
)
from testerkit.data.channels.server import _make_put_hook, _stream_key_from_descriptor
from testerkit.data.channels.store import ChannelStore
from testerkit.data.ref import make_channel_uri, parse_channel_uri

_WIRED = StreamKey("v_sense", "dmm", "1", "TP1")
_ROLE_ONLY = StreamKey("v_sense", "dmm", "", "")
_BARE = StreamKey("v_sense")


class TestWiringFilter:
    def test_none_matches_any_value(self) -> None:
        f = WiringFilter()
        assert f.is_any
        assert all(f.matches(k) for k in (_WIRED, _ROLE_ONLY, _BARE))

    def test_a_value_is_an_exact_match(self) -> None:
        f = WiringFilter(uut_pin="TP1")
        assert f.matches(_WIRED)
        assert not f.matches(_ROLE_ONLY)
        assert not WiringFilter(instrument_role="dm").matches(_WIRED)

    def test_an_empty_value_means_the_stream_has_none(self) -> None:
        f = WiringFilter(uut_pin="")
        assert not f.matches(_WIRED)
        assert f.matches(_ROLE_ONLY)
        assert f.matches(_BARE)

    def test_matches_a_descriptor_too(self) -> None:
        desc = ChannelDescriptor(
            channel_id="v_sense", instrument_role="dmm", instrument_channel=None, uut_pin="TP1"
        )
        assert WiringFilter(uut_pin="TP1").matches(desc)
        assert WiringFilter(instrument_channel="").matches(desc)

    def test_from_descriptor_selects_exactly_that_stream(self) -> None:
        desc = ChannelDescriptor(channel_id="v_sense", instrument_role="dmm", uut_pin=None)
        f = WiringFilter.from_descriptor(desc)
        assert f == WiringFilter(
            instrument_role="dmm", instrument_channel="", uut_pin="", site_index=""
        )
        assert f.matches(desc)
        assert not f.matches(_WIRED)  # a wired sibling of the same name is not this stream

    def test_query_params_round_trip_keeping_empty_values(self) -> None:
        f = WiringFilter(instrument_role="dmm", uut_pin="")
        params = f.to_query_params()
        assert params == {"instrument_role": "dmm", "uut_pin": ""}
        assert WiringFilter.from_query_params(params) == f
        # parse_qs-shaped input (lists) decodes the same way.
        assert WiringFilter.from_query_params({k: [v] for k, v in params.items()}) == f
        assert WiringFilter.from_query_params({}) == WiringFilter()


class TestStreamKey:
    def test_the_key_is_a_named_tuple_normalised_to_empty_strings(self) -> None:
        key = stream_key("v", None, "ch1", None)
        assert key == ("v", "", "ch1", "", None, "")
        assert (key.channel_id, key.instrument_channel) == ("v", "ch1")

    def test_a_descriptor_names_its_own_key(self) -> None:
        desc = ChannelDescriptor(channel_id="v", instrument_role="dmm", uut_pin="TP1")
        assert desc.stream_key == StreamKey("v", "dmm", "", "TP1")

    def test_the_tag_is_the_wiring_tag_and_cached(self) -> None:
        assert _WIRED.tag == wiring_tag("dmm", "1", "TP1")
        assert _BARE.tag == ""
        before = wiring_tag.cache_info().hits
        _WIRED.tag  # noqa: B018
        assert wiring_tag.cache_info().hits > before

    def test_the_segment_notify_sentinel_is_a_stream_key(self) -> None:
        assert isinstance(SEGMENT_NOTIFY_KEY, StreamKey)


class TestTicketWiring:
    def test_the_ticket_carries_a_wiring_filter(self) -> None:
        ticket = parse_channel_uri(make_channel_uri("v", "S", 3, uut_pin="TP2"))
        # A sample link names its stream's full wiring: fields the stream has none of are "".
        assert ticket.wiring == WiringFilter(
            instrument_role="", instrument_channel="", uut_pin="TP2", site_index=""
        )
        assert parse_channel_uri("channel://v?session=S").wiring.is_any
        whole = parse_channel_uri(make_channel_uri("v", "S", uut_pin="TP2"))
        assert whole.wiring == WiringFilter(uut_pin="TP2")  # a whole-channel link stays partial

    def test_a_sample_link_with_no_wiring_fields_predates_wiring(self) -> None:
        # Y218 (92), (103): links recorded before wiring carry no fields at all; the filter
        # stays open and the reader resolves it to the name's only stream.
        ticket = parse_channel_uri("channel://v?session=S&sample_offset=3")
        assert ticket.predates_wiring
        assert ticket.wiring.is_any

    def test_an_unwired_sample_link_lists_every_field_empty(self) -> None:
        uri = make_channel_uri("v", "S", 3)
        assert uri == (
            "channel://v?session=S&sample_offset=3&instrument_role=&instrument_channel=&uut_pin="
        )
        ticket = parse_channel_uri(uri)
        assert not ticket.predates_wiring
        assert ticket.wiring == WiringFilter.from_key(StreamKey("v"))

    def test_a_whole_channel_link_stays_short(self) -> None:
        assert make_channel_uri("v", "S") == "channel://v?session=S"
        assert not parse_channel_uri("channel://v?session=S").predates_wiring

    def test_a_wired_sample_link_lists_every_field(self) -> None:
        for role, channel, pin in [
            ("dmm", "", ""),
            ("", "1", ""),
            ("", "", "TP2"),
            ("dmm", "1", "TP2"),
        ]:
            uri = make_channel_uri(
                "v", "S", 3, instrument_role=role, instrument_channel=channel, uut_pin=pin
            )
            assert "instrument_role=" in uri and "instrument_channel=" in uri and "uut_pin=" in uri
            assert parse_channel_uri(uri).wiring == WiringFilter.from_key(
                StreamKey("v", role, channel, pin)
            )


class TestQueryResult:
    def test_one_stream_is_data_and_several_are_streams(self) -> None:
        one = ChannelQueryResult(channel_id="v", data=[{"value": 1.0}])
        assert one.to_json() == {"channel_id": "v", "data": [{"value": 1.0}]}
        many = ChannelQueryResult(
            channel_id="v",
            streams=[ChannelStreamData(uut_pin="TP1", data=[{"value": 1.0}])],
        )
        assert many.to_json() == {
            "channel_id": "v",
            "streams": [
                {
                    "instrument_role": "",
                    "instrument_channel": "",
                    "uut_pin": "TP1",
                    "data": [{"value": 1.0}],
                }
            ],
        }


class TestStoreWiredStreams:
    def test_channel_unit_finds_the_unit_of_a_wired_stream(self, tmp_path: Path) -> None:
        store = ChannelStore(tmp_path, uuid4())
        store.open()
        try:
            store.write("dmm.v", 1.0, unit="V", instrument_role="dmm", uut_pin="TP1")
            assert store.channel_unit("dmm.v") == "V"
            assert store.channel_unit("dmm.missing") is None
            # Two wirings that disagree: no unit to inherit.
            store.write("dmm.v", 1.0, unit="mV", instrument_role="dmm", uut_pin="TP2")
            assert store.channel_unit("dmm.v") is None
        finally:
            store.close()

    def test_descriptor_accessor_reads_one_stream(self, tmp_path: Path) -> None:
        store = ChannelStore(tmp_path, uuid4())
        store.open()
        try:
            store.write("dmm.v", 1.0, instrument_role="dmm", uut_pin="TP1")
            desc = store.descriptor(StreamKey("dmm.v", "dmm", "", "TP1"))
            assert desc is not None and desc.uut_pin == "TP1"
            assert store.descriptor(StreamKey("dmm.v")) is None
        finally:
            store.close()

    def test_an_in_process_query_of_several_wirings_is_in_time_order(self, tmp_path: Path) -> None:
        store = ChannelStore(tmp_path, uuid4())
        store.open()
        try:
            # Interleave two wirings: stream order would put every TP1 row first.
            for i in range(6):
                store.write("dmm.v", float(i), instrument_role="dmm", uut_pin=f"TP{i % 2 + 1}")
            table = store.query("dmm.v")
            assert table.column("value").to_pylist() == [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
            last = store.query("dmm.v", last_n=2)
            assert last.column("value").to_pylist() == [4.0, 5.0]
            one = store.query("dmm.v", wiring=WiringFilter(uut_pin="TP2"))
            assert one.column("value").to_pylist() == [1.0, 3.0, 5.0]
        finally:
            store.close()


def _put_table(channel_id: str, session_id: str, desc: ChannelDescriptor | None) -> pa.Table:
    batch = sample_to_batch(
        ChannelSample(
            channel_id=channel_id,
            received_at=datetime.now(UTC),
            value=1.0,
            session_id=session_id,
            sample_offset=0,
        )
    )
    schema = sample_schema()
    if desc is not None:
        schema = schema.with_metadata(
            {b"testerkit.channel_descriptor": desc.model_dump_json().encode()}
        )
    return pa.Table.from_batches([batch], schema=schema)


class TestPutHook:
    """The Flight do_put hook keys a batch by the wiring its descriptor carries."""

    def test_a_descriptor_in_the_stream_schema_names_the_wired_stream(self, tmp_path: Path) -> None:
        sid = str(uuid4())
        store = ChannelStore(tmp_path, uuid4(), index=True)
        store.open()
        try:
            hook = _make_put_hook(store)
            desc = ChannelDescriptor(
                channel_id="dmm.v",
                value_type="float",
                instrument_role="dmm",
                uut_pin="TP1",
                session_id=sid,
            )
            hook(_put_table("dmm.v", sid, desc))
            assert store._index is not None
            assert store._index.has(StreamKey("dmm.v", "dmm", "", "TP1"))
            assert not store._index.has(StreamKey("dmm.v"))
            # The live rows are tagged with the wiring: the filter finds them.
            assert store.query("dmm.v", wiring=WiringFilter(uut_pin="TP1")).num_rows == 1
            assert store.query("dmm.v", wiring=WiringFilter(uut_pin="TP2")).num_rows == 0
        finally:
            store.close()

    def test_a_write_with_no_descriptor_is_the_unwired_stream(self, tmp_path: Path) -> None:
        sid = str(uuid4())
        store = ChannelStore(tmp_path, uuid4(), index=True)
        store.open()
        try:
            hook = _make_put_hook(store)
            hook(_put_table("dmm.bare", sid, None))
            assert store.query("dmm.bare").num_rows == 1
            # No descriptor, so no registry row: no wiring filter finds it (known limit).
            assert store.query("dmm.bare", wiring=WiringFilter(uut_pin="TP1")).num_rows == 0
        finally:
            store.close()

    def test_the_key_cache_is_bounded(self) -> None:
        _stream_key_from_descriptor.cache_clear()
        for i in range(2000):
            desc = ChannelDescriptor(channel_id="v", session_id=str(i), uut_pin="TP1")
            assert _stream_key_from_descriptor(desc.model_dump_json().encode()) == StreamKey(
                "v", "", "", "TP1"
            )
        assert _stream_key_from_descriptor.cache_info().currsize <= 1024
