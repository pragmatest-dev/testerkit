"""Y218 (92), (103), (104): sample links, legacy links, and the site in a stream's identity.

A stream is its producer (session, plus the site of a multi-site launch) and its signal
(name plus wiring). Two site workers writing the same name and wiring in one session are two
streams, each counting its own ``sample_offset`` from 0, so neither drops the other's samples.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pyarrow as pa
import pytest
from pyarrow import ipc

from testerkit.data.backends.parquet import link_notice, load_ref
from testerkit.data.channels.client import ChannelClient
from testerkit.data.channels.models import (
    SEGMENT_STEM_RE,
    ChannelDescriptor,
    StreamKey,
    WiringFilter,
    stream_key,
    wiring_tag,
)
from testerkit.data.channels.server import _stream_key_from_descriptor, start_server_background
from testerkit.data.channels.store import ChannelStore
from testerkit.data.ref import LinkNotice, make_channel_uri, parse_channel_uri
from testerkit.execution._state import (
    _site_index_var,
    _site_name_var,
    set_current_site_index,
    set_current_site_name,
)
from testerkit.pytest_plugin.helpers import stream_site_index


@pytest.fixture(autouse=True)
def _restore_site_vars() -> Iterator[None]:
    """The tests below set the site ContextVars; put them back to what they were (unset)."""
    index, name = _site_index_var.set(_site_index_var.get()), _site_name_var.set(None)
    yield
    _site_index_var.reset(index)
    _site_name_var.reset(name)


def _write_as_site(
    data_dir: Path, session_id: UUID, site_index: int, values: list[float]
) -> list[str]:
    """One site worker: its own store on the shared session, writing one wired name."""
    store = ChannelStore(data_dir, session_id, site_index=site_index)
    store.open()
    try:
        return [
            store.write("dmm.vout", v, instrument_role="dmm", instrument_channel="1", uut_pin="TP1")
            for v in values
        ]
    finally:
        store.close()


def test_the_tag_outside_a_multi_site_launch_is_unchanged() -> None:
    wired = hashlib.sha256(b"dmm\x1f1\x1fTP1").hexdigest()[:8]
    assert wiring_tag("dmm", "1", "TP1") == wired
    assert wiring_tag("dmm", "1", "TP1", "") == wired
    assert wiring_tag("dmm", "1", "TP1", None) == wired
    assert wiring_tag("", "", "", "") is None
    assert wiring_tag(None, None, None) is None
    assert StreamKey("v", "dmm", "1", "TP1").tag == wired
    assert hashlib.sha256(b"dmm\x1f\x1f").hexdigest()[:8] == wiring_tag("dmm", "", "")


def test_the_site_is_one_more_input_to_the_tag() -> None:
    wired = wiring_tag("dmm", "1", "TP1")
    first = stream_key("v", "dmm", "1", "TP1", 0).tag
    assert first not in (None, wired)
    assert first == hashlib.sha256(b"dmm\x1f1\x1fTP1\x1f0").hexdigest()[:8]
    assert stream_key("v", "dmm", "1", "TP1", 1).tag != first
    # An unwired stream of a site still gets its own tag.
    assert stream_key("v", None, None, None, 0).tag not in (None, "", wired)


def test_the_filter_selects_by_site() -> None:
    first = stream_key("v", "dmm", "1", "TP1", 0)
    bare = stream_key("v", "dmm", "1", "TP1")
    assert WiringFilter(site_index=0).matches(first)
    assert not WiringFilter(site_index=1).matches(first)
    assert not WiringFilter(site_index=0).matches(bare)
    assert WiringFilter(site_index="").matches(bare)
    assert not WiringFilter(site_index="").matches(first)
    assert WiringFilter().matches(first) and WiringFilter().matches(bare)
    assert WiringFilter.from_key(first) == WiringFilter(
        instrument_role="dmm", instrument_channel="1", uut_pin="TP1", site_index=0
    )
    assert WiringFilter.from_query_params({"site_index": ["0"]}) == WiringFilter(site_index=0)
    assert ChannelDescriptor(channel_id="v", site_index=0).stream_key == StreamKey(
        "v", "", "", "", 0
    )


def test_a_stream_and_a_link_of_07_keep_their_site_text() -> None:
    old = stream_key("v", "dmm", "1", "TP1", site="left")
    assert old.tag == hashlib.sha256(b"dmm\x1f1\x1fTP1\x1fleft").hexdigest()[:8]
    assert WiringFilter.from_query_params({"site": "left"}).matches(old)
    assert not WiringFilter(site_index=0).matches(old)
    link = "channel://v?session=S&site=left"
    assert make_channel_uri("v", "S", site="left") == link
    assert parse_channel_uri(link).wiring == WiringFilter(site="left")
    numbered = stream_key("v", "dmm", "1", "TP1", 1)
    assert WiringFilter.from_query_params({"site": "1"}).matches(numbered)


def test_a_07_segment_of_a_named_site_opens_under_the_new_names(tmp_path: Path) -> None:
    descriptor = {
        "channel_id": "dmm.vout",
        "session_id": "s1",
        "value_type": "scalar:float",
        "instrument_role": "dmm",
        "site": "left",
    }
    now = pa.array([datetime.now(UTC)], type=pa.timestamp("us", tz="UTC"))
    table = pa.table(
        {
            "received_at": now,
            "sampled_at": now,
            "value": [3.3],
            "source_method": ["measure_voltage"],
            "session_id": ["s1"],
            "sample_offset": [0],
        }
    ).replace_schema_metadata(
        {"schema_version": "0.2", "testerkit.channel_descriptor": json.dumps(descriptor)}
    )
    day = tmp_path / "channels" / "2026-07-02"
    day.mkdir(parents=True)
    tag = stream_key("dmm.vout", "dmm", "", "", site="left").tag
    path = day / f"dmm.vout~{tag}_a1b2c3d4.arrow"
    with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)

    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    try:
        rows = reader.query("dmm.vout", wiring=WiringFilter(site="left"))
        assert rows.column("driver_method").to_pylist() == ["measure_voltage"]
        ((old, _schema),) = reader.list_channel_info()
        assert (old.value_type, old.site, old.site_index) == ("float", "left", None)
    finally:
        reader.close()


def test_a_sample_link_carries_the_site_only_when_there_is_one() -> None:
    plain = make_channel_uri("v", "S", 2, instrument_role="dmm", uut_pin="TP1")
    assert "site" not in plain
    sited = make_channel_uri("v", "S", 2, instrument_role="dmm", uut_pin="TP1", site_index=0)
    assert sited.endswith("&uut_pin=TP1&site_index=0")
    assert parse_channel_uri(sited).wiring == WiringFilter(
        instrument_role="dmm", instrument_channel="", uut_pin="TP1", site_index=0
    )
    assert make_channel_uri("v", "S", site_index=0) == "channel://v?session=S&site_index=0"
    assert parse_channel_uri(plain).wiring.site_index == ""


def test_two_site_workers_write_two_streams_and_drop_nothing(tmp_path: Path) -> None:
    session = uuid4()
    links_left = _write_as_site(tmp_path, session, 0, [1.0, 2.0, 3.0])
    links_right = _write_as_site(tmp_path, session, 1, [10.0, 20.0, 30.0])

    stems = sorted(p.stem for p in (tmp_path / "channels").rglob("*.arrow"))
    assert len(stems) == 2
    tags = {SEGMENT_STEM_RE.match(stem)["wiring"] for stem in stems}  # type: ignore[index]
    assert tags == {
        stream_key("dmm.vout", "dmm", "1", "TP1", 0).tag,
        stream_key("dmm.vout", "dmm", "1", "TP1", 1).tag,
    }

    # Each site counts its own sample_offset from 0.
    assert [parse_channel_uri(u).sample_offset for u in links_left] == [0, 1, 2]
    assert [parse_channel_uri(u).sample_offset for u in links_right] == [0, 1, 2]

    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    try:
        both = reader.query("dmm.vout", session_id=str(session))
        assert sorted(both.column("value").to_pylist()) == [1.0, 2.0, 3.0, 10.0, 20.0, 30.0]
        only_left = reader.query(
            "dmm.vout", session_id=str(session), wiring=WiringFilter(site_index=0)
        )
        assert only_left.column("value").to_pylist() == [1.0, 2.0, 3.0]
        for left_link, right_link, lv, rv in zip(
            links_left, links_right, (1.0, 2.0, 3.0), (10.0, 20.0, 30.0), strict=True
        ):
            assert load_ref(left_link, channel_store=reader).column("value").to_pylist() == [lv]
            assert load_ref(right_link, channel_store=reader).column("value").to_pylist() == [rv]
    finally:
        reader.close()


def test_a_sample_link_resolves_through_the_daemon_client(tmp_path: Path) -> None:
    session = uuid4()
    links_left = _write_as_site(tmp_path, session, 0, [1.0, 2.0, 3.0])
    links_right = _write_as_site(tmp_path, session, 1, [10.0, 20.0, 30.0])

    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    server, location = start_server_background(reader)
    client = ChannelClient(location)
    try:
        pinned = client.query("dmm.vout", session_id=str(session), sample_offset=1)
        assert sorted(pinned.column("value").to_pylist()) == [2.0, 20.0]
        assert load_ref(links_left[2], channel_store=client).column("value").to_pylist() == [3.0]
        assert load_ref(links_right[0], channel_store=client).column("value").to_pylist() == [10.0]
    finally:
        client.close()
        server.shutdown()
        reader.close()


def test_the_put_descriptor_names_its_site(tmp_path: Path) -> None:
    """The daemon's do_put path reads the stream's site from the descriptor it is sent."""
    descriptor = ChannelDescriptor(
        channel_id="dmm.vout", instrument_role="dmm", uut_pin="TP1", site_index=0
    )
    key = _stream_key_from_descriptor(descriptor.model_dump_json().encode())
    assert key == stream_key("dmm.vout", "dmm", "", "TP1", 0)


def test_an_unwired_stream_link_still_matches_exactly(tmp_path: Path) -> None:
    session = uuid4()
    store = ChannelStore(tmp_path, session)
    store.open()
    store.write("v", 5.0, instrument_role="dmm")
    link = store.write("v", 7.0)
    store.close()
    assert link.endswith(
        f"&instrument_role=&instrument_channel=&uut_pin=&writer_key={store.writer_key[:8]}"
    )
    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    try:
        assert load_ref(link, channel_store=reader).column("value").to_pylist() == [7.0]
    finally:
        reader.close()


def test_a_link_that_predates_wiring_resolves_to_the_only_stream(tmp_path: Path) -> None:
    session = uuid4()
    store = ChannelStore(tmp_path, session)
    store.open()
    store.write("v", 5.0)
    store.write("v", 6.0)
    store.close()
    legacy = f"channel://v?session={session}&sample_offset=1"
    assert parse_channel_uri(legacy).predates_wiring
    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    try:
        assert load_ref(legacy, channel_store=reader).column("value").to_pylist() == [6.0]
    finally:
        reader.close()


def test_a_link_that_predates_wiring_and_matches_several_streams_says_so(tmp_path: Path) -> None:
    session = uuid4()
    _write_as_site(tmp_path, session, 0, [1.0])
    _write_as_site(tmp_path, session, 1, [10.0])
    legacy = f"channel://dmm.vout?session={session}&sample_offset=0"
    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    try:
        notice = load_ref(legacy, channel_store=reader)
    finally:
        reader.close()
    assert isinstance(notice, LinkNotice)
    assert notice.message == "this link predates wiring and matches 2 streams"
    assert notice.link == f"channel://dmm.vout?session={session}"


def test_a_link_that_predates_wiring_counts_streams_not_rows_at_its_offset(
    tmp_path: Path,
) -> None:
    """Two streams of the name, only one long enough to hold the link's offset: still two."""
    session = uuid4()
    _write_as_site(tmp_path, session, 0, [1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    _write_as_site(tmp_path, session, 1, [10.0, 11.0])
    legacy = f"channel://dmm.vout?session={session}&sample_offset=4"
    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    try:
        notice = load_ref(legacy, channel_store=reader)
    finally:
        reader.close()
    assert isinstance(notice, LinkNotice)
    assert notice.message == "this link predates wiring and matches 2 streams"


def test_a_notice_is_told_from_the_stream_list_without_reading_samples(tmp_path: Path) -> None:
    session = uuid4()
    _write_as_site(tmp_path, session, 0, [1.0])
    _write_as_site(tmp_path, session, 1, [10.0])
    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()

    def never(*_a: object, **_k: object) -> None:
        raise AssertionError("the samples were read")

    reader.query = never  # type: ignore[method-assign]
    try:
        several = link_notice(f"channel://dmm.vout?session={session}&sample_offset=0", reader)
        one_stream = link_notice(f"channel://dmm.vout?session={session}&wiring=left", reader)
        not_a_channel = link_notice("file://x", reader)
    finally:
        reader.close()
    assert isinstance(several, LinkNotice) and "2 streams" in several.message
    assert one_stream is None and not_a_channel is None


def test_the_site_a_worker_writes_under(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("_TESTERKIT_SITE_INDEX", raising=False)
    monkeypatch.delenv("_TESTERKIT_SITE_COUNT", raising=False)
    assert stream_site_index() is None  # plain pytest, or an interactive session
    monkeypatch.setenv("_TESTERKIT_SITE_INDEX", "1")
    monkeypatch.setenv("_TESTERKIT_SITE_COUNT", "1")
    assert stream_site_index() is None  # a single-site run
    monkeypatch.setenv("_TESTERKIT_SITE_COUNT", "2")
    set_current_site_index(1)
    assert stream_site_index() == 1
    set_current_site_name("right")
    assert stream_site_index() == 1  # a site's name does not change it


def test_a_single_process_run_that_selects_a_site_records_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Y218 (106): ``--site=N`` in one process names the site on its streams too."""
    monkeypatch.delenv("_TESTERKIT_SITE_INDEX", raising=False)
    monkeypatch.delenv("_TESTERKIT_SITE_COUNT", raising=False)

    def config(site: str | None) -> Any:
        return SimpleNamespace(getoption=lambda name, default=None: site)

    assert stream_site_index(config(None)) is None
    set_current_site_index(2)
    assert stream_site_index(config("2")) == 2
    set_current_site_name("right")
    assert stream_site_index(config("right")) == 2
