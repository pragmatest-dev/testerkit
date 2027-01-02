"""Live channels (docs/48 D24): the bench side of ``POST /ingest/live/channels``.

Drives ``ChannelsLivePusher`` with a fake clock, a fake server and a fake registry — no
daemon, no network. ``on_batch`` is fed exactly what ``ChannelClient.on_channel_batch``
delivers: RecordBatches in ``sample_schema()``.
"""

from __future__ import annotations

import json
import urllib.error
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from pydantic import ValidationError

from testerkit.cli import forward_cmd
from testerkit.cli.forward_cmd import ChannelsLivePusher, LiveChannelsSettings
from testerkit.data.channels.models import (
    ChannelSample,
    sample_schema,
    samples_to_batch,
    wiring_tag,
)
from testerkit.data.live_channels import (
    MAX_BODY_BYTES,
    MAX_CHUNK_BYTES,
    MAX_DOCS_PER_PUSH,
    ChannelsOutbox,
    LiveChannelChunk,
    LiveChannelDescriptor,
    LiveChannelsPush,
    LiveChannelsResponse,
    descriptor_from_registry,
)

T0 = datetime(2026, 10, 3, 12, 0, tzinfo=UTC)
# The registry rows below are wired through an instrument role "dmm": the stream's tag.
_WIRING = wiring_tag("dmm", None, None) or ""
_KEY: tuple[str, str, str] = ("ch0", "s1", _WIRING)
CHANNEL_FIELDS = {
    "channel_id",
    "session_id",
    "wiring",
    "site_index",
    "writer_key",
    "value_type",
    "unit",
    "hostname",
    "instrument_role",
    "instrument_resource_name",
    "instrument_channel",
    "uut_pin",
    "attributes",
}
CHUNK_FIELDS = {
    "channel_id",
    "session_id",
    "wiring",
    "site_index",
    "writer_key",
    "lo",
    "hi",
    "sample_offset",
    "received_at",
    "sampled_at",
    "value",
    "driver_method",
    "unit",
    "sample_interval_seconds",
}


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeServer:
    def __init__(self) -> None:
        self.pushes: list[LiveChannelsPush] = []
        self.fail: Exception | None = None
        self.on_post: Any = None

    def __call__(self, push: LiveChannelsPush) -> LiveChannelsResponse:
        if self.on_post is not None:
            self.on_post(push)
        if self.fail is not None:
            raise self.fail
        self.pushes.append(push)
        return LiveChannelsResponse(written=push.docs, chunks=len(push.chunks))

    def offsets(
        self, channel: str = "ch0", session: str = "s1", wiring: str = _WIRING
    ) -> list[int]:
        return [
            o
            for p in self.pushes
            for c in p.chunks
            if (c.channel_id, c.session_id, c.wiring) == (channel, session, wiring)
            for o in c.sample_offset
        ]

    def gaps(self) -> list[tuple[str, str, int, int]]:
        return [(g.channel_id, g.session_id, g.lo, g.hi) for p in self.pushes for g in p.gaps]


def _registry_row(channel: str = "ch0", session: str = "s1", **over: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "channel_id": channel,
        "session_id": session,
        "hostname": "bench-1",
        "value_type": "float",
        "instrument_role": "dmm",
        "instrument_resource_name": "GPIB::1",
        "unit": "V",
        "first_seen_at": T0,
        "last_updated_at": T0,
    }
    row.update(over)
    return row


def _descriptor(channel: str = "ch0", session: str = "s1", **over: Any) -> LiveChannelDescriptor:
    return descriptor_from_registry(_registry_row(channel, session, **over))


def _batch(
    offsets: range | list[int],
    *,
    channel: str = "ch0",
    session: str | None = "s1",
    value: Any = None,
    wiring: str = _WIRING,
    site_index: int | None = None,
    writer_key: str = "",
) -> pa.RecordBatch:
    samples = [
        ChannelSample(
            channel_id=channel,
            received_at=T0 + timedelta(milliseconds=i),
            sampled_at=T0 + timedelta(milliseconds=i, microseconds=5) if i % 2 else None,
            value=float(i) if value is None else value,
            driver_method="observe",
            unit="V",
            sample_interval_seconds=0.001 if i % 3 else None,
            session_id=session,
            sample_offset=i,
            writer_key=writer_key,
        )
        for i in offsets
    ]
    return samples_to_batch(samples, wiring, site_index)


def _pusher(
    server: FakeServer,
    clock: FakeClock,
    *,
    rows: list[dict[str, Any]] | None = None,
    attributes: dict[tuple[str, str], dict[str, Any]] | None = None,
    **settings: Any,
) -> ChannelsLivePusher:
    # linger 0 unless a test says otherwise: the production default (1 s) would hide the
    # timing these tests exercise (the default has its own test).
    settings.setdefault("linger_seconds", 0.0)
    registry_rows = [_registry_row()] if rows is None else rows
    return ChannelsLivePusher(
        server,
        Path("unused"),
        settings=LiveChannelsSettings(**settings),
        registry=lambda: (registry_rows, attributes or {}),
        clock=clock,
        perf=lambda: 0.0,
    )


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("http://x", code, "err", {}, None)  # type: ignore[arg-type]


# --- payload exactness --------------------------------------------------------


def test_a_chunk_is_the_batch_columns_exactly() -> None:
    batch = _batch(range(10, 16))
    outbox = ChannelsOutbox()
    assert outbox.add_batch(batch, {_KEY: _descriptor()}) == set()
    ((push, count),) = outbox.pushes()
    assert count == 2  # descriptor + chunk

    (chunk,) = push.chunks
    local = batch.to_pydict()
    assert chunk.lo == 10 and chunk.hi == 15
    for name in (
        "received_at",
        "sampled_at",
        "value",
        "driver_method",
        "unit",
        "sample_interval_seconds",
    ):
        assert getattr(chunk, name) == local[name], name
    assert chunk.sample_offset == local["sample_offset"]
    assert chunk.channel_id == "ch0" and chunk.session_id == "s1"

    body = json.loads(push.body())
    assert set(body) == {"v", "channels", "chunks", "gaps"} and body["v"] == 4  # 4: writer_key
    assert set(body["chunks"][0]) == CHUNK_FIELDS
    assert set(body["channels"][0]) == CHANNEL_FIELDS
    assert body["chunks"][0]["value"] == local["value"]  # the local JSON text, untouched
    assert body["gaps"] == []


def test_the_descriptor_carries_the_registry_columns_and_the_channel_attributes() -> None:
    desc = descriptor_from_registry(_registry_row(unit=None), {"calibrated": True})
    assert desc.model_dump() == {
        "channel_id": "ch0",
        "session_id": "s1",
        "wiring": _WIRING,
        "site_index": None,
        "writer_key": "",
        "value_type": "float",
        "unit": None,
        "hostname": "bench-1",
        "instrument_role": "dmm",
        "instrument_resource_name": "GPIB::1",
        "instrument_channel": None,
        "uut_pin": None,
        "attributes": {"calibrated": True},
    }
    assert descriptor_from_registry(_registry_row()).attributes is None


def test_two_writers_of_one_stream_are_two_chunks_and_no_false_gap() -> None:
    outbox = ChannelsOutbox()
    for writer in ("w1", "w2"):
        assert outbox.add_batch(_batch(range(5), writer_key=writer), {_KEY: _descriptor()}) == set()
    outbox.add_batch(_batch(range(9, 11), writer_key="w2"), {_KEY: _descriptor()})
    ((push, _),) = outbox.pushes()

    assert [d.writer_key for d in push.channels] == ["w1", "w2"]
    assert [(c.writer_key, c.lo, c.hi) for c in push.chunks] == [
        ("w1", 0, 4),
        ("w2", 0, 4),
        ("w2", 9, 10),
    ]
    assert [(g.writer_key, g.lo, g.hi) for g in push.gaps] == [("w2", 5, 8)]

    outbox.clear()
    outbox.add_batch(_batch(range(5, 6), writer_key="w1"), {_KEY: _descriptor()})
    ((push, _),) = outbox.pushes()
    assert [(g.writer_key, g.lo, g.hi) for g in push.gaps] == [("w1", 0, 4)]


def test_wire_models_forbid_extra_fields_and_malformed_chunks() -> None:
    good = ChannelsOutbox()
    good.add_batch(_batch(range(3)), {_KEY: _descriptor()})
    push = good.pushes()[0][0]
    with pytest.raises(ValidationError):
        LiveChannelsPush.model_validate({**push.model_dump(), "extra": 1})
    with pytest.raises(ValidationError):
        LiveChannelDescriptor.model_validate({**push.channels[0].model_dump(), "extra": 1})
    chunk = push.chunks[0].model_dump()
    with pytest.raises(ValidationError):
        LiveChannelChunk.model_validate({**chunk, "value": chunk["value"][:-1]})  # lengths
    with pytest.raises(ValidationError):
        LiveChannelChunk.model_validate({**chunk, "sample_offset": [2, 1, 0], "lo": 2, "hi": 0})
    with pytest.raises(ValidationError):
        LiveChannelChunk.model_validate({**chunk, "session_id": ""})


# --- gaps ---------------------------------------------------------------------


def test_an_offset_jump_within_a_channel_session_is_sent_as_a_gap() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock(), rows=[_registry_row(), _registry_row(session="s2")])
    pusher.on_batch(_batch(range(5, 8)))
    pusher.on_batch(_batch(range(12, 14)))  # 8..11 were dropped by the daemon's ring
    pusher.on_batch(
        _batch(range(14, 15), channel="ch0", session="s2")
    )  # other session: own counter
    pusher.tick()
    assert server.gaps() == [("ch0", "s1", 8, 11)]
    assert server.offsets() == [5, 6, 7, 12, 13]
    assert server.offsets(session="s2") == [14]  # first sight of a key is never a gap


def test_a_replayed_offset_is_not_sent_twice() -> None:
    outbox = ChannelsOutbox()
    descs = {_KEY: _descriptor()}
    outbox.add_batch(_batch(range(0, 4)), descs)
    outbox.add_batch(_batch(range(2, 6)), descs)
    ((push, _),) = outbox.pushes()
    assert [o for c in push.chunks for o in c.sample_offset] == [0, 1, 2, 3, 4, 5]
    assert push.gaps == []


# --- descriptors --------------------------------------------------------------


def test_the_descriptor_is_sent_once_and_again_on_change() -> None:
    outbox = ChannelsOutbox()
    key = _KEY
    outbox.add_batch(_batch(range(0, 2)), {key: _descriptor()})
    outbox.add_batch(_batch(range(2, 4)), {key: _descriptor()})
    ((push, _),) = outbox.pushes()
    assert len(push.channels) == 1

    outbox.consume(len(outbox))
    outbox.add_batch(_batch(range(4, 6)), {key: _descriptor()})
    assert [type(i).__name__ for i in outbox._items] == ["_Chunk"]  # unchanged: not resent
    outbox.add_batch(_batch(range(6, 8)), {key: _descriptor(unit="mV")})
    ((push, _),) = outbox.pushes()
    assert [d.unit for d in push.channels] == ["mV"]


def test_a_batch_without_a_descriptor_adds_nothing_and_names_the_missing_key() -> None:
    outbox = ChannelsOutbox()
    missing = outbox.add_batch(_batch(range(3)), {})
    assert missing == {_KEY}
    assert len(outbox) == 0


def test_an_unknown_channel_session_refreshes_the_registry_and_attaches_attributes() -> None:
    server = FakeServer()
    reads: list[int] = []
    rows = [_registry_row()]

    def registry() -> tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, Any]]]:
        reads.append(1)
        return rows, {("ch0", _WIRING): {"gain": 2}}

    pusher = ChannelsLivePusher(
        server,
        Path("unused"),
        settings=LiveChannelsSettings(linger_seconds=0),
        registry=registry,
        clock=FakeClock(),
        perf=lambda: 0.0,
    )
    pusher.on_batch(_batch(range(3)))
    pusher.tick()
    pusher.on_batch(_batch(range(3, 6)))
    pusher.tick()
    assert len(reads) == 1  # known after the first read: no further registry reads
    assert server.pushes[0].channels[0].attributes == {"gain": 2}
    assert [len(p.channels) for p in server.pushes] == [1, 0]


def test_samples_wait_for_the_registry_then_go_out_in_order() -> None:
    server = FakeServer()
    clock = FakeClock()
    rows: list[dict[str, Any]] = []
    pusher = _pusher(server, clock, rows=rows, descriptor_refresh_seconds=1)
    pusher.on_batch(_batch(range(0, 3)))
    deadline = pusher.tick()
    assert server.pushes == [] and deadline == pytest.approx(clock.now + 1.0)  # retry deadline
    pusher.on_batch(_batch(range(3, 5)))
    pusher.tick()
    assert server.pushes == []  # throttled: not yet time to read the registry again
    rows.append(_registry_row())
    clock.now += 1.0
    pusher.tick()
    assert server.offsets() == [0, 1, 2, 3, 4]
    assert server.gaps() == []


# --- coalescing, caps ---------------------------------------------------------


def test_arrivals_during_an_in_flight_send_coalesce_into_one_follow_up() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())
    pusher.on_batch(_batch(range(0, 2)))

    def during_first_send(push: LiveChannelsPush) -> None:
        if not server.pushes:
            pusher.on_batch(_batch(range(2, 4)))
            pusher.on_batch(_batch(range(4, 7)))

    server.on_post = during_first_send
    pusher.tick()
    pusher.tick()
    assert [[c.sample_offset for c in p.chunks] for p in server.pushes] == [
        [[0, 1]],
        [[2, 3, 4, 5, 6]],  # two batches, one chunk
    ]


def test_chunks_respect_the_byte_cap_with_the_exact_encoding() -> None:
    cap = 4096
    outbox = ChannelsOutbox(chunk_max_bytes=cap)
    outbox.add_batch(_batch(range(0, 300)), {_KEY: _descriptor()})
    ((push, _),) = outbox.pushes()
    assert len(push.chunks) > 1
    for chunk in push.chunks:
        assert len(chunk.model_dump_json().encode()) <= cap
    assert [o for c in push.chunks for o in c.sample_offset] == list(range(300))
    # adjacent chunks are contiguous
    assert all(b.lo == a.hi + 1 for a, b in zip(push.chunks, push.chunks[1:], strict=False))


def test_one_sample_bigger_than_the_cap_goes_out_alone() -> None:
    outbox = ChannelsOutbox(chunk_max_bytes=1000)
    outbox.add_batch(_batch(range(0, 3), value="x" * 5000), {_KEY: _descriptor()})
    ((push, _),) = outbox.pushes()
    assert [c.sample_offset for c in push.chunks] == [[0], [1], [2]]


def test_requests_split_at_the_doc_cap_and_the_body_cap() -> None:
    assert (MAX_DOCS_PER_PUSH, MAX_BODY_BYTES, MAX_CHUNK_BYTES) == (400, 4 << 20, 512 << 10)
    outbox = ChannelsOutbox(chunk_max_bytes=2048)
    descs = {_KEY: _descriptor()}
    outbox.add_batch(_batch(range(0, 200)), descs)
    total = len(outbox)
    parts = outbox.pushes(max_docs=4)
    assert sum(c for _, c in parts) == total
    assert all(p.docs <= 4 for p, _ in parts)

    one = len(outbox.pushes(max_docs=1)[0][0].body())
    parts = outbox.pushes(max_body_bytes=one + 5)
    assert all(len(p.body()) <= one + 5 or c == 1 for p, c in parts)

    server = FakeServer()
    pusher = _pusher(server, FakeClock(), max_writes_per_push=3, chunk_max_bytes=2048)
    pusher.on_batch(_batch(range(0, 100)))
    pusher.tick()
    assert all(p.docs <= 3 for p in server.pushes) and len(server.pushes) > 1
    assert server.offsets() == list(range(100))


def test_the_default_doc_cap_is_the_servers() -> None:
    outbox = ChannelsOutbox(chunk_max_bytes=600)
    outbox.add_batch(_batch(range(0, 1500)), {_KEY: _descriptor()})
    parts = outbox.pushes()
    assert len(parts) > 1 and all(p.docs <= 400 for p, _ in parts)


def test_linger_waits_then_packs() -> None:
    server = FakeServer()
    clock = FakeClock()
    pusher = _pusher(server, clock, linger_seconds=0.5)
    pusher.on_batch(_batch(range(0, 2)))
    deadline = pusher.tick()
    assert server.pushes == [] and deadline == pytest.approx(clock.now + 0.5)
    pusher.on_batch(_batch(range(2, 4)))
    clock.now += 0.5
    pusher.tick()
    assert [[c.sample_offset for c in p.chunks] for p in server.pushes] == [[[0, 1, 2, 3]]]


def test_idle_loop_sleeps_with_no_timeout() -> None:
    assert _pusher(FakeServer(), FakeClock()).tick() is None


# --- failures -----------------------------------------------------------------


def test_a_404_drops_what_is_pending_and_new_samples_are_sent_again() -> None:
    server = FakeServer()
    server.fail = _http_error(404)
    pusher = _pusher(server, FakeClock())
    pusher.on_batch(_batch(range(0, 2)))
    assert pusher.tick() is None
    server.fail = None
    pusher.on_batch(_batch(range(2, 4)))
    pusher.tick()
    assert server.offsets() == [2, 3]
    assert server.gaps() == [("ch0", "s1", 0, 1)]  # the dropped samples show as a gap
    assert len(server.pushes[0].channels) == 1  # descriptor resent
    assert pusher.stats.failures == 1


def test_a_failed_send_keeps_everything_and_retries_after_a_backoff() -> None:
    server = FakeServer()
    clock = FakeClock()
    pusher = _pusher(server, clock)
    server.fail = _http_error(503)
    pusher.on_batch(_batch(range(0, 2)))
    deadline = pusher.tick()
    assert deadline is not None and deadline > clock.now
    server.fail = None
    pusher.on_batch(_batch(range(2, 4)))
    pusher.tick()
    assert server.pushes == []  # still backing off
    clock.now = deadline
    pusher.tick()
    assert server.offsets() == [0, 1, 2, 3]
    assert server.gaps() == []


# --- the buffer bound ---------------------------------------------------------


def test_overflow_turns_new_samples_into_a_gap_and_counts_them(
    caplog: pytest.LogCaptureFixture,
) -> None:
    server = FakeServer()
    clock = FakeClock()
    one_row = ChannelsOutbox()
    one_row.add_batch(_batch(range(1)), {_KEY: _descriptor()})
    budget = one_row.buffered_bytes * 3  # room for ~3 samples
    pusher = _pusher(server, clock, max_buffer_bytes=budget, linger_seconds=1)
    pusher.on_batch(_batch(range(0, 8)))
    with caplog.at_level("WARNING", logger="testerkit.forward"):
        pusher.tick()
    assert "sample(s) turned into gaps" in caplog.text
    clock.now += 1
    pusher.tick()
    kept = server.offsets()
    gaps = server.gaps()
    assert kept == [0, 1, 2]
    assert gaps == [("ch0", "s1", 3, 7)]  # merged into one gap
    assert pusher.stats.gaps == 1


# --- streams ------------------------------------------------------------------


def test_two_streams_of_one_name_are_two_descriptors_chunks_and_gaps() -> None:
    """Y218 (90), (124): each stream (name + wiring) counts its own offsets, has its own
    descriptor, chunks and gaps, and every document names its wiring and site."""
    outbox = ChannelsOutbox()
    a = _descriptor(instrument_channel="1", uut_pin="TP_A", site_index=1)
    b = _descriptor(instrument_channel="2", uut_pin="TP_B", site_index=2)
    assert a.wiring != b.wiring and (a.site_index, b.site_index) == (1, 2)
    descriptors = {a.key: a, b.key: b}
    for lo in (0, 3):
        for d in (a, b):
            batch = _batch(range(lo, lo + 3), wiring=d.wiring, site_index=d.site_index)
            assert outbox.add_batch(batch, descriptors) == set()
    pushes = [push for push, _ in outbox.pushes()]
    assert sum(push.rows for push in pushes) == 12
    assert [gap for push in pushes for gap in push.gaps] == []
    assert sorted((d.wiring, d.site_index) for p in pushes for d in p.channels) == sorted(
        [(a.wiring, 1), (b.wiring, 2)]
    )
    assert sorted((c.wiring, c.site_index, c.lo, c.hi) for p in pushes for c in p.chunks) == sorted(
        [(a.wiring, 1, 0, 5), (b.wiring, 2, 0, 5)]
    )
    # A replay is judged per stream: stream A's offsets 0..5 are owed, B's too.
    before = sum(push.rows for push in pushes)
    outbox.add_batch(_batch(range(0, 3), wiring=a.wiring, site_index=1), descriptors)
    assert sum(push.rows for push, _ in outbox.pushes()) == before
    # A jump in one stream is that stream's gap alone, carrying its wiring and site.
    outbox.add_batch(_batch(range(9, 10), wiring=b.wiring, site_index=2), descriptors)
    outbox.add_batch(_batch(range(6, 7), wiring=a.wiring, site_index=1), descriptors)
    gaps = [g for push, _ in outbox.pushes() for g in push.gaps]
    assert [(g.wiring, g.site_index, g.lo, g.hi) for g in gaps] == [(b.wiring, 2, 6, 8)]


def test_the_descriptor_wiring_and_site_are_what_the_local_batch_stamps() -> None:
    row = _registry_row(instrument_channel="1", uut_pin="TP_A", site_index=3)
    desc = descriptor_from_registry(row)
    assert desc.site_index == 3
    assert desc.wiring == wiring_tag("dmm", "1", "TP_A", "3")
    assert descriptor_from_registry({**row, "site_index": None}).wiring == wiring_tag(
        "dmm", "1", "TP_A"
    )
    unwired = {**row, "instrument_role": "", "instrument_channel": None, "uut_pin": None}
    assert descriptor_from_registry({**unwired, "site_index": None}).wiring == ""


def test_the_pusher_keys_descriptors_and_attributes_per_stream() -> None:
    server = FakeServer()
    one, two = (_registry_row(instrument_channel=str(n), site_index=n) for n in (1, 2))
    attributes: dict[tuple[str, str], dict[str, Any]] = {
        ("ch0", wiring_tag("dmm", "1", "", "1") or ""): {"gain": 1},
        ("ch0", wiring_tag("dmm", "2", "", "2") or ""): {"gain": 2},
    }
    pusher = _pusher(server, FakeClock(), rows=[one, two], attributes=attributes)
    for n in (1, 2):
        tag = wiring_tag("dmm", str(n), "", str(n)) or ""
        pusher.on_batch(_batch(range(3), wiring=tag, site_index=n))
    pusher.tick()
    sent = {(d.site_index, d.wiring): d.attributes for p in server.pushes for d in p.channels}
    assert sent == {
        (1, wiring_tag("dmm", "1", "", "1")): {"gain": 1},
        (2, wiring_tag("dmm", "2", "", "2")): {"gain": 2},
    }
    assert {(c.site_index, c.wiring) for p in server.pushes for c in p.chunks} == set(sent)


# --- sessions -----------------------------------------------------------------


def test_a_sample_without_a_session_is_skipped_never_sent_as_null(
    caplog: pytest.LogCaptureFixture,
) -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())
    mixed = pa.record_batch(
        {
            "channel_id": ["ch0", "ch0", "ch0"],
            "received_at": [T0] * 3,
            "sampled_at": [None] * 3,
            "value": ["1.0", "2.0", "3.0"],
            "driver_method": ["observe"] * 3,
            "unit": ["V"] * 3,
            "sample_interval_seconds": [None] * 3,
            "session_id": ["s1", None, ""],
            "sample_offset": [0, 1, 2],
            "wiring": [_WIRING] * 3,
            "site_index": [None] * 3,
            "writer_key": ["w1"] * 3,
        },
        schema=sample_schema(),
    )
    pusher.on_batch(mixed)
    pusher.on_batch(_batch(range(0, 1), session=None))
    with caplog.at_level("WARNING", logger="testerkit.forward"):
        pusher.tick()
    assert server.offsets() == [0]
    assert "no session_id" in caplog.text
    body = server.pushes[0].body().decode()
    assert "null" not in json.dumps(json.loads(body)["channels"][0]["session_id"])
    with pytest.raises(ValidationError):
        LiveChannelDescriptor(**{**_descriptor().model_dump(), "session_id": None})


# --- settings and transport ---------------------------------------------------


def test_settings_resolve_flag_then_env_then_default_and_clamp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    names = (
        "TESTERKIT_LIVE_CHANNELS_LINGER_SECONDS",
        "TESTERKIT_LIVE_CHANNELS_MAX_IN_FLIGHT",
        "TESTERKIT_LIVE_CHANNELS_MAX_WRITES",
        "TESTERKIT_LIVE_CHANNELS_CHUNK_MAX_BYTES",
        "TESTERKIT_LIVE_CHANNELS_MAX_BUFFER_BYTES",
        "TESTERKIT_LIVE_CHANNELS_DESCRIPTOR_REFRESH_SECONDS",
    )
    for name in names:
        monkeypatch.delenv(name, raising=False)
    d = LiveChannelsSettings.resolve()
    assert (d.linger_seconds, d.max_in_flight, d.max_writes_per_push) == (1.0, 1, 400)
    assert (d.chunk_max_bytes, d.max_buffer_bytes) == (512 * 1024, 32 * 1024 * 1024)
    assert d.descriptor_refresh_seconds == 1.0

    monkeypatch.setenv("TESTERKIT_LIVE_CHANNELS_LINGER_SECONDS", "0.25")
    monkeypatch.setenv("TESTERKIT_LIVE_CHANNELS_MAX_WRITES", "99999")
    monkeypatch.setenv("TESTERKIT_LIVE_CHANNELS_CHUNK_MAX_BYTES", "2000000")
    monkeypatch.setenv("TESTERKIT_LIVE_CHANNELS_MAX_BUFFER_BYTES", "5000")
    monkeypatch.setenv("TESTERKIT_LIVE_CHANNELS_DESCRIPTOR_REFRESH_SECONDS", "0.02")
    env = LiveChannelsSettings.resolve()
    assert (env.linger_seconds, env.max_writes_per_push) == (0.25, 400)
    assert (env.chunk_max_bytes, env.max_buffer_bytes) == (512 * 1024, 5000)
    assert env.descriptor_refresh_seconds == 0.02
    flagged = LiveChannelsSettings.resolve(
        linger_seconds=0.005, chunk_max_bytes=4096, max_in_flight=3
    )
    assert (flagged.linger_seconds, flagged.chunk_max_bytes, flagged.max_in_flight) == (
        0.005,
        4096,
        3,
    )
    monkeypatch.setenv("TESTERKIT_LIVE_CHANNELS_LINGER_SECONDS", "junk")
    assert LiveChannelsSettings.resolve().linger_seconds == 1.0


def test_the_default_channels_linger_is_one_second() -> None:
    server, clock = FakeServer(), FakeClock()
    pusher = _pusher(server, clock, linger_seconds=1)  # the production default, spelled out
    assert LiveChannelsSettings().linger_seconds == 1.0
    pusher.on_batch(_batch(range(3)))
    start = clock.now
    deadline = pusher.tick()
    assert server.pushes == [] and deadline == pytest.approx(start + 1.0)
    clock.now = start + 1.0
    pusher.tick()
    assert len(server.pushes) == 1


def test_explicit_zero_channels_linger_is_honoured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_LIVE_CHANNELS_LINGER_SECONDS", "0.3")
    assert LiveChannelsSettings.resolve(linger_seconds=0).linger_seconds == 0.0  # flag 0 beats env
    monkeypatch.setenv("TESTERKIT_LIVE_CHANNELS_LINGER_SECONDS", "0")
    assert LiveChannelsSettings.resolve().linger_seconds == 0.0  # env 0 beats the default


def test_post_live_channels_hits_the_live_route(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    class _Resp:
        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def read(self) -> bytes:
            return b'{"written": 2, "chunks": 1, "skipped": 0}'

    def fake_urlopen(req: Any, timeout: float) -> _Resp:
        seen["url"], seen["auth"], seen["body"] = req.full_url, req.headers, req.data
        return _Resp()

    monkeypatch.setattr(forward_cmd.urllib.request, "urlopen", fake_urlopen)
    outbox = ChannelsOutbox()
    outbox.add_batch(_batch(range(2)), {_KEY: _descriptor()})
    push = outbox.pushes()[0][0]
    resp = forward_cmd._post_live_channels("https://srv/", "tok", push, timeout=5)
    assert seen["url"] == "https://srv/ingest/live/channels"
    assert seen["auth"]["Authorization"] == "Bearer tok"
    assert seen["body"] == push.body()
    assert (resp.written, resp.chunks, resp.skipped) == (2, 1, 0)


def test_attach_holds_the_daemon_for_the_subscription_and_releases_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    class _Client:
        def __init__(self, location: str) -> None:
            calls.append(f"connect {location}")

        def on_channel_batch(self, channel_id: str, callback: Any) -> Any:
            calls.append(f"subscribe {channel_id}")
            return lambda: calls.append("unsubscribe")

        def close(self) -> None:
            calls.append("close")

    monkeypatch.setattr(
        forward_cmd.flight_manager,
        "acquire",
        lambda d: calls.append("acquire") or "grpc://x",
    )
    monkeypatch.setattr(forward_cmd.flight_manager, "release", lambda d: calls.append("release"))
    monkeypatch.setattr(forward_cmd, "ChannelClient", _Client)
    pusher = ChannelsLivePusher(FakeServer(), Path("unused"))
    pusher.attach()
    pusher.stop()
    assert calls == [
        "acquire",
        "connect grpc://x",
        "subscribe *",
        "unsubscribe",
        "close",
        "release",
    ]
