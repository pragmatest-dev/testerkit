"""Live FileStore streams panel.

Subscribes to :class:`~testerkit.data.events.FileStarted` and
:class:`~testerkit.data.events.FileEnded` events from the EventStore
and renders a row per stream: name / format / status (OPEN → DONE) /
size / link to the artifact viewer once the stream closes.

This is the **discovery** view per the lifecycle-only File event
model (see ``data-stores.md`` §6). Sample data — i.e. the bytes
themselves — flows on a separate transport (the file on disk;
consumers range-read or format-decode it). The event log tells
operators *what's open* and *what closed when*; clicking through
to the artifact viewer hands them the bytes.

Push-based: no polling — :func:`ui_subscribe` delivers each File*
event on the NiceGUI thread the moment it lands.
"""

from __future__ import annotations

import urllib.parse
from collections.abc import Callable
from typing import Any
from uuid import UUID

from nicegui import ui

from testerkit.data.event_store import EventStore
from testerkit.ui.components.site_scope import SiteScope
from testerkit.ui.shared.event_binding import ui_subscribe
from testerkit.ui.shared.timestamps import format_time_short

_STATUS_OPEN_CLS = "px-2 py-0.5 rounded text-xs font-semibold bg-run-soft text-run"
_STATUS_DONE_CLS = "px-2 py-0.5 rounded text-xs font-semibold bg-pass-soft text-pass"


def create_file_streams_panel(
    store: EventStore,
    *,
    run_id: UUID | None = None,
    session_id: UUID | None = None,
    scope: SiteScope | None = None,
    only_runs: set[str] | None = None,
    on_first: Callable[[], None] | None = None,
) -> tuple[ui.column, Callable[[], None]]:
    """Live streams table — scoped to ``run_id`` when supplied.

    A row appears when ``FileStarted`` lands; its status flips from
    OPEN → DONE and the size + artifact link populate when the
    matching ``FileEnded`` (by ``file_id``) arrives.

    ``run_id`` filters the subscription to events whose ``run_id``
    matches — used by ``/results/{run_id}`` so operators only see streams
    from the run they're looking at. ``None`` shows everything (for
    diagnostic / aggregate views). ``session_id`` covers every site of a launch instead:
    each row names its site and *scope* filters by it. *only_runs* lists the files of those
    runs only. With *on_first* the panel shows nothing until its first file, then calls it.

    Returns ``(container, unsubscribe)`` so the caller can stop
    updates on page teardown.
    """
    # file_id → (status_label, size_label, link_container)
    stream_rows: dict[str, tuple[ui.label, ui.label, ui.row]] = {}
    # file_id → (the row, the event that opened it), for the site filter
    lines: dict[str, tuple[ui.row, ui.label | None, dict[str, Any]]] = {}

    container = ui.column().classes("w-full gap-2")

    container.set_visibility(on_first is None)
    with container:
        placeholder = ui.label("No streams yet").classes("text-sm text-muted italic")
        header = ui.row().classes("w-full px-3 py-1 border-b border-line no-wrap gap-2 hidden")
        with header:
            if scope is not None:
                ui.label("Site").classes("w-10 text-xs font-semibold text-muted")
            ui.label("Name").classes("flex-1 min-w-0 text-xs font-semibold text-muted")
            ui.label("Format").classes("w-16 text-xs font-semibold text-muted gt-xs")
            ui.label("Status").classes("w-14 text-xs font-semibold text-muted")
            ui.label("Size").classes("w-24 text-xs font-semibold text-muted")
            ui.label("Opened").classes("w-20 text-xs font-semibold text-muted gt-xs")
            ui.label("Artifact").classes("w-14 text-xs font-semibold text-muted")
        rows_container = ui.column().classes("w-full gap-0")

    placeholder_removed = False

    def _on_started(evt: dict) -> None:
        nonlocal placeholder_removed

        sid = evt.get("file_id")
        if not sid:
            return
        if only_runs is not None and evt.get("run_id") not in only_runs:
            return
        if sid in stream_rows:
            return  # idempotent — already shown

        if not placeholder_removed:
            placeholder_removed = True
            placeholder.delete()
            header.classes(remove="hidden")
            if on_first is not None:
                container.set_visibility(True)
                on_first()

        name = evt.get("name") or "(unnamed)"
        fmt = evt.get("format") or "?"
        opened_at = format_time_short(evt.get("occurred_at") or evt.get("received_at") or "")

        with rows_container:
            with ui.row().classes(
                "w-full px-3 py-1.5 border-b border-line items-center no-wrap gap-2"
            ) as line:
                site_lbl = (
                    ui.label(scope.site_of(evt) or "—").classes(
                        "w-10 text-sm font-semibold text-muted"
                    )
                    if scope is not None
                    else None
                )
                ui.label(name).classes("flex-1 min-w-0 truncate text-sm font-mono text-text")
                ui.label(fmt).classes("w-16 text-xs text-muted font-mono gt-xs")
                with ui.element("div").classes("w-14"):
                    status_lbl = ui.label("OPEN").classes(_STATUS_OPEN_CLS)
                size_lbl = ui.label("still being written").classes("w-24 text-xs text-muted")
                ui.label(opened_at).classes("w-20 text-xs text-muted gt-xs")
                link_container = ui.row().classes("w-14 items-center")
        stream_rows[sid] = (status_lbl, size_lbl, link_container)
        lines[sid] = (line, site_lbl, evt)
        line.set_visibility(scope is None or scope.shows(evt))

    def _on_ended(evt: dict) -> None:
        sid = evt.get("file_id")
        if not sid or sid not in stream_rows:
            return
        status_lbl, size_lbl, link_container = stream_rows[sid]

        status_lbl.set_text("DONE")
        status_lbl.classes(remove=_STATUS_OPEN_CLS)
        status_lbl.classes(add=_STATUS_DONE_CLS)

        size = evt.get("size_bytes")
        if isinstance(size, int):
            size_lbl.set_text(_format_size(size))

        uri = evt.get("uri")
        if uri:
            with link_container:
                # /api/files/content resolves file:// URIs via FileStore (the run
                # may not be materialized yet, so /api/runs/{id}/ref isn't
                # available for live streams).
                encoded = urllib.parse.quote(uri, safe="")
                ui.link("open →", f"/api/files/content?uri={encoded}").classes(
                    "text-xs text-accent hover:underline"
                )

    def _apply_site_filter() -> None:
        for line, site_lbl, evt in lines.values():
            line.set_visibility(scope is None or scope.shows(evt))
            if scope is not None and site_lbl is not None:
                site_lbl.set_text(scope.site_of(evt) or "—")

    if scope is not None:
        scope.on_change(_apply_site_filter)
    unsub_started = ui_subscribe(
        store, _on_started, event_type="file.started", run_id=run_id, session_id=session_id
    )
    unsub_ended = ui_subscribe(
        store, _on_ended, event_type="file.ended", run_id=run_id, session_id=session_id
    )

    def unsubscribe() -> None:
        unsub_started()
        unsub_ended()

    return container, unsubscribe


def _format_size(n: int) -> str:
    """Human-friendly byte size."""
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    if n < 1024 * 1024 * 1024:
        return f"{n / (1024 * 1024):.1f} MB"
    return f"{n / (1024 * 1024 * 1024):.2f} GB"
