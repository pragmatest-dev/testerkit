"""Files browser — list every artifact written to FileStore."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any, NamedTuple

import pyarrow as pa
from fastapi.responses import Response, StreamingResponse
from nicegui import app, run, ui

from testerkit.config_errors import ConfigError
from testerkit.data._catalog_keys import CONTENT_FOLDER
from testerkit.data._flight_errors import FlightQueryError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.files.models import FileStream
from testerkit.data.files.streaming import get_format
from testerkit.data.index_wait import IndexStatus, indexes_being_built
from testerkit.data.pictures import content_response, is_content_key
from testerkit.ui.shared.components import (
    data_table,
    filter_row,
    format_datetime,
    format_file_size,
    page_header,
    page_layout,
    push_url_state,
    refresh_button,
    render_definition_error,
    render_no_data_card,
    session_filter_banner,
)
from testerkit.ui.shared.event_binding import ui_subscribe, unsubscribe_when_page_closes
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import files_dir_exists, list_files_and_streams

logger = logging.getLogger(__name__)

# Walk depth cap. The on-disk layout is unbounded as a glob; this
# limits memory + render time on huge projects. Past the cap, older
# artifacts need a date-window filter to reach.
_LIST_LIMIT = 1000

# What the table shows after filters are applied. Tuned for a single
# screen of rows on a typical viewport.
_PAGE_LIMIT = 200

# How long until the list is read again after it, or its streams, could not be read.
_RETRY_SECONDS = 2.0

_LIST_ERRORS = (FlightQueryError, OSError, RuntimeError, pa.ArrowException)


def _row_for_artifact(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "live": "○ done",  # at-rest: a closed/one-shot artifact in the catalog
        "filename": entry["filename"],
        "mime": entry["mime"] or entry["extension"].lstrip("."),
        "size": format_file_size(entry["size_bytes"]),
        "created_at": format_datetime(entry["created_at"]),
        "uri": entry["uri"],
        # Routes carry the full key ({date}/{session_id}/{filename}) so the
        # detail/serve endpoints rebuild the exact URI — no date-less guess.
        "detail_url": f"/files/{entry['uri'].removeprefix('file://')}",
        "download_url": f"/files-static/{entry['uri'].removeprefix('file://')}?download=1",
    }


def _entry_for_stream(stream: FileStream) -> dict[str, Any]:
    """A stream that is not saved, with what the filters read of a file."""
    try:
        fmt = get_format(stream.format)
        mime, extension = fmt.mime, fmt.extension
    except ValueError:  # a format only the writing program registered
        mime, extension = stream.format, ""
    return {
        "stream": stream,
        "session_id": stream.session_id,
        "filename": stream.name,
        "mime": mime,
        "extension": extension,
        "created_at": stream.started_at,
    }


def _row_for_stream(stream: FileStream) -> dict[str, Any]:
    """A stream that is not saved: live, or not closed. It has no file to link to."""
    return {
        "live": "● live" if stream.state == "open" else stream.state,
        "filename": stream.name or "(stream)",
        "mime": stream.format or "stream",
        "size": "—",
        "created_at": format_datetime(stream.started_at),
        "uri": f"stream:{stream.file_id}",  # row key only
        "detail_url": "",
        "download_url": "",
    }


def _apply_filters(
    entries: list[dict[str, Any]],
    *,
    session_id: str,
    mime: str,
    name: str,
    since: str,
    until: str,
) -> list[dict[str, Any]]:
    """Filter entries by session_id (URL-only), mime, filename substring, and date window.

    Empty strings are wildcards. Date comparisons use the ISO
    representation, which sorts correctly for the format
    ``format_datetime`` emits and ``datetime.isoformat()`` produces.
    """
    name_lower = name.lower()
    out: list[dict[str, Any]] = []
    for e in entries:
        if session_id and e["session_id"] != session_id:
            continue
        if mime and (e["mime"] or e["extension"].lstrip(".")) != mime:
            continue
        if name_lower and name_lower not in e["filename"].lower():
            continue
        if since or until:
            created_iso = e["created_at"].isoformat()
            if since and created_iso < since:
                continue
            if until and created_iso > until:
                continue
        out.append(e)
    return out


def _mime_options_from_entries(entries: list[dict[str, Any]]) -> dict[str, str]:
    """Build the mime/extension dropdown values from observed entries."""
    mimes: dict[str, str] = {"": "(any)"}
    for e in entries:
        mime_or_ext = e["mime"] or e["extension"].lstrip(".")
        if mime_or_ext and mime_or_ext not in mimes:
            mimes[mime_or_ext] = mime_or_ext
    return mimes


class _Filters:
    """Lazy filter-value accessors so callbacks read the live widget state.

    The widget attributes are declared at class scope but populated
    on the INSTANCE after the widgets are constructed inside
    ``files_page``. An instance is not usable until each attribute
    has been assigned — the page guarantees this by construction
    (build the widgets, then call the getters). Do not type the
    attributes as ``ui.select | None`` to make this safer; the
    accessor methods would then need defensive ``None`` checks
    that obscure the actual access pattern.

    ``session_id`` is intentionally NOT a filter widget — it's
    URL-only and flows through the page-level parameter. Same
    shape as ``/events`` / ``/channels``.
    """

    mime_select: ui.select
    name_input: ui.input
    since_input: ui.input
    until_input: ui.input

    def mime(self) -> str:
        return (str(self.mime_select.value) if self.mime_select.value else "").strip()

    def name(self) -> str:
        return (self.name_input.value or "").strip()

    def since(self) -> str:
        return (self.since_input.value or "").strip()

    def until(self) -> str:
        return (self.until_input.value or "").strip()


class _Listing(NamedTuple):
    """One read of what the page shows, made off the UI's event loop."""

    entries: list[dict[str, Any]] | None  # None: the list could not be read
    streams: list[FileStream] | None  # None: not known now
    failure: str
    status: IndexStatus | None  # with no files: how far the files service has read them
    dir_exists: bool


def _read_listing() -> _Listing:
    entries, streams, failure, status = None, None, "", None
    try:
        entries, streams = list_files_and_streams(limit=_LIST_LIMIT)
    except _LIST_ERRORS as exc:
        logger.debug("Files cannot be listed: %s", exc)
        failure = str(exc)
    if entries == []:
        status = _catalog_status()
    return _Listing(entries, streams, failure, status, files_dir_exists())


@ui.page("/files")
def files_page(
    session_id: str = "",
    mime: str = "",
    name: str = "",
    since: str = "",
    until: str = "",
) -> None:
    """List artifact files captured by ``observe()`` / ``files.stream`` / ``files.write``.

    Filter state is mirrored into the URL via ``history.replaceState``
    so views are bookmarkable and shareable. Same pattern as
    ``/events`` / ``/channels`` / ``/metrics`` / ``/explore``.

    Session scoping is URL-only — set by deep-links from pages that
    already know the session (e.g. ``/results/{run_id}`` →
    ``/files?session_id=...``). The :func:`session_filter_banner` is
    the only affordance to clear it; UUIDs never appear in widgets.
    """
    create_layout("Files")

    # Filters apply in memory to the last read of the list. Every read is made off the UI's
    # event loop: the first once the page is built, later ones on a change or Refresh.
    # Live status: the files service lists the open streams with the saved files. The
    # events below only say that the list changed; a ui.timer then reads it again (no
    # per-tick rebuild → no flicker). Subscribed before the first read, so nothing is
    # missed between them. Best-effort: without the events service the table still
    # lists the saved files.
    live_dirty = [False]

    def _on_change(_event: dict) -> None:
        live_dirty[0] = True

    try:
        _event_store = EventStore.get_shared(resolve_data_dir())
        _since = datetime.now(UTC)  # from now on: history would only mark it changed
        unsubscribe_when_page_closes(
            *(
                ui_subscribe(_event_store, _on_change, event_type=kind, since=_since)
                for kind in ("file.started", "file.ended", "session.ended")
            )
        )
    except (ConfigError, OSError, RuntimeError) as exc:
        logger.debug("Files live status unavailable: %s", exc)

    all_entries: list[dict[str, Any]] = []
    streams: list[FileStream] = []
    failure = ""  # why the last read of the list failed
    status: IndexStatus | None = None
    dir_exists = True
    loaded = False
    streams_known = False  # the streams have been read at least once
    broken = False  # testerkit.yaml does not load
    retry_at = [0.0]  # when to read again; 0 while nothing is missing
    one_read = asyncio.Lock()  # so that an older read never replaces a newer one

    async def _load() -> None:
        nonlocal all_entries, streams, failure, status, dir_exists, loaded, streams_known
        retry_at[0] = 0.0
        listing = await run.io_bound(_read_listing)
        if listing is None:  # the server is stopping
            return
        loaded = True
        failure, status, dir_exists = listing.failure, listing.status, listing.dir_exists
        if listing.streams is None:
            # Not known now: the rows of the last whole read stay, files and streams
            # together, so that no stream shows both live and saved.
            retry_at[0] = time.monotonic() + _RETRY_SECONDS
            if streams_known:
                return
        else:
            streams, streams_known = listing.streams, True
        if listing.entries is not None:
            all_entries = listing.entries

    with page_layout():
        page_header("Files")
        ui.label(
            "Artifact files captured by ``observe(value)`` for non-channel-shaped "
            "values (images, bytes, Pydantic models) and by ``files.stream(...)`` "
            "byte streams. Click the filename to open or download."
        ).classes("text-sm text-muted")

        # Session scoping is URL-only — same shape as /events,
        # /channels. The banner is the only affordance to clear.
        session_filter_banner(session_id, clear_path="/files")

        filters = _Filters()

        # Filter card renders FIRST (above table) per the operator-UI
        # consistency rule: filters must always appear above the data
        # they filter.
        with ui.card().classes("w-full").props('data-testid="files-filters"'):
            with filter_row("w-full p-2"):
                filters.mime_select = ui.select(
                    {"": "(any)", mime: mime} if mime else {"": "(any)"},
                    value=mime,
                    label="Type",
                    with_input=True,
                    on_change=lambda _: _apply_and_render(),
                ).classes("w-56")
                filters.name_input = ui.input(
                    "Filename contains", value=name, on_change=lambda _: _apply_and_render()
                ).classes("w-56")
                filters.since_input = ui.input(
                    "Since (ISO)", value=since, on_change=lambda _: _apply_and_render()
                ).classes("w-56")
                filters.until_input = ui.input(
                    "Until (ISO)", value=until, on_change=lambda _: _apply_and_render()
                ).classes("w-56")
                refresh_button(lambda: refresh())

        count_label = ui.label("…").classes("text-sm text-muted")
        table_holder = (
            ui.column()
            .classes("testerkit-holder w-full flex-1 min-h-0 gap-0")
            .props('data-testid="files-table"')
        )
        empty_state = ui.column().classes("testerkit-holder w-full")

        waiting = [False]  # no rows, because the files service has not read the files

        def _show_catalog_state(status: IndexStatus) -> None:
            empty_state.clear()
            render_no_data_card(
                empty_state,
                title="The files can't be listed now."
                if status.error
                else "The files index is still being built.",
                reason=status.error or f"{status.counts().capitalize()}.",
                icon="folder_off" if status.error else "hourglass_empty",
                emphasis="warning" if status.error else "default",
            )

        async def _wait_for_catalog() -> None:
            if not waiting[0]:
                return
            found = await run.io_bound(_catalog_status)
            if found is None:
                waiting[0] = False
                await refresh()
            else:
                _show_catalog_state(found)

        ui.timer(2.0, _wait_for_catalog)

        async def refresh(*, only_if_changed: bool = False) -> None:
            # Read again in case new artifacts landed since the last render.
            nonlocal broken
            async with one_read:
                before = (loaded, all_entries, streams, failure)
                try:
                    await _load()
                except ConfigError as exc:  # testerkit.yaml does not load: the card names why
                    broken = True
                    empty_state.clear()
                    with empty_state:
                        render_definition_error(exc)
                    return
                if loaded and not (
                    only_if_changed and (loaded, all_entries, streams, failure) == before
                ):
                    _show_again()

        def _show_again() -> None:
            # Rebuild the option dropdown so newly-seen mimes become selectable. A type
            # from the address that no file has is dropped, unless nothing could be read.
            options = _mime_options_from_entries(all_entries)
            chosen = filters.mime()
            if chosen not in options:
                if failure:
                    options[chosen] = chosen
                else:
                    chosen = ""
            filters.mime_select.set_options(options, value=chosen)
            _apply_and_render()

        def _apply_and_render() -> None:
            push_url_state(
                "/files",
                {
                    # session_id is URL-only — preserved across refresh
                    # via the page-level param, not the filter widgets.
                    "session_id": session_id,
                    "mime": filters.mime(),
                    "name": filters.name(),
                    "since": filters.since(),
                    "until": filters.until(),
                },
            )
            if not loaded:
                return  # nothing has been read yet
            filtered, unsaved = (
                _apply_filters(
                    entries,
                    session_id=session_id,
                    mime=filters.mime(),
                    name=filters.name(),
                    since=filters.since(),
                    until=filters.until(),
                )
                for entries in (all_entries, [_entry_for_stream(s) for s in streams])
            )

            # Live streams ride at the top. One that was not closed is listed by its
            # start time among the saved files.
            live_rows = [
                _row_for_stream(e["stream"]) for e in unsaved if e["stream"].state == "open"
            ]
            listed = [e for e in unsaved if e["stream"].state != "open"] + filtered
            listed.sort(key=lambda e: e["created_at"], reverse=True)
            rows = live_rows + [
                _row_for_stream(e["stream"]) if "stream" in e else _row_for_artifact(e)
                for e in listed[:_PAGE_LIMIT]
            ]

            count_label.text = (
                f"{min(len(filtered), _PAGE_LIMIT)} of {len(all_entries)} file(s)"
                + (f" (first {_LIST_LIMIT})" if len(all_entries) >= _LIST_LIMIT else "")
                + (f" · {len(live_rows)} live" if live_rows else "")
            )

            table_holder.clear()
            empty_state.clear()
            waiting[0] = False
            if not rows:
                if failure and not all_entries:
                    render_no_data_card(
                        empty_state,
                        title="The files can't be listed now.",
                        reason=failure,
                        icon="folder_off",
                        emphasis="warning",
                    )
                    return
                if not all_entries and status is not None:
                    waiting[0] = True
                    _show_catalog_state(status)
                    return
                _show_empty_state(
                    empty_state,
                    has_data=bool(all_entries or streams),
                    dir_exists=dir_exists,
                )
                return
            with table_holder:
                _build_table(rows)

        async def _live_tick() -> None:
            # The first read, then again when a stream opened or closed or a session ended,
            # and while something could not be read. Rebuild only on a change (no flicker).
            due = retry_at[0] and time.monotonic() >= retry_at[0]
            if broken or (loaded and not (live_dirty[0] or due)):
                return
            live_dirty[0] = False
            await refresh(only_if_changed=True)

        ui.timer(0.5, _live_tick)


def _catalog_status() -> IndexStatus | None:
    """The files service's status while it has not read the files; ``None`` once it has."""
    return indexes_being_built(resolve_data_dir()).get("files")


def _build_table(rows: list[dict[str, Any]]) -> ui.table:
    columns = [
        {"name": "live", "label": "Live", "field": "live", "align": "left"},
        {"name": "filename", "label": "Filename", "field": "filename", "align": "left"},
        {"name": "mime", "label": "Type", "field": "mime", "align": "left"},
        {"name": "size", "label": "Size", "field": "size", "align": "right"},
        {"name": "created_at", "label": "Created", "field": "created_at", "align": "left"},
        {"name": "actions", "label": "", "field": "actions", "align": "right"},
    ]
    table = data_table(
        columns=columns,
        rows=rows,
        row_key="uri",
        time_columns=["created_at"],
    )
    # Live cell: ``pass`` ● live for an open stream, ``warn`` not closed, muted ○ done.
    table.add_slot(
        "body-cell-live",
        '<q-td :props="props">'
        "<span :class=\"props.value === '● live' "
        "? 'text-pass font-semibold text-xs' : props.value === 'not closed' "
        "? 'text-warn font-semibold text-xs' : 'text-muted text-xs'\">"
        "{{ props.value }}</span>"
        "</q-td>",
    )
    # Filename cell links to the detail page (metadata + inline viewer).
    table.add_slot(
        "body-cell-filename",
        '<q-td :props="props">'
        '<a v-if="props.row.detail_url" :href="props.row.detail_url" '
        'class="text-accent hover:underline font-mono text-xs">'
        "{{ props.value }}</a>"
        '<span v-else class="font-mono text-xs">{{ props.value }}</span>'
        "</q-td>",
    )
    # Actions cell offers a direct download link bypassing the viewer.
    table.add_slot(
        "body-cell-actions",
        '<q-td :props="props">'
        '<a v-if="props.row.download_url" :href="props.row.download_url" '
        'class="text-accent hover:underline text-xs">Download</a>'
        "</q-td>",
    )
    return table


def _show_empty_state(slot: ui.column, *, has_data: bool, dir_exists: bool) -> None:
    """Distinguish three empty causes: filtered-empty, no-data, no-dir.

    ``dir_exists=False`` signals a missing FileStore directory — either
    a fresh project that has never written a file, or a data wipe.
    Different copy from "no files yet (directory present)" so an
    operator looking at a long-running project notices the difference.
    """
    if has_data:
        render_no_data_card(
            slot,
            title="No files match the current filters.",
            reason="Clear the filters above to see all artifacts.",
            icon="folder_off",
        )
        return
    if not dir_exists:
        render_no_data_card(
            slot,
            title="FileStore directory not found.",
            reason=(
                "Either the project has never written a FileStore artifact, or the "
                "``files/`` directory under the project's data_dir has been removed. "
                "If this is a long-running project, check whether the data directory "
                "moved or was wiped. The directory is created on the first "
                "``context.observe(name, value)`` or ``files.write(...)`` call."
            ),
            icon="folder_off",
            emphasis="warning",
        )
        return
    render_no_data_card(
        slot,
        title="No artifact files yet.",
        reason=(
            "Files appear once a test calls ``context.observe(name, value)`` with a "
            "blob value (PIL.Image / bytes / Pydantic model) or opens a "
            "``files.stream(name, format=...)`` sink."
        ),
        icon="folder",
    )


@app.get("/files-static/_content/{filename}")
def serve_content_file(filename: str, download: int = 0) -> Response:
    """Serve a file kept once per project, by its ``file://_content/{filename}`` URI."""
    return _serve(f"file://{CONTENT_FOLDER}/{filename}", filename, download)


@app.get("/files-static/{date}/{session_id}/{filename}")
def serve_file_artifact(date: str, session_id: str, filename: str, download: int = 0) -> Response:
    """Serve an artifact by its ``file://{date}/{session_id}/{filename}`` URI.

    Streams the bytes through the FileStore (blob backend) — the on-disk /
    object-store layout stays an implementation detail and the body is
    never buffered whole. 404 when the URI resolves to nothing.

    Pass ``?download=1`` to force ``Content-Disposition: attachment`` so
    the browser saves the file regardless of mime (otherwise the
    browser uses its own rules — inline for images/JSON/text, download
    for octet-stream).
    """
    return _serve(f"file://{date}/{session_id}/{filename}", filename, download)


def _serve(uri: str, filename: str, download: int) -> Response:
    from fastapi import HTTPException

    from testerkit.api._mime import sniff_mime
    from testerkit.data.files import get_filestore

    store = get_filestore()
    size = store.size(uri)
    handle = store.open_input(uri)
    if size is None or handle is None:
        raise HTTPException(status_code=404, detail=uri)
    key = uri.removeprefix("file://")
    extra: dict[str, str] = {}
    if is_content_key(key):
        media_type, extra = content_response(key)
    else:
        media_type = sniff_mime(store.read_range(uri, offset=0, length=64) or b"")

    def _body() -> Iterator[bytes]:
        try:
            while chunk := handle.read(1 << 20):
                yield chunk
        finally:
            handle.close()

    headers = {"Accept-Ranges": "bytes", "Content-Length": str(size), **extra}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    return StreamingResponse(_body(), media_type=media_type, headers=headers)
