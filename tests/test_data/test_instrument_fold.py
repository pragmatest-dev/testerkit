"""One ``instruments[]`` entry per role, folded from the instrument events.

The run-start emission is declared (``connected=False``); the pool's connect
emission is real (``connected=True``). Each field takes its latest non-empty
value; ``connected`` takes the latest event's value.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

from testerkit.data._runs_duckdb_daemon import _INSTRUMENTS_PERSISTED_COLUMNS
from testerkit.data.backends._event_accumulator import (
    _INSTRUMENT_EVENT_TEXT_FIELDS,
    EventAccumulator,
    fold_instrument_events,
)
from testerkit.data.backends._row_helpers import INSTRUMENT_STRUCT_FIELDS
from testerkit.data.events import InstrumentConnected, RunStarted
from testerkit.execution.instrument_events import emit_instrument_events
from testerkit.instruments.pool import InstrumentPool
from testerkit.models.instrument import InstrumentRecord


def _acc() -> tuple[EventAccumulator, object, object]:
    run_id = uuid4()
    session_id = uuid4()
    acc = EventAccumulator()
    acc.on_event(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            station_definition="st1",
            uut_serial_number="SN001",
            occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    return acc, session_id, run_id


def _declared(session_id, run_id, role: str) -> InstrumentConnected:
    return InstrumentConnected(
        session_id=session_id,
        run_id=run_id,
        role=role,
        definition=f"{role}_def",
        driver="drivers.Fake",
        resource_name=f"FAKE::{role}",
        connected=False,
    )


def _connected(session_id, run_id, role: str, **extra) -> InstrumentConnected:
    return InstrumentConnected(
        session_id=session_id,
        run_id=run_id,
        role=role,
        resource_name=f"FAKE::{role}",
        connected=True,
        **extra,
    )


def test_two_role_run_has_two_entries():
    acc, sid, rid = _acc()
    for role in ("dmm", "psu"):
        acc.on_event(_declared(sid, rid, role))
    for role in ("dmm", "psu"):
        acc.on_event(_connected(sid, rid, role, serial_number=f"SN-{role}"))
    records = acc._build_instrument_records()
    assert [r["role"] for r in records] == ["dmm", "psu"]
    assert all(r["connected"] is True for r in records)


def test_run_stopped_before_connect_keeps_declared_entries():
    acc, sid, rid = _acc()
    for role in ("dmm", "psu"):
        acc.on_event(_declared(sid, rid, role))
    records = acc._build_instrument_records()
    assert [r["role"] for r in records] == ["dmm", "psu"]
    assert all(r["connected"] is False for r in records)


def test_field_only_in_run_start_event_survives_connect_event():
    acc, sid, rid = _acc()
    acc.on_event(_declared(sid, rid, "dmm"))
    acc.on_event(_connected(sid, rid, "dmm", serial_number="SN-dmm"))
    (entry,) = acc._build_instrument_records()
    assert entry["definition"] == "dmm_def"
    assert entry["driver"] == "drivers.Fake"
    assert entry["serial_number"] == "SN-dmm"
    assert entry["connected"] is True


class _Log:
    def __init__(self) -> None:
        self.events: list = []

    def emit(self, event) -> None:
        self.events.append(event)


def test_run_start_emission_is_declared_and_pool_connect_is_real():
    record = InstrumentRecord(
        role="dmm",
        instrument_id="dmm",
        resource_name="FAKE::dmm",
        definition="acme_dmm",
    )

    declared_log = _Log()
    scope = SimpleNamespace(_session_id=uuid4(), test_run=SimpleNamespace(id=uuid4()))
    emit_instrument_events(scope, declared_log, {"dmm": record})  # type: ignore[arg-type]
    (declared,) = declared_log.events
    assert declared.connected is False
    assert declared.definition == "acme_dmm"
    assert declared.resource_name == "FAKE::dmm"

    connect_log = _Log()
    pool = InstrumentPool(session_id=uuid4(), event_log=connect_log, channel_store=None)  # type: ignore[arg-type]
    pool._emit_connected("dmm", record)
    (connected,) = connect_log.events
    assert connected.connected is True
    assert connected.definition == "acme_dmm"


def test_materialized_columns_match_struct_fields():
    persisted = [c for c, _ in _INSTRUMENTS_PERSISTED_COLUMNS if c not in ("file_path", "run_id")]
    assert persisted == list(INSTRUMENT_STRUCT_FIELDS)


def test_fold_field_list_is_derived_from_struct_and_event_fields():
    carried = set(INSTRUMENT_STRUCT_FIELDS) & set(InstrumentConnected.model_fields)
    assert set(_INSTRUMENT_EVENT_TEXT_FIELDS) == carried - {"role", "mocked", "connected"}
    # A field on the entry struct AND the event is carried by the fold.
    assert {"definition", "resource_name", "cal_lab"} <= set(_INSTRUMENT_EVENT_TEXT_FIELDS)


def test_fold_instrument_events_one_entry_per_role():
    sid, rid = uuid4(), uuid4()
    entries = fold_instrument_events(
        [
            _declared(sid, rid, "dmm"),
            _connected(sid, rid, "dmm", serial_number="SN-dmm"),
        ]
    )
    assert len(entries) == 1
    assert entries[0]["definition"] == "dmm_def"
    assert entries[0]["serial_number"] == "SN-dmm"
    assert entries[0]["connected"] is True
