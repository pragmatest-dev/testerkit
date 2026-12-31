"""Tests for EventLog writer and subscriber dispatch."""

import json
import os
import sys
import threading
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit.data._append_file import read_append
from testerkit.data._events_prune import session_id_of
from testerkit.data._ipc_writer import read_ipc_batches
from testerkit.data.event_log import (
    EVENT_LOG_SCHEMA_VERSION,
    PROCESS_KEY,
    EventLog,
    EventSubscriber,
    WritingProcess,
    event_file_may_be_written,
    read_event_file,
)
from testerkit.data.events import (
    EventBase,
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    SessionStarted,
    StepStarted,
)
from testerkit.replication import WalScanner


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
            tmp_path,
            "seg",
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


class TestEventFiles:
    def test_the_name_has_the_writer_and_the_header_the_process(self, tmp_path):
        session = uuid4()
        log = EventLog(tmp_path, session)
        log.emit_and_release(RunStarted())
        log.emit_and_release(RunStarted())

        first, second = sorted(tmp_path.glob("*/*.arrow"))
        table = read_ipc_batches(first)
        assert table is not None
        writer = table.column("writer_key")[0].as_py()[:8]
        assert [first.name, second.name] == [
            f"{session}-{writer}_0.arrow",
            f"{session}-{writer}_1.arrow",
        ]
        raw = table.schema.metadata[PROCESS_KEY]
        process = WritingProcess.model_validate_json(raw)
        assert process.pid == os.getpid()
        assert process.started_at.utcoffset() == timedelta(0)
        assert process.started_at <= datetime.now(UTC)
        assert json.loads(raw)["started_at"].endswith("+00:00")

    def test_two_logs_of_a_session_write_their_own_files(self, tmp_path):
        session = uuid4()
        one, two = EventLog(tmp_path, session), EventLog(tmp_path, session)
        one.emit(RunStarted())
        two.emit(RunStarted())
        one.close()
        two.close()
        assert one.path != two.path
        assert [len(_on_disk(one)), len(_on_disk(two))] == [1, 1]

    def test_the_date_change_starts_the_next_file_in_the_new_folder(self, tmp_path, monkeypatch):
        day = ["2026-01-01"]
        monkeypatch.setattr("testerkit.data.event_log.utc_today", lambda: day[0])
        log = EventLog(tmp_path, uuid4())
        log.emit(RunStarted())
        first = log.path
        day[0] = "2026-01-02"
        log.emit(RunStarted())
        second = log.path
        day[0] = "2026-01-01"  # a clock set back stays in the newest folder
        log.emit(RunStarted())
        assert log.path == second
        log.close()

        assert [first.parent.name, second.parent.name] == ["2026-01-01", "2026-01-02"]
        assert second.name == first.name.replace("_0.arrow", "_1.arrow")
        ended = read_append(first)
        assert ended is not None and ended.closed
        tables = [read_ipc_batches(path) for path in (first, second)]
        rows = [row for table in tables if table is not None for row in table.to_pylist()]
        assert [row["event_offset"] for row in rows] == [0, 1, 2]
        assert len({row["writer_key"] for row in rows}) == 1
        assert len(log.events()) == 3

    def test_an_open_file_is_being_written_only_while_its_process_runs(self, tmp_path, monkeypatch):
        log = EventLog(tmp_path, uuid4())
        log.emit(RunStarted())
        assert event_file_may_be_written(log.path)
        log.close()
        assert not event_file_may_be_written(log.path)  # ended: nothing more comes

        gone = WritingProcess(pid=4194303, started_at=datetime.now(UTC))  # no such process
        header = {PROCESS_KEY: gone.model_dump_json().encode()}
        monkeypatch.setattr("testerkit.data.event_log._process_header", lambda: header)
        dead = EventLog(tmp_path, uuid4())
        dead.emit(RunStarted())
        assert not event_file_may_be_written(dead.path)

    @pytest.mark.parametrize("entry", [b"41872", b'{"pid": "41872"}', b"{not json"])
    def test_a_process_entry_that_cannot_be_read_hides_no_rows(
        self, tmp_path, monkeypatch, caplog, entry: bytes
    ):
        monkeypatch.setattr(
            "testerkit.data.event_log._process_header", lambda: {PROCESS_KEY: entry}
        )
        log = EventLog(tmp_path, uuid4())
        log.emit(RunStarted())

        read, complete = read_event_file(log.path)
        assert complete and read is not None and read.num_rows == 1
        forwarded = WalScanner().read(tmp_path, {})
        assert forwarded is not None and forwarded.num_rows == 1
        assert event_file_may_be_written(log.path)  # nobody to ask: look again
        assert len([r for r in caplog.records if str(log.path) in r.getMessage()]) == 1
        log.close()
        assert not event_file_may_be_written(log.path)  # ended, whoever wrote it

    def test_a_taken_name_is_passed_over(self, tmp_path):
        session = uuid4()
        log = EventLog(tmp_path, session)
        taken = log.path
        taken.parent.mkdir(parents=True, exist_ok=True)
        taken.write_bytes(b"someone else's")

        log.emit(RunStarted())
        log.emit(RunStarted())
        log.close()

        assert taken.read_bytes() == b"someone else's"
        assert log.path.name == taken.name.replace("_0.arrow", "_1.arrow")
        assert len(_on_disk(log)) == 2

    def test_a_file_whose_writer_has_a_later_one_is_finished(self, tmp_path, monkeypatch):
        day = ["2026-01-01"]
        monkeypatch.setattr("testerkit.data.event_log.utc_today", lambda: day[0])
        log = EventLog(tmp_path, uuid4())
        log.emit(RunStarted())
        first = log.path
        kept = first.read_bytes()  # open, no end marker
        day[0] = "2026-01-02"  # the next file is in another date folder
        log.emit(RunStarted())
        log.close()

        first.write_bytes(kept[:-8])  # as if it was never ended: a torn tail
        assert not event_file_may_be_written(first)
        log.path.unlink()
        assert event_file_may_be_written(first)  # its process runs and nothing came after

    def test_a_0_7_file_is_told_by_its_header_not_its_name(self, tmp_path):
        """A 0.7 file has no process in its header, so the id in its name counts."""
        log = EventLog(tmp_path, uuid4())
        log.emit(RunStarted())
        table = read_ipc_batches(log.path)
        log.close()
        assert table is not None
        old = table.replace_schema_metadata(
            {k: v for k, v in table.schema.metadata.items() if not k.startswith(b"testerkit.")}
        )
        path = log.path.with_name(f"{log.session_id}-{os.getpid()}.arrow")
        with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, old.schema) as writer:
            writer.write_table(old)

        read, complete = read_event_file(path)
        assert complete and read is not None and read.num_rows == 1
        assert event_file_may_be_written(path)  # the end marker says nothing for 0.7
        assert session_id_of(path) == str(log.session_id)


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
