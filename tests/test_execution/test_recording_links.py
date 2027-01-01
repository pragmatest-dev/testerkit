"""``observe(name, recording)`` links what the test or vector recorded (#126, Y423)."""

from __future__ import annotations

import threading
import time
from uuid import UUID, uuid4

import pytest

from testerkit.channels import _ChannelSink
from testerkit.data.backends.parquet import ParquetBackend, load_ref
from testerkit.data.channels.client import channel_query_client
from testerkit.data.channels.store import ChannelStore
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.ref import make_channel_uri, parse_channel_uri
from testerkit.execution.harness import TestHarness
from tests.test_execution.inner_run import INI, run_pytest

pytest_plugins = ["pytester"]


def test_a_link_with_a_count_parses_back():
    uri = make_channel_uri("v", "s", 50, uut_pin="TP1", sample_count=5)
    assert "sample_offset=50&sample_count=5" in uri
    ticket = parse_channel_uri(uri)
    assert (ticket.sample_offset, ticket.sample_count, ticket.wiring.uut_pin) == (50, 5, "TP1")
    assert not ticket.one_sample
    assert parse_channel_uri(make_channel_uri("v", "s", 3)).one_sample


def test_a_range_is_read_by_the_store_and_the_service():
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True)
    store.open()
    try:
        name = f"range_{uuid4().hex}"
        for value in range(6):
            store.write(name, float(value))
        uri = make_channel_uri(name, str(store.session_id), 2, sample_count=3)
        table = load_ref(uri, channel_store=store)
        assert [float(v) for v in table["value"].to_pylist()] == [2.0, 3.0, 4.0]
    finally:
        store.close()


_TESTS = """
import pytest
from testerkit import channels

NAME = "{name}"

EARLIER = []

def test_before(stream):
    stream(NAME, 0.0)
    EARLIER.append(stream(NAME, 0.0))

def test_sink_first(observe, verify):
    with channels.stream(NAME) as recording:
        observe(NAME, recording)
        for x in (1.0, 2.0, 3.0):
            recording.write(x)
    verify("v", 1.0)

def test_link_last(observe, stream):
    for x in (4.0, 5.0):
        link = stream(NAME, x)
    observe(NAME, link)

@pytest.mark.testerkit_sweeps([{{"vin": [1, 2]}}])
def test_each_vector(context, observe, stream, vectors, measure):
    for vector in vectors:
        with channels.stream(NAME) as recording:
            observe("trace", recording)
            for _ in range(vector["vin"]):
                recording.write(9.0)
        measure(f"v{{vector['vin']}}", 1.0)

def test_older_link(observe, stream):
    stream(NAME, 3.0)
    observe("baseline", EARLIER[0])
"""


def test_the_link_covers_what_the_test_or_vector_recorded(pytester: pytest.Pytester):
    name = f"ch_{uuid4().hex}"
    session_id = str(uuid4())
    pytester.makeini(INI)
    pytester.makepyfile(test_inner=_TESTS.format(name=name))
    with pytest.MonkeyPatch.context() as env:
        env.setenv("_TESTERKIT_SESSION_ID", session_id)
        result = run_pytest(pytester, f"--uut-serial-number={uuid4().hex}")
    assert result.ret == 0, result.stdout.str()
    events = EventStore.get_shared().events(session_id=UUID(session_id))
    saved: dict[tuple[str, object, str], str] = {}
    for event in events:
        if event["event_type"] == "output.recorded":
            saved[(event["step_name"], event.get("vector_index"), event["name"])] = event["value"]
    links = {key: _range(value) for key, value in saved.items()}
    assert links[("test_sink_first", None, name)] == (2, 3)
    assert links[("test_link_last", None, name)] == (5, 2)
    assert [links[("test_each_vector", i, "trace")] for i in (0, 1)] == [(7, 1), (8, 2)]
    # A link to something recorded before the test stays as given.
    assert links[("test_older_link", None, "baseline")] == (1, None)
    ended = [e for e in events if e["event_type"] in ("step.ended", "vector.ended")]
    for event in ended:
        if event["step_name"] != "test_older_link":
            for value in (event.get("outputs") or {}).values():
                assert "sample_count=" in value, event
    run_id = next(e["run_id"] for e in events if e["event_type"] == "run.started")
    backend = ParquetBackend(data_dir=resolve_data_dir())
    rows = _wait(lambda: backend.get_measurements(run_id), 3)
    saved_with = {row["measurement_name"]: row["outputs"] for row in rows}
    assert _range(saved_with["v1"]["trace"]) == (7, 1)
    assert _range(saved_with["v2"]["trace"]) == (8, 2)
    with channel_query_client(resolve_data_dir() / "channels") as client:
        link = saved[("test_sink_first", None, name)]
        values = _wait(
            lambda: [float(v) for v in load_ref(link, channel_store=client)["value"].to_pylist()],
            3,
        )
    assert values == [1.0, 2.0, 3.0]


def _wait(read, length: int = 1):
    deadline = time.monotonic() + 20
    while len(result := read()) < length and time.monotonic() < deadline:
        time.sleep(0.05)
    return result


def _range(uri: str) -> tuple[int | None, int | None]:
    ticket = parse_channel_uri(uri)
    return ticket.sample_offset, ticket.sample_count


def test_the_harness_closes_the_link_and_an_older_recording_keeps_its_own():
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True)
    store.open()
    try:
        name = f"h_{uuid4().hex}"
        old = store.write(name, 1.0)
        harness = TestHarness(channel_store=store, session_id=store.session_id)
        with harness.step(), harness.run_vector(harness.vectors[0]) as record:
            harness.context.observe("earlier", old)
            harness.context.observe("now", store.write(name, 2.0))
            store.write(name, 3.0)
        assert record.outputs["earlier"] != record.outputs["now"]
        assert _range(record.outputs["now"]) == (1, 2)
    finally:
        store.close()


def test_a_link_open_on_the_step_stays_out_of_its_vectors():
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True)
    store.open()
    try:
        name = f"s_{uuid4().hex}"
        harness = TestHarness(channel_store=store, session_id=store.session_id)
        with harness.step():
            harness.context.observe("around", store.write(name, 1.0))
            with harness.run_vector(harness.vectors[0]) as record:
                harness.context.observe("own", store.write(name, 2.0))
        assert list(record.outputs) == ["own"]
        assert _range(record.outputs["own"]) == (1, 1)
    finally:
        store.close()


def test_samples_on_their_way_from_a_sink_are_counted(monkeypatch: pytest.MonkeyPatch):
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True)
    store.open()
    try:
        name = f"w_{uuid4().hex}"
        sink = _ChannelSink(store, name)
        for value in (1.0, 2.0, 3.0):
            sink.write(value)
        flushing = threading.Event()
        write_many = store._write_many

        def slow(*args, **kwargs):
            flushing.set()
            time.sleep(0.3)
            return write_many(*args, **kwargs)

        monkeypatch.setattr(store, "_write_many", slow)
        closing = threading.Thread(target=sink.close)
        closing.start()
        assert flushing.wait(5)
        assert store.next_offsets()[sink.stream_key] == 3
        closing.join()
    finally:
        store.close()


def test_a_link_from_a_sink_that_has_written_nothing_yet_still_gets_its_range():
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True)
    store.open()
    try:
        name = f"u_{uuid4().hex}"
        harness = TestHarness(channel_store=store, session_id=store.session_id)
        sink = _ChannelSink(store, name)
        with harness.step(), harness.run_vector(harness.vectors[0]) as record:
            harness.context.observe("txt", sink.write(1.0))
        assert _range(record.outputs["txt"]) == (0, 1)
        sink.close()
    finally:
        store.close()


def test_a_refused_write_of_a_sink_leaves_nothing_waiting():
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True)
    store.open()
    try:
        name = f"r_{uuid4().hex}"
        store.write(name, 1.0)
        sink = _ChannelSink(store, name)
        sink.write("text")
        with pytest.raises(ValueError):
            sink.close()
        assert store.next_offsets()[sink.stream_key] == 1
    finally:
        store.close()


def _finishes(*runs) -> None:
    """Run each in its own thread; a hang fails after a few seconds and blocks nothing."""
    threads = [threading.Thread(target=run, daemon=True) for run in runs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert not any(thread.is_alive() for thread in threads), "hung"


def test_a_subscriber_may_write_to_a_sink_while_a_vector_starts():
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True)
    store.open()
    name = f"v_{uuid4().hex}"
    other = _ChannelSink(store, f"p_{uuid4().hex}")
    source = _ChannelSink(store, name)
    inside = threading.Event()

    def forward(sample):
        inside.set()
        time.sleep(0.3)
        other.write(1.0)

    def enter():
        assert inside.wait(5)
        harness = TestHarness(channel_store=store, session_id=store.session_id)
        with harness.run_vector(harness.vectors[0]):
            pass

    store.on_channel(name, forward)
    source.write(1.0)
    _finishes(source.close, enter)
    other.close()
    store.close()


def test_two_sinks_may_close_while_their_subscribers_ask_for_offsets():
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True)
    store.open()
    both = threading.Barrier(2, timeout=5)
    sinks = []
    for _ in range(2):
        name = f"t_{uuid4().hex}"
        sinks.append(_ChannelSink(store, name))

        def ask(sample):
            both.wait()
            store.next_offsets()

        store.on_channel(name, ask)
        sinks[-1].write(1.0)
    _finishes(*(sink.close for sink in sinks))
    assert [store.next_offsets()[sink.stream_key] for sink in sinks] == [1, 1]
    store.close()
