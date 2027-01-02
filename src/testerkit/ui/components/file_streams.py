"""Live FileStore streams panel.

Renders a row per file that ``files.stream`` writes: name / format / status (OPEN, then
DONE, or NOT CLOSED when the session ended first) / size / link to the artifact viewer
once the file is saved.

The list comes from the files service, which knows the streams, also those opened
before the page. The ``file.started`` / ``file.ended`` /
``session.ended`` events only say that the list changed.
"""

from __future__ import annotations

import logging
import time
import urllib.parse
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

import pyarrow as pa
from nicegui import run, ui

from testerkit.config_errors import ConfigError
from testerkit.data._flight_errors import FlightQueryError
from testerkit.data.event_store import EventStore
from testerkit.data.files.models import FileStream
from testerkit.ui.components.site_scope import SiteScope
from testerkit.ui.shared.event_binding import ui_subscribe
from testerkit.ui.shared.services import list_file_streams
from testerkit.ui.shared.timestamps import format_time_short

logger = logging.getLogger(__name__)

_STATUS_OPEN_CLS = "px-2 py-0.5 rounded text-xs font-semibold bg-run-soft text-run"
_STATUS_DONE_CLS = "px-2 py-0.5 rounded text-xs font-semibold bg-pass-soft text-pass"
_STATUS_CUT_CLS = "px-2 py-0.5 rounded text-xs font-semibold bg-warn-soft text-warn"

_STATUS = {
    "open": ("OPEN", _STATUS_OPEN_CLS),
    "done": ("DONE", _STATUS_DONE_CLS),
    "not closed": ("NOT CLOSED", _STATUS_CUT_CLS),
}

# How long until the list is asked for again after it could not be read.
_RETRY_SECONDS = 2.0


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

    A row appears when a stream opens; its status flips from
    OPEN → DONE and the size + artifact link populate once the file is
    saved, or to NOT CLOSED, with neither, when the session ended first.

    ``run_id`` keeps the streams of that run, used by ``/results/{run_id}``.
    ``None`` shows the open streams of every session (for
    diagnostic / aggregate views). ``session_id`` covers every site of a launch instead:
    each row names its site and *scope* filters by it. *only_runs* lists the files of those
    runs only. With *on_first* the panel shows nothing until its first file, then calls it.

    Returns ``(container, unsubscribe)`` so the caller can stop
    updates on page teardown.
    """
    # file_id → (the row, its site label, what the site filter reads)
    lines: dict[str, tuple[ui.row, ui.label | None, dict[str, str | None]]] = {}
    # file_id → (status_label, size_label, link_container)
    cells: dict[str, tuple[ui.label, ui.label, ui.row]] = {}
    # file_id → what its row shows now: a row not closed becomes done on a late close
    shown: dict[str, tuple[str, str | None, int | None]] = {}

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
            ui.label("Status").classes("w-24 text-xs font-semibold text-muted")
            ui.label("Size").classes("w-24 text-xs font-semibold text-muted")
            ui.label("Opened").classes("w-20 text-xs font-semibold text-muted gt-xs")
            ui.label("Artifact").classes("w-14 text-xs font-semibold text-muted")
        rows_container = ui.column().classes("w-full gap-0")

    placeholder_removed = False

    def _add(stream: FileStream) -> None:
        nonlocal placeholder_removed

        if not placeholder_removed:
            placeholder_removed = True
            placeholder.delete()
            header.classes(remove="hidden")
            if on_first is not None:
                container.set_visibility(True)
                on_first()

        event = {"run_id": stream.run_id}
        with rows_container:
            with ui.row().classes(
                "w-full px-3 py-1.5 border-b border-line items-center no-wrap gap-2"
            ) as line:
                site_lbl = (
                    ui.label(scope.site_of(event) or "—").classes(
                        "w-10 text-sm font-semibold text-muted"
                    )
                    if scope is not None
                    else None
                )
                ui.label(stream.name or "(unnamed)").classes(
                    "flex-1 min-w-0 truncate text-sm font-mono text-text"
                )
                ui.label(stream.format or "?").classes("w-16 text-xs text-muted font-mono gt-xs")
                with ui.element("div").classes("w-24"):
                    status_lbl = ui.label("OPEN").classes(_STATUS_OPEN_CLS)
                size_lbl = ui.label("still being written").classes("w-24 text-xs text-muted")
                ui.label(format_time_short(stream.started_at.isoformat())).classes(
                    "w-20 text-xs text-muted gt-xs"
                )
                link_container = ui.row().classes("w-14 items-center")
        cells[stream.file_id] = (status_lbl, size_lbl, link_container)
        shown[stream.file_id] = ("open", None, None)
        lines[stream.file_id] = (line, site_lbl, event)
        line.set_visibility(scope is None or scope.shows(event))

    def _update(stream: FileStream) -> None:
        now = (stream.state, stream.uri, stream.size_bytes)
        if shown[stream.file_id] == now:
            return
        shown[stream.file_id] = now
        status_lbl, size_lbl, link_container = cells[stream.file_id]
        text, cls = _STATUS[stream.state]
        status_lbl.set_text(text)
        status_lbl.classes(remove=" ".join(c for _, c in _STATUS.values()))
        status_lbl.classes(add=cls)
        if stream.state == "open":
            size_lbl.set_text("still being written")
        else:
            size = stream.size_bytes
            size_lbl.set_text("" if size is None else _format_size(size))
        link_container.clear()
        if stream.uri and stream.state == "done":
            with link_container:
                # /api/files/content resolves file:// URIs via FileStore (the run
                # may not be materialized yet, so /api/runs/{id}/ref isn't
                # available for live streams).
                encoded = urllib.parse.quote(stream.uri, safe="")
                ui.link("open →", f"/api/files/content?uri={encoded}").classes(
                    "text-xs text-accent hover:underline"
                )

    def _read() -> list[FileStream] | None:
        try:
            return list_file_streams(
                session_id=str(session_id) if session_id else None,
                run_id=str(run_id) if run_id else None,
            )
        except (ConfigError, FlightQueryError, OSError, RuntimeError, pa.ArrowException) as exc:
            logger.debug("Files being written are not listed: %s", exc)
            return None

    def _show(streams: list[FileStream]) -> None:
        if only_runs is not None:
            streams = [s for s in streams if s.run_id in only_runs]
        listed = {s.file_id for s in streams}
        for file_id in [f for f in lines if f not in listed]:
            lines.pop(file_id)[0].delete()
            cells.pop(file_id)
            shown.pop(file_id)
        for stream in streams:
            if stream.file_id not in lines:
                _add(stream)
            _update(stream)

    def _apply_site_filter() -> None:
        for line, site_lbl, event in lines.values():
            line.set_visibility(scope is None or scope.shows(event))
            if scope is not None and site_lbl is not None:
                site_lbl.set_text(scope.site_of(event) or "—")

    if scope is not None:
        scope.on_change(_apply_site_filter)

    dirty = [True]  # the first read, made off the page's build
    not_before = [0.0]

    def _on_change(_event: dict) -> None:
        dirty[0] = True

    since = datetime.now(UTC)  # the list holds what came before
    unsubscribes = [
        ui_subscribe(
            store,
            _on_change,
            event_type=kind,
            run_id=run_id,
            session_id=session_id,
            since=since,
        )
        for kind in ("file.started", "file.ended")
    ]
    if session_id:  # a session's end carries no run, and only this one's matters
        unsubscribes.append(
            ui_subscribe(
                store, _on_change, event_type="session.ended", session_id=session_id, since=since
            )
        )

    async def _tick() -> None:
        if not dirty[0] or time.monotonic() < not_before[0]:
            return
        dirty[0] = False
        streams = await run.io_bound(_read)
        if streams is None:  # not known now: the rows stay, and it is asked again
            dirty[0] = True
            not_before[0] = time.monotonic() + _RETRY_SECONDS
        else:
            _show(streams)

    with container:
        ui.timer(0.5, _tick)

    def unsubscribe() -> None:
        for end in unsubscribes:
            end()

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
