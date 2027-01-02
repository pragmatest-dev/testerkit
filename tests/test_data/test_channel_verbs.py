"""Consumer verbs on testerkit.channels: query (pull), live (push batches),
latest (push newest, conflated). Per test convention: serve=True uses the
canonical data dir (never tmp_path), isolated by a unique uuid channel name.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pyarrow as pa
import pytest

import testerkit.channels as channels
from testerkit.channels import _dedup_against_history, _history_to_wire_batch
from testerkit.data._duckdb_flight_server import _SubscriberBuffer
from testerkit.data.channels.models import ChannelSample, samples_to_batch, stream_key
from testerkit.data.channels.store import ChannelStore
from testerkit.data.data_dir import resolve_data_dir
from testerkit.models.data_options import ChannelOptions


def _wait(pred, timeout: float = 5.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


def _producer() -> ChannelStore:
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True)
    store.open()
    return store


def test_query_reads_written_samples() -> None:
    ch = f"verbtest.q_{uuid4().hex[:8]}"
    store = _producer()
    try:
        for i in range(5):
            store.write(ch, float(i))
        assert _wait(lambda: channels.query(ch).num_rows >= 5)
    finally:
        store.close()


def test_live_receives_batches() -> None:
    ch = f"verbtest.live_{uuid4().hex[:8]}"
    store = _producer()
    received: list = []
    unsub = channels.live(ch, received.append)
    try:
        time.sleep(0.3)  # let the subscription attach
        for i in range(3):
            store.write(ch, float(i))
        assert _wait(lambda: sum(b.num_rows for b in received) >= 3)
    finally:
        unsub()
        store.close()


def test_live_window_latest_and_query_give_a_list_channel_the_same_value() -> None:
    ch = f"verbtest.list_{uuid4().hex[:8]}"
    store = _producer()
    lived: list = []
    windowed: list = []
    latest: list = []
    unsubs = [
        channels.live(ch, lived.append),
        channels.window(ch, windowed.append, duration=60.0),
        channels.latest(ch, latest.append),
    ]
    try:
        time.sleep(0.3)  # let the subscriptions attach
        store.write(ch, [1.0, 2.0, 3.0], sample_interval_seconds=0.5)
        assert _wait(lambda: lived and windowed and latest and channels.query(ch).num_rows)
        for batch in (lived[0], windowed[0], channels.query(ch)):
            assert batch.column("value").to_pylist() == [[1.0, 2.0, 3.0]]
            assert batch.column("sample_interval_seconds").to_pylist() == [0.5]
        assert (latest[0].value, latest[0].sample_interval_seconds) == ([1.0, 2.0, 3.0], 0.5)
    finally:
        for unsub in unsubs:
            unsub()
        store.close()


def test_a_rate_limit_delays_samples_and_loses_none() -> None:
    ch = f"verbtest.hz_{uuid4().hex[:8]}"
    store = _producer()
    limited: list = []
    windowed: list = []
    calls: list[float] = []

    def collect(batch) -> None:
        calls.append(time.monotonic())
        limited.extend(batch.column("value").to_pylist())

    unsub = channels.live(ch, collect, max_hz=2)
    unsub_window = channels.window(
        ch, lambda b: windowed.extend(b.column("value").to_pylist()), duration=60.0, max_hz=2
    )
    try:
        time.sleep(0.3)  # let the subscriptions attach
        started = time.monotonic()
        for i in range(20):
            store.write(ch, float(i))
            time.sleep(0.02)
        # Nothing is written after the last sample, so only a timer can deliver it.
        assert _wait(lambda: len(limited) >= 20 and len(windowed) >= 20)
        assert limited == windowed == [float(i) for i in range(20)]
        assert len(calls) <= 2 + 2 * (time.monotonic() - started)
    finally:
        unsub()
        unsub_window()
        store.close()


def test_a_timer_that_fired_before_its_cancel_delivers_nothing_early(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [0.0]
    fired: list[Callable[[], None]] = []

    class _Timer:
        def __init__(self, wait: float, run: Callable[[], None]) -> None:
            fired.append(run)

        def start(self) -> None: ...

        def cancel(self) -> None: ...

    monkeypatch.setattr(channels, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(
        channels,
        "threading",
        SimpleNamespace(**{**vars(threading), "Timer": _Timer}),
    )
    got: list[float] = []
    deliver, _stop = channels._batch_delivery(
        "v", lambda b: got.extend(b.column("value").to_pylist()), max_hz=1
    )

    def send(at: float, value: float) -> None:
        now[0] = at
        sample = ChannelSample(
            channel_id="v", session_id="s", received_at=datetime.now(UTC), value=value
        )
        deliver(samples_to_batch([sample]))

    send(10.0, 0.0)
    send(10.1, 1.0)  # held, on a timer
    send(11.0, 2.0)  # due: delivers 1 and 2
    send(11.001, 3.0)  # held again
    fired[0]()  # the first timer, late
    assert got == [0.0, 1.0, 2.0]
    now[0] = 12.0
    fired[-1]()
    assert got == [0.0, 1.0, 2.0, 3.0]


def test_latest_conflates_to_newest() -> None:
    ch = f"verbtest.latest_{uuid4().hex[:8]}"
    store = _producer()
    seen: list = []
    unsub = channels.latest(ch, seen.append)
    try:
        time.sleep(0.3)
        store.write(ch, 42.0)
        assert _wait(lambda: any(float(s.value) == 42.0 for s in seen))
    finally:
        unsub()
        store.close()


def test_window_prefills_history_then_continues_live() -> None:
    """The stitch delivers the full union — every sequence once, no gap, no dup."""
    ch = f"verbtest.win_{uuid4().hex[:8]}"
    store = _producer()
    n_hist, n_live = 8, 5
    delivered: list[int] = []
    lock = threading.Lock()

    def collect(batch: pa.RecordBatch) -> None:
        seqs = batch.column("sample_offset").to_pylist()
        with lock:
            delivered.extend(seqs)

    try:
        for i in range(n_hist):
            store.write(ch, float(i))
        # History must reach the warm index before the window reads it.
        assert _wait(lambda: channels.query(ch).num_rows >= n_hist)

        unsub = channels.window(ch, collect, duration=3600.0)
        try:
            assert _wait(lambda: len(delivered) >= n_hist)  # prefill arrived
            for i in range(n_hist, n_hist + n_live):
                store.write(ch, float(i))
            assert _wait(lambda: len(delivered) >= n_hist + n_live)
        finally:
            unsub()
    finally:
        store.close()

    with lock:
        seen = sorted(delivered)
    # Exact union: 0..N+M-1, each exactly once. A gap means a lost sample; a
    # repeat means the seam double-counted.
    assert seen == list(range(n_hist + n_live))


def test_dedup_against_history_drops_covered_rows() -> None:
    """A live row at or below its session's history high-water is a duplicate."""
    batch = pa.record_batch(
        {
            "session_id": ["s1", "s1", "s1", "s2"],
            "wiring": ["", "", "", ""],
            "writer_key": ["w", "w", "w", "w"],
            "sample_offset": [3, 4, 5, 0],
        }
    )
    # s1 history reached sample_offset 4; s2 has no history.
    survivors = _dedup_against_history(batch, {("s1", "", "w"): 4})
    assert survivors is not None
    pairs = list(
        zip(
            survivors.column("session_id").to_pylist(),
            survivors.column("sample_offset").to_pylist(),
            strict=True,
        )
    )
    # seq 3,4 on s1 are covered (≤4) and dropped; 5 survives; s2/0 survives.
    assert pairs == [("s1", 5), ("s2", 0)]
    # No history → nothing dropped.
    assert _dedup_against_history(batch, {}) is batch


def test_dedup_against_history_keys_the_seam_by_stream() -> None:
    """Two wirings of one name each count from 0: a high-water on one stream drops
    nothing of the other."""
    batch = pa.record_batch(
        {
            "session_id": ["s1", "s1", "s1", "s1"],
            "wiring": ["aaaa", "bbbb", "aaaa", "bbbb"],
            "writer_key": ["w", "w", "w", "w"],
            "sample_offset": [0, 0, 1, 1],
        }
    )
    survivors = _dedup_against_history(batch, {("s1", "aaaa", "w"): 1})
    assert survivors is not None
    assert survivors.column("wiring").to_pylist() == ["bbbb", "bbbb"]
    # Nor does it drop anything of another writer of the same stream.
    assert _dedup_against_history(batch, {("s1", "aaaa", "other"): 1}) is batch


def test_window_old_keyword_names_the_new_one() -> None:
    import pytest

    with pytest.raises(TypeError, match="window\\(\\) no longer takes 'dur'; use 'duration'"):
        channels.window("x", lambda b: None, dur=3.0)  # type: ignore[call-arg]


def test_window_and_live_lose_no_row_across_two_wirings() -> None:
    """One name through two wirings: each stream counts from 0, the live batches name
    their stream, and the history/live seam drops nothing of either."""
    ch = f"verbtest.twowin_{uuid4().hex[:8]}"
    store = _unclosed_producer()
    got_window: list[tuple[str, int]] = []
    got_live: list[tuple[str, int]] = []
    lock = threading.Lock()

    def collect(sink: list[tuple[str, int]]):
        def _cb(batch: pa.RecordBatch) -> None:
            rows = zip(
                batch.column("wiring").to_pylist(),
                batch.column("sample_offset").to_pylist(),
                strict=True,
            )
            with lock:
                sink.extend(rows)

        return _cb

    try:
        for i in range(3):  # history: both streams at offsets 0..2
            store.write(ch, float(i), instrument_role="dmm", uut_pin="TP1")
            store.write(ch, float(i), instrument_role="dmm", uut_pin="TP2")
        assert _wait(lambda: channels.query(ch).num_rows >= 6)
        unsub_live = channels.live(ch, collect(got_live))
        unsub_window = channels.window(ch, collect(got_window), duration=3600.0)
        try:
            time.sleep(0.3)
            for i in range(3, 6):  # live: offsets 3..5 on both
                store.write(ch, float(i), instrument_role="dmm", uut_pin="TP1")
                store.write(ch, float(i), instrument_role="dmm", uut_pin="TP2")
            assert _wait(lambda: len(got_window) >= 12 and len(got_live) >= 6)
        finally:
            unsub_window()
            unsub_live()
    finally:
        store.close()

    with lock:
        window_rows, live_rows = sorted(got_window), sorted(got_live)
    wirings = sorted({w for w, _ in window_rows})
    assert len(wirings) == 2 and "" not in wirings
    assert window_rows == sorted((w, o) for w in wirings for o in range(6))
    assert live_rows == sorted((w, o) for w in wirings for o in range(3, 6))


def _write_two_pins(store: ChannelStore, ch: str) -> None:
    store.write(ch, 1.0, instrument_role="dmm", instrument_channel="1", uut_pin="TP1")
    store.write(ch, 2.0, instrument_role="dmm", instrument_channel="2", uut_pin="TP2")


def _unclosed_producer() -> ChannelStore:
    """A producer whose segment cannot close during the test (long idle flush, high
    row threshold): the daemon learns the wiring ONLY from the do_put stream's
    descriptor metadata, never from an announced segment."""
    store = ChannelStore(
        resolve_data_dir(),
        uuid4(),
        serve=True,
        options=ChannelOptions(
            writer_flush_interval_seconds=3600.0, writer_flush_threshold=100_000
        ),
    )
    store.open()
    return store


def test_query_narrows_by_uut_pin() -> None:
    """Asserted before any segment closes, so the filter rests on the put-hook's
    descriptor metadata path (the live rows' wiring tag + registry row)."""
    ch = f"verbtest.wiring_{uuid4().hex[:8]}"
    store = _unclosed_producer()
    try:
        _write_two_pins(store, ch)
        assert _wait(lambda: channels.query(ch).num_rows >= 2)
        assert _wait(lambda: channels.query(ch, uut_pin="TP2").num_rows == 1)
        assert channels.query(ch, uut_pin="TP9").num_rows == 0
    finally:
        store.close()


def test_channels_query_tool_returns_streams_per_wiring() -> None:
    from testerkit.mcp.tools import channels_query

    ch = f"verbtest.streams_{uuid4().hex[:8]}"
    store = _producer()
    try:
        _write_two_pins(store, ch)
        # A stream is listed just before its first rows can be read, so wait for both.
        assert _wait(
            lambda: [len(s["data"]) for s in channels_query(ch).get("streams", [])] == [1, 1]
        )
        result = channels_query(ch)
        assert result["channel_id"] == ch
        assert {s["uut_pin"] for s in result["streams"]} == {"TP1", "TP2"}
        assert all(len(s["data"]) == 1 for s in result["streams"])
        assert len(channels_query(ch, uut_pin="TP2")["data"]) == 1
    finally:
        store.close()


def test_a_session_query_lists_only_that_sessions_wirings() -> None:
    from testerkit.mcp.tools import channels_query

    ch = f"verbtest.session_{uuid4().hex[:8]}"
    first, second = _producer(), _producer()
    try:
        _write_two_pins(first, ch)
        second.write(ch, 3.0, instrument_role="dmm", instrument_channel="1", uut_pin="TP1")
        assert _wait(lambda: len(channels_query(ch).get("streams", [])) == 2)
        scoped = channels_query(ch, session_id=str(second.session_id))
        # One stream in this session: a single ``data`` list, not ``streams``.
        assert "streams" not in scoped
        assert _wait(
            lambda: len(channels_query(ch, session_id=str(second.session_id))["data"]) == 1
        )
    finally:
        first.close()
        second.close()


def test_recent_rows_carry_only_their_own_streams_samples() -> None:
    from testerkit.mcp.tools import recent_channel_streams

    ch = f"verbtest.recent_{uuid4().hex[:8]}"
    store = _producer()
    try:
        store.write(ch, 9.0)  # the unwired stream
        store.write(ch, 1.0, instrument_role="dmm", uut_pin="TP1")
        store.write(ch, 2.0, instrument_role="dmm", uut_pin="TP2")

        def _rows() -> dict[str, object]:
            return {
                c.uut_pin or "": c.recent.latest
                for c in recent_channel_streams(data_dir=resolve_data_dir())
                if c.channel_id == ch
            }

        assert _wait(lambda: len(_rows()) == 3)
        assert _wait(lambda: _rows() == {"": 9.0, "TP1": 1.0, "TP2": 2.0})
    finally:
        store.close()


def _site_producer(site_index: int) -> ChannelStore:
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True, site_index=site_index)
    store.open()
    return store


def test_the_gauge_keeps_the_newest_batch_of_each_stream() -> None:
    """Y218 (106): conflation is per stream, not per name — a name read through two wirings
    or sites keeps one newest batch for each."""
    from testerkit.data.channels.models import samples_to_batch

    def batch(wiring: str, value: float) -> pa.RecordBatch:
        sample = ChannelSample(channel_id="n", received_at=datetime.now(UTC), value=value)
        sample.session_id = "s"
        return samples_to_batch([sample], wiring)

    buf = _SubscriberBuffer(lossy=True, conflate=True)
    for wiring, value in (("a", 1.0), ("b", 2.0), ("a", 3.0)):
        buf.put(batch(wiring, value))
    drained = buf.drain(0.1) or []
    assert sorted(
        (b.column("wiring")[0].as_py(), b.column("value")[0].as_py()) for b in drained
    ) == [
        ("a", "3.0"),
        ("b", "2.0"),
    ]
    assert buf.drain(0.01) == []


def test_live_rows_carry_their_site_and_live_narrows_by_site() -> None:
    ch = f"verbtest.site_{uuid4().hex[:8]}"
    left, right = _site_producer(0), _site_producer(1)
    everything: list[pa.RecordBatch] = []
    only_left: list[pa.RecordBatch] = []
    unsub_all = channels.live(ch, everything.append)
    unsub_left = channels.live(ch, only_left.append, site_index=0)
    try:
        time.sleep(0.3)
        left.write(ch, 1.0)
        right.write(ch, 2.0)
        assert _wait(lambda: sum(b.num_rows for b in everything) >= 2)
        assert _wait(lambda: sum(b.num_rows for b in only_left) >= 1)
        time.sleep(0.3)
    finally:
        unsub_all()
        unsub_left()
        left.close()
        right.close()
    assert sorted(s for b in everything for s in b.column("site_index").to_pylist()) == [0, 1]
    assert [s for b in only_left for s in b.column("site_index").to_pylist()] == [0]


def test_latest_and_window_narrow_by_site_and_by_wiring() -> None:
    ch = f"verbtest.narrow_{uuid4().hex[:8]}"
    left, right = _site_producer(0), _site_producer(1)
    seen: list[ChannelSample] = []
    windowed: list[pa.RecordBatch] = []
    pinned: list[pa.RecordBatch] = []
    try:
        left.write(ch, 1.0, instrument_role="dmm", uut_pin="TP1")
        right.write(ch, 2.0, instrument_role="dmm", uut_pin="TP1")
        assert _wait(lambda: channels.query(ch).num_rows >= 2)
        unsub_latest = channels.latest(ch, seen.append, site_index=1)
        unsub_window = channels.window(ch, windowed.append, duration=3600.0, site_index=0)
        unsub_pin = channels.live(ch, pinned.append, uut_pin="TP2")
        try:
            time.sleep(0.3)
            left.write(ch, 3.0, instrument_role="dmm", uut_pin="TP1")
            right.write(ch, 4.0, instrument_role="dmm", uut_pin="TP1")
            right.write(ch, 5.0, instrument_role="dmm", uut_pin="TP2")
            assert _wait(lambda: any(s.value == 4.0 for s in seen))
            assert _wait(lambda: sum(b.num_rows for b in pinned) >= 1)
            assert _wait(lambda: sum(b.num_rows for b in windowed) >= 2)
        finally:
            unsub_latest()
            unsub_window()
            unsub_pin()
    finally:
        left.close()
        right.close()
    assert {s.site_index for s in seen} == {1}
    assert sorted(v for b in windowed for v in b.column("value").to_pylist()) == [1.0, 3.0]
    assert [v for b in pinned for v in b.column("value").to_pylist()] == [5.0]


def test_window_history_rows_carry_the_site_of_their_own_stream() -> None:
    """The history prefill names each row's site from its wiring tag, not from the filter."""
    left = stream_key("v", "dmm", "", "TP1", 0).tag
    right = stream_key("v", "dmm", "", "TP1", 1).tag
    table = pa.table({"value": [1.0, 2.0, 3.0], "wiring": [left, right, ""]})
    batch = _history_to_wire_batch("v", table, {left: 0, right: 1})
    assert batch is not None
    assert batch.column("site_index").to_pylist() == [0, 1, None]
