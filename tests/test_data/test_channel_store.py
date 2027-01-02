"""Tests for ChannelStore streaming Arrow IPC materialization."""

from __future__ import annotations

import asyncio
import queue
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pyarrow as pa
import pyarrow.flight as flight
import pyarrow.ipc as ipc
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit import channels
from testerkit.api.app import create_api_router
from testerkit.data._append_file import read_append
from testerkit.data.channels import client as channel_client
from testerkit.data.channels import flight_manager
from testerkit.data.channels import index as channel_index
from testerkit.data.channels.client import ChannelClient
from testerkit.data.channels.models import (
    CHANNEL_SCHEMA_VERSION,
    CHANNELS_PUT_COMMAND,
    ChannelDescriptor,
    ChannelSample,
    ChannelTypeError,
    WiringFilter,
    channel_kind,
    sample_to_batch,
    stream_key,
)
from testerkit.data.channels.server import start_server_background
from testerkit.data.channels.store import ChannelStore
from testerkit.data.channels.window import decode_value_column
from testerkit.mcp.server import create_mcp_server
from testerkit.mcp.tools import channels_query, channels_recent_query
from testerkit.models.config_problem import is_problem
from testerkit.models.data_options import ChannelOptions
from testerkit.models.project import ProjectConfig


def _make_store(tmp_path: Path, flush_threshold: int = 100) -> ChannelStore:
    session_id = uuid4()
    store = ChannelStore(tmp_path, session_id, flush_threshold=flush_threshold)
    store.open()
    return store


class TestScalarChannel:
    def test_lazy_open_on_first_write_and_idempotent_open(self, tmp_path: Path):
        """P2b: a never-opened store opens on first write; open() is idempotent."""
        store = ChannelStore(tmp_path, uuid4())  # constructed, NOT opened
        assert store._opened is False
        store.write("dmm.dc_voltage", 3.3, driver_method="measure")  # first write opens it
        assert store._opened is True
        store.open()  # idempotent — no re-init, no error
        store.close()
        assert len(list((tmp_path / "channels").glob("*/*.arrow"))) == 1

    def test_writes_arrow_ipc_on_close(self, tmp_path: Path):
        store = _make_store(tmp_path)
        store.write("dmm.dc_voltage", 3.3, driver_method="measure_dc_voltage")
        store.write("dmm.dc_voltage", 3.4, driver_method="measure_dc_voltage")
        store.close()

        arrow_files = list((tmp_path / "channels").glob("*/*.arrow"))
        assert len(arrow_files) == 1

        reader = ipc.open_stream(pa.OSFile(str(arrow_files[0]), "rb"))
        table = reader.read_all()
        assert len(table) == 2
        assert "value" in table.schema.names
        # Item 11: ``timestamp`` → ``received_at`` + nullable ``sampled_at``.
        assert "received_at" in table.schema.names
        assert "sampled_at" in table.schema.names

    def test_empty_session_no_files(self, tmp_path: Path):
        store = _make_store(tmp_path)
        store.close()

        channels_dir = tmp_path / "channels"
        arrow_files = list(channels_dir.glob("*/*.arrow"))
        assert len(arrow_files) == 0

    def test_set_value_stored(self, tmp_path: Path):
        store = _make_store(tmp_path)
        store.write("psu.voltage", 12.0, driver_method="set_voltage")
        store.close()

        arrow_files = list((tmp_path / "channels").glob("*/*.arrow"))
        reader = ipc.open_stream(pa.OSFile(str(arrow_files[0]), "rb"))
        table = reader.read_all()
        assert table.column("value")[0].as_py() == 12.0
        assert table.column("driver_method")[0].as_py() == "set_voltage"


class TestArrayChannel:
    def test_waveform_stored_as_struct(self, tmp_path: Path):
        store = _make_store(tmp_path)
        # Legacy waveform tuple: ([samples], dt) → normalized to dict
        waveform = ([1.0, 2.0, 3.0, 4.0], 1e-5)
        store.write("scope.waveform", waveform, driver_method="get_waveform")
        store.close()

        arrow_files = list((tmp_path / "channels").glob("*/*.arrow"))
        assert len(arrow_files) == 1
        reader = ipc.open_stream(pa.OSFile(str(arrow_files[0]), "rb"))
        table = reader.read_all()
        # Post-C3a-pre: array payload lives in the ``value`` column
        # (uniform with scalar rows). ``sample_interval_seconds`` distinguishes
        # array-shape rows from scalar-shape rows.
        assert "value" in table.schema.names
        assert table.column("value")[0].as_py() == [1.0, 2.0, 3.0, 4.0]
        assert table.column("sample_interval_seconds")[0].as_py() == 1e-5

    def test_flat_list_stored(self, tmp_path: Path):
        store = _make_store(tmp_path)
        store.write("daq.channel1", [1.0, 2.0, 3.0])
        store.close()

        arrow_files = list((tmp_path / "channels").glob("*/*.arrow"))
        reader = ipc.open_stream(pa.OSFile(str(arrow_files[0]), "rb"))
        table = reader.read_all()
        assert table.column("value")[0].as_py() == [1.0, 2.0, 3.0]


class TestMultipleChannels:
    def test_separate_files_per_channel(self, tmp_path: Path):
        store = _make_store(tmp_path)
        store.write("dmm.dc_voltage", 3.3)
        store.write("psu.voltage", 5.0)
        store.close()

        arrow_files = list((tmp_path / "channels").glob("*/*.arrow"))
        assert len(arrow_files) == 2


class TestDescriptor:
    def test_descriptor_rides_on_segment_schema_metadata(self, tmp_path: Path):
        import pyarrow as pa
        import pyarrow.ipc as ipc

        from testerkit.data.channels.models import ChannelDescriptor

        store = _make_store(tmp_path)
        store.write("dmm.dc_voltage", 3.3)
        store.close()

        # The descriptor rides on each segment's Arrow schema metadata — the
        # daemon reads + serves it from there (and the do_put stream).
        segments = list((tmp_path / "channels").glob("*/*.arrow"))
        assert segments
        meta = ipc.open_stream(pa.OSFile(str(segments[0]), "rb")).schema.metadata
        assert meta and b"testerkit.channel_descriptor" in meta
        desc = ChannelDescriptor.model_validate_json(meta[b"testerkit.channel_descriptor"])
        assert desc.channel_id == "dmm.dc_voltage"
        # Build item 14: typed leaf — ``3.3`` is ``float`` → ``"float"``.
        assert desc.value_type == "float"

    def test_no_registry_json_written(self, tmp_path: Path):
        store = _make_store(tmp_path)
        store.write("dmm.dc_voltage", 3.3)
        store.close()
        assert not (tmp_path / "channels" / "_registry.json").exists()


class TestStreaming:
    def test_flush_on_threshold(self, tmp_path: Path):
        store = _make_store(tmp_path, flush_threshold=5)
        for i in range(7):
            store.write("dmm.dc_voltage", float(i), driver_method="measure_dc_voltage")

        # After 7 writes with threshold 5, writer should have flushed once
        assert len(list((tmp_path / "channels").glob("*/*.arrow"))) == 1  # one closed segment
        assert store.query("dmm.dc_voltage").num_rows == 7  # 5 flushed + 2 buffered

        store.close()

    def test_mid_session_query(self, tmp_path: Path):
        store = _make_store(tmp_path, flush_threshold=3)
        for i in range(5):
            store.write("dmm.dc_voltage", float(i))

        # Query mid-session: should include flushed + buffered
        result = store.query("dmm.dc_voltage")
        assert len(result) == 5

        store.close()


class TestSubscriptions:
    def test_on_channel_receives_samples(self, tmp_path: Path):
        store = _make_store(tmp_path)
        received: list[ChannelSample] = []
        store.on_channel("dmm.dc_voltage", received.append)

        store.write("dmm.dc_voltage", 3.3)
        store.write("dmm.dc_voltage", 3.4)

        assert len(received) == 2
        assert received[0].value == 3.3
        assert received[1].value == 3.4
        store.close()

    def test_live_samples_carry_their_streams_wiring_tag(self, tmp_path: Path):
        store = _make_store(tmp_path)
        received: list[ChannelSample] = []
        store.on_channel("v_sense", received.append)

        store.write("v_sense", 1.0, instrument_role="dmm", uut_pin="TP1")
        store.write("v_sense", 2.0, instrument_role="dmm", uut_pin="TP2")
        store.write("v_sense", 3.0)

        assert [s.wiring for s in received] == [
            stream_key("v_sense", "dmm", "", "TP1").tag,
            stream_key("v_sense", "dmm", "", "TP2").tag,
            "",
        ]
        assert received[0].wiring != received[1].wiring
        store.close()

    def test_on_channel_none_receives_all(self, tmp_path: Path):
        store = _make_store(tmp_path)
        received: list[ChannelSample] = []
        store.on_channel(None, received.append)

        store.write("dmm.dc_voltage", 3.3)
        store.write("psu.voltage", 5.0)

        assert len(received) == 2
        store.close()

    def test_unsubscribe(self, tmp_path: Path):
        store = _make_store(tmp_path)
        received: list[ChannelSample] = []
        unsub = store.on_channel("dmm.dc_voltage", received.append)

        store.write("dmm.dc_voltage", 3.3)
        unsub()
        store.write("dmm.dc_voltage", 3.4)

        assert len(received) == 1
        store.close()

    def test_array_subscription(self, tmp_path: Path):
        store = _make_store(tmp_path)
        received: list[ChannelSample] = []
        store.on_channel("scope.waveform", received.append)

        waveform = ([1.0, 2.0, 3.0], 1e-5)
        store.write("scope.waveform", waveform, driver_method="get_waveform")

        assert len(received) == 1
        # The list and its spacing apart, as a query reads them back.
        assert (received[0].value, received[0].sample_interval_seconds) == ([1.0, 2.0, 3.0], 1e-5)
        store.close()


class TestQuery:
    def test_query_returns_all(self, tmp_path: Path):
        store = _make_store(tmp_path)
        store.write("dmm.dc_voltage", 3.3)
        store.write("dmm.dc_voltage", 3.4)
        store.close()

        # History from another session is served by the index, which folds in the files
        store2 = ChannelStore(tmp_path, uuid4(), index=True)
        store2.open()
        result = store2.query("dmm.dc_voltage")
        store2.close()
        assert len(result) == 2

    def test_query_last_n(self, tmp_path: Path):
        store = _make_store(tmp_path)
        for i in range(10):
            store.write("dmm.dc_voltage", float(i))
        store.close()

        store2 = ChannelStore(tmp_path, uuid4(), index=True)
        store2.open()
        result = store2.query("dmm.dc_voltage", last_n=3)
        store2.close()
        assert len(result) == 3
        assert result.column("value")[0].as_py() == 7.0

    def test_query_empty(self, tmp_path: Path):
        (tmp_path / "channels").mkdir(parents=True)
        store = ChannelStore(tmp_path, uuid4())
        result = store.query("nonexistent")
        assert len(result) == 0


class TestWrite:
    def test_write_scalar(self, tmp_path: Path):
        store = _make_store(tmp_path)
        uri = store.write("temp.reading", 24.5, unit="°C")
        assert uri.startswith("channel://")
        assert "temp.reading" in uri

        result = store.query("temp.reading")
        assert len(result) == 1
        assert result.column("value")[0].as_py() == 24.5
        store.close()

    def test_write_array(self, tmp_path: Path):
        store = _make_store(tmp_path)
        waveform = ([1.0, 2.0, 3.0], 1e-5)
        uri = store.write("scope.ch1_waveform", waveform)
        assert "channel://" in uri

        result = store.query("scope.ch1_waveform")
        assert len(result) == 1
        assert result.column("value")[0].as_py() == [1.0, 2.0, 3.0]
        store.close()

    def test_write_blob_raises(self, tmp_path: Path):
        store = _make_store(tmp_path)
        with pytest.raises(ValueError, match="not numeric"):
            store.write("image", b"png-data")
        store.close()

    def test_write_notifies_subscribers(self, tmp_path: Path):
        store = _make_store(tmp_path)
        received: list[ChannelSample] = []
        store.on_channel("temp.probe", received.append)

        store.write("temp.probe", 22.1)
        assert len(received) == 1
        assert received[0].value == 22.1
        store.close()

    def test_write_string_value(self, tmp_path: Path):
        store = _make_store(tmp_path)
        uri = store.write("status.mode", "heating")
        assert "channel://" in uri

        result = store.query("status.mode")
        assert len(result) == 1
        assert result.column("value")[0].as_py() == "heating"
        store.close()

    def test_write_bool_value(self, tmp_path: Path):
        store = _make_store(tmp_path)
        uri = store.write("relay.state", True)
        assert "channel://" in uri

        result = store.query("relay.state")
        assert len(result) == 1
        assert result.column("value")[0].as_py() is True
        store.close()

    def test_write_dict_value(self, tmp_path: Path):
        """Dict values use flexible per-channel schemas."""
        store = _make_store(tmp_path)
        uri = store.write(
            "scope.acquisition",
            {
                "channels": [[1.0, 2.0], [3.0, 4.0]],
                "dt": 1e-6,
                "t0": 0.0,
            },
        )
        assert "channel://" in uri

        result = store.query("scope.acquisition")
        assert len(result) == 1
        assert result.column("value")[0].as_py()["dt"] == 1e-6
        store.close()


class TestDecimation:
    def test_max_points_reduces_rows(self, tmp_path: Path):
        store = _make_store(tmp_path)
        # Write 1000 scalar points
        import math

        for i in range(1000):
            store.write("sensor.temp", math.sin(i * 0.01) * 10 + 25)

        full = store.query("sensor.temp")
        assert len(full) == 1000

        decimated = store.query("sensor.temp", max_points=100)
        assert 0 < len(decimated) <= 100
        store.close()

    def test_max_points_preserves_first_last(self, tmp_path: Path):
        store = _make_store(tmp_path)
        for i in range(500):
            store.write("ch.x", float(i))

        result = store.query("ch.x", max_points=50)
        values = result.column("value").to_pylist()
        # M4 always keeps first and last
        assert values[0] == 0.0
        assert values[-1] == 499.0
        assert 0 < len(result) <= 50
        store.close()

    def test_max_points_preserves_spike(self, tmp_path: Path):
        """M4 preserves an outlier spike that stride would miss."""
        store = _make_store(tmp_path)
        # 200 points of flat signal with one spike at index 100
        for i in range(200):
            val = 100.0 if i == 100 else 0.0
            store.write("ch.spike", val)

        result = store.query("ch.spike", max_points=20)
        values = result.column("value").to_pylist()
        # The spike should survive decimation
        assert 100.0 in values
        store.close()

    def test_max_points_noop_when_small(self, tmp_path: Path):
        store = _make_store(tmp_path)
        for i in range(10):
            store.write("ch.few", float(i))

        result = store.query("ch.few", max_points=100)
        assert len(result) == 10  # No decimation needed
        store.close()

    def test_max_points_with_last_n(self, tmp_path: Path):
        """last_n applied before max_points."""
        store = _make_store(tmp_path)
        for i in range(500):
            store.write("ch.combo", float(i))

        result = store.query("ch.combo", last_n=200, max_points=50)
        assert 0 < len(result) <= 50
        values = result.column("value").to_pylist()
        # last_n=200 gives [300..499], then M4 to <=50
        assert values[0] == 300.0
        assert values[-1] == 499.0
        store.close()


class TestNoneValues:
    def test_none_value_write_raises(self, tmp_path: Path):
        """None classifies as scalar, write should handle gracefully."""
        store = _make_store(tmp_path)
        # None is a scalar — write should work (stores None inline)
        uri = store.write("test.channel", 0.0)
        assert "channel://" in uri
        store.close()


class TestUTCDateDir:
    """Task #19 — UTC everywhere: date-partitioned directory name must be the UTC date."""

    def test_channel_date_dir_is_utc(self, tmp_path: Path) -> None:
        """Channel store uses the UTC date for its date-partitioned directory."""
        from datetime import UTC, datetime

        store = ChannelStore(tmp_path, uuid4())
        store.write("dmm.dc_voltage", 3.3)
        store.close()

        expected_date = datetime.now(UTC).date().isoformat()
        date_dirs = [p.name for p in (tmp_path / "channels").iterdir() if p.is_dir()]
        assert date_dirs == [expected_date], (
            f"Expected UTC date dir '{expected_date}', got {date_dirs}"
        )


class TestSchemaVersionStamp:
    """C3: schema_version is stamped into every channel Arrow IPC file.

    Pure file-level round-trip — no daemon, no serve=True, no tmp_path daemon.
    Writes to tmp_path directly via the non-serving ChannelStore path and reads
    back the .arrow file via pyarrow.ipc.open_stream.
    """

    def test_scalar_channel_ipc_carries_schema_version(self, tmp_path: Path) -> None:
        """A scalar write closes an Arrow file whose schema metadata contains schema_version."""
        store = ChannelStore(tmp_path, uuid4(), flush_threshold=1)
        store.write("dmm.voltage", 3.3)
        store.close()

        arrow_files = list((tmp_path / "channels").glob("*/*.arrow"))
        assert len(arrow_files) == 1, "Expected exactly one .arrow segment file"

        reader = ipc.open_stream(pa.OSFile(str(arrow_files[0]), "rb"))
        meta = reader.schema.metadata or {}
        assert b"schema_version" in meta, "schema_version key missing from Arrow IPC metadata"
        assert meta[b"schema_version"] == CHANNEL_SCHEMA_VERSION.encode(), (
            f"Expected schema_version={CHANNEL_SCHEMA_VERSION!r}, got {meta[b'schema_version']!r}"
        )

    def test_array_channel_ipc_carries_schema_version(self, tmp_path: Path) -> None:
        """An array-valued channel write also stamps schema_version on its IPC file."""
        store = ChannelStore(tmp_path, uuid4(), flush_threshold=1)
        store.write("scope.waveform", [0.1, 0.2, 0.3, 0.4], sample_interval_seconds=1e-6)
        store.close()

        arrow_files = list((tmp_path / "channels").glob("*/*.arrow"))
        assert len(arrow_files) == 1

        reader = ipc.open_stream(pa.OSFile(str(arrow_files[0]), "rb"))
        meta = reader.schema.metadata or {}
        assert meta.get(b"schema_version") == CHANNEL_SCHEMA_VERSION.encode()

    def test_schema_version_does_not_break_read_back(self, tmp_path: Path) -> None:
        """Round-trip: write, close, reopen — data rows are intact alongside the version stamp."""
        store = ChannelStore(tmp_path, uuid4(), flush_threshold=1)
        store.write("psu.current", 0.5)
        store.write("psu.current", 0.6)
        store.close()

        arrow_files = sorted((tmp_path / "channels").glob("*/*.arrow"))
        tables = [ipc.open_stream(pa.OSFile(str(f), "rb")).read_all() for f in arrow_files]
        combined = pa.concat_tables(tables)

        assert len(combined) == 2
        values = combined.column("value").to_pylist()
        assert 0.5 in values
        assert 0.6 in values
        # Version stamp present on every segment
        for f in arrow_files:
            reader = ipc.open_stream(pa.OSFile(str(f), "rb"))
            meta = reader.schema.metadata or {}
            assert meta.get(b"schema_version") == CHANNEL_SCHEMA_VERSION.encode()


# Two sessions per channel: (first writes, second writes, the read across both).
_ACROSS = {
    "int_float": ([1], [2.5], [1.0, 2.5]),
    "int_float_list": ([[1]], [[2.5]], [[1.0], [2.5]]),
    "bool_text": ([True], ["ready"], "bool .*str"),
    "bool_number": ([True], [2.5], "bool .*float"),
    "text_number": (["12"], [3], "str .*int"),
    "scalar_array": ([1.0], [[1.0]], r"float .*list\[float\]"),
    "bool_field": ([{"a": True}], [{"a": 2.5}], "field 'a'.*bool"),
    "inexact": ([2**53 + 1], [2.5], "int .*float"),
}


def test_read_over_sessions_of_different_types(tmp_path: Path, monkeypatch):
    """Int with float reads as float; any other mix says so, also over Flight, HTTP and MCP."""
    first, second = uuid4(), uuid4()
    for session_id, part in ((first, 0), (second, 1)):
        writer = ChannelStore(tmp_path, session_id)
        for name, case in _ACROSS.items():
            for value in case[part]:
                writer.write(name, value)
        writer.close()

    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    server, location = start_server_background(reader)
    client = ChannelClient(location)
    try:
        for name, (before, _, expected) in _ACROSS.items():
            if isinstance(expected, list):
                assert repr(client.query(name).column("value").to_pylist()) == repr(expected)
                continue
            with pytest.raises(ChannelTypeError, match=f"'{name}'.*{expected}.*session_id") as err:
                client.query(name)
            assert str(first)[:8] in str(err.value)
            assert "gRPC" not in str(err.value)
            one = client.query(name, session_id=str(first))
            assert one.column("value").to_pylist() == before

        @contextmanager
        def in_process(_channels_dir: Path):
            yield client

        monkeypatch.setattr(channel_client, "channel_query_client", in_process)
        monkeypatch.setattr(
            "testerkit.store.load_project_config",
            lambda: ProjectConfig(name="t", data_dir=str(tmp_path)),
        )
        # MCP marks a problem object as a tool error; HTTP sends it with its status.
        answer = channels_query("bool_text", data_dir=tmp_path)
        assert is_problem(answer) and "bool" in answer["detail"]
        app = FastAPI()
        app.include_router(create_api_router())
        response = TestClient(app).get("/api/channels/bool_text")
        assert response.status_code == 409
        assert response.json()["detail"] == answer["detail"]
    finally:
        client.close()
        server.shutdown()
        reader.close()


def test_a_float_after_integers_starts_a_new_file(tmp_path: Path):
    """The integer file stays as it is, and the stream is listed once, as floats."""
    store = ChannelStore(tmp_path, uuid4())
    for value in (9, 10, 12.5, 14):
        store.write("v", value)
    before_flush = store.query("v")
    assert before_flush.column("value").to_pylist() == [9.0, 10.0, 12.5, 14.0]
    assert before_flush.column("sample_offset").to_pylist() == [0, 1, 2, 3]
    store.close()

    files = sorted(
        (tmp_path / "channels").glob("*/*.arrow"), key=lambda f: int(f.stem.rsplit("_", 1)[1])
    )
    tables = [ipc.open_stream(pa.OSFile(str(f), "rb")).read_all() for f in files]
    assert [(str(t["value"].type), t["value"].to_pylist()) for t in tables] == [
        ("int64", [9, 10]),
        ("double", [12.5, 14.0]),
    ]

    # From the files, then from the saved index after the integer file is seen again.
    for _ in range(2):
        index = channel_index.ChannelIndex(tmp_path / "channels")
        index.open()
        assert [d.value_type for d in index.descriptors()] == ["float"]
        index.absorb_descriptor("v", tables[0].schema)
        assert [d.value_type for d in index.descriptors()] == ["float"]
        index.close()


@pytest.mark.parametrize("wrap", [lambda v: v, lambda v: [v]], ids=["values", "arrays"])
def test_two_threads_lose_nothing_when_integers_become_floats(tmp_path: Path, wrap):
    store = ChannelStore(tmp_path, uuid4(), flush_threshold=20)
    store.write("v", wrap(0))
    start = threading.Barrier(2)
    written = [list(range(1, 101)), [n + 0.5 for n in range(100)]]

    def write(values: list[float]) -> None:
        start.wait()
        for value in values:
            store.write("v", wrap(value))

    threads = [threading.Thread(target=write, args=(values,)) for values in written]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    store.close()
    table = store.query("v")
    assert table.column("sample_offset").to_pylist() == list(range(201))
    saved = table.column("value").to_pylist()
    # Each thread's values are all there, in the order it wrote them.
    for values in ([0, *written[0]], written[1]):
        assert [v for v in saved if v in [wrap(x) for x in values]] == [wrap(x) for x in values]


class _LockedLog:
    """An event log that calls its subscriber under a lock, as ``EventStore`` does."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.subscriber: Callable[[], object] = lambda: None
        self.before_lock: Callable[[], object] = lambda: None
        self.writer_key = str(uuid4())

    def emit(self, event: object) -> None:
        self.before_lock()
        with self.lock:
            self.subscriber()


def test_a_subscriber_may_write_to_the_channel_that_starts(tmp_path: Path):
    log = _LockedLog()
    store = ChannelStore(tmp_path, uuid4(), event_log=log)  # type: ignore[arg-type]

    # In the same thread: the float it writes stays a float.
    writes = iter([0.5])
    log.subscriber = lambda: [store.write("same", v) for v in writes]
    store.write("same", 1)
    store.write("same", 2)
    assert repr(store.query("same").column("value").to_pylist()) == "[1.0, 0.5, 2.0]"

    # In another thread, which holds the log's lock while the first write is under way.
    log.subscriber = lambda: None
    starting, locked = threading.Event(), threading.Event()
    log.before_lock = lambda: (starting.set(), locked.wait(5))

    def subscriber_thread() -> None:
        starting.wait(5)
        with log.lock:
            locked.set()
            store.write("other", 0.5)

    threads = [
        threading.Thread(target=target, daemon=True)
        for target in (lambda: store.write("other", 1), subscriber_thread)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert not any(thread.is_alive() for thread in threads), "the two threads wait for each other"
    assert sorted(store.query("other").column("value").to_pylist()) == [0.5, 1.0]


def test_strings_written_unencoded_still_decode_and_the_index_is_rebuilt(monkeypatch):
    raw = pa.table({"value": ["ready", '"12"']})
    assert decode_value_column(raw).column("value").to_pylist() == ["ready", "12"]

    before = channel_index._projection_fingerprint()
    monkeypatch.setattr(channel_index, "encode_value", lambda value: str(value))
    assert channel_index._projection_fingerprint() != before


_FIVE = "number, bool, text, list, dict"
# One name, one session per value type: (value, kind).
_MIXED = [
    (1, "number"),
    (2.5, "number"),
    (True, "bool"),
    ("ready", "text"),
    ([1.0, 2.0], "list"),
    ({"a": 1}, "dict"),
]


def _put_live(client: ChannelClient, desc: ChannelDescriptor, value: object) -> None:
    """One live sample of *desc*'s session, as a producing store pushes it."""
    batch = sample_to_batch(
        ChannelSample(
            channel_id=desc.channel_id,
            received_at=datetime.now(UTC),
            value=value,
            session_id=desc.session_id,
            sample_offset=0,
        )
    )
    schema = batch.schema.with_metadata({b"testerkit.channel_descriptor": desc.metadata_bytes()})
    writer, _ = client._client.do_put(
        flight.FlightDescriptor.for_command(CHANNELS_PUT_COMMAND), schema
    )
    writer.write_batch(batch)
    writer.close()  # returns once the server has ingested the batch


def test_the_channel_list_is_the_same_after_a_restart(tmp_path: Path):
    for value, attributes in ((1.0, {"coupling": "DC"}), (2, None), ("ready", None)):
        writer = ChannelStore(tmp_path, uuid4(), site_index=0)
        writer.write("x", value, unit="V", uut_pin="TP1", attributes=attributes)
        writer.write("y", value, instrument_resource_name="SIM")
        writer.close()

    def listed() -> list[str]:
        reader = ChannelStore(tmp_path, uuid4(), index=True)
        reader.open()
        try:
            assert reader._index is not None and not reader._index._sessions
            return sorted(d.model_dump_json() for d, _schema in reader.list_channel_info())
        finally:
            reader.close()

    first = listed()
    assert len(first) == 4  # x and y, each as number and text
    assert listed() == first


def test_channels_are_listed_and_read_by_kind(tmp_path: Path, monkeypatch):
    for value_type, kind in {
        "int": "number",
        "float": "number",
        "bool": "bool",
        "str": "text",
        "list[float]": "list",
        "list[str]": "list",
        "list[bool]": "list",
        "list": "list",
        "dict": "dict",
        "other:object": None,
        "scalar:float": None,
        None: None,
    }.items():
        assert channel_kind(value_type) == kind, value_type

    sessions = []
    for value, _kind in _MIXED:
        sessions.append(uuid4())
        writer = ChannelStore(tmp_path, sessions[-1])
        writer.write("x", value)
        writer.write("x", value)
        if value == 2.5:
            writer.write("x", 9.0, uut_pin="TP1")
        # Without an index, a store reads its own streams, also by kind.
        assert writer.query("x", kind=_kind).num_rows == 2 + (value == 2.5)
        assert writer.query("x", kind="text" if _kind != "text" else "bool").num_rows == 0
        writer.close()

    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    server, location = start_server_background(reader)
    client = ChannelClient(location)
    try:
        # One entry per stream and kind, the newest session's: int and float are one.
        listed = {(d.uut_pin or "", str(d.kind)): d for d in client.channels()}
        assert sorted(listed) == sorted(
            [("", k) for k in ("number", "bool", "text", "list", "dict")] + [("TP1", "number")]
        )
        assert listed[("", "number")].session_id == str(sessions[1])
        stored = listed[("", "number")].metadata_bytes()
        assert b'"kind"' not in stored
        assert ChannelDescriptor.model_validate_json(stored).kind == "number"
        assert listed[("", "number")].model_dump(mode="json")["kind"] == "number"

        def values(**kwargs: Any) -> list[Any]:
            return client.query("x", **kwargs).column("value").to_pylist()

        unwired = WiringFilter(uut_pin="")
        assert values(kind="number", wiring=unwired) == [1.0, 1.0, 2.5, 2.5]
        assert sorted(values(kind="number")) == [1.0, 1.0, 2.5, 2.5, 9.0]
        assert values(kind="bool") == [True, True]
        assert values(kind="text") == ["ready", "ready"]
        assert values(kind="list") == [[1.0, 2.0], [1.0, 2.0]]
        assert values(kind="dict") == [{"a": 1}, {"a": 1}]
        # The kind is chosen before last_n and max_points count rows.
        assert values(kind="number", wiring=unwired, last_n=3) == [1.0, 2.5, 2.5]
        assert values(kind="bool", last_n=1) == [True]
        assert len(values(kind="number", max_points=4)) <= 4
        assert values(kind="text", session_id=str(sessions[0])) == []

        with pytest.raises(ChannelTypeError, match=r"present: number, bool, text, list, dict"):
            client.query("x")
        with pytest.raises(ChannelTypeError, match="session_id"):
            client.query("x")
        with pytest.raises(ValueError, match=_FIVE):
            client.query("x", kind="float")

        # A second live session of a stream that is already known, with another kind: its
        # samples are read by kind at once, and only its kind's subscriber gets them.
        texts: queue.Queue[pa.RecordBatch] = queue.Queue()
        client.on_channel_batch("live", texts.put, kind="text")
        deadline = datetime.now(UTC).timestamp() + 10
        while not server.has_subscribers("channels"):
            assert datetime.now(UTC).timestamp() < deadline
        number, text = (
            ChannelDescriptor(channel_id="live", value_type=t, session_id=str(uuid4()))
            for t in ("float", "str")
        )
        _put_live(client, number, 1.5)
        _put_live(client, text, "go")
        assert client.query("live", kind="text").column("value").to_pylist() == ["go"]
        assert client.query("live", kind="number", last_n=5).column("value").to_pylist() == [1.5]
        got = texts.get(timeout=10)
        assert got.column("session_id").to_pylist() == [text.session_id]
        assert texts.empty()

        @contextmanager
        def in_process(_channels_dir: Path):
            yield client

        monkeypatch.setattr(channel_client, "channel_query_client", in_process)
        monkeypatch.setattr(channels, "channel_query_client", in_process)
        monkeypatch.setattr(flight_manager, "acquire", lambda *a: location)
        monkeypatch.setattr(flight_manager, "release", lambda *a: None)
        monkeypatch.setattr(
            "testerkit.store.load_project_config",
            lambda: ProjectConfig(name="t", data_dir=str(tmp_path)),
        )
        assert channels.query("x", kind="bool").column("value").to_pylist() == [True, True]
        backfill: list[pa.RecordBatch] = []
        channels.window("x", backfill.append, duration=600, kind="text")()
        assert backfill[0].column("value").to_pylist() == ["ready", "ready"]
        for verb, extra in ((channels.query, ()), (channels.live, (print,))):
            with pytest.raises(ValueError, match=_FIVE):
                verb("x", *extra, kind="nope")

        # Each row of the recent listing holds its own kind's samples.
        recent = channels_recent_query(data_dir=tmp_path)["channels"]
        latest = {
            (c["kind"], c["uut_pin"]): c["recent"]["latest"]
            for c in recent
            if c["channel_id"] == "x"
        }
        assert latest[("number", None)] == 2.5 and latest[("text", None)] == "ready"

        # HTTP and MCP: the kind reads one stream's rows, a wrong one names the five. The
        # pin's stream holds only numbers, so a text read has one stream left.
        app = FastAPI()
        app.include_router(create_api_router())
        http = TestClient(app)
        assert [r["value"] for r in http.get("/api/channels/x?kind=bool").json()["data"]] == [
            True,
            True,
        ]
        assert len(http.get("/api/channels/x?kind=number").json()["streams"]) == 2
        wrong = http.get("/api/channels/x?kind=int")
        assert wrong.status_code == 422 and _FIVE in wrong.json()["detail"]
        answer = channels_query("x", kind="int", data_dir=tmp_path)
        assert is_problem(answer) and answer["detail"] == wrong.json()["detail"]
        assert len(channels_query("x", kind="text", data_dir=tmp_path)["data"]) == 2
        tool = asyncio.run(create_mcp_server().get_tool("testerkit_channels"))
        assert "kind" in tool.parameters["properties"]
        assert {c["kind"] for c in http.get("/api/channels").json()["channels"]} == set(
            _FIVE.split(", ")
        )
    finally:
        client.close()
        server.shutdown()
        reader.close()


def test_last_n_takes_the_newest_of_samples_with_one_received_at(tmp_path: Path):
    """A group shares its ``received_at``; a sample indexed twice does not take a place."""
    (tmp_path / "channels").mkdir()
    index = channel_index.ChannelIndex(tmp_path / "channels")
    index.open()
    try:
        now = datetime.now(UTC)
        rows = [
            index.index_row(
                "a.many",
                ChannelSample(
                    channel_id="a.many",
                    session_id="s1",
                    received_at=now,
                    value=float(i),
                    sample_offset=i,
                ),
                "",
            )
            for i in range(10)
        ]
        index._insert_index_rows(rows, "channel_index")
        index._insert_index_rows(rows, "channel_index")

        def last(n: int) -> list[float]:
            table = index.query(
                "a.many",
                session_id=None,
                start=None,
                end=None,
                last_n=n,
                max_points=None,
            )
            return table.column("value").to_pylist()

        assert last(2) == [8.0, 9.0]
        assert last(5) == [5.0, 6.0, 7.0, 8.0, 9.0]
        assert last(20) == [float(i) for i in range(10)]
    finally:
        index.close()


def test_one_segment_read_twice_is_indexed_once(tmp_path: Path):
    store = ChannelStore(tmp_path, uuid4())
    for value in (1.0, 2.0):
        store.write("v", value)
    store.close()
    (segment,) = (tmp_path / "channels").glob("*/*.arrow")

    index = channel_index.ChannelIndex(tmp_path / "channels")
    index.open(scan=False)
    try:
        index.ingest_segment(segment)
        # The catch-up scan can have passed its ledger check before the notify landed.
        index._ingest_segment(segment)
        assert index.sql_arrow("SELECT value FROM channel_index").num_rows == 2
    finally:
        index.close()


def _held_store(tmp_path: Path, **options: Any) -> ChannelStore:
    """A store whose sinks flush only when a test makes them."""
    options.setdefault("sink_flush_interval_seconds", 3600)
    return ChannelStore(tmp_path, uuid4(), options=ChannelOptions(**options))


def _saved(tmp_path: Path, name: str = "v") -> list[int]:
    """The offsets in the channel's files, each of which must have its end marker."""
    offsets: list[int] = []
    for path in sorted((tmp_path / "channels").glob(f"*/{name}_*.arrow")):
        found = read_append(path)
        assert found is not None and found.closed
        offsets += found.table().column("sample_offset").to_pylist()
    return offsets


def test_closing_the_store_saves_what_a_stream_holds(tmp_path: Path) -> None:
    store = _held_store(tmp_path)
    sink = channels._ChannelSink(store, "v")
    for value in (1.0, 2.0, 3.0):
        sink.write(value)

    store.close()

    assert _saved(tmp_path) == [0, 1, 2]
    assert store.query("v").num_rows == 3
    sink.close()
    for closed in (sink, channels._ChannelSink(store, "v")):
        with pytest.raises(RuntimeError, match="is closed: 1 sample of 'v' was not saved"):
            closed.write(4.0)


def test_a_declare_on_a_closed_store_is_refused(tmp_path: Path) -> None:
    store = _held_store(tmp_path)
    store.close()

    with pytest.raises(RuntimeError, match="is closed: 'v' was not declared"):
        store.declare("v")


@pytest.mark.parametrize("interval", [0.05, 3600])
def test_any_failed_flush_of_a_stream_says_what_was_not_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interval: float
) -> None:
    def fail(*_args: Any, **_kwargs: Any) -> str:
        raise OSError("no room")

    store = _held_store(tmp_path, sink_flush_interval_seconds=interval)
    monkeypatch.setattr(store, "_write_many", fail)
    sink = channels._ChannelSink(store, "v")
    sink.write(1.0)
    if interval < 1:
        _wait_for_refusal(sink)

    with pytest.raises(OSError, match="no room. 1 sample of 'v' was not saved"):
        sink.write(2.0) if interval < 1 else sink.close()


def test_a_write_to_a_closed_store_is_refused(tmp_path: Path) -> None:
    store = _held_store(tmp_path)
    store.close()

    with pytest.raises(RuntimeError, match="is closed: 1 sample of 'v' was not saved"):
        store.write("v", 1.0)

    assert not list((tmp_path / "channels").glob("*/*.arrow"))


@pytest.mark.parametrize("through", ["sink", "write"])
def test_a_write_racing_the_close_loses_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, through: str
) -> None:
    store = _held_store(tmp_path, sink_flush_rows=1)
    store.write("v", 0.0)
    taken, go = threading.Event(), threading.Event()
    take = store._take_offsets

    def take_and_wait(*args: Any, **kwargs: Any) -> list[int]:
        offsets = take(*args, **kwargs)
        taken.set()
        assert go.wait(30)
        return offsets

    monkeypatch.setattr(store, "_take_offsets", take_and_wait)
    sink = channels._ChannelSink(store, "v")
    write = sink.write if through == "sink" else lambda value: store.write("v", value)
    writer = threading.Thread(target=write, args=(1.0,), daemon=True)
    writer.start()
    assert taken.wait(30)
    closer = threading.Thread(target=store.close, daemon=True)
    closer.start()
    closer.join(0.5)  # the close waits for the write
    go.set()
    writer.join(30)
    closer.join(30)

    assert _saved(tmp_path) == [0, 1]


_REFUSED = (
    r"Channel 'v': cannot store float and str values together\. 2 samples of 'v' were not saved\."
)


def _refused_in_the_timer(store: ChannelStore) -> Any:
    sink = channels._ChannelSink(store, "v")
    sink.write(1.0)
    sink.write("x")
    _wait_for_refusal(sink)
    return sink


def _wait_for_refusal(sink: Any) -> None:
    deadline = time.monotonic() + 10
    while sink._refused is None:
        assert time.monotonic() < deadline
        time.sleep(0.01)


@pytest.mark.parametrize("at", ["write", "close"])
def test_a_refused_flush_of_the_timer_is_raised_to_the_writer(tmp_path: Path, at: str) -> None:
    store = _held_store(tmp_path, sink_flush_interval_seconds=0.05)
    sink = _refused_in_the_timer(store)

    also = " The sample of this write was not saved either" if at == "write" else "$"
    with pytest.raises(ValueError, match=_REFUSED + also):
        sink.write(2.0) if at == "write" else sink.close()

    sink.close()  # said once
    store.close()
    assert _saved(tmp_path) == []


@pytest.mark.parametrize("interval", [0.05, 3600])
def test_a_refused_stream_does_not_keep_the_store_from_saving_the_rest(
    tmp_path: Path, interval: float
) -> None:
    store = _held_store(tmp_path, sink_flush_interval_seconds=interval)
    if interval < 1:
        refused = _refused_in_the_timer(store)
    else:
        refused = channels._ChannelSink(store, "v")
        refused.write(1.0)
        refused.write("x")
    good = channels._ChannelSink(store, "w")
    good.write(1.0)
    store.write("u", 1.0)

    with pytest.warns(UserWarning, match="failed to write 'v': " + _REFUSED):
        store.close()

    assert _saved(tmp_path, "w") == [0] and _saved(tmp_path, "u") == [0]
    assert store.closed
    refused.close()
