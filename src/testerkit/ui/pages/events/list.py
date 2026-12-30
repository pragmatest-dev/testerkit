"""Events browser — filter the event log across sessions and time."""

from __future__ import annotations

import html
import json
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from nicegui import ui

# Local ``json`` is used by the per-event detail dialog; ``push_url_state``
# imports its own json on demand.
from testerkit.config_errors import ConfigError
from testerkit.data.old_names import check_event_type
from testerkit.ui.shared.components import (
    data_table,
    filter_row,
    format_datetime,
    format_session_label,
    index_being_built,
    multi_select_filter,
    page_header,
    page_layout,
    push_url_state,
    refresh_button,
    render_no_data_card,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import get_session, query_events, query_sessions
from testerkit.ui.shared.timestamps import (
    ask_browser_zone,
    browser_zone,
    in_zone,
    parse_iso_timestamp,
)

MAX_EVENTS = 10_000  # the most one table reads

# Curated event-type list. The actual event store can hold any value
# (see ``src/testerkit/data/events.py`` for the full ~25-class set); the
# entries below are the categories worth a one-click filter. Every
# value here must match the literal ``event_type`` of an actual event
# class in events.py — drift quietly breaks the filter (no rows
# returned).
_EVENT_TYPE_OPTIONS: list[str] = [
    "(any)",
    "session.started",
    "session.ended",
    "run.started",
    "run.ended",
    "test.step_started",
    "test.step_ended",
    "test.measurement",
    "channel.started",
    "instrument.set",
    "fixture.instrument_connected",
    "fixture.instrument_disconnected",
    "prompt.opened",
    "prompt.answer_offered",
    "prompt.answered",
    "warning.raised",
]


@ui.page("/events")
async def events_page(
    request: Request,
    event_type: str = "",
    role: str = "",
    since: str = "",
    limit: int = 100,
) -> None:
    """Browse the event log with filter widgets + refresh.

    Filter state is mirrored into the URL via ``history.replaceState``
    so views are bookmarkable and shareable. Page-load reads URL
    params back into the widgets so a deep link opens at the same
    filtered state. Same pattern as ``/metrics`` and ``/explore``.
    """
    create_layout("Events")
    chosen = [s for s in request.query_params.getlist("session_id") if s]

    # A type from the address stays chosen, listed or not.
    type_options = list(_EVENT_TYPE_OPTIONS)
    if event_type and event_type not in type_options:
        type_options.append(event_type)
    initial_event_type = event_type or "(any)"

    with page_layout():
        page_header("Event Log", icon="event_note")
        ui.label(
            "Browse every event the platform recorded — session lifecycle, "
            "instrument reads, test measurements, prompts."
        ).classes("text-sm text-muted")

        filters = _Filters()

        def reload() -> None:
            """Read the list of sessions again, then the events."""
            chosen = filters.sessions()
            filters.session_select.set_options(_session_options(chosen), value=chosen)
            refresh()

        def refresh() -> None:
            current_limit = filters.limit()
            sessions = filters.sessions()
            since_at = _read_since(filters.since()) if filters.since_input.validate() else None
            # An offset is written only when the browser's zone is known.
            address = since_at.isoformat() if since_at and browser_zone() else filters.since()
            push_url_state(
                "/events",
                {
                    "session_id": sessions,
                    "event_type": filters.event_type(),
                    "role": filters.role(),
                    "since": address if since_at else "",
                    "limit": current_limit if current_limit != 100 else "",
                },
            )
            try:
                check_event_type(filters.event_type())
            except ConfigError as exc:
                count_label.text = ""
                table_slot.clear()
                render_no_data_card(
                    table_slot,
                    title=exc.problem[:1].upper() + exc.problem[1:],
                    reason=exc.fix or "",
                    icon="error_outline",
                )
                return
            events = _events_of(
                sessions,
                event_type=filters.event_type() or None,
                role=filters.role() or None,
                since=since_at.astimezone(UTC).isoformat() if since_at else None,
                limit=current_limit,
            )
            count_label.text = f"{len(events)} event(s)"
            render_events_table(table_slot, events)

        # data-testid attributes are stable selectors for the
        # screenshot-regeneration script (scripts/regenerate-ui-
        # screenshots.py). Don't drop them without updating that
        # script's MANIFEST.
        # Filters render FIRST (above the table) so they read in
        # natural top-down order. The table slot is reserved second.
        with ui.card().classes("w-full").props('data-testid="events-filters"'):
            with filter_row("w-full p-2"):
                filters.session_select = multi_select_filter(
                    "Session",
                    _session_options(chosen),
                    chosen,
                    lambda _: refresh(),
                    classes="w-64 sm:w-80 testerkit-wide",
                )
                filters.event_type_select = ui.select(
                    type_options,
                    value=initial_event_type,
                    label="Event type",
                    on_change=lambda _: refresh(),
                ).classes("w-56")
                filters.role_input = ui.input(
                    "Role", value=role, on_change=lambda _: refresh()
                ).classes("w-40")
                filters.since_input = ui.input(
                    "Since (ISO)",
                    value=since,
                    on_change=lambda _: refresh(),
                    validation=_since_problem,
                ).classes("w-56")
                filters.limit_input = ui.number(
                    "Limit",
                    value=limit if limit and limit > 0 else 100,
                    min=1,
                    max=MAX_EVENTS,
                    step=50,
                    on_change=lambda _: refresh(),
                ).classes("w-28")
                refresh_button(lambda: reload())

        count_label = ui.label().classes("text-sm text-muted px-2 py-1")
        table_slot = (
            ui.column().classes("w-full flex-1 min-h-96 gap-0").props('data-testid="events-table"')
        )

        # Before Since is read, and written to the address with its offset.
        if browser_zone() is None:
            await ask_browser_zone()
        refresh()


def _session_options(chosen: list[str]) -> dict[str, str]:
    """The sessions the filter offers, latest first, each by its start and the program that
    opened it. A chosen session older than the list is added to it."""
    listed = {str(s.get("session_id")): s for s in query_sessions().get("sessions") or []}
    options = {sid: format_session_label(s) for sid, s in reversed(listed.items())}
    for sid in chosen:
        if sid not in options:
            older = get_session(sid)
            if older:
                options[sid] = format_session_label(older)
            elif (building := index_being_built("events")) is not None:
                options[sid] = f"Session (events index being built: {building.counts()})"
            else:
                options[sid] = "Session not found"
    return options


def _read_since(text: str) -> datetime | None:
    """The Since field: a time without an offset is in the browser's zone. ``None`` when empty.

    Raises:
        ValueError: *text* is not a date and time.
    """
    if not text:
        return None
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = in_zone(moment, browser_zone())
    try:
        moment.astimezone(UTC)
    except OverflowError as exc:  # the first and last day of the calendar
        raise ValueError(text) from exc
    return moment


def _since_problem(text: str | None) -> str | None:
    """What the Since field shows under a text that is not a date and time."""
    try:
        _read_since((text or "").strip())
    except ValueError:
        return "Not a date and time, such as 2026-12-26T06:00"
    return None


def _events_of(
    sessions: list[str],
    *,
    event_type: str | None,
    role: str | None,
    since: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    """The newest ``limit`` events that match, of the chosen sessions or of all, latest first."""
    events: list[dict[str, Any]] = []
    for sid in sessions or [None]:
        if sid is not None and get_session(sid) is None and index_being_built("events") is None:
            continue  # an address naming no session matches nothing
        payload = query_events(
            session_id=sid, event_type=event_type, role=role, since=since, limit=limit
        )
        events += payload.get("events") or []
    return _newest_first(events)[:limit]


def _newest_first(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The events by their time, the latest one first."""
    # The store gives the later one of two equal times last; the sort keeps the order given.
    return sorted(
        reversed(events),
        key=lambda e: parse_iso_timestamp(str(e.get("occurred_at"))),
        reverse=True,
    )


class _Filters:
    """Tiny container so callbacks read filter values lazily."""

    session_select: ui.select
    event_type_select: ui.select
    role_input: ui.input
    since_input: ui.input
    limit_input: ui.number

    def sessions(self) -> list[str]:
        return list(self.session_select.value or [])

    def event_type(self) -> str:
        v = (self.event_type_select.value or "").strip()
        return "" if v == "(any)" else v

    def role(self) -> str:
        return (self.role_input.value or "").strip()

    def since(self) -> str:
        return (self.since_input.value or "").strip()

    def limit(self) -> int:
        try:
            return max(1, min(MAX_EVENTS, int(self.limit_input.value or 100)))
        except (TypeError, ValueError):
            return 100


# A warning is marked with ``warn``; it is not an error.
_TYPE_CELL = r"""
<q-td :props="props">
  <q-badge v-if="props.value === 'warning.raised'" color="warning" :label="props.value" />
  <span v-else>{{ props.value }}</span>
</q-td>
"""


def render_events_table(
    slot: ui.column,
    events: list[dict[str, Any]],
    *,
    sites: dict[str, str] | None = None,
    none_title: str = "No events match the current filters.",
    none_reason: str = "Clear the filters above (or widen the time window) to see more events.",
) -> ui.table | None:
    """Replace ``slot`` content with a viewport-bound event table; a row opens its event."""
    slot.clear()

    with slot:
        if not events:
            render_no_data_card(
                ui.column().classes("w-full"),
                title=none_title,
                reason=none_reason,
                icon="notifications_off",
            )
            return None

        columns = [
            {"name": "occurred_at", "label": "Timestamp", "field": "occurred_at", "align": "left"},
            {"name": "event_type", "label": "Type", "field": "event_type", "align": "left"},
            {"name": "role", "label": "Role", "field": "role", "align": "left"},
            {"name": "summary", "label": "Summary", "field": "summary", "align": "left"},
        ]
        if sites:
            columns.insert(1, {"name": "site", "label": "Site", "field": "site", "align": "left"})
        table = data_table(
            columns=columns,
            rows=event_rows(events, sites),
            row_key="id",
            on_row_click=lambda r: _show_detail_dialog(events[int(r["id"])]),
            time_columns=["occurred_at"],
        )
        table.add_slot("body-cell-event_type", _TYPE_CELL)
        return table


def event_rows(
    events: list[dict[str, Any]], sites: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    """The table's rows, one per event; ``id`` is the event's place in ``events``. ``sites``
    names the site of each run."""
    return [
        {
            "id": str(idx),
            "occurred_at": format_datetime(evt.get("occurred_at"), milliseconds=True),
            "event_type": evt.get("event_type") or "",
            "role": evt.get("instrument_role") or evt.get("role") or "",
            "summary": _summarize(evt),
            "site": (sites or {}).get(evt.get("run_id") or "", ""),
        }
        for idx, evt in enumerate(events)
    ]


def _show_detail_dialog(event: dict[str, Any]) -> None:
    """Pop a dialog with the full event JSON."""
    with ui.dialog() as dialog, ui.card().classes("p-4 w-[min(900px,90vw)]"):
        ui.label(event.get("event_type") or "Event").classes("text-lg font-semibold mb-2")
        try:
            content = json.dumps(event, indent=2, default=str)
        except (TypeError, ValueError):
            content = repr(event)
        ui.html(
            f'<pre class="text-xs whitespace-pre-wrap break-all" '
            f'style="max-height:60vh;overflow:auto">{html.escape(content)}</pre>',
            sanitize=False,
        )
        with ui.row().classes("w-full justify-end mt-2"):
            ui.button("Close", on_click=dialog.close).classes("testerkit-button").props("flat")
    dialog.open()


def _summarize(event: dict[str, Any]) -> str:
    """One-line summary for the table — picks salient fields per event type."""
    et = event.get("event_type") or ""
    if et == "channel.started":
        ch = event.get("channel_id") or ""
        unit = event.get("unit") or ""
        return f"{ch} ({unit})" if unit else ch
    if et == "instrument.set":
        ch = event.get("channel_id") or ""
        val = event.get("value")
        unit = event.get("unit") or ""
        return f"{ch} ← {val} {unit}".strip()
    if et == "test.measurement":
        name = event.get("measurement_name") or ""
        val = event.get("value")
        outcome = event.get("outcome") or ""
        return f"{name} = {val} ({outcome})".strip()
    if et in ("session.started", "session.ended"):
        return event.get("station_definition") or ""
    if et in ("run.started", "run.ended"):
        return event.get("uut_serial_number") or event.get("station_definition") or ""
    if et.startswith("test.step"):
        return event.get("step_name") or ""
    if et == "warning.raised":
        where = event.get("step_path")
        return f"{where}: {event.get('message')}" if where else str(event.get("message") or "")
    return ""
