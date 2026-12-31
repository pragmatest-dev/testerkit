"""Runner-neutral instrument-event emission.

Each runner emits ``InstrumentConnected`` events for the instruments
its session resolved. The shape is the same across runners — only
the source of the records differs (pytest reads
``get_instrument_records()`` from the active state; OpenHTF reads
its own plug registry, etc.).
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from testerkit.data.events import InstrumentConnected
from testerkit.execution.run_scope import (
    RunScope,
    instrument_cal_fields,
    instrument_info_fields,
)
from testerkit.models.instrument import InstrumentRecord


def emit_instrument_events(
    logger: RunScope,
    event_log: Any,
    records: dict[str, InstrumentRecord],
    connected: Collection[str] = (),
) -> None:
    """Emit one ``InstrumentConnected`` per resolved instrument.

    ``connected`` is true for the roles in *connected* (connected before step 1) and false for
    the rest (declared only).
    """
    for role, rec in records.items():
        event = InstrumentConnected(
            session_id=logger._session_id,
            run_id=logger.test_run.run_id,
            role=role,
            definition=rec.definition,
            driver=rec.driver,
            resource_name=rec.resource_name,
            protocol=rec.protocol,
            **instrument_info_fields(rec, connected=role in connected),
            **instrument_cal_fields(rec),
            mocked=rec.mocked,
            connected=role in connected,
        )
        event_log.emit(event)
