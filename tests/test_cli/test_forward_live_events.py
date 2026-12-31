"""Live events (docs/48 D24): the bench side of ``POST /ingest/live/events``.

Drives ``EventsLivePusher`` with a fake clock and a fake server — no daemon, no network.
``on_event`` is fed exactly what ``EventStore.on_event`` delivers to a separate-process
subscriber: the parsed event JSON with the column-level ``writer_key`` / ``event_offset``
merged on.
"""

from __future__ import annotations

import json
import urllib.error
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest
from pydantic import ValidationError

from testerkit.cli import forward_cmd
from testerkit.cli.forward_cmd import EventsLivePusher, LiveEventsSettings
from testerkit.data.live_events import (
    MAX_BODY_BYTES,
    MAX_EVENTS_PER_PUSH,
    EventsOutbox,
    LiveEventEnvelope,
    LiveEventsPush,
    LiveEventsResponse,
    event_envelope,
    is_eligible,
)
from testerkit.replication import EVENT_WAL_SCHEMA, read_segments

T0 = datetime(2026, 10, 3, 12, 0, tzinfo=UTC)
ENVELOPE_FIELDS = {
    "id",
    "event_type",
    "occurred_at",
    "received_at",
    "session_id",
    "run_id",
    "writer_key",
    "event_offset",
}


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeServer:
    def __init__(self) -> None:
        self.pushes: list[LiveEventsPush] = []
        self.fail: Exception | None = None
        self.on_post: Any = None

    def __call__(self, push: LiveEventsPush) -> LiveEventsResponse:
        if self.on_post is not None:
            self.on_post(push)
        if self.fail is not None:
            raise self.fail
        self.pushes.append(push)
        return LiveEventsResponse(written=len(push.events))

    def ids(self) -> list[str]:
        return [e.id for p in self.pushes for e in p.events]


def _evt(i: int, *, writer: str | None = "w0", offset: int | None = None, **over: Any) -> dict:
    evt: dict[str, Any] = {
        "id": f"e{i}",
        "event_type": over.pop("event_type", "step.ended"),
        "occurred_at": T0.isoformat(),
        "received_at": T0.isoformat(),
        "session_id": "s1",
        "run_id": "r1",
        "writer_key": writer,
        "event_offset": i if offset is None else offset,
        "payload_field": "not forwarded",
    }
    evt.update(over)
    return evt


def _pusher(
    server: FakeServer,
    clock: FakeClock,
    *,
    cursor: dict[str, int] | None = None,
    **settings: Any,
) -> EventsLivePusher:
    return EventsLivePusher(
        server,
        durable_cursor=lambda: cursor or {},
        settings=LiveEventsSettings(**settings),
        clock=clock,
        perf=lambda: 0.0,
    )


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("http://x", code, "err", {}, None)  # type: ignore[arg-type]


# --- eligibility parity with the durable path --------------------------------


def test_eligibility_matches_the_durable_forward(tmp_path: Path) -> None:
    rows = [
        ("ok0", "w0", 0, "run.started"),
        ("ok1", "w0", 1, "run.materialized"),  # every event type is forwarded
        ("nooff", "w0", None, "step.ended"),  # no event_offset: never forwarded
        ("ok2", "w1", 0, "measurement.recorded"),
    ]
    n = len(rows)
    data: dict[str, list[object]] = {name: [None] * n for name in EVENT_WAL_SCHEMA.names}
    data["id"] = [r[0] for r in rows]
    data["writer_key"] = [r[1] for r in rows]
    data["event_offset"] = [r[2] for r in rows]
    data["event_type"] = [r[3] for r in rows]
    data["occurred_at"] = [T0] * n
    data["received_at"] = [T0] * n
    data["session_id"] = ["s1"] * n
    data["json"] = ["{}"] * n
    seg = tmp_path / "2026-10-03" / "seg.arrow"
    seg.parent.mkdir(parents=True)
    table = pa.table(data, schema=EVENT_WAL_SCHEMA)
    with pa.OSFile(str(seg), "wb") as sink, ipc.new_stream(sink, EVENT_WAL_SCHEMA) as w:
        w.write_table(table)

    durable = read_segments(tmp_path, cursor={})
    assert durable is not None
    durable_ids = set(durable.column("id").to_pylist())

    live_ids = set()
    for rec in table.to_pylist():
        if is_eligible(rec):
            live_ids.add(event_envelope(rec).id)
    assert live_ids == durable_ids == {"ok0", "ok1", "ok2"}


def test_an_event_without_writer_key_or_offset_is_not_sent() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())
    pusher.on_event(_evt(0, writer=None))
    pusher.on_event(_evt(1, offset=None) | {"event_offset": None})
    pusher.on_event(_evt(2, event_type="run.materialized"))
    pusher.tick()
    assert server.ids() == ["e2"]


# --- payload exactness --------------------------------------------------------


def test_the_body_carries_the_envelope_only_with_local_names() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())
    pusher.on_event(_evt(3, run_id=None))
    pusher.tick()

    body = json.loads(server.pushes[0].body())
    assert set(body) == {"v", "events"} and body["v"] == 1
    (sent,) = body["events"]
    assert set(sent) == ENVELOPE_FIELDS
    assert sent["id"] == "e3" and sent["event_offset"] == 3 and sent["run_id"] is None
    assert sent["occurred_at"].endswith("Z") or "+00:00" in sent["occurred_at"]


def test_wire_models_forbid_extra_fields_and_naive_times() -> None:
    good = event_envelope(_evt(0)).model_dump()
    with pytest.raises(ValidationError):
        LiveEventEnvelope.model_validate({**good, "payload": "x"})
    with pytest.raises(ValidationError):
        LiveEventsPush.model_validate({"v": 1, "events": [], "extra": 1})
    with pytest.raises(ValidationError):
        LiveEventEnvelope(**{**good, "event_offset": -1})
    # a datetime without a zone is read as UTC (the local log stamps UTC)
    naive = event_envelope(_evt(0, occurred_at="2026-10-03T12:00:00"))
    assert naive.occurred_at.tzinfo is not None


# --- coalescing, caps, linger -------------------------------------------------


def test_arrivals_during_an_in_flight_send_coalesce_into_one_follow_up() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())
    pusher.on_event(_evt(0))

    def during_first_send(push: LiveEventsPush) -> None:
        if not server.pushes:
            pusher.on_event(_evt(1))
            pusher.on_event(_evt(2))

    server.on_post = during_first_send
    pusher.tick()
    pusher.tick()

    assert [[e.id for e in p.events] for p in server.pushes] == [["e0"], ["e1", "e2"]]


def test_requests_split_at_the_event_cap_and_the_byte_cap() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock(), max_writes_per_push=3)
    for i in range(7):
        pusher.on_event(_evt(i))
    pusher.tick()
    assert [len(p.events) for p in server.pushes] == [3, 3, 1]

    outbox = EventsOutbox()
    for i in range(5):
        outbox.add(event_envelope(_evt(i)))
    one = len(outbox.pushes(max_events=1)[0][0].body())
    parts = outbox.pushes(max_body_bytes=one + 10)  # room for one event per request
    assert [c for _, c in parts] == [1, 1, 1, 1, 1]
    assert all(len(p.body()) <= one + 10 for p, _ in parts)


def test_the_default_caps_are_the_servers() -> None:
    assert (MAX_EVENTS_PER_PUSH, MAX_BODY_BYTES) == (400, 4 * 1024 * 1024)
    server = FakeServer()
    pusher = _pusher(server, FakeClock())
    for i in range(401):
        pusher.on_event(_evt(i))
    pusher.tick()
    assert [len(p.events) for p in server.pushes] == [400, 1]


def test_linger_waits_then_packs() -> None:
    server = FakeServer()
    clock = FakeClock()
    pusher = _pusher(server, clock, linger_seconds=0.5)
    pusher.on_event(_evt(0))
    deadline = pusher.tick()
    assert server.pushes == [] and deadline == pytest.approx(clock.now + 0.5)
    pusher.on_event(_evt(1))
    clock.now += 0.5
    pusher.tick()
    assert [len(p.events) for p in server.pushes] == [2]


def test_idle_loop_sleeps_with_no_timeout() -> None:
    assert _pusher(FakeServer(), FakeClock()).tick() is None


# --- failures -----------------------------------------------------------------


def test_a_404_drops_the_updates_instead_of_retrying() -> None:
    server = FakeServer()
    server.fail = _http_error(404)
    pusher = _pusher(server, FakeClock())
    pusher.on_event(_evt(0))
    assert pusher.tick() is None
    server.fail = None
    assert pusher.tick() is None
    assert server.pushes == []
    assert pusher.stats.failures == 1


def test_a_failed_send_keeps_everything_and_retries_after_a_backoff() -> None:
    server = FakeServer()
    clock = FakeClock()
    pusher = _pusher(server, clock)
    server.fail = _http_error(503)
    pusher.on_event(_evt(0))
    deadline = pusher.tick()
    assert deadline is not None and deadline > clock.now
    server.fail = None
    pusher.on_event(_evt(1))
    pusher.tick()
    assert server.pushes == []  # still backing off
    clock.now = deadline
    pusher.tick()
    assert server.ids() == ["e0", "e1"]


# --- the durable cursor and the buffer bound ----------------------------------


def test_events_covered_by_the_durable_cursor_are_dropped_before_sending() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock(), cursor={"w0": 1})
    for i in range(4):
        pusher.on_event(_evt(i))
    pusher.on_event(_evt(0, writer="w1"))  # another writer is unaffected
    pusher.tick()
    assert server.ids() == ["e2", "e3", "e0"]
    assert pusher.stats.covered == 2


def test_overflow_drops_the_oldest_pending_and_counts_them(
    caplog: pytest.LogCaptureFixture,
) -> None:
    server = FakeServer()
    clock = FakeClock()
    pusher = _pusher(server, clock, max_buffer=3, linger_seconds=1)
    for i in range(5):
        pusher.on_event(_evt(i))
    with caplog.at_level("WARNING", logger="testerkit.forward"):
        pusher.tick()
    assert "2 pending event(s) dropped" in caplog.text
    clock.now += 1
    pusher.tick()
    assert server.ids() == ["e2", "e3", "e4"]


# --- settings -----------------------------------------------------------------


def test_settings_resolve_flag_then_env_then_default_and_clamp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (
        "TESTERKIT_LIVE_EVENTS_LINGER_SECONDS",
        "TESTERKIT_LIVE_EVENTS_MAX_IN_FLIGHT",
        "TESTERKIT_LIVE_EVENTS_MAX_WRITES",
        "TESTERKIT_LIVE_EVENTS_MAX_BODY_BYTES",
        "TESTERKIT_LIVE_EVENTS_MAX_BUFFER",
    ):
        monkeypatch.delenv(name, raising=False)
    d = LiveEventsSettings.resolve()
    assert (d.linger_seconds, d.max_in_flight, d.max_writes_per_push) == (0.0, 1, 400)
    assert (d.max_body_bytes, d.max_buffer) == (4 * 1024 * 1024, 10_000)

    monkeypatch.setenv("TESTERKIT_LIVE_EVENTS_LINGER_SECONDS", "0.25")
    monkeypatch.setenv("TESTERKIT_LIVE_EVENTS_MAX_WRITES", "99999")
    monkeypatch.setenv("TESTERKIT_LIVE_EVENTS_MAX_BODY_BYTES", "1000")
    monkeypatch.setenv("TESTERKIT_LIVE_EVENTS_MAX_BUFFER", "50")
    env = LiveEventsSettings.resolve()
    assert (env.linger_seconds, env.max_writes_per_push) == (0.25, 400)
    assert (env.max_body_bytes, env.max_buffer) == (1000, 50)
    assert LiveEventsSettings.resolve(linger_seconds=0.005, max_buffer=7).max_buffer == 7
    assert LiveEventsSettings.resolve(linger_seconds=0).linger_seconds == 0  # explicit 0 beats env
    monkeypatch.setenv("TESTERKIT_LIVE_EVENTS_LINGER_SECONDS", "0")
    assert LiveEventsSettings.resolve().linger_seconds == 0
    monkeypatch.setenv("TESTERKIT_LIVE_EVENTS_LINGER_SECONDS", "junk")
    assert LiveEventsSettings.resolve().linger_seconds == 0  # junk falls through to the default


def test_post_live_events_hits_the_live_route(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    class _Resp:
        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def read(self) -> bytes:
            return b'{"written": 1, "skipped": 0}'

    def fake_urlopen(req: Any, timeout: float) -> _Resp:
        seen["url"], seen["auth"], seen["body"] = req.full_url, req.headers, req.data
        return _Resp()

    monkeypatch.setattr(forward_cmd.urllib.request, "urlopen", fake_urlopen)
    push = LiveEventsPush(events=[event_envelope(_evt(0))])
    resp = forward_cmd._post_live_events("https://srv/", "tok", push, timeout=5)
    assert seen["url"] == "https://srv/ingest/live/events"
    assert seen["auth"]["Authorization"] == "Bearer tok"
    assert seen["body"] == push.body()
    assert (resp.written, resp.skipped) == (1, 0)


def test_an_event_without_a_session_is_a_bug_and_is_skipped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    for bad in (None, ""):
        with pytest.raises(ValueError, match="session_id"):
            event_envelope(_evt(0, session_id=bad))
    with pytest.raises(ValidationError):
        LiveEventEnvelope(**{**event_envelope(_evt(0)).model_dump(), "session_id": None})
    server = FakeServer()
    pusher = _pusher(server, FakeClock())
    pusher.on_event(_evt(0, session_id=None))
    pusher.on_event(_evt(1))
    with caplog.at_level("WARNING", logger="testerkit.forward"):
        pusher.tick()
    assert server.ids() == ["e1"]
    assert "session_id" in caplog.text
