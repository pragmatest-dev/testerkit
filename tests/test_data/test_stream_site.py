"""Y218 (92), (103), (104): sample links, legacy links, and the site in a stream's identity.

A stream is its producer (session, plus the site of a multi-site launch) and its signal
(name plus wiring). Two site workers writing the same name and wiring in one session are two
streams, each counting its own ``sample_offset`` from 0, so neither drops the other's samples.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest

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
from testerkit.pytest_plugin.helpers import stream_site


@pytest.fixture(autouse=True)
def _restore_site_vars() -> Iterator[None]:
    """The tests below set the site ContextVars; put them back to what they were (unset)."""
    index, name = _site_index_var.set(_site_index_var.get()), _site_name_var.set(None)
    yield
    _site_index_var.reset(index)
    _site_name_var.reset(name)


def _write_as_site(data_dir: Path, session_id: UUID, site: str, values: list[float]) -> list[str]:
    """One site worker: its own store on the shared session, writing one wired name."""
    store = ChannelStore(data_dir, session_id, site=site)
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
    left = wiring_tag("dmm", "1", "TP1", "left")
    assert left not in (None, wired)
    assert left == hashlib.sha256(b"dmm\x1f1\x1fTP1\x1fleft").hexdigest()[:8]
    assert wiring_tag("dmm", "1", "TP1", "right") != left
    # An unwired stream of a site still gets its own tag.
    assert wiring_tag("", "", "", "left") not in (None, left)


def test_the_filter_selects_by_site() -> None:
    left = stream_key("v", "dmm", "1", "TP1", "left")
    bare = stream_key("v", "dmm", "1", "TP1")
    assert WiringFilter(site="left").matches(left)
    assert not WiringFilter(site="left").matches(bare)
    assert WiringFilter(site="").matches(bare)
    assert not WiringFilter(site="").matches(left)
    assert WiringFilter().matches(left) and WiringFilter().matches(bare)
    assert WiringFilter.from_key(left) == WiringFilter(
        instrument_role="dmm", instrument_channel="1", uut_pin="TP1", site="left"
    )
    assert WiringFilter.from_query_params({"site": ["left"]}) == WiringFilter(site="left")
    assert ChannelDescriptor(channel_id="v", site="left").stream_key == StreamKey(
        "v", "", "", "", "left"
    )


def test_a_sample_link_carries_the_site_only_when_there_is_one() -> None:
    plain = make_channel_uri("v", "S", 2, instrument_role="dmm", uut_pin="TP1")
    assert "site" not in plain
    sited = make_channel_uri("v", "S", 2, instrument_role="dmm", uut_pin="TP1", site="left")
    assert sited.endswith("&uut_pin=TP1&site=left")
    ticket = parse_channel_uri(sited)
    assert ticket.wiring == WiringFilter(
        instrument_role="dmm", instrument_channel="", uut_pin="TP1", site="left"
    )
    assert make_channel_uri("v", "S", site="left") == "channel://v?session=S&site=left"
    assert parse_channel_uri("channel://v?session=S&site=left").wiring == WiringFilter(site="left")


def test_two_site_workers_write_two_streams_and_drop_nothing(tmp_path: Path) -> None:
    session = uuid4()
    links_left = _write_as_site(tmp_path, session, "left", [1.0, 2.0, 3.0])
    links_right = _write_as_site(tmp_path, session, "right", [10.0, 20.0, 30.0])

    stems = sorted(p.stem for p in (tmp_path / "channels").rglob("*.arrow"))
    assert len(stems) == 2
    tags = {SEGMENT_STEM_RE.match(stem)["wiring"] for stem in stems}  # type: ignore[index]
    assert tags == {
        wiring_tag("dmm", "1", "TP1", "left"),
        wiring_tag("dmm", "1", "TP1", "right"),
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
            "dmm.vout", session_id=str(session), wiring=WiringFilter(site="left")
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
    links_left = _write_as_site(tmp_path, session, "left", [1.0, 2.0, 3.0])
    links_right = _write_as_site(tmp_path, session, "right", [10.0, 20.0, 30.0])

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
        channel_id="dmm.vout", instrument_role="dmm", uut_pin="TP1", site="left"
    )
    key = _stream_key_from_descriptor(descriptor.model_dump_json().encode())
    assert key == stream_key("dmm.vout", "dmm", "", "TP1", "left")


def test_an_unwired_stream_link_still_matches_exactly(tmp_path: Path) -> None:
    session = uuid4()
    store = ChannelStore(tmp_path, session)
    store.open()
    store.write("v", 5.0, instrument_role="dmm")
    link = store.write("v", 7.0)
    store.close()
    assert link.endswith("&instrument_role=&instrument_channel=&uut_pin=")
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
    _write_as_site(tmp_path, session, "left", [1.0])
    _write_as_site(tmp_path, session, "right", [10.0])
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
    _write_as_site(tmp_path, session, "left", [1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    _write_as_site(tmp_path, session, "right", [10.0, 11.0])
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
    _write_as_site(tmp_path, session, "left", [1.0])
    _write_as_site(tmp_path, session, "right", [10.0])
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
    assert stream_site() == ""  # plain pytest, or an interactive session
    monkeypatch.setenv("_TESTERKIT_SITE_INDEX", "1")
    monkeypatch.setenv("_TESTERKIT_SITE_COUNT", "1")
    assert stream_site() == ""  # a single-site run
    monkeypatch.setenv("_TESTERKIT_SITE_COUNT", "2")
    set_current_site_index(1)
    set_current_site_name(None)
    assert stream_site() == "1"  # no site names: the index
    set_current_site_name("right")
    assert stream_site() == "right"  # named sites: the name


def test_a_single_process_run_that_selects_a_site_records_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Y218 (106): ``--site=N`` in one process names the site on its streams too."""
    monkeypatch.delenv("_TESTERKIT_SITE_INDEX", raising=False)
    monkeypatch.delenv("_TESTERKIT_SITE_COUNT", raising=False)

    def config(site: str | None) -> Any:
        return SimpleNamespace(getoption=lambda name, default=None: site)

    assert stream_site(config(None)) == ""
    set_current_site_index(2)
    set_current_site_name(None)
    assert stream_site(config("2")) == "2"
    set_current_site_name("right")
    assert stream_site(config("right")) == "right"
