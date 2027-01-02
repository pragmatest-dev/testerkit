"""Runner-neutral instrument-event emission.

Each runner emits ``InstrumentConnected`` events for the instruments
it connected before the run opened. The shape is the same across runners — only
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
    connected: Collection[str],
) -> None:
    """Emit ``InstrumentConnected`` for each instrument in *connected*.

    These connected before the run opened; the pool reports one that connects later. An
    instrument nothing connected gets no event (Y443).
    """
    for role, rec in records.items():
        if role not in connected:
            continue
        event = InstrumentConnected(
            session_id=logger._session_id,
            run_id=logger.test_run.run_id,
            instrument_role=role,
            definition=rec.definition,
            driver=rec.driver,
            resource_name=rec.resource_name,
            protocol=rec.protocol,
            **instrument_info_fields(rec),
            **instrument_cal_fields(rec),
            mocked=rec.mocked,
            connected=True,
        )
        event_log.emit(event)
