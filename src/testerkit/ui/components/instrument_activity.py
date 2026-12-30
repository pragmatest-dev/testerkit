"""Live instrument activity table component.

Displays a scrollable, auto-updating table of instrument read/set/configure
events from the shared EventStore. Shows cross-process activity.

Usage::

    with ui.card().classes("w-full"):
        ui.label("My Activity Log").classes("text-lg")
        create_instrument_activity(store)
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from nicegui import ui

from testerkit.data.event_store import EventStore
from testerkit.ui.shared.components import (
    STICKY_TABLE_CSS,
    table_cell_slot,
    table_col,
    testerkit_table,
)
from testerkit.ui.shared.event_binding import ui_subscribe
from testerkit.utils import local_time

_INSTRUMENT_TYPES = {
    "instrument.read",
    "instrument.set",
    "instrument.configured",
}
_MAX_DETAIL_LEN = 40


def _truncate(val: object) -> str:
    s = str(val)
    if len(s) > _MAX_DETAIL_LEN:
        return s[: _MAX_DETAIL_LEN - 3] + "..."
    return s


def create_instrument_activity(
    store: EventStore,
    *,
    height: str = "250px",
) -> ui.table:
    """Create a live instrument activity table with sticky header.

    Place inside any container (card, column, etc). Returns
    the ``ui.table`` so callers can further style it.

    Args:
        height: CSS height for the scrollable area (e.g. "250px").
    """
    ui.add_css(STICKY_TABLE_CSS)
    label_cache: dict[str, str] = {}

    def _session_label(sid: str) -> str:
        if sid not in label_cache:
            short = sid[:4]
            try:
                found = store.sessions(session_id=UUID(sid), limit=1)
            except ValueError:
                found = []
            if found:
                client = found[0].get("client") or found[0].get("session_type") or "session"
                label_cache[sid] = f"{client} #{short}"
            else:
                label_cache[sid] = f"#{short}"
        return label_cache[sid]

    def _format_row(evt: dict) -> dict | None:
        et = evt.get("event_type", "")
        if et not in _INSTRUMENT_TYPES:
            return None
        ts = evt.get("received_at") or evt.get("occurred_at") or ""
        sid = str(evt.get("session_id", ""))
        if et == "instrument.read":
            detail = f"{evt.get('channel_id', '')} = {_truncate(evt.get('value', ''))}"
        elif et == "instrument.set":
            detail = (
                f"{evt.get('channel_id', '')}.{evt.get('attribute', '')} = "
                f"{_truncate(evt.get('value', ''))}"
            )
        elif et == "instrument.configured":
            role = evt.get("instrument_role", "")
            detail = f"{role}.{evt.get('method', '')}()"
        else:
            detail = ""
        return {
            "time": local_time(str(ts), "%H:%M:%S.%f")[:-3] if ts else "",
            "event": et,
            "source": _session_label(sid),
            "detail": detail,
        }

    table = testerkit_table(
        [
            table_col("time", "Time", width="80px"),
            table_col("event", "Event", width="100px"),
            table_col("source", "Source", width="180px"),
            table_col("detail", "Detail"),
        ],
        per_page=0,
    )
    table.classes("testerkit-sticky-table")
    table.style(f"height: {height}")
    table_cell_slot(table, "time", "cell-muted")
    table.add_slot(
        "body-cell-event",
        """
        <q-td :props="props">
            <span :class="'event-badge ' + props.value.split('.')[1]">
                {{ props.value.split('.')[1] }}
            </span>
        </q-td>
    """,
    )
    table_cell_slot(table, "source", "cell-dim")

    max_rows = 200
    all_rows: list[dict] = []
    row_idx = 0
    dirty = False

    def _on_activity(evt: dict) -> None:
        nonlocal row_idx, dirty
        row = _format_row(evt)
        if row is None:
            return
        row["idx"] = row_idx
        row_idx += 1
        all_rows.insert(0, row)
        del all_rows[max_rows:]
        dirty = True

    def _flush_table() -> None:
        nonlocal dirty
        if dirty:
            dirty = False
            table.update_rows(all_rows)

    ui.timer(0.5, _flush_table)
    ui_subscribe(store, _on_activity, since=datetime.now(UTC))

    return table
