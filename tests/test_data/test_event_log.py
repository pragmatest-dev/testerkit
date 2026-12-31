"""Tests for EventLog writer and subscriber dispatch."""

import json
import sys
import threading
from uuid import uuid4

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit.data._ipc_writer import read_ipc_batches
from testerkit.data.event_log import EVENT_LOG_SCHEMA_VERSION, EventLog, EventSubscriber
from testerkit.data.events import (
    EventBase,
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    SessionStarted,
    StepStarted,
)


class TestEventLog:
    def test_emit_writes_arrow_ipc(self, tmp_path):
        run_id = uuid4()
        log = EventLog(tmp_path / "events", run_id)

        event = RunStarted(
            run_id=run_id,
            station_definition="st1",
            uut_serial_number="SN001",
        )
        log.emit(event)
        log.close()

        reader = ipc.open_stream(pa.OSFile(str(log.path), "rb"))
        table = reader.read_all()
        assert len(table) == 1
        data = json.loads(table.column("json")[0].as_py())
        assert data["event_type"] == "run.started"
        assert data["station_definition"] == "st1"
        assert data["received_at"] is not None

    def test_emit_sets_received_at(self, tmp_path):
        log = EventLog(tmp_path / "events", uuid4())
        event = RunEnded(outcome="passed")
        assert event.received_at is None

        log.emit(event)
        assert event.received_at is not None
        log.close()

    def test_subscriber_dispatch(self, tmp_path):
        log = EventLog(tmp_path / "events", uuid4())
        received = []

        class Sub(EventSubscriber):
            format_name = "test"
            event_types = {MeasurementRecorded}

            def open(self):
                pass

            def on_event(self, event):
                received.append(event)

            def close(self):
                pass

        log.add_subscriber(Sub())

        # Should NOT dispatch (wrong type)
        log.emit(SessionStarted(station_definition="st1"))
        assert len(received) == 0

        # Should dispatch
        log.emit(
            MeasurementRecorded(
                step_name="s",
                step_index=0,
                measurement_name="v",
                value=1.0,
            )
        )
        assert len(received) == 1
        log.close()

    def test_failed_subscriber_disabled(self, tmp_path):
        import warnings as w

        log = EventLog(tmp_path / "events", uuid4())
        call_count = 0

        class BadSub(EventSubscriber):
            format_name = "bad-disabled"
            event_types = {MeasurementRecorded}

            def open(self):
                pass

            def on_event(self, event):
                nonlocal call_count
                call_count += 1
                raise RuntimeError("boom")

            def close(self):
                pass

        log.add_subscriber(BadSub())

        with w.catch_warnings(record=True):
            w.simplefilter("always")
            log.emit(
                MeasurementRecorded(
                    step_name="s",
                    step_index=0,
                    measurement_name="m1",
                    value=1.0,
                )
            )
            log.emit(
                MeasurementRecorded(
                    step_name="s",
                    step_index=0,
                    measurement_name="m2",
                    value=2.0,
                )
            )

        assert call_count == 1
        log.close()

    def test_multiple_events_in_one_file(self, tmp_path):
        run_id = uuid4()
        log = EventLog(tmp_path / "events", run_id)

        log.emit(RunStarted(run_id=run_id, station_definition="st1", uut_serial_number="SN001"))
        log.emit(
            MeasurementRecorded(
                run_id=run_id,
                step_name="s",
                step_index=0,
                measurement_name="v",
                value=1.0,
            )
        )
        log.emit(RunEnded(run_id=run_id, outcome="passed"))
        log.close()

        reader = ipc.open_stream(pa.OSFile(str(log.path), "rb"))
        table = reader.read_all()
        types = table.column("event_type").to_pylist()
        assert types == ["run.started", "measurement.recorded", "run.ended"]

    def test_ipc_file_carries_schema_version(self, tmp_path):
        """Round-trip: written IPC file's Arrow schema metadata carries schema_version."""
        run_id = uuid4()
        log = EventLog(tmp_path / "events", run_id)
        log.emit(RunStarted(run_id=run_id, station_definition="st1", uut_serial_number="SN001"))
        log.emit(RunEnded(run_id=run_id, outcome="passed"))
        log.close()

        reader = ipc.open_stream(pa.OSFile(str(log.path), "rb"))
        schema = reader.schema
        assert schema.metadata is not None, "Arrow schema metadata must not be None"
        assert b"schema_version" in schema.metadata, (
            "Arrow schema metadata must contain 'schema_version'"
        )
        assert schema.metadata[b"schema_version"] == EVENT_LOG_SCHEMA_VERSION.encode(), (
            f"Expected schema_version={EVENT_LOG_SCHEMA_VERSION!r}, "
            f"got {schema.metadata[b'schema_version']!r}"
        )

    def test_date_dir_is_utc(self, tmp_path):
        """Date-partitioned directory name equals the UTC date (task #19 — UTC everywhere)."""
        from datetime import UTC, datetime

        log = EventLog(tmp_path / "events", uuid4())
        log.emit(RunStarted(station_definition="st1", uut_serial_number="SN001"))
        log.close()

        expected_date = datetime.now(UTC).date().isoformat()
        date_dirs = [p.name for p in (tmp_path / "events").iterdir() if p.is_dir()]
        assert date_dirs == [expected_date], (
            f"Expected UTC date dir '{expected_date}', got {date_dirs}"
        )


class TestEventOffsets:
    """event_offset is this writer's position in its file: dense and in file order.

    The forwarder's cursor and the server's per-writer high-water mark both
    advance past everything at or below the last offset they saw, so a row
    written after a higher offset, or an offset with no row, is lost.
    """

    def test_concurrent_emits_reach_the_file_in_offset_order(self, tmp_path):
        log = EventLog(tmp_path / "events", uuid4(), flush_threshold=3)
        threads, per_thread = 8, 100
        old_interval = sys.getswitchinterval()
        sys.setswitchinterval(1e-6)  # force thread switches between offset and append
        try:
            workers = [
                threading.Thread(
                    target=lambda: [
                        log.emit(RunStarted(station_definition="st1", uut_serial_number="SN"))
                        for _ in range(per_thread)
                    ]
                )
                for _ in range(threads)
            ]
            for w in workers:
                w.start()
            for w in workers:
                w.join()
        finally:
            sys.setswitchinterval(old_interval)
        log.close()

        table = ipc.open_stream(pa.OSFile(str(log.path), "rb")).read_all()
        offsets = table.column("event_offset").to_pylist()
        assert offsets == list(range(threads * per_thread))

    def test_event_that_fails_to_build_takes_no_offset(self, tmp_path, monkeypatch):
        log = EventLog(tmp_path / "events", uuid4())
        log.emit(RunStarted(station_definition="st1", uut_serial_number="SN1"))

        def boom(self):
            raise RuntimeError("payload failed")

        with monkeypatch.context() as m:
            m.setattr(RunStarted, "typed_payload_values", boom)
            try:
                log.emit(RunStarted(station_definition="st1", uut_serial_number="SN2"))
            except RuntimeError:
                pass
        log.emit(RunStarted(station_definition="st1", uut_serial_number="SN3"))
        log.close()

        table = ipc.open_stream(pa.OSFile(str(log.path), "rb")).read_all()
        assert table.column("event_offset").to_pylist() == [0, 1]


class TestSegmentRotation:
    def test_each_segment_holds_the_row_limit_not_one_flush(self, tmp_path):
        from testerkit.data.event_log import _EventIPCWriter

        schema = pa.schema([("n", pa.int64())])
        writer = _EventIPCWriter(
            tmp_path / "seg.arrow",
            schema,
            flush_threshold=2,
            max_rows_per_segment=10,
        )
        for i in range(60):
            writer.append({"n": i})
        writer.close()

        paths = writer.all_paths
        sizes = [len(ipc.open_stream(pa.OSFile(str(p), "rb")).read_all()) for p in paths]
        # Closed segments each hold the limit (rotation is checked after a flush).
        assert sizes[:-1] and all(10 <= s < 12 for s in sizes[:-1]), sizes
        assert sum(sizes) <= 60


def _on_disk(log: EventLog) -> list[str]:
    table = read_ipc_batches(log.path)
    return [] if table is None else table.column("id").to_pylist()


def _reading(outcome: str) -> MeasurementRecorded:
    return MeasurementRecorded(step_name="t", step_index=0, measurement_name="v", outcome=outcome)


@pytest.mark.parametrize(
    "event",
    [
        RunStarted(),
        StepStarted(step_name="t", step_index=0),
        _reading("failed"),
        _reading("errored"),
    ],
    ids=["run", "step", "failed", "errored"],
)
def test_it_is_on_disk_as_soon_as_it_is_emitted(tmp_path, event: EventBase) -> None:
    """What a program killed right after it leaves behind: the event and all before it."""
    sent: list[int] = []
    log = EventLog(
        tmp_path, uuid4(), flush_threshold=1000, on_flush=lambda b: sent.append(b.num_rows)
    )
    earlier = _reading("passed")
    log.emit(earlier)
    log.emit(event)
    assert _on_disk(log) == [str(earlier.id), str(event.id)]
    # The run's start is also sent at once: a run killed in setup has only that.
    assert sum(sent) == (2 if isinstance(event, RunStarted) else 0)
    log.close()
    # Writing early changes neither what is sent nor what the file holds.
    assert sum(sent) == 2 and len(_on_disk(log)) == 2
