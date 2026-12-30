"""Live files (docs/48 D24): the bench side of ``POST /ingest/live/files``.

Drives ``FilesLivePusher`` with a fake clock and a fake server — no daemon, no network.
The three intake methods are fed exactly what the bench's existing signals deliver: a
files-catalog row (discrete), ``file.started`` / ``file.ended`` events and daemon frames
(streams). One test at the bottom runs the real catalog fan-out end to end.
"""

from __future__ import annotations

import base64
import io
import json
import time
import urllib.error
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from testerkit.cli import forward_cmd
from testerkit.cli.forward_cmd import (
    FilesLivePusher,
    LiveFilesSettings,
    file_blob_multipart,
)
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.files.models import FileArtifactMetadata
from testerkit.data.files.store import FileStore
from testerkit.data.live_files import (
    MAX_CHUNK_BYTES,
    FilesOutbox,
    LiveFileChunk,
    LiveFileDoc,
    LiveFileGap,
    LiveFilesPush,
    LiveFilesResponse,
)
from testerkit.replication import read_new_file_records

SESSION = "11111111-1111-1111-1111-111111111111"
FID = "22222222-2222-2222-2222-222222222222"
URI = f"file://2026-10-03/{SESSION}/cap.bin"
DOC_FIELDS = {
    "kind",
    "state",
    "uri",
    "name",
    "mime",
    "extension",
    "format",
    "size_bytes",
    "session_id",
    "run_id",
    "instrument_role",
    "instrument_resource_name",
    "attributes",
    "created_at",
}


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeServer:
    def __init__(self) -> None:
        self.pushes: list[LiveFilesPush] = []
        self.fail: Exception | None = None
        self.on_post: Any = None

    def __call__(self, push: LiveFilesPush) -> LiveFilesResponse:
        if self.on_post is not None:
            self.on_post(push)
        if self.fail is not None:
            raise self.fail
        self.pushes.append(push)
        return LiveFilesResponse(written=push.docs)


def _pusher(
    server: FakeServer,
    clock: FakeClock,
    *,
    sent: set[str] | None = None,
    files_dir: Path | None = None,
    **settings: Any,
) -> FilesLivePusher:
    return FilesLivePusher(
        server,
        files_dir or resolve_data_dir() / "files",
        durable_sent=lambda: set() if sent is None else sent,
        settings=LiveFilesSettings(**settings),
        clock=clock,
        perf=lambda: 0.0,
    )


def _row(uri: str = URI, session: str | None = SESSION, **over: Any) -> dict[str, Any]:
    return {
        "uri": uri,
        "session_id": session,
        "run_id": "run-1",
        "name": uri.rsplit("/", 1)[-1],
        "path": f"2026-10-03/{session}/{uri.rsplit('/', 1)[-1]}",
        "mime": "application/octet-stream",
        "extension": ".bin",
        "size_bytes": 5,
        "instrument_role": "dmm",
        "instrument_resource_name": "TCPIP::1",
        "created_at": datetime(2026, 10, 3, 12, 0, tzinfo=UTC),
        "attributes": json.dumps({"k": 1}),
        **over,
    }


def _started(file_id: str = FID, session: str = SESSION) -> dict[str, Any]:
    return {
        "event_type": "file.started",
        "file_id": file_id,
        "session_id": session,
        "run_id": "run-1",
        "name": "cap",
        "format": "raw",
        "occurred_at": "2026-10-03T12:00:00+00:00",
    }


def _ended(file_id: str = FID, size: int | None = None, uri: str = URI) -> dict[str, Any]:
    return {
        "event_type": "file.ended",
        "file_id": file_id,
        "session_id": SESSION,
        "uri": uri,
        "size_bytes": size,
        "occurred_at": "2026-10-03T12:00:05+00:00",
    }


def _frame(
    offset: int, data: bytes | None, *, length: int | None = None, file_id: str = FID
) -> dict[str, Any]:
    n = len(data) if data is not None else length
    return {"file_id": file_id, "uri": URI, "byte_offset": offset, "length": n, "payload": data}


def _http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("http://x", code, "err", None, io.BytesIO(b""))  # type: ignore[arg-type]


def _all(server: FakeServer) -> tuple[list[LiveFileDoc], list[LiveFileChunk], list[LiveFileGap]]:
    return (
        [f for p in server.pushes for f in p.files],
        [c for p in server.pushes for c in p.chunks],
        [g for p in server.pushes for g in p.gaps],
    )


# --- discrete -----------------------------------------------------------------


def test_a_catalog_row_becomes_one_on_bench_entry() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())

    pusher.on_catalog_row(_row())
    assert pusher.tick() is None

    (push,) = server.pushes
    body = json.loads(push.body())
    assert body["v"] == 1
    assert body["chunks"] == [] and body["gaps"] == []
    (doc,) = body["files"]
    assert set(doc) <= DOC_FIELDS
    assert doc["kind"] == "discrete" and doc["state"] == "on_bench"
    assert doc["uri"] == URI
    assert "file_id" not in doc and "step_path" not in doc and "path" not in doc
    assert doc["name"] == "cap.bin"
    assert doc["mime"] == "application/octet-stream"
    assert doc["extension"] == ".bin"
    assert doc["format"] is None
    assert doc["size_bytes"] == 5
    assert doc["session_id"] == SESSION
    assert doc["run_id"] == "run-1"
    assert (doc["instrument_role"], doc["instrument_resource_name"]) == ("dmm", "TCPIP::1")
    assert doc["attributes"] == {"k": 1}
    created = datetime.fromisoformat(doc["created_at"])
    assert created.tzinfo is not None and created == datetime(2026, 10, 3, 12, tzinfo=UTC)


def test_a_uri_already_in_the_durable_cursor_is_not_announced() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock(), sent={URI})

    pusher.on_catalog_row(_row())
    pusher.tick()

    assert server.pushes == []


# --- streams ------------------------------------------------------------------


def test_stream_start_frames_end() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())

    pusher.on_event(_started())
    pusher.on_frame(_frame(0, b"abc"))
    pusher.on_frame(_frame(3, b"defg"))
    pusher.on_event(_ended(size=7))
    assert pusher.tick() is None

    docs, chunks, gaps = _all(server)
    streaming, ended = docs
    assert (streaming.kind, streaming.state, streaming.uri) == ("stream", "streaming", URI)
    assert streaming.name == "cap" and streaming.format == "raw"
    assert streaming.run_id == "run-1" and streaming.session_id == SESSION
    assert (ended.state, ended.uri, ended.size_bytes) == ("ended", URI, 7)
    (chunk,) = chunks  # contiguous frames coalesce
    assert (chunk.lo, chunk.hi) == (0, 7)
    assert base64.b64decode(chunk.data or "") == b"abcdefg"
    assert gaps == []


def test_a_tdms_like_frame_is_a_progress_chunk_without_data() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())

    pusher.on_event(_started())
    pusher.on_frame(_frame(0, None, length=100))
    pusher.on_frame(_frame(100, None, length=50))
    pusher.tick()

    _, chunks, _ = _all(server)
    (chunk,) = chunks
    assert (chunk.lo, chunk.hi, chunk.data) == (0, 150, None)
    assert json.loads(server.pushes[0].body())["chunks"][0]["data"] is None


def test_a_skipped_range_is_sent_as_a_gap() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())

    pusher.on_event(_started())
    pusher.on_frame(_frame(0, b"abc"))
    pusher.on_frame(_frame(10, b"xyz"))  # frames [3, 10) were dropped by the daemon ring
    pusher.tick()

    _, chunks, gaps = _all(server)
    assert [(c.lo, c.hi) for c in chunks] == [(0, 3), (10, 13)]
    assert [(g.uri, g.lo, g.hi) for g in gaps] == [(URI, 3, 10)]


def test_frames_that_beat_their_started_event_are_held_until_it_names_the_session() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())

    pusher.on_frame(_frame(0, b"abc"))  # separate streams: the frame (with the uri) can win
    pusher.on_frame(_frame(3, b"def"))
    pusher.tick()
    assert server.pushes == []  # nothing is sent without a session

    pusher.on_event(_started())  # FileStarted carries the session
    pusher.tick()
    docs, chunks, _ = _all(server)
    assert [d.state for d in docs] == ["streaming"]
    assert (docs[0].uri, docs[0].session_id, docs[0].name, docs[0].format) == (
        URI,
        SESSION,
        "cap",
        "raw",
    )
    assert [(c.uri, c.lo, c.hi) for c in chunks] == [(URI, 0, 6)]


def test_held_frames_over_the_buffer_bound_become_a_gap() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock(), max_buffer_bytes=4)
    pusher.on_frame(_frame(0, b"abc"))
    pusher.on_frame(_frame(3, b"def"))  # over the bound: dropped
    pusher.on_frame(_frame(6, b"g"))
    pusher.on_event(_started())
    pusher.tick()
    _, chunks, gaps = _all(server)
    assert [(c.lo, c.hi) for c in chunks] == [(0, 3), (6, 7)]
    assert [(g.lo, g.hi) for g in gaps] == [(3, 6)]


def test_an_ended_event_with_the_session_releases_held_frames() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())
    pusher.on_frame(_frame(0, b"abc"))
    pusher.on_event(_ended(size=3))
    pusher.tick()
    docs, chunks, _ = _all(server)
    assert [d.state for d in docs] == ["streaming", "ended"]
    assert all(d.session_id == SESSION for d in docs) and len(chunks) == 1


def test_a_stream_that_never_learns_its_session_is_skipped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    server = FakeServer()
    clock = FakeClock()
    pusher = _pusher(server, clock)
    pusher.on_frame(_frame(0, b"abc"))
    pusher.on_event(_ended(size=3) | {"session_id": None})
    with caplog.at_level("WARNING", logger="testerkit.forward"):
        pusher.tick()
        clock.now += 3  # past the ended grace
        pusher.tick()
    assert server.pushes == [] and "no session_id" in caplog.text


def test_ended_waits_for_frames_still_in_flight_then_reports_a_gap() -> None:
    server = FakeServer()
    clock = FakeClock()
    pusher = _pusher(server, clock)

    pusher.on_event(_started())
    pusher.on_frame(_frame(0, b"abc"))
    pusher.on_event(_ended(size=10))
    deadline = pusher.tick()
    assert deadline is not None and deadline > clock.now  # waiting for 7 more bytes
    assert [d.state for d in _all(server)[0]] == ["streaming"]

    pusher.on_frame(_frame(3, b"defghij"))  # they arrive: no gap
    pusher.tick()
    docs, chunks, gaps = _all(server)
    assert docs[-1].state == "ended" and gaps == []
    assert [(c.lo, c.hi) for c in chunks] == [(0, 3), (3, 10)]


def test_ended_after_the_grace_with_missing_frames_reports_the_gap() -> None:
    server = FakeServer()
    clock = FakeClock()
    pusher = _pusher(server, clock)

    pusher.on_event(_started())
    pusher.on_frame(_frame(0, b"abc"))
    pusher.on_event(_ended(size=10))
    deadline = pusher.tick()
    assert deadline is not None
    clock.now = deadline + 0.1
    assert pusher.tick() is None

    docs, _, gaps = _all(server)
    assert docs[-1].state == "ended" and docs[-1].size_bytes == 10
    assert [(g.lo, g.hi) for g in gaps] == [(3, 10)]


def test_a_streamed_files_catalog_row_is_its_ended_entrys_columns_not_a_discrete_entry() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())

    pusher.on_event(_started())
    pusher.on_frame(_frame(0, b"abc"))
    pusher.on_catalog_row(_row(size_bytes=3))  # the sink catalogs at close, before FileEnded
    pusher.on_event(_ended(size=3))
    pusher.tick()

    docs, _, _ = _all(server)
    assert [(d.kind, d.state) for d in docs] == [
        ("stream", "streaming"),
        ("stream", "ended"),
        ("stream", "ended"),
    ]
    assert docs[1].size_bytes == 3
    assert (docs[2].extension, docs[2].instrument_role, docs[2].attributes) == (
        ".bin",
        "dmm",
        {"k": 1},
    )
    assert docs[2].format is None


def test_a_catalog_row_after_the_stream_ended_still_completes_it() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())

    pusher.on_frame(_frame(0, b"abc"))
    pusher.on_event(_ended(size=3))
    pusher.on_catalog_row(_row(size_bytes=3))
    pusher.tick()

    docs, _, _ = _all(server)
    assert [(d.kind, d.state) for d in docs] == [
        ("stream", "streaming"),
        ("stream", "ended"),
        ("stream", "ended"),
    ]


def test_frames_of_a_file_already_sent_discrete_are_ignored() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())

    pusher.on_catalog_row(_row())
    pusher.on_frame(_frame(0, b"abc"))
    pusher.tick()

    docs, chunks, _ = _all(server)
    assert [d.kind for d in docs] == ["discrete"] and chunks == []


def test_an_ended_with_no_frames_seen_still_names_the_file() -> None:
    server, clock = FakeServer(), FakeClock()
    pusher = _pusher(server, clock)

    pusher.on_event(_started())
    pusher.on_event(_ended(size=4))
    deadline = pusher.tick()
    assert deadline is not None
    clock.now = deadline + 0.1
    pusher.tick()

    docs, _, gaps = _all(server)
    assert [d.state for d in docs] == ["streaming", "ended"]
    assert docs[1].uri == URI and docs[1].size_bytes == 4
    assert [(g.lo, g.hi) for g in gaps] == [(0, 4)]


# --- batching -----------------------------------------------------------------


def test_arrivals_during_an_in_flight_send_coalesce_into_one_follow_up() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())
    pusher.on_event(_started())
    pusher.on_frame(_frame(0, b"aa"))

    def during_first_send(push: LiveFilesPush) -> None:
        if not server.pushes:
            pusher.on_frame(_frame(2, b"bb"))
            pusher.on_frame(_frame(4, b"cc"))

    server.on_post = during_first_send
    pusher.tick()
    pusher.tick()

    assert len(server.pushes) == 2
    (chunk,) = server.pushes[1].chunks
    assert (chunk.lo, chunk.hi) == (2, 6)
    assert base64.b64decode(chunk.data or "") == b"bbcc"


def test_chunks_split_at_the_chunk_cap() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock(), chunk_max_bytes=4)

    pusher.on_event(_started())
    pusher.on_frame(_frame(0, b"0123456789"))
    pusher.tick()

    _, chunks, _ = _all(server)
    assert [(c.lo, c.hi) for c in chunks] == [(0, 4), (4, 8), (8, 10)]
    assert b"".join(base64.b64decode(c.data or "") for c in chunks) == b"0123456789"


def test_requests_split_at_the_document_cap_and_the_byte_cap() -> None:
    outbox = FilesOutbox(chunk_max_bytes=1000)
    for _ in range(5):
        outbox.add_doc(
            LiveFileDoc(
                kind="discrete",
                state="on_bench",
                uri="file://d/s/a",
                session_id="s",
                created_at=datetime.now(UTC),
            )
        )
    by_docs = outbox.pushes(max_docs=2)
    assert [p.docs for p, _ in by_docs] == [2, 2, 1]
    assert [n for _, n in by_docs] == [2, 2, 1]
    one = len(by_docs[0][0].body())
    by_bytes = outbox.pushes(max_docs=400, max_body_bytes=one)
    assert all(p.docs <= 2 for p, _ in by_bytes)
    assert sum(p.docs for p, _ in by_bytes) == 5


def test_the_default_caps_are_the_servers() -> None:
    outbox = FilesOutbox()
    for i in range(401):
        outbox.add_doc(
            LiveFileDoc(
                kind="discrete",
                state="on_bench",
                uri=f"file://d/s/{i}",
                session_id="s",
                created_at=datetime.now(UTC),
            )
        )
    first, second = (p for p, _ in outbox.pushes())
    assert (first.docs, second.docs) == (400, 1)
    assert LiveFilesSettings().chunk_max_bytes == MAX_CHUNK_BYTES == 512 * 1024


def test_the_new_settings_resolve_and_take_effect(monkeypatch: pytest.MonkeyPatch) -> None:
    for n in ("ENDED_GRACE_SECONDS", "MAX_BUFFER_BYTES"):
        monkeypatch.delenv(f"TESTERKIT_LIVE_FILES_{n}", raising=False)
    d = LiveFilesSettings.resolve()
    assert (d.ended_grace_seconds, d.max_buffer_bytes) == (2.0, 32 * 1024**2)
    monkeypatch.setenv("TESTERKIT_LIVE_FILES_ENDED_GRACE_SECONDS", "0.5")
    assert LiveFilesSettings.resolve().ended_grace_seconds == 0.5

    # grace is the one-shot deadline, from settings
    server, clock = FakeServer(), FakeClock()
    pusher = _pusher(server, clock, ended_grace_seconds=7.0)
    pusher.on_event(_started())
    pusher.on_frame(_frame(0, b"abc"))
    pusher.on_event(_ended(size=10))
    assert pusher.tick() == pytest.approx(clock.now + 7.0)

    # buffer bound: overflow counted
    pusher = _pusher(FakeServer(), FakeClock(), max_buffer_bytes=4)
    pusher.on_event(_started())
    pusher.on_frame(_frame(0, b"abc"))
    pusher.on_frame(_frame(3, b"defgh"))
    pusher.tick()
    assert pusher._outbox.overflowed == 1


def test_a_chunk_over_the_buffer_bound_becomes_a_gap() -> None:
    outbox = FilesOutbox(max_buffer_bytes=4)
    outbox.add_chunk(URI, 0, 3, b"abc")
    outbox.add_chunk(URI, 3, 8, b"defgh")  # would exceed the bound: bytes dropped, range kept
    assert outbox.overflowed == 1
    (push,) = (p for p, _ in outbox.pushes())
    assert [(c.lo, c.hi) for c in push.chunks] == [(0, 3)]
    assert [(g.lo, g.hi) for g in push.gaps] == [(3, 8)]


def test_linger_waits_then_packs() -> None:
    server = FakeServer()
    clock = FakeClock()
    pusher = _pusher(server, clock, linger_seconds=0.5)

    pusher.on_catalog_row(_row())
    deadline = pusher.tick()
    assert server.pushes == [] and deadline == pytest.approx(clock.now + 0.5)
    pusher.on_catalog_row(_row(uri="file://2026-10-03/s/b.bin"))
    clock.now += 0.5
    pusher.tick()

    assert len(server.pushes) == 1 and len(server.pushes[0].files) == 2


# --- failure handling ---------------------------------------------------------


def test_a_failed_send_keeps_everything_and_retries_after_a_backoff() -> None:
    server = FakeServer()
    clock = FakeClock()
    pusher = _pusher(server, clock)
    pusher.on_event(_started())
    pusher.on_frame(_frame(0, b"abc"))

    server.fail = _http_error(500)
    retry_at = pusher.tick()
    assert retry_at is not None and retry_at > clock.now
    assert pusher.stats.failures == 1

    server.fail = None
    clock.now = retry_at
    pusher.tick()

    docs, chunks, _ = _all(server)
    assert docs[0].state == "streaming" and len(chunks) == 1


def test_a_404_drops_the_updates_instead_of_retrying() -> None:
    server = FakeServer()
    server.fail = _http_error(404)
    pusher = _pusher(server, FakeClock())

    pusher.on_catalog_row(_row())
    assert pusher.tick() is None

    server.fail = None
    assert pusher.tick() is None
    assert server.pushes == []


def test_idle_loop_sleeps_with_no_timeout() -> None:
    assert _pusher(FakeServer(), FakeClock()).tick() is None


# --- the wire contract --------------------------------------------------------


def test_wire_models_forbid_extra_fields() -> None:
    now = datetime.now(UTC)
    with pytest.raises(ValidationError):
        LiveFileDoc.model_validate(
            {"kind": "discrete", "state": "on_bench", "uri": "u", "created_at": now, "sha256": "x"}
        )
    with pytest.raises(ValidationError):
        LiveFileChunk.model_validate({"uri": "f", "lo": 0, "hi": 1, "extra": 1})
    with pytest.raises(ValidationError):
        LiveFileGap.model_validate({"uri": "f", "lo": 0, "hi": 1, "data": None})
    with pytest.raises(ValidationError):
        LiveFilesPush.model_validate({"v": 1, "entries": []})
    with pytest.raises(ValidationError):  # a naive timestamp is not timezone-aware
        LiveFileDoc.model_validate(
            {
                "kind": "discrete",
                "state": "on_bench",
                "uri": "u",
                "created_at": "2026-10-03T12:00:00",
            }
        )


def test_an_empty_push_body_is_the_contract_shape() -> None:
    assert json.loads(LiveFilesPush().body()) == {"v": 1, "files": [], "chunks": [], "gaps": []}


def test_settings_resolve_flag_then_env_then_default_and_clamp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (
        "TESTERKIT_LIVE_FILES_LINGER_SECONDS",
        "TESTERKIT_LIVE_FILES_MAX_IN_FLIGHT",
        "TESTERKIT_LIVE_FILES_CHUNK_MAX_BYTES",
        "TESTERKIT_LIVE_FILES_MAX_WRITES",
    ):
        monkeypatch.delenv(name, raising=False)
    default = LiveFilesSettings.resolve()
    assert (default.linger_seconds, default.max_in_flight) == (0.0, 1)
    assert (default.chunk_max_bytes, default.max_writes_per_push) == (512 * 1024, 400)

    monkeypatch.setenv("TESTERKIT_LIVE_FILES_LINGER_SECONDS", "0.25")
    monkeypatch.setenv("TESTERKIT_LIVE_FILES_CHUNK_MAX_BYTES", "1000")
    monkeypatch.setenv("TESTERKIT_LIVE_FILES_MAX_WRITES", "99999")
    env = LiveFilesSettings.resolve()
    assert (env.linger_seconds, env.chunk_max_bytes, env.max_writes_per_push) == (0.25, 1000, 400)
    assert LiveFilesSettings.resolve(linger_seconds=0.005).linger_seconds == 0.005
    assert LiveFilesSettings.resolve(linger_seconds=0).linger_seconds == 0  # explicit 0 beats env
    monkeypatch.setenv("TESTERKIT_LIVE_FILES_LINGER_SECONDS", "0")
    assert LiveFilesSettings.resolve().linger_seconds == 0
    monkeypatch.setenv("TESTERKIT_LIVE_FILES_LINGER_SECONDS", "junk")
    assert LiveFilesSettings.resolve().linger_seconds == 0  # junk falls through to the default


# --- the durable upload carries the bench creation time -----------------------


def test_multipart_meta_carries_the_bench_creation_time(tmp_path: Path) -> None:
    folder = tmp_path / "2026-10-03" / SESSION
    folder.mkdir(parents=True)
    (folder / "a.bin").write_bytes(b"hello")
    meta = FileArtifactMetadata(mime="application/octet-stream", extension=".bin", size_bytes=5)
    (folder / "a.bin.meta.json").write_text(meta.model_dump_json())
    (record,) = read_new_file_records(tmp_path, set())
    body, content_type = file_blob_multipart(record)
    assert content_type.startswith("multipart/form-data; boundary=")
    start = body.index(b"\r\n\r\n") + 4
    parsed = json.loads(body[start : body.index(b"\r\n--", start)])
    created = datetime.fromisoformat(parsed["created_at"])
    assert created.tzinfo is not None
    assert created == record.created_at
    # the local catalog columns under their local names; no invented or renamed fields
    assert set(parsed) == {
        "uri",
        "name",
        "session_id",
        "run_id",
        "mime",
        "extension",
        "size_bytes",
        "instrument_role",
        "instrument_resource_name",
        "attributes",
        "schema_version",
        "created_at",
    }
    assert (parsed["extension"], parsed["size_bytes"]) == (".bin", 5)


def test_post_live_files_hits_the_live_route(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    class _Resp:
        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *a: object) -> bool:
            return False

        def read(self) -> bytes:
            return b'{"written": 1, "skipped": 0}'

    def fake_urlopen(req: Any, timeout: float) -> _Resp:
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["body"] = req.data
        return _Resp()

    monkeypatch.setattr(forward_cmd.urllib.request, "urlopen", fake_urlopen)
    push = LiveFilesPush(
        files=[
            LiveFileDoc(
                kind="discrete",
                state="on_bench",
                uri="u",
                session_id="s",
                created_at=datetime.now(UTC),
            )
        ]
    )

    resp = forward_cmd._post_live_files("http://srv/", "tk", push, timeout=5.0)

    assert resp.written == 1
    assert captured["url"] == "http://srv/ingest/live/files"
    assert captured["auth"] == "Bearer tk"
    assert captured["body"] == push.body()


# --- real signals, end to end -------------------------------------------------


def test_real_catalog_fan_out_and_frames_reach_the_pusher() -> None:
    """A real ``FileStore.write`` and a real ``open_stream`` sink drive the pusher through
    the files daemon's catalog and frame fan-out (canonical files dir, shared daemon)."""
    server = FakeServer()
    pusher = _pusher(server, FakeClock())
    pusher.attach_files()
    sid = uuid4().hex
    try:
        store = FileStore()
        uri = store.write(f"live.discrete.{uuid4().hex[:8]}", b"hello-live", session_id=sid)
        _wait_for(pusher, server, lambda: any(d.uri == uri for d in _all(server)[0]))
        (doc,) = [d for d in _all(server)[0] if d.uri == uri]
        assert (doc.kind, doc.state, doc.size_bytes, doc.session_id) == (
            "discrete",
            "on_bench",
            10,
            sid,
        )

        with store.open_stream(
            f"live.stream.{uuid4().hex[:8]}", format="raw", session_id=sid
        ) as sink:
            pusher.on_event(_started(file_id=str(sink.file_id), session=sid))
            sink.write(b"xxxx")
            _wait_for(
                pusher,
                server,
                lambda: any(c.uri == sink.uri and c.hi >= 4 for c in _all(server)[1]),
            )
        pusher.on_event(_ended(file_id=str(sink.file_id), uri=sink.uri, size=4))
        # the stream is keyed by the sink's uri from its first frame
        chunks = [c for c in _all(server)[1] if c.uri == sink.uri]
        assert base64.b64decode(chunks[0].data or "").startswith(b"xxxx")
        _wait_for(
            pusher,
            server,
            lambda: any(
                d.uri == sink.uri and d.kind == "stream" and d.extension for d in _all(server)[0]
            ),
        )
        # the sink's own catalog row (written at close) is not a discrete entry
        assert [d.kind for d in _all(server)[0] if d.uri == sink.uri] != []
        assert "discrete" not in [d.kind for d in _all(server)[0] if d.uri == sink.uri]
    finally:
        pusher.stop()


def _wait_for(pusher: FilesLivePusher, server: FakeServer, done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5.0
    while not done():
        pusher.tick()
        time.sleep(0.02)
        assert time.monotonic() < deadline, "the daemon's fan-out never reached the pusher"


def test_a_record_without_a_session_is_skipped_not_sent_with_null() -> None:
    server = FakeServer()
    pusher = _pusher(server, FakeClock())
    pusher.on_catalog_row(_row(session=None))
    pusher.on_catalog_row(_row(uri=URI + "2"))
    pusher.tick()
    (doc,) = _all(server)[0]
    assert doc.uri == URI + "2" and doc.session_id == SESSION
    with pytest.raises(ValueError, match="session_id"):
        forward_cmd.stream_doc(
            state="streaming", uri=URI, created_at=datetime.now(UTC), session_id=""
        )
    with pytest.raises(ValidationError):
        LiveFileDoc.model_validate(
            {"kind": "discrete", "state": "on_bench", "uri": URI, "created_at": datetime.now(UTC)}
        )
