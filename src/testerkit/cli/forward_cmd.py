"""``testerkit forward`` — store-and-forward this bench's data to a server.

A thin loop over the public replication surface. Events forward unconditionally
(unchanged default behavior, on since the original B1 build): read complete event
batches from the local WAL past a durable cursor, POST them to a central server's authed
``/ingest/events``, and advance the cursor only on rows the server accepted. Exactly-once falls
out of the server's ``id`` dedup, so a crash-and-resume simply re-sends and de-dupes.

Channel segments and file blobs forward by DEFAULT (``--no-channels`` / ``--no-files`` to
skip; docs/22 Part B). Both use the same store-and-forward shape as events (durable local
cursor, advance only on a server-accepted POST).

Channels forward in BATCHES per stream (one channel in one session): what a stream's files
hold and the server does not is sent, in numeric sequence order, into one POST once it is at
least ``--channel-flush-bytes`` or its oldest part is ``--channel-flush-age-seconds`` seconds old
(or on ``--once``). A file is sent as far as it is written, while it still grows. The cursor
holds per stream the highest file number that is finished and all sent, and how far into the
next file was sent. Events hold each writer's
pending rows until ``--event-flush-bytes`` / ``--event-flush-age-seconds`` the same way. Dedup is
SERVER-side by per-stream offset high-water mark (events by writer ``event_offset``,
channels by ``sample_offset``): the server keeps only rows above what it already holds, so
a resend or a re-chunked batch lands each row once. The one rule the bench owes it is to
send each stream's rows in ascending offset order and never skip ahead. A channel batch's
``rel_path`` is a range name, the stream and the first and last ``sample_offset`` sent
(``{date}/{channel}[~{wiring}]_{session8}-{writer8}_{lo}-{hi}.arrow``); only
pre-offset segments (null ``sample_offset``) are sent one file per POST under their real
``rel_path``. File blobs dedup server-side by URI.

Meant to run standing (systemd/container) — it is NOT a DaemonManager daemon. Auth is a
per-bench machine token in ``TESTERKIT_TOKEN``; the server URL is ``--url`` or
``TESTERKIT_SERVER_URL``.

Run Parquet forwards by DEFAULT (``--no-runs`` to skip; docs/36 P2/P3) — same
store-and-forward shape as channels/files: a durable local ledger (keyed
``(run_id, content_hash)`` — see ``testerkit.replication.RunArtifact``'s docstring for why
content hash, not path, is the identity), advance only on a server-accepted POST. A
finished run Parquet forwards as-is (no transcode — it's already Parquet at rest). (A
second, per-run compacted-events-artifact pipe — ``/ingest/runs/{run_id}/events`` — used to
ship alongside the run Parquet; it was removed 2026-09-23 as redundant with the main WAL
forward below, which already carries every run's events durably — see
docs/42-ingest-dedup-consistency.md §3.3.)

The ``/ingest/events``, ``/ingest/channels/{channel_id}``, ``/ingest/files``, and
``/ingest/runs`` endpoints this module POSTs to are LIVE on the server (docs/36 P3): the
run-Parquet path is the steady-state ingest that replaces cloud-side re-derivation, so the
at-rest results pages are populated entirely from it; the event WAL additionally feeds the
(P5) live overlay.
"""

from __future__ import annotations

import bisect
import json
import logging
import os
import queue
import re
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, TypeVar

import click
import duckdb
import pyarrow as pa
from filelock import FileLock
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from testerkit.cli.metrics import _renamed
from testerkit.cli.root import main
from testerkit.data._accumulator_pool import AccumulatorPool
from testerkit.data._append_file import (
    PROCESS_KEY,
    AppendRead,
    append_finished,
    header_says_may_be_written,
    read_to_its_end,
)
from testerkit.data._catalog_keys import CONTENT_FOLDER
from testerkit.data._index_epoch import (
    UnreadableRunFolder,
    check_run_folders,
    folders_to_scan,
    recent_dates,
    runs_folders_to_scan,
    runs_scan_roots,
    watermark_after,
    written_date_folders,
    written_run_folders,
)
from testerkit.data._json_numbers import spell_non_finite
from testerkit.data.channels import flight_manager
from testerkit.data.channels.client import ChannelClient
from testerkit.data.data_dir import channels_folder, events_folder, files_folder, runs_folder
from testerkit.data.event_log import event_file_may_be_written, read_event_file
from testerkit.data.event_store import EventStore
from testerkit.data.files._backend import BlobBackend, files_place, open_files_place, place_id
from testerkit.data.files.catalog_manager import subscribe_catalog, subscribe_frames
from testerkit.data.live_channels import (
    DEFAULT_MAX_BUFFER_BYTES as LIVE_CHANNELS_DEFAULT_MAX_BUFFER_BYTES,
)
from testerkit.data.live_channels import (
    LIVE_CHANNELS_PATH,
    LIVE_CHANNELS_WIRE_VERSION,
    ChannelsOutbox,
    LiveChannelDescriptor,
    LiveChannelsPush,
    LiveChannelsResponse,
    descriptor_from_registry,
)
from testerkit.data.live_channels import MAX_BODY_BYTES as LIVE_CHANNELS_MAX_BODY_BYTES
from testerkit.data.live_channels import MAX_CHUNK_BYTES as LIVE_CHANNELS_MAX_CHUNK_BYTES
from testerkit.data.live_channels import MAX_DOCS_PER_PUSH as LIVE_CHANNELS_MAX_DOCS
from testerkit.data.live_events import (
    DEFAULT_MAX_BUFFER,
    LIVE_EVENTS_PATH,
    LIVE_EVENTS_WIRE_VERSION,
    EventsOutbox,
    LiveEventsPush,
    LiveEventsResponse,
    event_envelope,
)
from testerkit.data.live_events import MAX_BODY_BYTES as LIVE_EVENTS_MAX_BODY_BYTES
from testerkit.data.live_events import MAX_EVENTS_PER_PUSH as LIVE_EVENTS_MAX_PER_PUSH
from testerkit.data.live_files import (
    LIVE_FILES_PATH,
    LIVE_FILES_WIRE_VERSION,
    MAX_CHUNK_BYTES,
    MAX_DOCS_PER_PUSH,
    FilesOutbox,
    LiveFileDoc,
    LiveFilesPush,
    LiveFilesResponse,
    discrete_doc,
    ended_doc,
    stream_doc,
)
from testerkit.data.live_files import MAX_BODY_BYTES as LIVE_FILES_MAX_BODY_BYTES
from testerkit.data.live_projection import LiveRunProjection, PartitionedAccumulator
from testerkit.data.live_rows import (
    DEFAULT_VECTOR_BUCKET_WIDTH,
    LIVE_WIRE_VERSION,
    MAX_BODY_BYTES,
    MAX_WRITES_PER_PUSH,
    LivePush,
    LivePushResponse,
    LiveSyncState,
)
from testerkit.data.old_names import record_columns, without_record_fields
from testerkit.data.retention import (
    FORWARD_CHANNELS_MARK,
    FORWARD_FILES_MARK,
    FORWARD_LEFT_OUT_KEY,
    FORWARD_LOCK_SUFFIX,
    FORWARD_PASSED_OVER_NAME,
    FORWARD_RUNS_MARK,
    FORWARD_STORE_MARKS,
    FORWARD_TOKEN_KEY,
    FORWARD_UNREAD_PREFIX,
    ChannelsPassedOver,
    read_passed_over,
    request_full_forward_check,
    set_aside_ids,
)
from testerkit.renamed import FORWARD_OPTIONS, FORWARD_VARIABLES, forward_note
from testerkit.replication import (
    ChannelFile,
    ChannelScanner,
    ChannelSegment,
    WalScanner,
    event_file_names,
    parse_channel_segment_path,
    read_channel_file,
    select_due_writers,
)

if TYPE_CHECKING:
    from testerkit.replication import FileRecord, RunArtifact

_TOKEN_ENV = "TESTERKIT_TOKEN"
_URL_ENV = "TESTERKIT_SERVER_URL"
_MAX_BYTES_ENV = "TESTERKIT_FORWARD_MAX_BYTES"
_CHANNEL_FLUSH_BYTES_ENV = "TESTERKIT_FORWARD_CHANNEL_FLUSH_BYTES"
_CHANNEL_FLUSH_AGE_SECONDS_ENV = "TESTERKIT_FORWARD_CHANNEL_FLUSH_AGE_SECONDS"
_EVENT_FLUSH_BYTES_ENV = "TESTERKIT_FORWARD_EVENT_FLUSH_BYTES"
_EVENT_FLUSH_AGE_SECONDS_ENV = "TESTERKIT_FORWARD_EVENT_FLUSH_AGE_SECONDS"
_ARROW_CONTENT_TYPE = "application/vnd.apache.arrow.stream"
_PARQUET_CONTENT_TYPE = "application/vnd.apache.parquet"
# Per-request byte budget for the events pass: a large WAL backlog is forwarded
# in chunks each ≤ this cap so a single POST can never exceed the server's
# request limit (Cloud Run ~32 MiB) and 413 forever. 16 MiB leaves headroom for
# Arrow IPC framing. Overridable via ``$TESTERKIT_FORWARD_MAX_BYTES`` / ``--max-bytes``.
_DEFAULT_MAX_BYTES = 16 * 1024 * 1024
# Batching triggers (docs: a stream flushes when its pending data reaches the byte
# threshold OR its oldest pending data reaches the age threshold OR on ``--once``).
_DEFAULT_CHANNEL_FLUSH_BYTES = 4 * 1024 * 1024
_DEFAULT_CHANNEL_FLUSH_AGE_SECONDS = 60.0
_DEFAULT_EVENT_FLUSH_BYTES = 1024 * 1024
_DEFAULT_EVENT_FLUSH_AGE_SECONDS = 60.0
# Streams forwarded in parallel (each stream stays strictly serial).
_CURSOR_SAVE_INTERVAL_S = 60.0
_CHANNEL_WORKERS = 4
# A channel file of which nothing can be read (no header yet, or a cut-off TesterKit 0.7
# file) for longer than this, with later files behind it, is a crash remnant: skip it
# (loudly) rather than block its stream forever.
_UNREADABLE_SKIP_S = 600.0

log = logging.getLogger("testerkit.forward")


def _load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


_Parsed = TypeVar("_Parsed")
_PARSED: dict[tuple[Path, str], tuple[tuple[int, int, int], Any]] = {}


def _load_parsed(path: Path, what: str, parse: Callable[[dict], _Parsed]) -> _Parsed:
    """``parse`` of the JSON in *path*, kept between passes while the file is unchanged: a
    sent list can hold hundreds of thousands of entries. The caller copies before changing."""
    try:
        stat = path.stat()
    except OSError:
        return parse({})
    signature = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
    kept = _PARSED.get((path, what))
    if kept is None or kept[0] != signature:
        kept = _PARSED[(path, what)] = (signature, parse(_load_json(path)))
    return kept[1]


def _save_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="._fwd-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


_WATERMARKS_FILE = "_forward_watermarks.json"
_FORWARD_FILES_PLACE = "stored_files_place"  # which place the files watermark is about


@dataclass(frozen=True)
class _Window:
    """The date folders one forward pass reads. ``folders`` ``None`` means every
    folder (no watermark yet, or ``--no-cursor``): the first pass reconciles
    everything once. Otherwise the folders named from one day before the store's
    watermark through tomorrow, looked up by name, so a poll costs the recent days,
    not the history."""

    folders: list[Path] | None


def _window(store_dir: Path, marks_path: Path, key: str, *, use_cursor: bool) -> _Window:
    mark = _load_json(marks_path).get(key) if use_cursor else None
    if mark is None:
        return _Window(None)
    folders, _ = folders_to_scan(store_dir, str(mark))
    return _Window(folders)


def _check_token(marks_path: Path) -> str | None:
    """The change token a pass reads before it takes its windows (``None`` when unset)."""
    token = _load_json(marks_path).get(FORWARD_TOKEN_KEY)
    return None if token is None else str(token)


def _advance_window(
    marks_path: Path,
    key: str,
    window: _Window,
    store_dir: Path,
    token: str | None,
    *,
    also: dict[str, str] | None = None,
) -> None:
    """Record a finished pass: the store's watermark moves to the newest folder read, unless a
    full check was requested since the pass took its windows (the token changed): then the
    folders copied meanwhile were not read, and the next pass must scan everything."""
    folders = window.folders
    if folders is None:
        folders = folders_to_scan(store_dir, None)[0] if store_dir.is_dir() else []
    marks_path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(marks_path) + FORWARD_LOCK_SUFFIX):
        marks = _load_json(marks_path)
        current = marks.get(FORWARD_TOKEN_KEY)
        if (None if current is None else str(current)) != token:
            return
        marks[key] = watermark_after(folders)
        marks.update(also or {})
        _save_json(marks_path, marks)


def _record_left_out(marks_path: Path, cursors: dict[str, Path], included: dict[str, bool]) -> None:
    """Note, for ``data prune``, which stores uploading leaves out (see
    ``FORWARD_LEFT_OUT_KEY``). One pass that includes a store settles it: where one scheduled
    task leaves a store out and another sends it, it counts as sent from here. So does a store
    the uploader's records show it has handled before."""
    marks_path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(marks_path) + FORWARD_LOCK_SUFFIX):
        marks = _load_json(marks_path)
        before = marks.get(FORWARD_LEFT_OUT_KEY) or {}
        record = dict(before)
        for store, sent in included.items():
            if sent:
                record[store] = False
            elif store not in record and not (
                cursors[store].exists() or any(key in marks for key in FORWARD_STORE_MARKS[store])
            ):
                record[store] = True
        if record != before:
            _save_json(marks_path, marks | {FORWARD_LEFT_OUT_KEY: record})


def _channels_window(
    channels_dir: Path, marks_path: Path, cursor_path: Path, *, use_cursor: bool
) -> _Window:
    """:func:`_window`, plus the folders written since: a session that goes on for days keeps
    writing into the folder of its first day. Reads folder times only, so it sends nothing
    more."""
    window = _window(channels_dir, marks_path, FORWARD_CHANNELS_MARK, use_cursor=use_cursor)
    if window.folders is None:
        return window
    mark = str(_load_json(marks_path)[FORWARD_CHANNELS_MARK])
    passed = read_passed_over(channels_dir.parent)
    skipped = passed.skipped if passed else {}
    # And those of files sent in part: a file grows and ends without its folder changing.
    partly = _load_channels_cursor(cursor_path).positions if use_cursor else {}
    waiting = (channels_dir / stream.split("/")[0] for stream in [*skipped, *partly])
    written = written_date_folders([channels_dir], mark)
    return _Window(sorted({*window.folders, *written, *(f for f in waiting if f.is_dir())}))


def _runs_window(runs_dir: Path, marks_path: Path, *, use_cursor: bool) -> _Window:
    """:func:`_window` over every run folder."""
    mark = _load_json(marks_path).get(FORWARD_RUNS_MARK) if use_cursor else None
    if mark is None:
        return _Window(None)
    folders = runs_folders_to_scan(runs_dir, str(mark))[0]
    return _Window(sorted({*folders, *written_run_folders(runs_dir, str(mark))}))


def _advance_runs_window(
    marks_path: Path, window: _Window, runs_dir: Path, token: str | None
) -> None:
    """:func:`_advance_window` over every run folder."""
    folders = window.folders
    if folders is None:
        folders = runs_folders_to_scan(runs_dir, None)[0]
    _advance_window(marks_path, FORWARD_RUNS_MARK, _Window(folders), runs_dir, token)


def _files_mark(files_dir: Path, marks_path: Path) -> str | None:
    """The files watermark, when it was recorded for the place that holds the files now."""
    marks = _load_json(marks_path)
    if marks.get(_FORWARD_FILES_PLACE) != place_id(files_place(files_dir)):
        return None
    mark = marks.get(FORWARD_FILES_MARK)
    return None if mark is None else str(mark)


def _files_window(files_dir: Path, marks_path: Path, *, use_cursor: bool) -> _Window:
    """:func:`_window` for stored files, which need not be on this disk: the folders are
    named, and looked for where the files are kept. Those this data folder says were written
    since are read too (a recording that ran for days)."""
    mark = _files_mark(files_dir, marks_path) if use_cursor else None
    open_files_place(files_dir, found_before=mark is not None)
    if mark is None:
        return _Window(None)
    written = {folder.name for folder in written_date_folders([files_dir], mark)}
    return _Window([files_dir / day for day in sorted({*recent_dates(mark), *written})])


def _advance_files_window(
    marks_path: Path, window: _Window, files_dir: Path, token: str | None
) -> None:
    """:func:`_advance_window` for stored files. A pass that found no folder leaves the
    watermark: an empty mount point looks like that."""
    place = files_place(files_dir)
    backend = BlobBackend.from_uri(place)
    days = (
        backend.all_dates()
        if window.folders is None
        else backend.existing_dates([folder.name for folder in window.folders])
    )
    if not days:
        return
    _advance_window(
        marks_path,
        FORWARD_FILES_MARK,
        _Window([files_dir / day for day in days]),
        files_dir,
        token,
        also={_FORWARD_FILES_PLACE: place_id(place)},
    )


def _existing_dates(store_dir: Path, dates: set[str]) -> set[str]:
    """The dates that still have a folder in *store_dir*: one check per distinct date."""
    return {d for d in dates if (store_dir / d).is_dir()}


def _load_cursor(path: Path) -> dict[str, int]:
    raw = _load_json(path)
    try:
        return {str(k): int(v) for k, v in raw.items()}
    except (TypeError, ValueError):
        return {}


def _save_cursor(path: Path, cursor: dict[str, int]) -> None:
    _save_json(path, cursor)


class ChannelsCursor(BaseModel):
    """The channels forward cursor: per stream
    (``{date}/{channel}[~{wiring}]_{session8}[-{writer8}]``), in ``streams`` the highest local
    file number that is finished and all accepted by the server (``-1``: none), and in
    ``positions`` the byte position up to which the next file was accepted. A stream absent
    from ``streams`` starts from the first file."""

    version: Literal[2] = 2
    streams: dict[str, int] = Field(default_factory=dict)
    positions: dict[str, int] = Field(default_factory=dict)


def _migrate_v1_channels_cursor(sent: list[str]) -> ChannelsCursor:
    """Fold a v1 cursor (the set of forwarded ``rel_path`` values) into per-stream
    high-water marks: for each stream, the highest ``k`` such that every sequence
    ``0..k`` was sent. Conservative — anything above a gap is re-sent, and the server
    drops what it already holds."""
    seqs: dict[str, set[int]] = {}
    for rel in sent:
        parsed = parse_channel_segment_path(str(rel))
        if parsed is not None:
            seqs.setdefault(parsed[1], set()).add(parsed[2])
    streams: dict[str, int] = {}
    for stream, have in seqs.items():
        k = -1
        while k + 1 in have:
            k += 1
        if k >= 0:
            streams[stream] = k
    return ChannelsCursor(streams=streams)


def _parse_channels_cursor(raw: dict) -> ChannelsCursor:
    if "streams" in raw:
        try:
            return ChannelsCursor.model_validate(raw)
        except ValidationError:
            return ChannelsCursor()
    if "sent" in raw:
        return _migrate_v1_channels_cursor(list(raw.get("sent") or []))
    return ChannelsCursor()


def _load_channels_cursor(path: Path) -> ChannelsCursor:
    """Load the channels cursor, migrating a v1 ``{"sent": [...]}`` file on the fly. A
    missing or unreadable file is an empty cursor."""
    kept = _load_parsed(path, "channels", _parse_channels_cursor)
    return ChannelsCursor(streams=dict(kept.streams), positions=dict(kept.positions))


def _save_channels_cursor(path: Path, cursor: ChannelsCursor) -> None:
    _save_json(path, cursor.model_dump(mode="json"))


_UNREADABLE_NOTES_LOGGED: set[Path] = set()  # say it once, not every pass


def _load_files_cursor(path: Path) -> set[str]:
    """The URIs already forwarded (never resent)."""
    return set(_load_parsed(path, "files", lambda raw: frozenset(raw.get("sent_uris", []))))


def _save_files_cursor(path: Path, sent_uris: set[str], dates_checked: str | None = None) -> None:
    saved = {"sent_uris": sorted(sent_uris)}
    _save_json(path, saved | ({"dates_checked": dates_checked} if dates_checked else {}))


def _forget_gone_dates(
    files_dir: Path, cursor_path: Path, sent_uris: set[str]
) -> tuple[set[str], str | None]:
    """The sent list without the entries whose date folder is gone, and the day that was
    looked at. Looked at once a day at most: the place can be a server that charges by
    request."""
    today = datetime.now(UTC).date().isoformat()
    checked = _load_json(cursor_path).get("dates_checked")
    if checked == today:
        return sent_uris, today
    dates = sorted({u.split("/")[2] for u in sent_uris if u.count("/") >= 3} - {CONTENT_FOLDER})
    try:
        alive = set(BlobBackend.from_uri(files_place(files_dir)).existing_dates(dates))
        alive.add(CONTENT_FOLDER)  # never removed, and no date folder
    except OSError:
        return sent_uris, checked  # the place does not answer: forget nothing
    return {u for u in sent_uris if u.count("/") < 3 or u.split("/")[2] in alive}, today


def _load_runs_cursor(path: Path) -> set[tuple[str, str]]:
    """``sent_runs`` — the durable ledger docs/36 P2 needs: the set of
    ``(run_id, content_hash)`` pairs whose run Parquet has already been
    forwarded (see ``RunArtifact``'s docstring for why content hash, not
    path — a re-materialized run overwrites the SAME path).

    Also reads a legacy ``sent_events`` key if present (pre-2026-09-23 cursor
    files, from the now-removed per-run events-artifact pipe) but discards
    it — nothing forwards against it anymore, and ``_save_runs_cursor`` no
    longer writes it back, so it drops out of the cursor file on the next
    save."""
    return set(
        _load_parsed(
            path,
            "runs",
            lambda raw: frozenset((str(r), str(h)) for r, h in raw.get("sent_runs", [])),
        )
    )


def _load_run_dates(path: Path) -> dict[str, str]:
    """``{run_id: date folder}`` for runs forwarded since dates were recorded; a run
    without one (a cursor written earlier) is kept in the ledger and never pruned."""
    return {str(r): str(d) for r, d in _load_json(path).get("run_dates", {}).items()}


def _save_runs_cursor(
    path: Path, sent_runs: set[tuple[str, str]], dates: dict[str, str] | None = None
) -> None:
    _save_json(path, {"sent_runs": sorted(sent_runs), "run_dates": dates or {}})


def _resolve_positive(
    cli_value: float | None, env_name: str, default: float, *, cast=float
) -> float:
    """``cli_value`` → ``$env_name`` → ``default``; a non-positive or unparseable value
    at any level falls through to the next."""
    if cli_value is not None and cli_value > 0:
        return cast(cli_value)
    env = os.environ.get(env_name)
    if env:
        try:
            parsed = cast(float(env))
        except ValueError:
            parsed = 0
        if parsed > 0:
            return parsed
    return default


def _resolve_non_negative(cli_value: float | None, env_name: str, default: float) -> float:
    """``cli_value`` → ``$env_name`` → ``default`` where 0 is a valid explicit value
    (the linger knobs: 0 = send as soon as produced); a negative or unparseable value at
    any level falls through to the next."""
    if cli_value is not None and cli_value >= 0:
        return float(cli_value)
    env = os.environ.get(env_name)
    if env:
        try:
            parsed = float(env)
        except ValueError:
            parsed = -1.0
        if parsed >= 0:
            return parsed
    return default


def _resolve_max_bytes(cli_value: int | None) -> int:
    """Resolve the events-pass request byte budget:
    ``--max-bytes`` → ``$TESTERKIT_FORWARD_MAX_BYTES`` → :data:`_DEFAULT_MAX_BYTES`.
    A non-positive or unparseable value at any level falls through to the next."""
    return int(_resolve_positive(cli_value, _MAX_BYTES_ENV, _DEFAULT_MAX_BYTES, cast=int))


class ForwardBatchPolicy(BaseModel):
    """When a channel stream or an events writer is due to send: its pending data reaches
    the byte threshold, or its oldest pending data reaches the age threshold, or the pass
    is a ``--once`` flush. Channel bytes are Arrow IPC on disk (a segment file is already
    an IPC stream); event bytes are the writer's pending rows serialized as IPC."""

    model_config = ConfigDict(frozen=True)

    channel_flush_bytes: int = _DEFAULT_CHANNEL_FLUSH_BYTES
    channel_flush_age_seconds: float = _DEFAULT_CHANNEL_FLUSH_AGE_SECONDS
    event_flush_bytes: int = _DEFAULT_EVENT_FLUSH_BYTES
    event_flush_age_seconds: float = _DEFAULT_EVENT_FLUSH_AGE_SECONDS

    @classmethod
    def resolve(
        cls,
        *,
        channel_flush_bytes: int | None = None,
        channel_flush_age_seconds: float | None = None,
        event_flush_bytes: int | None = None,
        event_flush_age_seconds: float | None = None,
    ) -> ForwardBatchPolicy:
        """Each knob: CLI flag → its ``$TESTERKIT_FORWARD_*`` variable → the default."""
        return cls(
            channel_flush_bytes=int(
                _resolve_positive(
                    channel_flush_bytes,
                    _CHANNEL_FLUSH_BYTES_ENV,
                    _DEFAULT_CHANNEL_FLUSH_BYTES,
                    cast=int,
                )
            ),
            channel_flush_age_seconds=_resolve_positive(
                channel_flush_age_seconds,
                _CHANNEL_FLUSH_AGE_SECONDS_ENV,
                _DEFAULT_CHANNEL_FLUSH_AGE_SECONDS,
            ),
            event_flush_bytes=int(
                _resolve_positive(
                    event_flush_bytes, _EVENT_FLUSH_BYTES_ENV, _DEFAULT_EVENT_FLUSH_BYTES, cast=int
                )
            ),
            event_flush_age_seconds=_resolve_positive(
                event_flush_age_seconds,
                _EVENT_FLUSH_AGE_SECONDS_ENV,
                _DEFAULT_EVENT_FLUSH_AGE_SECONDS,
            ),
        )


def _to_ipc_bytes(table) -> bytes:
    import pyarrow.ipc as ipc

    sink = pa.BufferOutputStream()
    with ipc.new_stream(sink, table.schema) as w:
        w.write_table(table)
    return sink.getvalue().to_pybytes()


def _post_ingest(url: str, token: str, body: bytes, *, timeout: float) -> dict:
    req = urllib.request.Request(
        url.rstrip("/") + "/ingest/events",
        data=body,
        method="POST",
        headers={"Content-Type": _ARROW_CONTENT_TYPE, "Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — our own server URL
        return json.loads(resp.read().decode("utf-8"))


def _advance_cursor(cursor: dict[str, int], table, rejected_ids: set[str]) -> dict[str, int]:
    """Advance each writer's cursor to the highest event_offset the server ACCEPTED
    (rows whose id was not rejected). Rejected rows never advance the cursor."""
    writer_keys = table.column("writer_key").to_pylist()
    offsets = table.column("event_offset").to_pylist()
    ids = table.column("id").to_pylist()
    out = dict(cursor)
    for wk, off, eid in zip(writer_keys, offsets, ids, strict=True):
        if off is None or str(eid) in rejected_ids:
            continue
        key = str(wk)
        if off > out.get(key, -1):
            out[key] = off
    return out


def _note_unread(events_dir: Path, cursor: dict[str, int], incomplete: dict[str, int]) -> bool:
    """Note in *cursor* each WAL file that could not be read to its end; whether the cursor
    changed, which must be saved before any offset moves past such a file.

    A file its writer may still add to is not noted: it is read again on the next pass, and
    no offset can move past what it has left until the writer starts another file.
    """
    changed = False
    for rel, highest in incomplete.items():
        if FORWARD_UNREAD_PREFIX + rel in cursor:
            continue
        if rel.endswith("/") or not event_file_may_be_written(events_dir / rel):
            log.warning("events file %s cannot be read to its end; what can be read is sent", rel)
            cursor[FORWARD_UNREAD_PREFIX + rel] = highest + 1
            changed = True
    # A folder that can be listed again stands for each of its files.
    for key in [k for k in cursor if k.startswith(FORWARD_UNREAD_PREFIX) and k.endswith("/")]:
        folder = events_dir / key.removeprefix(FORWARD_UNREAD_PREFIX)
        names = event_file_names(folder)
        if names is None:
            continue  # missing, or still not listable: the note stays
        for name in names:
            cursor.setdefault(key + name, 0)
        del cursor[key]
        changed = True
    return changed


@dataclass(frozen=True)
class _Noted:
    """A noted file as read for sending again."""

    state: tuple[int, int, int]  # size, mtime and ctime before it was read
    rows: pa.Table | None
    complete: bool
    unchanged: bool  # since the cursor was last saved by an earlier pass


def _read_noted(
    events_dir: Path, cursor: dict[str, int], scanner: WalScanner, saved_ns: int
) -> dict[str, _Noted]:
    """The noted files to send whole: those that changed since this process last sent them.
    A file that is missing keeps its note and is sent when it is back."""
    found: dict[str, _Noted] = {}
    for key in cursor:
        if not key.startswith(FORWARD_UNREAD_PREFIX) or key.endswith("/"):
            continue
        seg = events_dir / key.removeprefix(FORWARD_UNREAD_PREFIX)
        try:
            st = seg.stat()
        except OSError:
            scanner.sent_again.pop(key, None)
            continue
        state = (st.st_size, st.st_mtime_ns, st.st_ctime_ns)
        if scanner.sent_again.get(key) == state:
            continue
        table, complete = read_event_file(seg)
        if table is not None and "event_offset" not in table.column_names:
            table = None
        if table is not None:
            placed = [off is not None for off in table.column("event_offset").to_pylist()]
            table = table.filter(placed)
        if not st.st_size:  # a copy that has not started to arrive
            complete = False
        unchanged = max(st.st_mtime_ns, st.st_ctime_ns) < saved_ns
        found[key] = _Noted(state, table, complete, unchanged)
    return found


def _with_rows(table: pa.Table | None, more: list[pa.Table]) -> pa.Table:
    """*table* and *more* as one table, each event once, in the order the cursor advances."""
    tables = ([] if table is None else [table]) + more
    combined = pa.concat_tables(tables, promote_options="default")
    seen: set[str] = set()
    keep = []
    for event_id in combined.column("id").to_pylist():
        keep.append(event_id not in seen)
        seen.add(event_id)
    return combined.filter(keep).sort_by(
        [("writer_key", "ascending"), ("event_offset", "ascending")]
    )


def _runs_of(table: pa.Table, ids: set[str]) -> Iterator[tuple[pa.Table, bool]]:
    """*table* cut, in order, where its events go from being in *ids* to not being, so that
    the server's reply for a run speaks of one kind only."""
    inside = [event_id in ids for event_id in table.column("id").to_pylist()]
    start = 0
    for end in range(1, len(inside) + 1):
        if end == len(inside) or inside[end] != inside[start]:
            yield table.slice(start, end - start), inside[start]
            start = end


def _placed(table: pa.Table) -> Iterator[tuple[str, str, int]]:
    """Each row of *table* as (event id, writer, offset)."""
    return zip(
        table.column("id").to_pylist(),
        table.column("writer_key").to_pylist(),
        table.column("event_offset").to_pylist(),
        strict=True,
    )


def _passed_over(cursor: dict[str, int], noted: dict[str, _Noted]) -> set[str]:
    """The events of noted files that the cursor moved past without sending: at or below the
    writer's offset, and not below the note's (the server has all under that)."""
    return {
        event_id
        for key, read in noted.items()
        if read.rows is not None
        for event_id, writer, offset in _placed(read.rows)
        if cursor[key] <= offset <= cursor.get(writer, -1)
    }


def _record_sent(
    cursor: dict[str, int],
    noted: dict[str, _Noted],
    chunk: pa.Table,
    stored: bool,
    unstored: set[str],
) -> None:
    """Raise each note over what *chunk* put on the server. A file with an event the server
    did not take (*stored* false) goes in *unstored* and its note rises no further."""
    ids = set(chunk.column("id").to_pylist())
    for key, read in noted.items():
        if read.rows is None or key in unstored:
            continue
        sent = [offset for event_id, _, offset in _placed(read.rows) if event_id in ids]
        if sent and stored:
            cursor[key] = max(cursor[key], max(sent) + 1)
        elif sent:
            unstored.add(key)


def _settle_noted(
    cursor: dict[str, int], noted: dict[str, _Noted], unstored: set[str], scanner: WalScanner
) -> bool:
    """Drop the note of each file read to its end, unchanged since the previous pass, that the
    server has all of; remember the files that cannot be settled as sent. Whether to save the
    cursor.

    A file that is being copied back can read to its end while part of it is still to come,
    so a changed file is read once more, on a later pass, before its note goes."""
    changed = False
    for key, read in noted.items():
        if not read.complete or key in unstored:
            scanner.sent_again[key] = read.state
            continue
        if read.unchanged:
            del cursor[key]
        changed = True  # saving also dates this pass, for the next one
    return changed


def _forward_once(
    events_dir: Path,
    cursor_path: Path,
    url: str,
    token: str,
    *,
    timeout: float,
    max_bytes: int = _DEFAULT_MAX_BYTES,
    use_cursor: bool = True,
    policy: ForwardBatchPolicy | None = None,
    flush_all: bool = False,
    clock: Callable[[], float] = time.time,
    scanner: WalScanner | None = None,
    window: _Window | None = None,
) -> dict | None:
    """Forward one events pass, in ascending order, in byte-bounded chunks.

    Each writer's pending rows are HELD until they reach ``policy.event_flush_bytes`` or
    the oldest pending row (by ``occurred_at``) is ``policy.event_flush_age_seconds`` old, or
    ``flush_all`` is set (``--once``). A due writer sends all its pending rows; a writer
    that is not due sends nothing and its cursor stays put, so offsets are never skipped.
    ``scanner`` carries the WAL file-skip cache across passes.

    A file that cannot be read to its end, and that its writer will not add to, is noted in the
    cursor file (:func:`_note_unread`) and the other files go on being sent. A noted file is
    sent whole, again, whenever it changes, and the server drops what it holds. Its note, and
    so its date folder, stays until the file is read to its end, has not changed since the
    previous pass, and the server reports as
    inserted each event the cursor had moved past without sending: a server may drop an event
    that arrives behind the writer's offsets and call it a repeat.

    Instead of one POST of everything-past-cursor (which 413s a large backlog
    forever), the new rows are sliced into chunks each ≤ ``max_bytes`` and the
    cursor is saved after EACH accepted chunk — so a crash or a mid-drain HTTP
    failure persists all prior chunks' progress and only the un-acked tail
    re-sends next pass. A small delta that fits the budget is a single chunk =
    a single POST, so steady-state liveness is unchanged.

    ``use_cursor=False`` (the ``--no-cursor`` stateless mode) reads the FULL set
    (``cursor=None``) and never reads or writes the cursor file — correctness
    then rests entirely on the server's ``id`` dedup. The chunking still applies,
    so a full re-forward of a big WAL can't 413 either.
    """
    from testerkit.replication import chunk_table_by_bytes, read_segments

    policy = policy or ForwardBatchPolicy()
    cursor = _load_cursor(cursor_path) if use_cursor else {}
    folders = None
    if window is not None and window.folders is not None:
        # The replicated folder is not a date folder, so the window never names it.
        replicated = events_dir / "_replicated"
        folders = [*window.folders, *([replicated] if replicated.is_dir() else [])]
    scanner = scanner or WalScanner()
    table = read_segments(
        events_dir, cursor=cursor if use_cursor else None, scanner=scanner, folders=folders
    )
    noted: dict[str, _Noted] = {}
    if use_cursor:
        try:
            saved_ns = cursor_path.stat().st_mtime_ns  # before this pass saves it
        except OSError:
            saved_ns = 0
        if _note_unread(events_dir, cursor, scanner.incomplete):
            _save_cursor(cursor_path, cursor)
        noted = _read_noted(events_dir, cursor, scanner, saved_ns)
    noted_rows = [read.rows for read in noted.values() if read.rows is not None]
    noted_ids = {event_id for rows in noted_rows for event_id in rows.column("id").to_pylist()}
    if noted_ids:
        # Sent in one order with every pending row, or the cursor would pass a held one.
        table = _with_rows(table, noted_rows)
        flush_all = True
    elif _settle_noted(cursor, noted, set(), scanner):  # nothing in them to send
        _save_cursor(cursor_path, cursor)
    if table is None or table.num_rows == 0:
        return None
    due = select_due_writers(
        table,
        now=clock(),
        min_bytes=policy.event_flush_bytes,
        max_age_seconds=policy.event_flush_age_seconds,
        flush_all=flush_all,
    )
    if due is None:
        return None
    table = due
    # Chunk the ORDERED table so each POST body ≤ max_bytes and each chunk advances
    # the cursor monotonically per writer_key (see ``chunk_table_by_bytes``). Every
    # local event type is forwarded, ``run.materialized`` included.
    agg: dict = {"inserted": 0, "deduped": 0, "rejected_ids": []}
    # What the server has not yet reported as inserted goes in requests of its own.
    passed = _passed_over(cursor, noted)
    unstored: set[str] = set()
    chunks = (
        (chunk, late)
        for run, late in _runs_of(table, passed)
        for chunk in chunk_table_by_bytes(run, max_bytes=max_bytes)
    )
    for chunk, late in chunks:
        body = _to_ipc_bytes(chunk)
        if len(body) > max_bytes:
            # One row-batch alone exceeds the budget: send it as its own request
            # (never drop it, never spin) and let the server decide. Rare — a WAL
            # segment is a couple MiB against a multi-MiB budget.
            log.warning(
                "events chunk of %d row(s) serializes to %d bytes, over the "
                "%d-byte budget; forwarding as a single oversized request",
                chunk.num_rows,
                len(body),
                max_bytes,
            )
        disp = _post_ingest(url, token, body, timeout=timeout)
        rejected = {str(x) for x in disp.get("rejected_ids", [])}
        _record_rejected_events(
            runs_folder(events_dir.parent) / "_forward_conflicts.jsonl", rejected, url
        )
        cursor = _advance_cursor(cursor, chunk, rejected)
        _record_sent(
            cursor, noted, chunk, not late or disp.get("inserted") == chunk.num_rows, unstored
        )
        if use_cursor:
            _save_cursor(cursor_path, cursor)
        agg["inserted"] += disp.get("inserted") or 0
        agg["deduped"] += disp.get("deduped") or 0
        agg["rejected_ids"].extend(disp.get("rejected_ids", []))
    if noted_ids and _settle_noted(cursor, noted, unstored, scanner):
        _save_cursor(cursor_path, cursor)
    return agg


# --------------------------------------------------------------------------- #
# Channel segments (opt-in via --channels)                                    #
# --------------------------------------------------------------------------- #

# Envelope columns a closed segment carries alongside its payload (mirrors
# ``ChannelIndex._INDEX_ENVELOPE`` — kept as its own copy here since that one
# is a private implementation detail of the index, not a shared constant).
_SEGMENT_ENVELOPE = frozenset(
    {
        "received_at",
        "sampled_at",
        "driver_method",
        "session_id",
        "sample_interval_seconds",
        "sample_offset",
    }
)


def _channel_wire_table(segment: ChannelSegment) -> pa.Table:
    """Build the wire table for ``/ingest/channels/{channel_id}`` — testerkit's
    REAL channel-segment shape (docs/25 re-alignment): the same columns
    ``ChannelIndex`` reads — ``received_at, sampled_at, value, driver_method,
    session_id, sample_interval_seconds, sample_offset`` — carrying the segment's
    ``ChannelDescriptor`` in the Arrow schema metadata so the server catalog can
    read ``value_type``/``units`` without a registry lookup. The server stores
    this shape as-is and windows it on ``received_at``. ``channel_id`` is NOT a
    column — it rides in the ingest URL.

    ``value`` typing: a scalar/array channel already has a native ``value``
    column — passed through unchanged. A record channel (its
    fields spread across top-level columns) folds its non-envelope fields into
    one JSON-encoded ``value`` string, exactly as ``ChannelIndex`` encodes them
    at rest, so the server's ``decode_value_column`` round-trips it.
    """
    from testerkit.data.channels.models import encode_value, is_record_segment

    table = segment.table
    n = table.num_rows
    names = table.column_names

    def _col(name, typ):  # noqa: ANN001, ANN202 — pa arrays, local helper
        return table.column(name) if name in names else pa.array([None] * n, type=typ)

    method, interval = "driver_method", "sample_interval_seconds"
    if not is_record_segment(table.schema):
        value_col = table.column("value")
    else:
        columns = record_columns(table.schema, _SEGMENT_ENVELOPE)
        method, interval = columns.method, columns.interval
        rows = table.to_pylist()
        payloads = [{name: r[name] for name in columns.fields} for r in rows]
        value_col = pa.array([encode_value(p) for p in payloads], type=pa.utf8())

    wire = pa.table(
        {
            "received_at": _col("received_at", pa.timestamp("us", tz="UTC")),
            "sampled_at": _col("sampled_at", pa.timestamp("us", tz="UTC")),
            "value": value_col,
            "driver_method": _col(method, pa.utf8()),
            "session_id": _col("session_id", pa.utf8()),
            "sample_interval_seconds": _col(interval, pa.float64()),
            "sample_offset": _col("sample_offset", pa.int64()),
        }
    )
    # Preserve the ChannelDescriptor (+ any other) segment metadata so the server
    # can read value_type/units at ingest — single-sourced with the local index.
    meta = table.schema.metadata
    if meta:
        # The writing process is the local file's own, not the server's.
        meta = {k: v for k, v in without_record_fields(meta).items() if k != PROCESS_KEY}
        wire = wire.replace_schema_metadata(meta)
    return wire


def _post_channel_segment(
    url: str, token: str, channel_id: str, table: pa.Table, *, rel_path: str, timeout: float
) -> dict:
    """POST one channel batch to ``/ingest/channels/{channel_id}`` (Arrow IPC body,
    same transport as events' ``/ingest/events``). The server dedups chained rows by the
    stream's ``sample_offset`` high-water mark, not by ``rel_path``: it keeps only rows
    above what it already holds, so a resend or a differently-chunked batch lands each row
    once. ``rel_path`` is required by the route and is used only for audit and for
    pre-offset (null ``sample_offset``) segments, where it is the segment's real local
    path. Response mirrors ``ingest_channel_segment``'s return
    ``{"segment_key", "row_count", "inserted"}``.
    """
    body = _to_ipc_bytes(table)
    endpoint = (
        url.rstrip("/")
        + f"/ingest/channels/{urllib.parse.quote(channel_id, safe='')}"
        + "?rel_path="
        + urllib.parse.quote(rel_path, safe="")
    )
    req = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={"Content-Type": _ARROW_CONTENT_TYPE, "Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — our own server URL
        return json.loads(resp.read().decode("utf-8"))


@dataclass
class _ChannelBatch:
    """One POST's worth of a stream: what was read of its files (in sequence order), where
    the stream stands once it is sent (``hi_seq`` and ``position``, as in the cursor) and
    whether it is a lone pre-offset file."""

    files: list[ChannelFile] = field(default_factory=list)
    tables: list[pa.Table] = field(default_factory=list)
    hi_seq: int | None = None
    position: int = 0
    legacy: bool = False
    skipped: list[int] = field(default_factory=list)  # not all readable, passed over
    torn: list[str] = field(default_factory=list)  # finished, and not readable to the end
    blocked: int | None = None  # unreadable, waited for


@dataclass
class _StreamOutcome:
    """What one stream's worker did: the new high-water mark and position, counts, and the
    error (if any) that stopped it. Progress before an error is kept."""

    hwm: int
    position: int = 0
    files: int = 0
    posts: int = 0
    rows: int = 0
    error: Exception | None = None
    skipped: set[int] = field(default_factory=set)
    dropped: set[int] = field(default_factory=set)


def _has_sample_offsets(table: pa.Table) -> bool:
    """True when every row carries a non-negative ``sample_offset`` (so the server can
    chain it); pre-offset local data has none."""
    if "sample_offset" not in table.column_names:
        return False
    col = table.column("sample_offset")
    if col.null_count:
        return False
    return all(o >= 0 for o in col.to_pylist())


def _value_column_type(table: pa.Table) -> pa.DataType | None:
    """The type of the ``value`` column; None for records, which have no such column."""
    return table.schema.field("value").type if "value" in table.column_names else None


def _pending_files(files: list[ChannelFile], hwm: int) -> list[ChannelFile]:
    return files[bisect.bisect_right(files, hwm, key=lambda f: f.seq) :]


def _resume_at(pending: list[ChannelFile], hwm: int, position: int) -> int:
    """Where to read the first pending file from: the cursor's position when it is that
    file's, else the start."""
    first = pending[0]
    return position if first.seq == hwm + 1 and position <= first.size else 0


def _stream_due(
    pending: list[ChannelFile],
    *,
    position: int,
    policy: ForwardBatchPolicy,
    now: float,
    flush_all: bool,
) -> bool:
    """A stream is due on ``--once``, when what it has not sent is at least
    ``channel_flush_bytes``, or when the oldest of it is ``channel_flush_age_seconds`` old.

    The age is that of the first pending file when it has not been written to for that long
    (no file is opened); else of the oldest sample past ``position``, by its ``received_at``."""
    if not pending:
        return False
    age = policy.channel_flush_age_seconds
    if flush_all or now - pending[0].mtime >= age:
        return True
    if sum(f.size for f in pending) - position >= policy.channel_flush_bytes:
        return True
    found = read_channel_file(pending[0], position, max_bytes=1)  # its first batch
    if found is None or not found.batches or "received_at" not in found.schema.names:
        return False
    oldest = found.batches[0].column("received_at")[0].as_py()
    return oldest is not None and now - oldest.timestamp() >= age


def _read_pending(
    file: ChannelFile, start: int, max_bytes: int | None = None
) -> tuple[AppendRead, bool, bool] | None:
    """What *file* holds past ``start``, whether it is finished, and whether that is all of
    it. ``None`` when nothing of it can be taken: no complete header, or a TesterKit 0.7 file
    that is not all there.

    Raises:
        OSError: the system cannot read the file.
    """
    may_be_written = header_says_may_be_written(file.path)  # before the read
    found = read_channel_file(file, start, max_bytes=max_bytes)
    if found is None:
        return None
    finished = append_finished(file.path, found, may_be_written)
    whole = read_to_its_end(file.path, found)
    if not finished and PROCESS_KEY not in (found.schema.metadata or {}):
        return None
    return found, finished, whole


def _assemble_channel_batch(
    pending: list[ChannelFile], *, position: int, max_bytes: int, now: float
) -> _ChannelBatch:
    """Read ``pending`` files in sequence order, the first from ``position``, into one batch
    of about ``max_bytes``. It ends where a file that still grows has no further complete
    batch.

    A finished file that cannot be read to its end gives what can be read and is noted.
    Stops at the first file of which nothing can be read (almost always the newest, just
    created, and skipping it would let a higher offset overtake it). Only such a file that
    is over ``_UNREADABLE_SKIP_S`` old with later files behind it is skipped, with a
    warning. A pre-offset file travels alone: it ends the batch before it, or is the whole
    batch. A batch also ends where the values change type, from integers to floats, so that
    each batch has one type."""
    batch = _ChannelBatch()
    size = 0
    for i, f in enumerate(pending):
        start = position if i == 0 else 0
        try:
            read = _read_pending(f, start, max_bytes - size)
        except OSError:
            read = None
        if read is None:
            if now - f.mtime > _UNREADABLE_SKIP_S and i + 1 < len(pending):
                log.warning(
                    "skipping channel segment %s: unreadable for over %d s (torn or corrupt)",
                    f.rel_path,
                    int(_UNREADABLE_SKIP_S),
                )
                batch.skipped.append(f.seq)
                continue
            batch.blocked = f.seq
            break
        found, finished, whole = read
        # Of a file that still grows, no more than it held when it was listed: a pass ends.
        there = len(found.batches) if finished else bisect.bisect_right(found.offsets, f.size)
        take = there
        if PROCESS_KEY in (found.schema.metadata or {}):
            full = start + max_bytes - size
            take = min(there, bisect.bisect_left(found.offsets, full) + 1)
        consumed = finished and take == len(found.batches)
        if not consumed and not take:
            break
        table = pa.Table.from_batches(found.batches[:take], schema=found.schema)
        legacy = table.num_rows > 0 and not _has_sample_offsets(table)
        if legacy and batch.files:
            break
        if (
            table.num_rows
            and batch.tables
            and _value_column_type(table) != _value_column_type(batch.tables[-1])
        ):
            break
        if consumed:
            batch.hi_seq, batch.position = f.seq, 0
            if not whole:
                batch.skipped.append(f.seq)
                batch.torn.append(f.rel_path)
        else:
            batch.hi_seq, batch.position = f.seq - 1, found.offsets[take - 1]
        if table.num_rows:
            batch.files.append(f)
            batch.tables.append(table)
            batch.legacy = legacy
            size += f.size if consumed and not start else found.offsets[take - 1] - start
        if legacy or not consumed or size >= max_bytes:
            break
    return batch


def _post_channel_batch(
    batch: _ChannelBatch, *, url: str, token: str, timeout: float
) -> tuple[dict, int]:
    """POST one assembled batch; returns ``(response, rows_sent)``. A chained batch goes
    under the range name ``{stream}_{lo:06d}-{hi:06d}.arrow``, its first and last
    ``sample_offset``; a pre-offset file goes under its own ``rel_path``."""
    first = batch.files[0]
    wires = [
        _channel_wire_table(ChannelSegment(f.channel_id, f.rel_path, t))
        for f, t in zip(batch.files, batch.tables, strict=True)
    ]
    wire = wires[0] if len(wires) == 1 else pa.concat_tables(wires, promote_options="default")
    if batch.legacy:
        rel_path = first.rel_path
    else:
        offsets = wire.column("sample_offset")
        rel_path = f"{first.stream}_{offsets[0].as_py():06d}-{offsets[-1].as_py():06d}.arrow"
    disp = _post_channel_segment(
        url, token, first.channel_id, wire, rel_path=rel_path, timeout=timeout
    )
    return disp, wire.num_rows


# Noted files found not readable to their end, each with the size and time it had then: such a
# file is read again only when one of them changed.
_NOT_WHOLE: dict[Path, tuple[int, int]] = {}


def _can_be_sent_whole(file: ChannelFile, max_bytes: int) -> bool:
    """Whether a noted file is finished and all of it reads, read ``max_bytes`` at a time."""
    try:
        stat = file.path.stat()
        seen = (stat.st_size, stat.st_mtime_ns)
        if _NOT_WHOLE.get(file.path) == seen:
            return False
        start = 0
        while True:
            read = _read_pending(file, start, max_bytes)
            if read is None or not read[0].cut:
                break
            start = read[0].offset
    except OSError:
        return False  # the system cannot read it now: tried again
    if read is None or not read[2]:
        _NOT_WHOLE[file.path] = seen
        return False
    _NOT_WHOLE.pop(file.path, None)
    return read[1]


def _send_skipped(
    files: list[ChannelFile],
    out: _StreamOutcome,
    *,
    url: str,
    token: str,
    timeout: float,
    max_bytes: int,
    now: float,
    progress: Callable[[_StreamOutcome], None],
) -> None:
    """Send the files passed over earlier that can be read now, one at a time, in POSTs of
    about ``max_bytes``. The server drops rows below those it has of the stream: a file it
    took nothing of is noted and not sent again."""
    for f in files:
        if f.seq not in out.skipped or f.seq > out.hwm or not _can_be_sent_whole(f, max_bytes):
            continue
        position, done, took, posted = 0, False, False, False
        while not done:
            batch = _assemble_channel_batch([f], position=position, max_bytes=max_bytes, now=now)
            if batch.hi_seq is None or (batch.hi_seq < f.seq and batch.position == position):
                break
            done, position = batch.hi_seq == f.seq, batch.position
            if batch.files:
                disp, _ = _post_channel_batch(batch, url=url, token=token, timeout=timeout)
                out.posts += 1
                out.rows += disp.get("row_count") or 0
                posted = True
                # A part sent before a POST that failed comes back as held already.
                took = took or not disp.get("deduped")
        if not done:
            continue
        if posted:
            out.files += 1
            if not took:
                log.warning("the server did not take channel segment %s", f.rel_path)
                out.dropped.add(f.seq)
        out.skipped.discard(f.seq)
        progress(out)


def _forward_stream(
    files: list[ChannelFile],
    hwm: int,
    position: int,
    *,
    url: str,
    token: str,
    timeout: float,
    policy: ForwardBatchPolicy,
    flush_all: bool,
    clock: Callable[[], float],
    skipped: set[int],
    dropped: set[int],
    note_skipped: Callable[[set[int]], None],
    progress: Callable[[_StreamOutcome], None],
) -> _StreamOutcome:
    """Send one stream's due batches strictly one after another, in ascending sequence
    order, until nothing is due or a file blocks it. Never raises: an error is returned
    with the progress made so far, so the caller can save the cursor before surfacing it.

    A file passed over is noted (``note_skipped``) before the POST that passes it: a process
    that ends before it hears the answer must still know of it."""
    out = _StreamOutcome(hwm=hwm, position=position, skipped=set(skipped), dropped=set(dropped))
    try:
        _send_skipped(
            files,
            out,
            url=url,
            token=token,
            timeout=timeout,
            max_bytes=policy.channel_flush_bytes,
            now=clock(),
            progress=progress,
        )
        while True:
            now = clock()
            pending = _pending_files(files, out.hwm)
            if not pending:
                break
            start = _resume_at(pending, out.hwm, out.position)
            if not _stream_due(
                pending, position=start, policy=policy, now=now, flush_all=flush_all
            ):
                break
            batch = _assemble_channel_batch(
                pending, position=start, max_bytes=policy.channel_flush_bytes, now=now
            )
            if batch.blocked is not None:
                out.skipped.add(batch.blocked)  # its folder is read again until it is sent
            if batch.hi_seq is None or (batch.hi_seq, batch.position) == (out.hwm, start):
                break  # nothing more to read now; retry next pass
            passed = {seq for seq in batch.skipped if seq <= batch.hi_seq}
            if passed - out.skipped:
                out.skipped |= passed
                for rel_path in batch.torn:
                    log.warning(
                        "channel file %s cannot be read to its end; what can be read is sent",
                        rel_path,
                    )
                note_skipped(passed)
            if batch.files:
                disp, _ = _post_channel_batch(batch, url=url, token=token, timeout=timeout)
                out.posts += 1
                out.files += len(batch.files)
                out.rows += disp.get("row_count") or 0
                sent = {f.seq for f in batch.files} - set(batch.skipped)
                # A noted file among them: the server does not say which rows it dropped.
                noted = sent & (out.skipped | out.dropped)
                out.skipped -= sent
                if disp.get("deduped"):
                    out.dropped |= noted
                else:
                    out.dropped -= noted
            out.hwm, out.position = batch.hi_seq, batch.position
            progress(out)
    except Exception as exc:  # noqa: BLE001 — returned, then re-raised after the cursor save
        out.error = exc
    return out


class _ChannelsRecord:
    """The signals list and what did not arrive, saved while a pass runs: the streams' workers
    report to it. A long first pass saves about every ``_CURSOR_SAVE_INTERVAL_S``, so that a
    bench switched off before it ends goes on from there."""

    def __init__(self, cursor_path: Path, channels_dir: Path) -> None:
        self._cursor_path = cursor_path
        stored_cursor = _load_channels_cursor(cursor_path)
        read = read_passed_over(channels_dir.parent)
        # Notes that can't be read are never written over: ``data prune`` keeps all signals
        # while they are so.
        self._notes_path = cursor_path.with_name(FORWARD_PASSED_OVER_NAME)
        self._write_notes = read is not None
        if read is None and self._notes_path not in _UNREADABLE_NOTES_LOGGED:
            _UNREADABLE_NOTES_LOGGED.add(self._notes_path)
            log.warning("can't read %s; `data prune` keeps all signals", self._notes_path)
        notes = read or ChannelsPassedOver(skipped={}, dropped={})
        stored = stored_cursor, notes
        self._stored_cursor = stored_cursor
        # None until the file is there: the first pass writes it, also when it is empty.
        self._stored_passed = notes if self._notes_path.exists() else None
        # An entry stays while its date folder exists: a later file of a long session is sent
        # from where it stopped, and ``data prune`` knows what was sent.
        keys = [*stored[0].streams, *stored[1].skipped, *stored[1].dropped]
        dates = _existing_dates(channels_dir, {k.split("/")[0] for k in keys})
        self.cursor = ChannelsCursor(
            streams={k: v for k, v in stored[0].streams.items() if k.split("/")[0] in dates},
            positions={k: v for k, v in stored[0].positions.items() if k.split("/")[0] in dates},
        )
        self.passed = ChannelsPassedOver(
            skipped={k: v for k, v in stored[1].skipped.items() if k.split("/")[0] in dates},
            dropped={k: v for k, v in stored[1].dropped.items() if k.split("/")[0] in dates},
        )
        self._lock = threading.Lock()
        self._saved_at = time.monotonic()

    def note_skipped(self, stream: str, seqs: set[int]) -> None:
        with self._lock:
            self.passed.skipped[stream] = sorted(seqs | set(self.passed.skipped.get(stream, ())))
            self._save_passed()

    def progress(self, stream: str, out: _StreamOutcome) -> None:
        with self._lock:
            if out.hwm >= 0 or out.position or out.skipped:  # a blocked stream is listed too
                self.cursor.streams[stream] = out.hwm
            if out.position:
                self.cursor.positions[stream] = out.position
            else:
                self.cursor.positions.pop(stream, None)
            for record, seqs in (
                (self.passed.skipped, out.skipped),
                (self.passed.dropped, out.dropped),
            ):
                if seqs:
                    record[stream] = sorted(seqs)
                else:
                    record.pop(stream, None)
            if time.monotonic() - self._saved_at >= _CURSOR_SAVE_INTERVAL_S:
                self._save()

    def save(self) -> None:
        with self._lock:
            self._save()

    def _save_passed(self) -> None:
        if self._write_notes and self.passed != self._stored_passed:
            _save_json(self._notes_path, self.passed.model_dump(mode="json"))
            self._stored_passed = self.passed.model_copy(deep=True)

    def _save(self) -> None:
        self._save_passed()  # first: the list must never say more than this allows
        if self.cursor != self._stored_cursor:
            _save_channels_cursor(self._cursor_path, self.cursor)
            self._stored_cursor = self.cursor.model_copy(deep=True)
        self._saved_at = time.monotonic()


def _forward_channels_once(  # noqa: PLR0913
    channels_dir: Path,
    cursor_path: Path,
    url: str,
    token: str,
    *,
    timeout: float,
    use_cursor: bool = True,
    policy: ForwardBatchPolicy | None = None,
    flush_all: bool = False,
    clock: Callable[[], float] = time.time,
    scanner: ChannelScanner | None = None,
    window: _Window | None = None,
) -> dict | None:
    """Forward due channel streams: batched, in numeric sequence order, up to
    ``_CHANNEL_WORKERS`` streams in parallel, each stream strictly serial.

    A stream (one channel in one session) is due when what it has not sent is
    ``policy.channel_flush_bytes``, or the oldest of it is ``policy.channel_flush_age_seconds``
    old, or ``flush_all`` (``--once``). Each batch is one POST. Exactly-once is the
    server's per-stream ``sample_offset`` high-water mark; the one rule owed to it is that
    a stream's rows arrive in ascending order, which the serial per-stream loop and the
    stop-at-first-unreadable-file rule guarantee.

    The cursor (:class:`ChannelsCursor`) is saved ONCE per pass, after every stream's
    worker returns — including on the error path, for the streams that made progress. A
    crash replays at most one pass of batches and the server drops the overlap. A failed
    stream stops for this pass only; the first error is re-raised for the caller's
    back-off.
    """
    policy = policy or ForwardBatchPolicy()
    scanner = scanner or ChannelScanner()
    record = _ChannelsRecord(cursor_path, channels_dir) if use_cursor else None
    cursor = record.cursor if record else ChannelsCursor()
    passed = record.passed if record else ChannelsPassedOver(skipped={}, dropped={})
    # A pass that reads every folder (a full check) also tries again what the server did not
    # take: it may take it now.
    check = window is None or window.folders is None
    streams = scanner.streams(channels_dir, window.folders if window else None)
    now = clock()
    work: list[tuple[str, list[ChannelFile], int, int, set[int], set[int]]] = []
    for stream, files in streams.items():
        hwm = cursor.streams.get(stream, -1)
        skipped = set(passed.skipped.get(stream, ()))
        dropped = set(passed.dropped.get(stream, ()))
        if check:
            skipped, dropped = skipped | dropped, set()
        again = any(seq <= hwm for seq in skipped)
        pending = _pending_files(files, hwm)
        position = cursor.positions.get(stream, 0)
        due = pending and _stream_due(
            pending,
            position=_resume_at(pending, hwm, position),
            policy=policy,
            now=now,
            flush_all=flush_all,
        )
        if again or due:
            work.append((stream, files, hwm, position, skipped, dropped))

    def send(
        item: tuple[str, list[ChannelFile], int, int, set[int], set[int]],
    ) -> _StreamOutcome:
        stream, files, hwm, position, skipped, dropped = item
        return _forward_stream(
            files,
            hwm,
            position,
            url=url,
            token=token,
            timeout=timeout,
            policy=policy,
            flush_all=flush_all,
            clock=clock,
            skipped=skipped,
            dropped=dropped,
            note_skipped=lambda seqs: record.note_skipped(stream, seqs) if record else None,
            progress=lambda out: record.progress(stream, out) if record else None,
        )

    outcomes: list[_StreamOutcome] = []
    if work:
        with ThreadPoolExecutor(max_workers=min(_CHANNEL_WORKERS, len(work))) as pool:
            outcomes = list(pool.map(send, work))

    if record:
        for item, out in zip(work, outcomes, strict=True):
            record.progress(item[0], out)  # also a stream that only blocked
        record.save()

    for out in outcomes:
        if out.error is not None:
            raise out.error
    posts = sum(o.posts for o in outcomes)
    if not posts:
        return None
    return {
        "segments": sum(o.files for o in outcomes),
        "posts": posts,
        "rows": sum(o.rows for o in outcomes),
    }


# --------------------------------------------------------------------------- #
# File blobs (opt-in via --files)                                             #
# --------------------------------------------------------------------------- #


def file_blob_multipart(record: FileRecord) -> tuple[bytes, str]:
    """The ``/ingest/files`` request for one blob + its sidecar: the
    ``multipart/form-data`` body and its Content-Type. A "meta" JSON field +
    a "file" binary field — chosen over a base64-in-JSON envelope so large
    blobs don't pay a ~33% size inflation, and over headers-only metadata
    since a sidecar's ``attributes`` bag has no size guarantee. ``meta.uri``
    is the file's identity on the server (required there); the other fields are the local
    files-catalog columns under their local names (minus the filesystem ``path``).
    ``created_at`` is the bench's creation time of the file (timezone-aware UTC ISO-8601),
    so the server records when the bench made the file, not when it received it.
    testerkit-server's contract test posts exactly this body to its route.
    """
    boundary = uuid.uuid4().hex
    meta = {
        "uri": record.uri,
        "name": record.name,
        "session_id": record.session_id,
        "run_id": record.metadata.run_id,
        "mime": record.metadata.mime,
        "extension": record.metadata.extension,
        "size_bytes": record.metadata.size_bytes,
        "instrument_role": record.metadata.instrument_role,
        "instrument_resource_name": record.metadata.instrument_resource_name,
        "attributes": record.metadata.attributes,
        "schema_version": record.metadata.schema_version,
        "created_at": record.created_at.isoformat(),
    }
    mime = record.metadata.mime or "application/octet-stream"
    body = b"".join(
        [
            f"--{boundary}\r\n".encode(),
            b'Content-Disposition: form-data; name="meta"\r\n\r\n',
            json.dumps(spell_non_finite(meta)).encode("utf-8"),
            b"\r\n",
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="file"; filename="{record.name}"\r\n'.encode(),
            f"Content-Type: {mime}\r\n\r\n".encode(),
            record.data,
            f"\r\n--{boundary}--\r\n".encode(),
        ]
    )
    return body, f"multipart/form-data; boundary={boundary}"


def _post_file_blob(url: str, token: str, record: FileRecord, *, timeout: float) -> dict:
    """POST one blob + its sidecar to ``/ingest/files``; returns the server's
    ``{"uri", "content_hash", "inserted"}``."""
    body, content_type = file_blob_multipart(record)
    req = urllib.request.Request(
        url.rstrip("/") + "/ingest/files",
        data=body,
        method="POST",
        headers={"Content-Type": content_type, "Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — our own server URL
        return json.loads(resp.read().decode("utf-8"))


def _forward_files_once(
    files_dir: Path,
    cursor_path: Path,
    url: str,
    token: str,
    *,
    timeout: float,
    use_cursor: bool = True,
    window: _Window | None = None,
    unread: list[str] | None = None,
) -> dict | None:
    """Forward every new FileStore artifact not yet in the durable cursor.

    Every URI is its own file on the server (a different URI with identical
    bytes is stored as a separate file there), so each record is POSTed once.
    A record is retired into ``sent_uris`` only after a confirmed 2xx POST. The list is saved
    once per pass, in a ``finally``, so a pass that fails part-way still records what the
    server accepted (a killed pass resends; a resend of the same URI is a server no-op).
    An entry is forgotten only when its date folder no longer exists where the files are
    kept, so a file that lands late in an old folder is still known; that is looked at when
    the list is saved, once a day at most. Nothing is saved when nothing was sent.
    """
    from testerkit.replication import read_new_file_records

    sent_uris = _load_files_cursor(cursor_path) if use_cursor else set()
    folders = window.folders if window else None
    records = read_new_file_records(files_dir, sent_uris, folders, unread)
    if not records:
        return None
    forwarded = 0
    try:
        for rec in records:
            _post_file_blob(url, token, rec, timeout=timeout)
            sent_uris.add(rec.uri)
            forwarded += 1
    finally:
        if use_cursor and forwarded:
            kept, checked = _forget_gone_dates(files_dir, cursor_path, sent_uris)
            _save_files_cursor(cursor_path, kept, checked)
    return {"files": forwarded}


# --------------------------------------------------------------------------- #
# Run Parquet + compacted per-run events artifact (opt-in via --runs)         #
# (docs/36 P2)                                                                #
# --------------------------------------------------------------------------- #


class RunIngestResponse(BaseModel):
    """Parsed ``POST /ingest/runs`` response body (docs/42): the server
    reports what it did with this run's Parquet via ``disposition`` —
    ``"accepted"``/``"duplicate"`` are routine no-ops; ``"conflict"`` (a
    DIFFERENT file already exists for this ``run_id``) and ``"rejected"``
    (structurally invalid) mean the server kept our upload aside
    (``quarantined_as``) instead of ingesting it. Older servers omit
    ``disposition`` entirely — treated the same as ``"accepted"``. Extra
    response fields are ignored, not an error."""

    model_config = ConfigDict(extra="ignore")

    disposition: Literal["accepted", "duplicate", "conflict", "rejected"] | None = None
    run_id: str | None = None
    reason: str | None = None
    quarantined_as: str | None = None


class ForwardConflictRecord(BaseModel):
    """One append-only line of ``<data_dir>/runs/_forward_conflicts.jsonl``: what the server
    did not take, a forwarded run it set aside (``run_id``, ``local_hash``) or an event it
    rejected (``event_id``). ``testerkit data prune`` keeps the data it names, and an operator
    can find it without digging through logs."""

    ts: datetime
    run_id: str | None = None
    event_id: str | None = None
    disposition: Literal["conflict", "rejected"]
    local_hash: str | None = None
    reason: str | None = None
    quarantined_as: str | None = None
    server: str


def _append_forward_conflict(path: Path, record: ForwardConflictRecord) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(record.model_dump_json(exclude_none=True))
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())  # on disk before any cursor moves past what it names


def _record_rejected_events(path: Path, rejected_ids: set[str], url: str) -> None:
    """Note each event the server rejected, once: the cursor moves past one when a later
    event of its writer is accepted, and nothing else would say it never arrived."""
    for event_id in sorted(rejected_ids - set_aside_ids(path, "event_id")):
        log.warning("event %s rejected by server (not ingested)", event_id)
        _append_forward_conflict(
            path,
            ForwardConflictRecord(
                ts=datetime.now(UTC), event_id=event_id, disposition="rejected", server=url
            ),
        )


def _post_run_parquet(url: str, token: str, artifact: RunArtifact, *, timeout: float) -> dict:
    """POST one finished run's Parquet to the proposed ``/ingest/runs``
    endpoint (Parquet body — already Parquet at rest, no transcode). REVIEW
    NEEDED: this endpoint does not exist on the server yet (see module
    docstring; docs/36 P3 is the cloud-side acceptance work) — response shape
    assumed to be ``{"run_id", "accepted"}``-ish; only a 2xx is relied on
    here, nothing in the body is parsed by the caller.
    """
    body = artifact.path.read_bytes()
    req = urllib.request.Request(
        url.rstrip("/") + "/ingest/runs",
        data=body,
        method="POST",
        headers={"Content-Type": _PARQUET_CONTENT_TYPE, "Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — our own server URL
        return json.loads(resp.read().decode("utf-8"))


def _forward_runs_once(
    runs_dir: Path,
    cursor_path: Path,
    url: str,
    token: str,
    *,
    timeout: float,
    use_cursor: bool = True,
    window: _Window | None = None,
) -> dict | None:
    """Forward every finished run Parquet not yet in the durable ledger.

    The ledger is saved once per pass, in a ``finally``, so a pass that fails part-way (a
    network or HTTP error stops it) still records the runs the server accepted; the run that
    failed is not recorded and is sent again next poll (a killed pass resends too). A resend
    is safe, never a duplicate — server-side idempotency (the ``(run_id, hash)`` supersede
    policy, docs/36 §7.6 G3). An entry is forgotten only when its date folder no longer
    exists in ``runs_dir``, so a run that lands late in an old folder is still known; an
    entry with no recorded date stays. Conflict lines are appended as they happen. Nothing is
    saved when nothing was sent.
    """
    from testerkit.replication import iter_new_run_artifacts

    sent_runs = _load_runs_cursor(cursor_path) if use_cursor else set()
    dates = _load_run_dates(cursor_path) if use_cursor else {}
    if use_cursor and dates:
        try:
            check_run_folders(runs_dir, [])
        except UnreadableRunFolder:
            dates_to_check: dict[str, str] = {}  # what is in there is unknown: forget nothing
        else:
            dates_to_check = dates
        recorded = set(dates_to_check.values())
        alive = set().union(*(_existing_dates(r, recorded) for r in runs_scan_roots(runs_dir)))
        gone = {r for r, d in dates_to_check.items() if d not in alive}
        sent_runs = {(r, h) for r, h in sent_runs if r not in gone}
        dates = {r: d for r, d in dates.items() if r not in gone}
    # One run at a time: a first pass over a long history must not hold it all in memory.
    artifacts = iter_new_run_artifacts(runs_dir, sent_runs, window.folders if window else None)
    forwarded = 0
    try:
        for art in artifacts:
            raw = _post_run_parquet(url, token, art, timeout=timeout)
            resp = RunIngestResponse.model_validate(raw)
            if resp.disposition in ("conflict", "rejected"):
                log.warning(
                    "run %s %s by server (not ingested): reason=%s quarantined_as=%s",
                    art.run_id,
                    resp.disposition,
                    resp.reason,
                    resp.quarantined_as,
                )
                _append_forward_conflict(
                    cursor_path.parent / "_forward_conflicts.jsonl",
                    ForwardConflictRecord(
                        ts=datetime.now(UTC),
                        run_id=art.run_id,
                        disposition=resp.disposition,
                        local_hash=art.content_hash,
                        reason=resp.reason,
                        quarantined_as=resp.quarantined_as,
                        server=url,
                    ),
                )
            # Terminal outcome either way (accepted/duplicate/conflict/rejected):
            # the server has made its decision and quarantined what it didn't
            # keep, so there is nothing to retry — advance past it like a success.
            sent_runs.add((art.run_id, art.content_hash))
            # The date folder, not a subfolder an earlier version left the file in.
            root = next(r for r in runs_scan_roots(runs_dir)[::-1] if art.path.is_relative_to(r))
            parts = art.path.relative_to(root).parts
            if len(parts) > 1:
                dates[art.run_id] = parts[0]
            forwarded += 1
    finally:
        if use_cursor and forwarded:
            _save_runs_cursor(cursor_path, sent_runs, dates)
    return {"runs": forwarded} if forwarded else None


def _forward_all_once(  # noqa: PLR0913
    events_dir: Path,
    events_cursor_path: Path,
    channels_dir: Path,
    channels_cursor_path: Path,
    files_dir: Path,
    files_cursor_path: Path,
    runs_dir: Path,
    runs_cursor_path: Path,
    url: str,
    token: str,
    *,
    timeout: float,
    channels: bool = True,
    files: bool = True,
    runs: bool = True,
    max_bytes: int = _DEFAULT_MAX_BYTES,
    use_cursor: bool = True,
    policy: ForwardBatchPolicy | None = None,
    flush_all: bool = False,
    clock: Callable[[], float] = time.time,
    wal_scanner: WalScanner | None = None,
    channel_scanner: ChannelScanner | None = None,
) -> dict:
    """Run one poll pass over the enabled data-artifact stores.

    ALL stores forward by DEFAULT — events, channels, files, and runs — so a
    plain ``testerkit forward`` uploads everything available. The ``channels``/
    ``files``/``runs`` flags exist only to LIMIT a pass (``--no-channels`` etc.);
    events always forward. A store with nothing new no-ops (its
    ``_forward_*_once`` returns ``None``). Any store's failure raises out
    immediately (the caller's retry/backoff handles it); a store that already
    sent this pass has advanced its own cursor before a later store raises, so
    its progress is never lost.

    ``flush_all`` (``--once``) overrides the batching holds; ``wal_scanner`` /
    ``channel_scanner`` carry the per-pass caches across a standing loop.
    """
    result: dict[str, dict] = {}
    marks = events_cursor_path.parent / _WATERMARKS_FILE
    included = {"channels": channels, "files": files}
    _record_left_out(
        marks,
        {"channels": channels_cursor_path, "files": files_cursor_path},
        # --no-cursor says only what it sends.
        {store: sent for store, sent in included.items() if use_cursor or sent},
    )
    check_token = _check_token(marks)  # read before the windows: see _advance_window
    win = {"events": _window(events_dir, marks, "events", use_cursor=use_cursor)}
    win["channels"] = _channels_window(
        channels_dir, marks, channels_cursor_path, use_cursor=use_cursor
    )
    win["runs"] = _runs_window(runs_dir, marks, use_cursor=use_cursor)
    disp = _forward_once(
        events_dir,
        events_cursor_path,
        url,
        token,
        timeout=timeout,
        max_bytes=max_bytes,
        use_cursor=use_cursor,
        policy=policy,
        flush_all=flush_all,
        clock=clock,
        scanner=wal_scanner,
        window=win["events"],
    )
    if use_cursor:
        _advance_window(marks, "events", win["events"], events_dir, check_token)
    if disp is not None:
        result["events"] = disp
    if channels:
        cdisp = _forward_channels_once(
            channels_dir,
            channels_cursor_path,
            url,
            token,
            timeout=timeout,
            use_cursor=use_cursor,
            policy=policy,
            flush_all=flush_all,
            clock=clock,
            scanner=channel_scanner,
            window=win["channels"],
        )
        if use_cursor:
            _advance_window(
                marks, FORWARD_CHANNELS_MARK, win["channels"], channels_dir, check_token
            )
        if cdisp is not None:
            result["channels"] = cdisp
    files_error: OSError | None = None  # raised after the runs, which go all the same
    if files:
        try:
            window = _files_window(files_dir, marks, use_cursor=use_cursor)
            unread: list[str] = []
            fdisp = _forward_files_once(
                files_dir,
                files_cursor_path,
                url,
                token,
                timeout=timeout,
                use_cursor=use_cursor,
                window=window,
                unread=unread,
            )
            # With a file left unread the watermark stays: a later pass looks again.
            if use_cursor and not unread:
                _advance_files_window(marks, window, files_dir, check_token)
            if fdisp is not None:
                result["files"] = fdisp
        except OSError as exc:
            log.warning("files are not uploaded: %s", exc)
            files_error = exc
    if runs:
        rdisp = _forward_runs_once(
            runs_dir,
            runs_cursor_path,
            url,
            token,
            timeout=timeout,
            use_cursor=use_cursor,
            window=win["runs"],
        )
        try:
            check_run_folders(runs_dir, win["runs"].folders)
        except UnreadableRunFolder as exc:  # the watermark stays: a later pass reads it
            raise OSError(
                f"{exc.reason}, so not every run is uploaded; the rest follow once it can be read"
            ) from exc
        if use_cursor:
            _advance_runs_window(marks, win["runs"], runs_dir, check_token)
        if rdisp is not None:
            result["runs"] = rdisp
    if files_error is not None:
        raise files_error
    return result


# --------------------------------------------------------------------------- #
# Live channel (docs/41): best-effort push of an executing run's folded rows  #
# --------------------------------------------------------------------------- #
#
# A separate thread with its OWN EventStore subscription and its OWN
# AccumulatorPool — it shares no cursor, queue or failure mode with the durable
# passes above. A failed push is dropped (the next push carries the current
# state); it never blocks or retries the durable channel.

_LIVE_ATTACH_RETRY_S = 5.0
_LIVE_RETRY_S = 1.0  # first retry gap after a failed / stale push; doubles per failure
_LIVE_RETRY_MAX_S = 30.0
# A route the server refused for its wire version is asked again this seldom: nothing changes
# until one side is upgraded, and what it holds stays queued meanwhile.
_LIVE_WIRE_RETRY_S = 300.0
# The paired server's 422 detail (testerkit_server/live_store.py ``validate_push``, "wire" for the
# push and "doc" for a document in it; saas_app.py's three live routes answer the "wire" form):
# ``unsupported live wire version {sent}``. A server that names the version it takes appends
# ``; this server accepts {accepts}`` (Y218 (139)).
_WIRE_REFUSAL = re.compile(
    r"unsupported live (?:wire|doc) version (?P<sent>\d+)"
    r"(?:; this server accepts (?P<accepts>\d+))?"
)


class _WireGate:
    """One live route's answer to "does the server speak my wire version" (Y218 (133)).

    The server refuses a push whose version it does not take with a 422 whose detail reads
    ``unsupported live wire version N`` (``N`` is the version sent), plus ``; this server
    accepts M`` when the server names the version it takes (Y218 (139)). :meth:`refused`
    recognises it, logs ONE clear error per episode naming both versions when it can, and
    tells the pusher to wait :data:`_LIVE_WIRE_RETRY_S` instead of backing off by seconds;
    the pusher keeps its queued data, and the first push the server accepts
    (:meth:`accepted`) ends the episode.
    """

    def __init__(self, route: str, version: int) -> None:
        self._route = route
        self._version = version
        self._refused = False

    def refused(self, exc: BaseException) -> bool:
        """Whether *exc* is the server refusing this route's wire version.

        Closes an ``HTTPError``: this is the last reader of its response body.
        """
        if not isinstance(exc, urllib.error.HTTPError):
            return False
        try:
            if exc.code != 422:
                return False
            detail = exc.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 - an unreadable body is not a version refusal
            return False
        finally:
            exc.close()
        refusal = _WIRE_REFUSAL.search(detail)
        if refusal is None:
            return False
        if not self._refused:
            self._refused = True
            accepts = refusal.group("accepts")
            if accepts:
                versions = (
                    f"this testerkit speaks wire version {self._version}, "
                    f"the server accepts version {accepts}"
                )
            else:
                versions = (
                    f"the server refused this testerkit's wire version {self._version} "
                    "and did not say which it accepts"
                )
            log.error(
                "live %s: %s. Upgrade whichever side is older. The queued data is kept and "
                "sending resumes once the versions match (asked again every %d s).",
                self._route,
                versions,
                int(_LIVE_WIRE_RETRY_S),
            )
        return True

    def accepted(self) -> None:
        """The server took a push: versions match."""
        if self._refused:
            self._refused = False
            log.warning("live %s: wire versions match again; sending resumed", self._route)


_LIVE_LINGER_SECONDS_ENV = "TESTERKIT_LIVE_LINGER_SECONDS"
_LIVE_MAX_IN_FLIGHT_ENV = "TESTERKIT_LIVE_MAX_IN_FLIGHT"
_LIVE_KEEPALIVE_AFTER_SECONDS_ENV = "TESTERKIT_LIVE_KEEPALIVE_AFTER_SECONDS"
_LIVE_CHUNK_MAX_BYTES_ENV = "TESTERKIT_LIVE_CHUNK_MAX_BYTES"
_LIVE_MAX_WRITES_ENV = "TESTERKIT_LIVE_MAX_WRITES_PER_PUSH"
_LIVE_VECTOR_BUCKET_WIDTH_ENV = "TESTERKIT_LIVE_VECTOR_BUCKET_WIDTH"
_LIVE_CPU_SHARE_ENV = "TESTERKIT_LIVE_CPU_SHARE"
_LIVE_MAX_GATE_SECONDS_ENV = "TESTERKIT_LIVE_MAX_GATE_SECONDS"
_LIVE_MIN_INTERVAL_SECONDS_ENV = "TESTERKIT_LIVE_MIN_INTERVAL_SECONDS"
_DEFAULT_LIVE_CPU_SHARE = 0.05
_DEFAULT_LIVE_MAX_GATE_SECONDS = 5.0
_DEFAULT_LIVE_MIN_INTERVAL_SECONDS = 3.5
_DEFAULT_LIVE_LINGER_SECONDS = 0.0
_DEFAULT_LIVE_MAX_IN_FLIGHT = 1
_DEFAULT_LIVE_KEEPALIVE_AFTER_SECONDS = 45.0
_DEFAULT_LIVE_CHUNK_MAX_BYTES = MAX_BODY_BYTES
_DEFAULT_LIVE_MAX_WRITES = MAX_WRITES_PER_PUSH
_DEFAULT_LIVE_VECTOR_BUCKET_WIDTH = DEFAULT_VECTOR_BUCKET_WIDTH


class LiveSettings(BaseModel):
    """Tunable trade-offs of the runs live pusher. Each has a default, a reason and a
    metric (the per-push DEBUG line and the summary logged at forward exit).

    - ``linger_seconds`` (0): wait up to this long after a run first changes before sending,
      to pack more changes into one push. 0 sends as soon as produced. Trades latency
      for fewer, fuller pushes (the server bills per document written).
    - ``max_in_flight`` (1): pushes per run in flight at once. Diffs are computed against
      the last *acknowledged* state, so only 1 is sound today; larger values are
      accepted and treated as 1 (a warning is logged).
    - ``keepalive_after_seconds`` (45): a header-only push when nothing for a run has been
      acknowledged for this long, so a long quiet step is not shown stalled. Keep it
      well below the server's lease (``TK_LIVE_LEASE_S``, default 90 s): a push
      renews the lease, and a keep-alive later than the lease lapses it.
    - ``chunk_max_bytes`` (4 MiB) / ``max_writes_per_push`` (400, also the server's cap):
      a larger change set goes out as sequential parts no bigger than this.
    - ``vector_bucket_width`` (16): sweep points per live chunk doc. A wider chunk is
      fewer documents written (the server bills per document written) but each change
      rewrites a larger doc; a narrower one is the reverse. The effect shows in the
      per-push ``docs=`` / ``bytes=`` and the summary's ``docs`` / ``bytes``. Set it
      before a run starts: a run's chunk doc ids embed the bucket.
    - ``cpu_share`` (0.05, ``0 < x <= 1``) / ``max_gate_seconds`` (5, ``> 0``): gate = last
      projection's wall time ÷ cpu_share (20 × at 0.05), capped at ``max_gate_seconds``; above
      a 0.25 s projection the cap wins and the pusher's share rises to projection ÷ cap.
      The per-push ``projection_ms=`` / ``gate_ms=`` and the summary's ``gate_capped``
      (pushes whose gate hit the cap) show the effect.
    - ``min_interval_seconds`` (3.5, ``>= 0``): a floor on the wait between two pushes of a run:
      wait = max(min_interval_seconds, min(projection ÷ cpu_share, max_gate_seconds)).
      0 turns the floor off.
      The default is a stop-gap until a live data optimizer ships.
      It bounds the push rate, and so the cloud write cost per watched run,
      independently of how fast the bench folds; it brings back as a tunable setting the
      runs throttle D24 retired. A lone change after a quiet period still goes out at
      once: the wait only constrains the next push after one went out. Pushes per run
      in the summary and the per-push ``gate_ms=`` (the wait actually set) show the effect.
    """

    linger_seconds: float = _DEFAULT_LIVE_LINGER_SECONDS
    max_in_flight: int = _DEFAULT_LIVE_MAX_IN_FLIGHT
    keepalive_after_seconds: float = _DEFAULT_LIVE_KEEPALIVE_AFTER_SECONDS
    chunk_max_bytes: int = _DEFAULT_LIVE_CHUNK_MAX_BYTES
    max_writes_per_push: int = _DEFAULT_LIVE_MAX_WRITES
    vector_bucket_width: int = _DEFAULT_LIVE_VECTOR_BUCKET_WIDTH
    cpu_share: float = Field(default=_DEFAULT_LIVE_CPU_SHARE, gt=0, le=1)
    max_gate_seconds: float = Field(default=_DEFAULT_LIVE_MAX_GATE_SECONDS, gt=0)
    min_interval_seconds: float = Field(default=_DEFAULT_LIVE_MIN_INTERVAL_SECONDS, ge=0)

    @classmethod
    def resolve(
        cls,
        *,
        linger_seconds: float | None = None,
        max_in_flight: int | None = None,
        keepalive_after_seconds: float | None = None,
        chunk_max_bytes: int | None = None,
        max_writes: int | None = None,
        vector_bucket_width: int | None = None,
        cpu_share: float | None = None,
        max_gate_seconds: float | None = None,
        min_interval_seconds: float | None = None,
    ) -> LiveSettings:
        """Each knob: flag → env → default; non-positive or unparseable falls through
        (``linger_seconds`` and ``min_interval_seconds`` accept an explicit 0).
        A ``cpu_share`` above 1 is
        rejected by the model's bound."""
        return cls(
            cpu_share=_resolve_positive(cpu_share, _LIVE_CPU_SHARE_ENV, _DEFAULT_LIVE_CPU_SHARE),
            max_gate_seconds=_resolve_positive(
                max_gate_seconds, _LIVE_MAX_GATE_SECONDS_ENV, _DEFAULT_LIVE_MAX_GATE_SECONDS
            ),
            min_interval_seconds=_resolve_non_negative(
                min_interval_seconds,
                _LIVE_MIN_INTERVAL_SECONDS_ENV,
                _DEFAULT_LIVE_MIN_INTERVAL_SECONDS,
            ),
            linger_seconds=_resolve_non_negative(
                linger_seconds, _LIVE_LINGER_SECONDS_ENV, _DEFAULT_LIVE_LINGER_SECONDS
            ),
            max_in_flight=int(
                _resolve_positive(
                    max_in_flight,
                    _LIVE_MAX_IN_FLIGHT_ENV,
                    _DEFAULT_LIVE_MAX_IN_FLIGHT,
                    cast=int,
                )
            ),
            keepalive_after_seconds=_resolve_positive(
                keepalive_after_seconds,
                _LIVE_KEEPALIVE_AFTER_SECONDS_ENV,
                _DEFAULT_LIVE_KEEPALIVE_AFTER_SECONDS,
            ),
            chunk_max_bytes=int(
                _resolve_positive(
                    chunk_max_bytes,
                    _LIVE_CHUNK_MAX_BYTES_ENV,
                    _DEFAULT_LIVE_CHUNK_MAX_BYTES,
                    cast=int,
                )
            ),
            max_writes_per_push=min(
                int(
                    _resolve_positive(
                        max_writes, _LIVE_MAX_WRITES_ENV, _DEFAULT_LIVE_MAX_WRITES, cast=int
                    )
                ),
                MAX_WRITES_PER_PUSH,
            ),
            vector_bucket_width=int(
                _resolve_positive(
                    vector_bucket_width,
                    _LIVE_VECTOR_BUCKET_WIDTH_ENV,
                    _DEFAULT_LIVE_VECTOR_BUCKET_WIDTH,
                    cast=int,
                )
            ),
        )


class LiveStats(BaseModel):
    """Totals for the summary logged when the pusher stops."""

    pushes: int = 0
    keepalives: int = 0
    failures: int = 0
    docs: int = 0
    bytes: int = 0
    send_s: float = 0.0
    max_send_s: float = 0.0
    changes: int = 0
    gate_capped: int = 0


def _post_live(url: str, token: str, push: LivePush, *, timeout: float) -> LivePushResponse:
    """``POST /ingest/live/runs/{run_id}`` with the station token, like every other
    bench upload. A 409 body (``{finalized: true}``) is a normal response."""
    req = urllib.request.Request(
        url.rstrip("/") + f"/ingest/live/runs/{urllib.parse.quote(push.run_id, safe='')}",
        data=push.model_dump_json().encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — our own server URL
            body = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code != 409:
            raise
        with exc:
            body = exc.read()
    return LivePushResponse.model_validate_json(body)


class _LiveRun:
    """Per-run pusher bookkeeping: what the server holds, when the run first became
    dirty, when the server last acknowledged anything, the retry / CPU gates, and the
    measured projection cost."""

    def __init__(self, vector_bucket_width: int = _DEFAULT_LIVE_VECTOR_BUCKET_WIDTH) -> None:
        self.sync = LiveSyncState()
        self.projection = LiveRunProjection(vector_bucket_width)
        self.pending = False
        self.dirty_since = 0.0  # clock time the run became dirty (for the linger window)
        self.last_ack: float | None = None  # last push the server acknowledged (renews the lease)
        self.retry_at = 0.0  # not before: backoff after a failed / stale push
        self.next_allowed = 0.0  # not before: the CPU self-limit (projection ÷ cpu_share, capped)
        self.fail_streak = 0
        self.projection_s = 0.0


class LivePusher:
    """The live channel's bench side (docs/41 §3): fold events into a pusher-owned
    pool, diff each dirty run to per-doc hashes, push only what changed.

    Event-driven: a dirty run is pushed as soon as possible, never on a clock. Sends
    are sequential, so while one is in flight new events queue up and go out together
    the moment it returns (coalescing). ``linger_seconds`` optionally waits that long after
    a run first changes to pack more in. Any acknowledged push renews the server's
    lease; only when nothing has been acknowledged for ``keepalive_after_seconds`` does a
    header-only keep-alive go out. The only deadlines are that keep-alive, the linger
    window, a retry backoff after failure, and the CPU self-limit (a minimum gap of the
    measured projection cost ÷ ``cpu_share``, capped at ``max_gate_seconds``). ``clock`` /
    ``perf`` / ``wall_ns`` are injectable so tests drive it with a fake clock;
    :meth:`tick` is one pass and returns the next deadline, :meth:`start` runs it on a
    thread that sleeps until an event or that deadline.
    """

    def __init__(
        self,
        post: Callable[[LivePush], LivePushResponse],
        *,
        settings: LiveSettings | None = None,
        clock: Callable[[], float] = time.monotonic,
        perf: Callable[[], float] = time.perf_counter,
        wall_ns: Callable[[], int] = time.time_ns,
    ) -> None:
        self._post = post
        self._settings = settings or LiveSettings()
        if self._settings.max_in_flight > 1:
            log.warning(
                "live: --live-max-in-flight %d treated as 1 (diffs are against acknowledged state)",
                self._settings.max_in_flight,
            )
        self.stats = LiveStats()
        self._wire = _WireGate("runs", LIVE_WIRE_VERSION)
        self._clock = clock
        self._perf = perf
        self._wall_ns = wall_ns
        width = self._settings.vector_bucket_width
        self._pool = AccumulatorPool(lambda: PartitionedAccumulator(width))
        self._events: queue.SimpleQueue[dict[str, Any]] = queue.SimpleQueue()
        self._changes: dict[str, int] = {}  # events folded per run since its last push
        self._runs: dict[str, _LiveRun] = {}
        # Runs owed an immediate final push (RunEnded seen / local materialization done),
        # bypassing linger and gates; ``_closing`` ones are evicted after it.
        self._flush: set[str] = set()
        self._closing: set[str] = set()
        self._stop = threading.Event()
        self._wake = threading.Event()  # set by on_event / stop: new work for the thread
        self._thread: threading.Thread | None = None
        # One in-memory DuckDB connection for every run's projection SQL (saves a connect
        # per push). Opened lazily and closed on the pusher's own thread (``_loop``'s exit),
        # never from ``stop()``; dropped after any error so the next push opens a fresh one.
        self._con: duckdb.DuckDBPyConnection | None = None
        self._unsubscribe: Callable[[], None] | None = None

    # -- event intake ------------------------------------------------------

    def on_event(self, evt: dict[str, Any]) -> None:
        """EventStore subscription callback. Only enqueues: the pusher thread is the
        pool's sole reader and writer, so the fold never races the projection."""
        self._events.put(evt)
        self._wake.set()

    def attach(self, event_store: EventStore) -> None:
        """Subscribe with the runs service's catch-up replay, so a pusher restart
        rebuilds the state of every open run."""
        self._unsubscribe = event_store.on_event(self.on_event, replay="unmaterialized_runs")

    def _drain_events(self) -> None:
        while True:
            try:
                evt = self._events.get_nowait()
            except queue.Empty:
                return
            try:
                rid = str(evt.get("run_id") or "")
                if evt.get("event_type") == "run.materialized":
                    if rid:  # one last push with the ended state, then pushing stops
                        self._closing.add(rid)
                else:
                    self._pool.dispatch(evt)
                    if rid:
                        self._changes[rid] = self._changes.get(rid, 0) + 1
                    if rid and evt.get("event_type") == "run.ended":
                        self._flush.add(rid)
            except Exception as exc:  # noqa: BLE001 — a bad event must not kill the pusher
                log.debug("live: event dispatch failed: %s", exc)

    # -- one pass ----------------------------------------------------------

    def tick(self) -> float | None:
        """Fold pending events, push every run that is due, and return the absolute
        ``clock`` time of the next deadline (None when nothing is waiting on a clock)."""
        self._drain_events()
        dirty, evicted = self._pool.take_dirty()
        for rid in evicted:
            self._runs.pop(rid, None)
            self._changes.pop(rid, None)
        now = self._clock()
        for rid in dirty:
            run = self._runs.setdefault(rid, _LiveRun(self._settings.vector_bucket_width))
            if not run.pending:
                run.pending = True
                run.dirty_since = now
        for rid in self._flush | self._closing:
            if (run := self._runs.get(rid)) is not None:
                self._push_run(rid, run, keepalive=False)  # final state, ignoring linger/gates
            if rid in self._closing:
                self._pool.evict(rid)
                self._runs.pop(rid, None)
                self._changes.pop(rid, None)
        self._flush.clear()
        self._closing.clear()
        for rid, run in list(self._runs.items()):
            now = self._clock()
            gate = max(run.retry_at, run.next_allowed)
            if now < gate:
                continue
            linger_seconds = self._settings.linger_seconds
            if run.pending and now - run.dirty_since >= linger_seconds:
                self._push_run(rid, run, keepalive=False)
            elif self._keepalive_due(run, now):
                self._push_run(rid, run, keepalive=True)
        return self._next_deadline()

    def _keepalive_due(self, run: _LiveRun, now: float) -> bool:
        return (
            run.last_ack is not None
            and now - run.last_ack >= self._settings.keepalive_after_seconds
        )

    def _next_deadline(self) -> float | None:
        linger_seconds = self._settings.linger_seconds
        deadlines: list[float] = []
        for run in self._runs.values():
            gate = max(run.retry_at, run.next_allowed)
            if run.pending:
                deadlines.append(max(gate, run.dirty_since + linger_seconds))
            if run.last_ack is not None:
                deadlines.append(max(gate, run.last_ack + self._settings.keepalive_after_seconds))
        return min(deadlines) if deadlines else None

    def _fail(self, run: _LiveRun, now: float, *, wire_refused: bool = False) -> None:
        run.fail_streak += 1
        run.retry_at = now + (
            _LIVE_WIRE_RETRY_S
            if wire_refused
            else min(_LIVE_RETRY_S * 2 ** (run.fail_streak - 1), _LIVE_RETRY_MAX_S)
        )
        run.pending = True
        run.dirty_since = now

    def _push_run(self, run_id: str, run: _LiveRun, *, keepalive: bool) -> None:
        acc = self._pool.get(run_id)
        if acc is None:
            self._runs.pop(run_id, None)
            return
        start = self._clock()
        t0 = self._perf()
        try:
            # projects only what changed since the last push
            run.projection.refresh(acc, con=self._connection())
        except Exception:
            self._drop_connection()
            raise
        if run.projection.header is None:  # no RunStarted yet
            run.pending = False
            return
        pushes = run.sync.build_pushes_from(
            run_id,
            run.projection.header,
            run.projection.docs,
            run.projection.hashes,
            now=start,
            now_ns=self._wall_ns(),
            force_header=keepalive,
            max_writes=self._settings.max_writes_per_push,
            max_body_bytes=self._settings.chunk_max_bytes,
        )
        if run.last_ack is not None:  # the first pass is a one-off catch-up, not steady state
            run.projection_s = self._perf() - t0
        uncapped_gate_seconds = run.projection_s / self._settings.cpu_share
        gate_seconds = max(
            self._settings.min_interval_seconds,
            min(uncapped_gate_seconds, self._settings.max_gate_seconds),
        )
        if uncapped_gate_seconds > self._settings.max_gate_seconds:
            self.stats.gate_capped += 1
        run.next_allowed = start + gate_seconds
        run.pending = False
        changes = self._changes.pop(run_id, 0)
        if not pushes:
            return
        for push in pushes:
            body_bytes = len(push.model_dump_json())
            sent_at = self._perf()
            try:
                resp = self._post(push)
            except Exception as exc:  # noqa: BLE001 — drop: the next push carries current state
                refused = self._wire.refused(exc)
                if not refused:
                    log.debug("live: push for %s dropped: %s", run_id, exc)
                self.stats.failures += 1
                self._changes[run_id] = self._changes.get(run_id, 0) + changes
                self._fail(run, self._clock(), wire_refused=refused)
                return
            self._wire.accepted()
            send_s = self._perf() - sent_at
            docs = len(push.upserts) + len(push.deletes) + (push.header is not None)
            log.debug(
                "live push run_id=%s docs=%d bytes=%d send_ms=%.1f coalesced_changes=%d "
                "projection_ms=%.1f gate_ms=%.1f%s",
                run_id,
                docs,
                body_bytes,
                send_s * 1000,
                changes,
                run.projection_s * 1000,
                gate_seconds * 1000,
                " keepalive" if keepalive else "",
            )
            self.stats.pushes += 1
            self.stats.keepalives += keepalive and not (push.upserts or push.deletes)
            self.stats.docs += docs
            self.stats.bytes += body_bytes
            self.stats.send_s += send_s
            self.stats.max_send_s = max(self.stats.max_send_s, send_s)
            self.stats.changes += changes
            changes = 0
            if resp.finalized:
                self._pool.evict(run_id)  # the server committed this run: stop pushing
                self._runs.pop(run_id, None)
                self._changes.pop(run_id, None)
                return
            # ``resp.watched`` is parsed for compatibility but no longer changes behaviour.
            if resp.stale:
                self._fail(run, self._clock())  # nothing was applied
                return
            ack = self._clock()
            run.sync.commit(push, now=start)
            run.last_ack = ack  # any acknowledged push renews the lease
            run.fail_streak = 0
            if resp.resync:  # after the commit, which clears the manifest debt
                run.sync.request_resync()

    def _connection(self) -> duckdb.DuckDBPyConnection:
        if self._con is None:
            self._con = duckdb.connect(":memory:")
        return self._con

    def _drop_connection(self) -> None:
        con, self._con = self._con, None
        if con is not None:
            try:
                con.close()
            except duckdb.Error as exc:
                log.debug("live: closing the projection connection failed: %s", exc)

    # -- thread ------------------------------------------------------------

    def _loop(self, event_store_factory: Callable[[], EventStore] | None) -> None:
        try:
            while event_store_factory is not None and not self._stop.is_set():
                try:
                    self.attach(event_store_factory())
                    break
                except Exception as exc:  # noqa: BLE001 — live is optional; retry, never fail forward
                    log.warning("live: cannot attach to the event store (will retry): %s", exc)
                    self._stop.wait(_LIVE_ATTACH_RETRY_S)
            while not self._stop.is_set():
                self._wake.clear()  # before the pass: an event arriving mid-pass re-wakes us
                deadline = None
                try:
                    deadline = self.tick()
                except Exception as exc:  # noqa: BLE001
                    log.warning("live: pass failed: %s", exc)
                # Sleep until a new event or the next deadline (keep-alive / linger / retry);
                # with nothing pending this blocks with no timeout — nothing runs on a clock.
                self._wake.wait(None if deadline is None else max(0.0, deadline - self._clock()))
        finally:
            self._drop_connection()  # on this thread, the only one that ever used it

    def start(self, event_store_factory: Callable[[], EventStore] | None = None) -> None:
        """Run on a daemon thread; ``event_store_factory`` builds the EventStore to
        subscribe to (omit to feed :meth:`on_event` directly)."""
        self._thread = threading.Thread(
            target=self._loop, args=(event_store_factory,), name="testerkit-live-push", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        st = self.stats
        log.info(
            "live summary: vector_bucket_width=%d pushes=%d keepalives=%d failures=%d "
            "docs=%d bytes=%d send_ms_total=%.0f send_ms_max=%.0f coalesced_changes=%d "
            "gate_capped=%d",
            self._settings.vector_bucket_width,
            st.pushes,
            st.keepalives,
            st.failures,
            st.docs,
            st.bytes,
            st.send_s * 1000,
            st.max_send_s * 1000,
            st.changes,
            st.gate_capped,
        )
        if self._unsubscribe is not None:
            self._unsubscribe()
        if self._thread is not None:
            self._thread.join(timeout=2.0)


# --------------------------------------------------------------------------- #
# Live files: tell the server about files the moment the bench produces them  #
# --------------------------------------------------------------------------- #
#
# Its own thread, queue and failure mode — it shares nothing with the durable file upload
# above, which is the only path that carries a file at rest. No new events and no new
# data: it listens to the three signals the bench already emits and forwards them.
#
# * discrete files: each committed row the files catalog daemon fans out (one per
#   ``FileStore.write``) -> an ``on_bench`` entry built from the row;
# * streaming files: ``FileStarted`` / ``FileEnded`` events (lifecycle) plus the daemon's
#   ephemeral frames (``byte_offset`` / ``length`` / ``payload``) -> ``streaming`` entry,
#   append-only tail chunks, a gap wherever frames skip a range, ``ended`` entry.
#
# Each arrival wakes the thread; a send takes everything accumulated, and while it is in
# flight new arrivals queue and go out together the moment it returns.

_FILES_KNOWN_URIS_MAX = 10_000
_DEFAULT_LIVE_FILES_ENDED_GRACE_SECONDS = 2.0
_DEFAULT_LIVE_FILES_MAX_BUFFER_BYTES = 32 * 1024 * 1024
_LIVE_FILES_ENDED_GRACE_SECONDS_ENV = "TESTERKIT_LIVE_FILES_ENDED_GRACE_SECONDS"
_LIVE_FILES_MAX_BUFFER_BYTES_ENV = "TESTERKIT_LIVE_FILES_MAX_BUFFER_BYTES"

_LIVE_FILES_LINGER_SECONDS_ENV = "TESTERKIT_LIVE_FILES_LINGER_SECONDS"
_LIVE_FILES_MAX_IN_FLIGHT_ENV = "TESTERKIT_LIVE_FILES_MAX_IN_FLIGHT"
_LIVE_FILES_CHUNK_MAX_BYTES_ENV = "TESTERKIT_LIVE_FILES_CHUNK_MAX_BYTES"
_LIVE_FILES_MAX_WRITES_ENV = "TESTERKIT_LIVE_FILES_MAX_WRITES"
_DEFAULT_LIVE_FILES_LINGER_SECONDS = 0.0
_DEFAULT_LIVE_FILES_MAX_IN_FLIGHT = 1


class LiveFilesSettings(BaseModel):
    """Tunable trade-offs of the live files pusher (docs/48 D26: per store). Each has a
    default, a reason and a metric (the per-send DEBUG line and the summary at exit).

    - ``linger_seconds`` (0): wait this long after the first unsent item before sending, to
      pack more per request. 0 sends as soon as produced.
    - ``max_in_flight`` (1): requests in flight at once. Chunks of a file must arrive in
      order, so only 1 is sound; larger values are treated as 1 (a warning is logged).
    - ``chunk_max_bytes`` (512 KiB, also the ceiling): the largest decoded ``data`` of one
      chunk; the server's per-document limit leaves no room above it.
    - ``max_writes_per_push`` (400, also the ceiling): documents per request (each file
      entry and each chunk is one); a larger backlog goes out as sequential requests.
    - ``ended_grace_seconds`` (2): how long a ``file.ended`` waits for frames still in flight
      (they travel on a separate stream) before the missing bytes are sent as a gap.
      Trades ``ended`` latency against spurious gaps; shows as ``gaps`` in the metrics.
    - ``max_buffer_bytes`` (32 MiB): chunk data held while sends are failing or slow; past
      it new chunks become gaps (the upload still carries the file). Trades memory against
      live completeness; shows as ``overflowed`` in the metrics.
    """

    linger_seconds: float = _DEFAULT_LIVE_FILES_LINGER_SECONDS
    max_in_flight: int = _DEFAULT_LIVE_FILES_MAX_IN_FLIGHT
    chunk_max_bytes: int = MAX_CHUNK_BYTES
    max_writes_per_push: int = MAX_DOCS_PER_PUSH
    ended_grace_seconds: float = _DEFAULT_LIVE_FILES_ENDED_GRACE_SECONDS
    max_buffer_bytes: int = _DEFAULT_LIVE_FILES_MAX_BUFFER_BYTES

    @classmethod
    def resolve(
        cls,
        *,
        linger_seconds: float | None = None,
        max_in_flight: int | None = None,
        chunk_max_bytes: int | None = None,
        max_writes: int | None = None,
        ended_grace_seconds: float | None = None,
        max_buffer_bytes: int | None = None,
    ) -> LiveFilesSettings:
        """Each knob: flag -> env -> default; non-positive or unparseable falls through.
        The two sizes are clamped to the server's caps."""
        return cls(
            linger_seconds=_resolve_non_negative(
                linger_seconds, _LIVE_FILES_LINGER_SECONDS_ENV, _DEFAULT_LIVE_FILES_LINGER_SECONDS
            ),
            max_in_flight=int(
                _resolve_positive(
                    max_in_flight,
                    _LIVE_FILES_MAX_IN_FLIGHT_ENV,
                    _DEFAULT_LIVE_FILES_MAX_IN_FLIGHT,
                    cast=int,
                )
            ),
            chunk_max_bytes=min(
                int(
                    _resolve_positive(
                        chunk_max_bytes,
                        _LIVE_FILES_CHUNK_MAX_BYTES_ENV,
                        MAX_CHUNK_BYTES,
                        cast=int,
                    )
                ),
                MAX_CHUNK_BYTES,
            ),
            max_writes_per_push=min(
                int(
                    _resolve_positive(
                        max_writes, _LIVE_FILES_MAX_WRITES_ENV, MAX_DOCS_PER_PUSH, cast=int
                    )
                ),
                MAX_DOCS_PER_PUSH,
            ),
            ended_grace_seconds=_resolve_positive(
                ended_grace_seconds,
                _LIVE_FILES_ENDED_GRACE_SECONDS_ENV,
                _DEFAULT_LIVE_FILES_ENDED_GRACE_SECONDS,
            ),
            max_buffer_bytes=int(
                _resolve_positive(
                    max_buffer_bytes,
                    _LIVE_FILES_MAX_BUFFER_BYTES_ENV,
                    _DEFAULT_LIVE_FILES_MAX_BUFFER_BYTES,
                    cast=int,
                )
            ),
        )


def _post_live_files(
    url: str, token: str, push: LiveFilesPush, *, timeout: float
) -> LiveFilesResponse:
    """``POST /ingest/live/files`` with the station token, like every other bench upload."""
    req = urllib.request.Request(
        url.rstrip("/") + LIVE_FILES_PATH,
        data=push.body(),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — our own server URL
        return LiveFilesResponse.model_validate_json(resp.read())


class FilesLiveStats(BaseModel):
    """Totals for the summary logged when the files pusher stops."""

    pushes: int = 0
    failures: int = 0
    entries: int = 0
    chunks: int = 0
    gaps: int = 0
    overflowed: int = 0
    written: int = 0
    skipped: int = 0
    bytes: int = 0
    send_s: float = 0.0
    max_send_s: float = 0.0


@dataclass
class _OpenStream:
    """What the pusher knows of one streaming file (keyed by its uri) between its first
    frame and its end."""

    uri: str
    created_at: datetime
    file_id: str | None = None
    session_id: str | None = None
    run_id: str | None = None
    name: str | None = None
    format: str | None = None
    expected: int = 0
    """Next byte offset the server is owed (everything below it was sent or gapped)."""
    ended: dict[str, Any] | None = None
    """The ``FileEnded`` event, held while frames are still arriving."""
    ended_deadline: float = 0.0
    row: dict[str, Any] | None = None
    """The stream's committed catalog row, sent after its ``ended`` entry."""
    opened: bool = False
    """False until ``file.started`` (or ``file.ended``) supplies the session: until then the
    stream's frames are held, not sent."""
    held: list[dict[str, Any]] = field(default_factory=list)
    """Frames received before the session was known, in arrival order."""


def _event_time(evt: dict[str, Any]) -> datetime:
    """The event's ``occurred_at`` as an aware UTC datetime (now when absent/unparseable)."""
    raw = evt.get("occurred_at")
    parsed = raw if isinstance(raw, datetime) else None
    if isinstance(raw, str):
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError:
            parsed = None
    if parsed is None:
        return datetime.now(UTC)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class FilesLivePusher:
    """The live files channel's bench side (docs/48 D24): forward what the bench already
    announces about its files, the moment it is produced.

    Intake (any thread): :meth:`on_event` (``file.started`` / ``file.ended``),
    :meth:`on_frame` (a files-daemon stream frame) and :meth:`on_catalog_row` (a committed
    catalog row). The pusher thread folds them into a :class:`FilesOutbox` and sends.

    * A streaming file is keyed by its uri, which rides every frame: its first frame opens
      it. ``FileStarted`` (``file_id``, ``name``, ``format``) is attached to the stream whose
      frames carry that ``file_id``; ``FileEnded`` supplies the final size.
    * A catalog row for a streamed file is sent as its ``ended`` entry's columns; any other
      row is a discrete ``on_bench`` entry.
    * Frames carry ``byte_offset``; when one skips past the next expected offset (the
      service's drop-oldest ring overflowed) the skipped range is sent as a gap.
    * A discrete notice whose uri is already in the durable files cursor is dropped before
      sending.
    * A failed send keeps everything and retries after a backoff; a 404 (the server has no
      live route) drops it all, since the durable upload delivers the files regardless.

    ``clock`` / ``perf`` are injectable for tests; :meth:`tick` is one pass and returns
    the next deadline.
    """

    def __init__(
        self,
        post: Callable[[LiveFilesPush], LiveFilesResponse],
        files_dir: Path,
        *,
        durable_sent: Callable[[], set[str]],
        settings: LiveFilesSettings | None = None,
        clock: Callable[[], float] = time.monotonic,
        perf: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._post = post
        self._files_dir = files_dir
        self._durable_sent = durable_sent
        self._settings = settings or LiveFilesSettings()
        if self._settings.max_in_flight > 1:
            log.warning(
                "live files: --live-files-max-in-flight %d treated as 1 "
                "(chunks of a file must arrive in order)",
                self._settings.max_in_flight,
            )
        self.stats = FilesLiveStats()
        self._clock = clock
        self._perf = perf
        self._inbox: queue.SimpleQueue[tuple[str, dict[str, Any]]] = queue.SimpleQueue()
        self._outbox = FilesOutbox(
            chunk_max_bytes=self._settings.chunk_max_bytes,
            max_buffer_bytes=self._settings.max_buffer_bytes,
        )
        self._streams: dict[str, _OpenStream] = {}  # uri -> open stream
        self._uri_by_file_id: dict[str, str] = {}  # FileStarted/FileEnded file_id -> uri
        self._started: dict[str, dict[str, Any]] = {}  # FileStarted seen before its frames
        self._closed: dict[str, bool] = {}  # uri -> was a stream; ended or sent discrete (ordered)
        self._overflow_logged = 0
        self._held_bytes = 0  # frame data held for streams still waiting on their session
        self._held_overflowed = 0
        self._held_overflow_logged = 0
        self._pending_since: float | None = None
        self._retry_at = 0.0
        self._fail_streak = 0
        self._wire = _WireGate("files", LIVE_FILES_WIRE_VERSION)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._unsubs: list[Callable[[], None]] = []

    # -- intake (any thread; only enqueues) -----------------------------------

    def on_event(self, evt: dict[str, Any]) -> None:
        if evt.get("event_type") in ("file.started", "file.ended"):
            self._inbox.put(("event", evt))
            self._wake.set()

    def on_frame(self, frame: dict[str, Any]) -> None:
        self._inbox.put(("frame", frame))
        self._wake.set()

    def on_catalog_row(self, row: dict[str, Any]) -> None:
        self._inbox.put(("row", row))
        self._wake.set()

    def attach(self, event_store: EventStore) -> None:
        """Subscribe to future file lifecycle events (a stream opened before the forwarder
        started is shown from its first frame seen; the durable upload carries its file)."""
        self._unsubs.append(event_store.on_event(self.on_event, replay="none"))

    def attach_files(self) -> None:
        """Subscribe to the files service's committed catalog rows and stream frames. Holds
        the service for as long as the pusher runs, so the writers publish to it."""
        self._unsubs.append(subscribe_catalog(self._files_dir, self.on_catalog_row))
        self._unsubs.append(subscribe_frames(self._files_dir, self.on_frame))

    # -- folding (pusher thread only) -----------------------------------------

    def _close_uri(self, uri: str, *, stream: bool) -> None:
        self._closed[uri] = stream
        while len(self._closed) > _FILES_KNOWN_URIS_MAX:
            del self._closed[next(iter(self._closed))]

    def _fold(self, kind: str, payload: dict[str, Any]) -> None:
        if kind == "frame":
            self._on_frame(payload)
        elif kind == "row":
            self._on_row(payload)
        elif payload.get("event_type") == "file.started":
            self._on_started(payload)
        else:
            self._on_ended(payload)

    def _stream_doc(self, stream: _OpenStream, state: Literal["streaming", "ended"]) -> None:
        try:
            doc = stream_doc(
                state=state,
                uri=stream.uri,
                created_at=stream.created_at,
                name=stream.name,
                format=stream.format,
                session_id=stream.session_id or "",
                run_id=stream.run_id,
                size_bytes=stream.expected if state == "ended" else None,
            )
        except ValueError as exc:  # a record without a session is a bug: skip, never send null
            log.warning("live files: stream %s skipped: %s", stream.uri, exc)
            return
        self._outbox.add_doc(doc)

    def _attach_started(self, stream: _OpenStream, evt: dict[str, Any]) -> None:
        """Take FileStarted's name/format (and the run/session it carries) for a stream."""
        stream.session_id = str(evt["session_id"]) if evt.get("session_id") else None
        stream.run_id = str(evt["run_id"]) if evt.get("run_id") else None
        stream.name = evt.get("name") or None
        stream.format = evt.get("format") or None
        stream.created_at = _event_time(evt)

    def _open(self, uri: str, file_id: str | None) -> _OpenStream:
        stream = _OpenStream(uri=uri, created_at=datetime.now(UTC), file_id=file_id)
        self._streams[uri] = stream
        if file_id:
            self._uri_by_file_id[file_id] = uri
            started = self._started.pop(file_id, None)
            if started is not None:
                self._attach_started(stream, started)
        if stream.session_id:
            self._release(stream)
        return stream

    def _release(self, stream: _OpenStream) -> None:
        """The session is known: announce the stream, then replay the frames held for it."""
        stream.opened = True
        self._stream_doc(stream, "streaming")
        held, stream.held = stream.held, []
        for frame in held:
            self._held_bytes -= len(frame.get("payload") or b"")
            self._apply_frame(stream, frame)

    def _on_started(self, evt: dict[str, Any]) -> None:
        file_id = str(evt.get("file_id") or "")
        if not file_id:
            return
        uri = self._uri_by_file_id.get(file_id)
        stream = self._streams.get(uri) if uri else None
        if stream is None:
            # The frames and the event travel on separate streams; the frames (which carry
            # the uri) may not have arrived yet. Keep it for the first one.
            self._started[file_id] = evt
            while len(self._started) > _FILES_KNOWN_URIS_MAX:
                del self._started[next(iter(self._started))]
            return
        self._attach_started(stream, evt)
        if stream.opened:
            self._stream_doc(stream, "streaming")
        elif stream.session_id:
            self._release(stream)

    def _on_frame(self, frame: dict[str, Any]) -> None:
        uri = str(frame.get("uri") or "")
        if not uri or uri in self._closed:
            return
        stream = self._streams.get(uri) or self._open(uri, str(frame.get("file_id") or "") or None)
        self._apply_frame(stream, frame)

    def _apply_frame(self, stream: _OpenStream, frame: dict[str, Any]) -> None:
        if not stream.opened:
            size = len(frame.get("payload") or b"")
            if self._held_bytes + size > self._settings.max_buffer_bytes:
                self._held_overflowed += 1  # dropped: the next frame's offset reports the gap
            else:
                self._held_bytes += size
                stream.held.append(frame)
            return
        offset = int(frame["byte_offset"])
        end = offset + int(frame["length"])
        payload: bytes | None = frame.get("payload")
        if end <= stream.expected:
            return  # already covered
        if offset > stream.expected:
            # The daemon's ring dropped frames: say which bytes the cloud will not see live.
            self._outbox.add_gap(stream.uri, stream.expected, offset)
        elif offset < stream.expected and payload is not None:
            payload = payload[stream.expected - offset :]
        lo = max(offset, stream.expected)
        self._outbox.add_chunk(stream.uri, lo, end, payload)
        stream.expected = end
        if stream.ended is not None and self._caught_up(stream):
            self._finish(stream)

    @staticmethod
    def _caught_up(stream: _OpenStream) -> bool:
        size = (stream.ended or {}).get("size_bytes")
        return size is None or stream.expected >= int(size)

    def _on_ended(self, evt: dict[str, Any]) -> None:
        file_id = str(evt.get("file_id") or "")
        uri = evt.get("uri") or self._uri_by_file_id.get(file_id)
        if not uri or uri in self._closed:
            return
        stream = self._streams.get(uri) or self._open(uri, file_id or None)
        if not stream.session_id and evt.get("session_id"):
            stream.session_id = str(evt["session_id"])
            stream.run_id = str(evt["run_id"]) if evt.get("run_id") else stream.run_id
            self._release(stream)
        stream.ended = evt
        if self._caught_up(stream):
            self._finish(stream)
        else:  # frames still in flight on their own stream
            stream.ended_deadline = self._clock() + self._settings.ended_grace_seconds

    def _finish(self, stream: _OpenStream) -> None:
        del self._streams[stream.uri]
        self._close_uri(stream.uri, stream=True)
        if not stream.opened:  # no session ever arrived: a bug upstream, never sent as null
            self._held_bytes -= sum(len(f.get("payload") or b"") for f in stream.held)
            log.warning("live files: stream %s skipped: no session_id seen", stream.uri)
            return
        size = (stream.ended or {}).get("size_bytes")
        size = stream.expected if size is None else int(size)
        if size > stream.expected:
            self._outbox.add_gap(stream.uri, stream.expected, size)
            stream.expected = size
        self._stream_doc(stream, "ended")
        if stream.row is not None:
            self._emit(ended_doc, stream.row)

    def _on_row(self, row: dict[str, Any]) -> None:
        uri = row.get("uri")
        stream = self._streams.get(uri) if isinstance(uri, str) else None
        if stream is not None:
            stream.row = row  # a stream's own row: sent with its ended entry
        elif isinstance(uri, str) and self._closed.get(uri):
            self._emit(ended_doc, row)
        elif row.get("session_id") is None and str(uri).startswith(f"file://{CONTENT_FOLDER}/"):
            return  # no session's bench has it: the upload carries it
        else:
            if isinstance(uri, str):
                self._close_uri(uri, stream=False)  # late frames of a complete file are ignored
            self._emit(discrete_doc, row)

    def _emit(self, build: Callable[[dict[str, Any]], LiveFileDoc], row: dict[str, Any]) -> None:
        try:
            self._outbox.add_doc(build(row))
        except (ValueError, KeyError, ValidationError) as exc:
            log.warning("live files: catalog row skipped: %s", exc)

    def _drain(self) -> None:
        while True:
            try:
                kind, payload = self._inbox.get_nowait()
            except queue.Empty:
                return
            try:
                self._fold(kind, payload)
            except Exception as exc:  # noqa: BLE001 — a bad item must not kill the pusher
                log.debug("live files: %s skipped: %s", kind, exc)

    # -- one pass --------------------------------------------------------------

    def _send_deadline(self) -> float:
        linger_seconds = self._settings.linger_seconds
        return max(self._retry_at, (self._pending_since or 0.0) + linger_seconds)

    def tick(self) -> float | None:
        """Fold arrivals, send what is due, and return the absolute ``clock`` time of the
        next deadline (None when nothing waits on a clock)."""
        self._drain()
        if self._outbox.overflowed > self._overflow_logged:
            log.warning(
                "live files: %d chunk(s) turned into gaps (buffer over "
                "--live-files-max-buffer-bytes); the upload still carries the file",
                self._outbox.overflowed - self._overflow_logged,
            )
            self._overflow_logged = self._outbox.overflowed
        if self._held_overflowed > self._held_overflow_logged:
            log.warning(
                "live files: %d frame(s) dropped while waiting for file.started (buffer over "
                "--live-files-max-buffer-bytes); the upload still carries the file",
                self._held_overflowed - self._held_overflow_logged,
            )
            self._held_overflow_logged = self._held_overflowed
        now = self._clock()
        for stream in list(self._streams.values()):
            if stream.ended is not None and now >= stream.ended_deadline:
                self._finish(stream)  # missing bytes become a gap
        if len(self._outbox) and self._pending_since is None:
            self._pending_since = now
        if len(self._outbox) and now >= self._send_deadline():
            self._send()
        deadlines = [s.ended_deadline for s in self._streams.values() if s.ended is not None]
        if len(self._outbox):
            deadlines.append(self._send_deadline())
        return min(deadlines) if deadlines else None

    def _send(self) -> None:
        self._outbox.discard_discrete(self._durable_sent())  # already at rest on the server
        for push, count in self._outbox.pushes(
            max_docs=self._settings.max_writes_per_push, max_body_bytes=LIVE_FILES_MAX_BODY_BYTES
        ):
            body_bytes = len(push.body())
            started = self._perf()
            try:
                resp = self._post(push)
            except urllib.error.HTTPError as exc:
                if exc.code == 404:  # TK_LIVE is off server-side: nothing to tell
                    exc.close()
                    log.warning("live files: server has no live route (404); updates dropped")
                    self._outbox.clear()
                    self._pending_since = None
                    self.stats.failures += 1
                    return
                self._fail(exc)
                return
            except Exception as exc:  # noqa: BLE001 — live is optional; never fail forward
                self._fail(exc)
                return
            self._wire.accepted()
            send_s = self._perf() - started
            log.debug(
                "live files push entries=%d chunks=%d gaps=%d bytes=%d send_ms=%.1f "
                "written=%d chunks_stored=%d skipped=%d",
                len(push.files),
                len(push.chunks),
                len(push.gaps),
                body_bytes,
                send_s * 1000,
                resp.written,
                resp.chunks,
                resp.skipped,
            )
            stats = self.stats
            stats.pushes += 1
            stats.entries += len(push.files)
            stats.chunks += len(push.chunks)
            stats.gaps += len(push.gaps)
            stats.written += resp.written
            stats.skipped += resp.skipped
            stats.bytes += body_bytes
            stats.send_s += send_s
            stats.max_send_s = max(stats.max_send_s, send_s)
            self._outbox.consume(count)
        self._fail_streak = 0
        self._pending_since = None

    def _fail(self, exc: Exception) -> None:
        self.stats.failures += 1
        if self._wire.refused(exc):
            self._retry_at = self._clock() + _LIVE_WIRE_RETRY_S
            return
        log.debug("live files: push deferred: %s", exc)
        self._fail_streak += 1
        self._retry_at = self._clock() + min(
            _LIVE_RETRY_S * 2 ** (self._fail_streak - 1), _LIVE_RETRY_MAX_S
        )

    def _loop(self, event_store_factory: Callable[[], EventStore] | None) -> None:
        events_attached = files_attached = event_store_factory is None
        while not (events_attached and files_attached) and not self._stop.is_set():
            try:
                if not events_attached and event_store_factory is not None:
                    self.attach(event_store_factory())
                    events_attached = True
                if not files_attached:
                    self.attach_files()
                    files_attached = True
            except Exception as exc:  # noqa: BLE001 — live is optional; retry, never fail forward
                log.warning("live files: cannot attach (will retry): %s", exc)
                self._stop.wait(_LIVE_ATTACH_RETRY_S)
        while not self._stop.is_set():
            self._wake.clear()  # before the pass: an arrival mid-pass re-wakes us
            deadline = None
            try:
                deadline = self.tick()
            except Exception as exc:  # noqa: BLE001
                log.warning("live files: pass failed: %s", exc)
            # Sleep until a new arrival or the next deadline (linger / retry / grace);
            # with nothing pending this blocks with no timeout — nothing runs on a clock.
            self._wake.wait(None if deadline is None else max(0.0, deadline - self._clock()))

    def start(self, event_store_factory: Callable[[], EventStore] | None = None) -> None:
        """Run on a daemon thread; ``event_store_factory`` builds the EventStore (and the
        files-daemon subscriptions follow). Omit it to feed the ``on_*`` methods directly."""
        self._thread = threading.Thread(
            target=self._loop,
            args=(event_store_factory,),
            name="testerkit-live-files",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        st = self.stats
        log.info(
            "live files summary: pushes=%d failures=%d entries=%d chunks=%d gaps=%d "
            "overflowed=%d written=%d skipped=%d bytes=%d "
            "send_ms_total=%.0f send_ms_max=%.0f",
            st.pushes,
            st.failures,
            st.entries,
            st.chunks,
            st.gaps,
            self._outbox.overflowed,
            st.written,
            st.skipped,
            st.bytes,
            st.send_s * 1000,
            st.max_send_s * 1000,
        )
        for unsub in self._unsubs:
            unsub()
        if self._thread is not None:
            self._thread.join(timeout=2.0)


# --------------------------------------------------------------------------- #
# Live events: tell the server about each event the moment the bench produces it #
# --------------------------------------------------------------------------- #
#
# Its own thread, queue and failure mode — it shares nothing with the durable events
# forward above, which is the only path that carries an event's payload. No new events
# and no new data: it subscribes to ``EventStore.on_event`` (live from now, no replay)
# and forwards each eligible event's local envelope.

_LIVE_EVENTS_LINGER_SECONDS_ENV = "TESTERKIT_LIVE_EVENTS_LINGER_SECONDS"
_LIVE_EVENTS_MAX_IN_FLIGHT_ENV = "TESTERKIT_LIVE_EVENTS_MAX_IN_FLIGHT"
_LIVE_EVENTS_MAX_WRITES_ENV = "TESTERKIT_LIVE_EVENTS_MAX_WRITES"
_LIVE_EVENTS_MAX_BODY_BYTES_ENV = "TESTERKIT_LIVE_EVENTS_MAX_BODY_BYTES"
_LIVE_EVENTS_MAX_BUFFER_ENV = "TESTERKIT_LIVE_EVENTS_MAX_BUFFER"
_DEFAULT_LIVE_EVENTS_LINGER_SECONDS = 0.0
_DEFAULT_LIVE_EVENTS_MAX_IN_FLIGHT = 1


class LiveEventsSettings(BaseModel):
    """Tunable trade-offs of the live events pusher (docs/48 D26: per store). Each has a
    default, a reason and a metric (the per-send DEBUG line and the summary at exit).

    - ``linger_seconds`` (0): wait this long after the first unsent event before sending, to
      pack more per request. 0 sends as soon as produced. Trades latency for fewer
      requests; the server bills per document written.
    - ``max_in_flight`` (1): requests in flight at once. Requests go out in order, so only
      1 is supported; larger values are treated as 1 (a warning is logged).
    - ``max_writes_per_push`` (400, also the ceiling): events per request (one document
      each); a larger backlog goes out as sequential requests.
    - ``max_body_bytes`` (4 MiB, also the ceiling): the largest request body.
    - ``max_buffer`` (10000): pending events held while sends fail or lag; past it the
      oldest pending events are dropped and a count is logged. Trades memory against live
      completeness: 10000 envelopes are about 3 MB and cover many minutes of a busy bench,
      and the durable upload still carries every dropped event. Shows as ``overflowed``.
    """

    linger_seconds: float = _DEFAULT_LIVE_EVENTS_LINGER_SECONDS
    max_in_flight: int = _DEFAULT_LIVE_EVENTS_MAX_IN_FLIGHT
    max_writes_per_push: int = LIVE_EVENTS_MAX_PER_PUSH
    max_body_bytes: int = LIVE_EVENTS_MAX_BODY_BYTES
    max_buffer: int = DEFAULT_MAX_BUFFER

    @classmethod
    def resolve(
        cls,
        *,
        linger_seconds: float | None = None,
        max_in_flight: int | None = None,
        max_writes: int | None = None,
        max_body_bytes: int | None = None,
        max_buffer: int | None = None,
    ) -> LiveEventsSettings:
        """Each knob: flag -> env -> default; non-positive or unparseable falls through.
        The two request caps are clamped to the server's."""
        return cls(
            linger_seconds=_resolve_non_negative(
                linger_seconds, _LIVE_EVENTS_LINGER_SECONDS_ENV, _DEFAULT_LIVE_EVENTS_LINGER_SECONDS
            ),
            max_in_flight=int(
                _resolve_positive(
                    max_in_flight,
                    _LIVE_EVENTS_MAX_IN_FLIGHT_ENV,
                    _DEFAULT_LIVE_EVENTS_MAX_IN_FLIGHT,
                    cast=int,
                )
            ),
            max_writes_per_push=min(
                int(
                    _resolve_positive(
                        max_writes,
                        _LIVE_EVENTS_MAX_WRITES_ENV,
                        LIVE_EVENTS_MAX_PER_PUSH,
                        cast=int,
                    )
                ),
                LIVE_EVENTS_MAX_PER_PUSH,
            ),
            max_body_bytes=min(
                int(
                    _resolve_positive(
                        max_body_bytes,
                        _LIVE_EVENTS_MAX_BODY_BYTES_ENV,
                        LIVE_EVENTS_MAX_BODY_BYTES,
                        cast=int,
                    )
                ),
                LIVE_EVENTS_MAX_BODY_BYTES,
            ),
            max_buffer=int(
                _resolve_positive(
                    max_buffer, _LIVE_EVENTS_MAX_BUFFER_ENV, DEFAULT_MAX_BUFFER, cast=int
                )
            ),
        )


def _post_live_events(
    url: str, token: str, push: LiveEventsPush, *, timeout: float
) -> LiveEventsResponse:
    """``POST /ingest/live/events`` with the station token, like every other bench upload."""
    req = urllib.request.Request(
        url.rstrip("/") + LIVE_EVENTS_PATH,
        data=push.body(),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — our own server URL
        return LiveEventsResponse.model_validate_json(resp.read())


class EventsLiveStats(BaseModel):
    """Totals for the summary logged when the events pusher stops."""

    pushes: int = 0
    failures: int = 0
    events: int = 0
    covered: int = 0
    written: int = 0
    skipped: int = 0
    bytes: int = 0
    send_s: float = 0.0
    max_send_s: float = 0.0


class EventsLivePusher:
    """The live events channel's bench side (docs/48 D24): forward each event's local
    envelope the moment the bench produces it.

    Intake (any thread): :meth:`on_event`, the ``EventStore.on_event`` callback. The
    pusher thread folds arrivals into an :class:`EventsOutbox` and sends.

    * Only events the durable forward would send are kept (``writer_key`` and
      ``event_offset`` present); every event type qualifies.
    * Sends are sequential: while one is in flight new events accumulate and go out
      together the moment it returns.
    * Events already covered by the durable events cursor are dropped before sending.
    * A failed send keeps everything and retries after a backoff; a 404 (the server has no
      live route) drops it all, since the durable upload delivers the events regardless.

    ``clock`` / ``perf`` are injectable for tests; :meth:`tick` is one pass and returns
    the next deadline.
    """

    def __init__(
        self,
        post: Callable[[LiveEventsPush], LiveEventsResponse],
        *,
        durable_cursor: Callable[[], dict[str, int]],
        settings: LiveEventsSettings | None = None,
        clock: Callable[[], float] = time.monotonic,
        perf: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._post = post
        self._durable_cursor = durable_cursor
        self._settings = settings or LiveEventsSettings()
        if self._settings.max_in_flight > 1:
            log.warning(
                "live events: --live-events-max-in-flight %d treated as 1 "
                "(requests go out in order)",
                self._settings.max_in_flight,
            )
        self.stats = EventsLiveStats()
        self._clock = clock
        self._perf = perf
        self._inbox: queue.SimpleQueue[dict[str, Any]] = queue.SimpleQueue()
        self._outbox = EventsOutbox(max_buffer=self._settings.max_buffer)
        self._overflow_logged = 0
        self._pending_since: float | None = None
        self._retry_at = 0.0
        self._fail_streak = 0
        self._wire = _WireGate("events", LIVE_EVENTS_WIRE_VERSION)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._unsubscribe: Callable[[], None] | None = None

    # -- intake (any thread; only enqueues) -----------------------------------

    def on_event(self, evt: dict[str, Any]) -> None:
        self._inbox.put(evt)
        self._wake.set()

    def attach(self, event_store: EventStore) -> None:
        """Subscribe to future events only (no replay): the durable upload carries history."""
        self._unsubscribe = event_store.on_event(self.on_event, replay="none")

    # -- one pass --------------------------------------------------------------

    def _drain(self) -> None:
        while True:
            try:
                evt = self._inbox.get_nowait()
            except queue.Empty:
                return
            try:
                self._outbox.add(event_envelope(evt))
            except (ValueError, ValidationError) as exc:
                log.warning("live events: event skipped: %s", exc)

    def _send_deadline(self) -> float:
        linger_seconds = self._settings.linger_seconds
        return max(self._retry_at, (self._pending_since or 0.0) + linger_seconds)

    def tick(self) -> float | None:
        """Fold arrivals, send what is due, and return the absolute ``clock`` time of the
        next deadline (None when nothing waits on a clock)."""
        self._drain()
        if self._outbox.overflowed > self._overflow_logged:
            log.warning(
                "live events: %d pending event(s) dropped (buffer over "
                "--live-events-max-buffer); the upload still carries them",
                self._outbox.overflowed - self._overflow_logged,
            )
            self._overflow_logged = self._outbox.overflowed
        now = self._clock()
        if len(self._outbox) and self._pending_since is None:
            self._pending_since = now
        if len(self._outbox) and now >= self._send_deadline():
            self._send()
        return self._send_deadline() if len(self._outbox) else None

    def _send(self) -> None:
        try:
            covered = self._outbox.discard_covered(self._durable_cursor())
        except Exception as exc:  # noqa: BLE001 — an unreadable cursor must not stop live
            log.debug("live events: durable cursor unreadable: %s", exc)
            covered = 0
        self.stats.covered += covered
        for push, count in self._outbox.pushes(
            max_events=self._settings.max_writes_per_push,
            max_body_bytes=self._settings.max_body_bytes,
        ):
            body_bytes = len(push.body())
            started = self._perf()
            try:
                resp = self._post(push)
            except urllib.error.HTTPError as exc:
                if exc.code == 404:  # the live route is off server-side: nothing to tell
                    exc.close()
                    log.warning("live events: server has no live route (404); updates dropped")
                    self._outbox.clear()
                    self._pending_since = None
                    self.stats.failures += 1
                    return
                self._fail(exc)
                return
            except Exception as exc:  # noqa: BLE001 — live is optional; never fail forward
                self._fail(exc)
                return
            self._wire.accepted()
            send_s = self._perf() - started
            log.debug(
                "live events push events=%d bytes=%d send_ms=%.1f written=%d skipped=%d",
                len(push.events),
                body_bytes,
                send_s * 1000,
                resp.written,
                resp.skipped,
            )
            stats = self.stats
            stats.pushes += 1
            stats.events += len(push.events)
            stats.written += resp.written
            stats.skipped += resp.skipped
            stats.bytes += body_bytes
            stats.send_s += send_s
            stats.max_send_s = max(stats.max_send_s, send_s)
            self._outbox.consume(count)
        self._fail_streak = 0
        self._pending_since = None

    def _fail(self, exc: Exception) -> None:
        self.stats.failures += 1
        if self._wire.refused(exc):
            self._retry_at = self._clock() + _LIVE_WIRE_RETRY_S
            return
        log.debug("live events: push deferred: %s", exc)
        self._fail_streak += 1
        self._retry_at = self._clock() + min(
            _LIVE_RETRY_S * 2 ** (self._fail_streak - 1), _LIVE_RETRY_MAX_S
        )

    def _loop(self, event_store_factory: Callable[[], EventStore] | None) -> None:
        while event_store_factory is not None and not self._stop.is_set():
            try:
                self.attach(event_store_factory())
                break
            except Exception as exc:  # noqa: BLE001 — live is optional; retry, never fail forward
                log.warning("live events: cannot attach (will retry): %s", exc)
                self._stop.wait(_LIVE_ATTACH_RETRY_S)
        while not self._stop.is_set():
            self._wake.clear()  # before the pass: an arrival mid-pass re-wakes us
            deadline = None
            try:
                deadline = self.tick()
            except Exception as exc:  # noqa: BLE001
                log.warning("live events: pass failed: %s", exc)
            # Sleep until a new arrival or the next deadline (linger / retry); with nothing
            # pending this blocks with no timeout — nothing runs on a clock.
            self._wake.wait(None if deadline is None else max(0.0, deadline - self._clock()))

    def start(self, event_store_factory: Callable[[], EventStore] | None = None) -> None:
        """Run on a daemon thread; ``event_store_factory`` builds the EventStore to
        subscribe to (omit to feed :meth:`on_event` directly)."""
        self._thread = threading.Thread(
            target=self._loop,
            args=(event_store_factory,),
            name="testerkit-live-events",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        st = self.stats
        log.info(
            "live events summary: pushes=%d failures=%d events=%d covered=%d overflowed=%d "
            "written=%d skipped=%d bytes=%d send_ms_total=%.0f send_ms_max=%.0f",
            st.pushes,
            st.failures,
            st.events,
            st.covered,
            self._outbox.overflowed,
            st.written,
            st.skipped,
            st.bytes,
            st.send_s * 1000,
            st.max_send_s * 1000,
        )
        if self._unsubscribe is not None:
            self._unsubscribe()
        if self._thread is not None:
            self._thread.join(timeout=2.0)


# --------------------------------------------------------------------------- #
# Live channels: tell the server about each sample the moment the bench makes it #
# --------------------------------------------------------------------------- #
#
# Its own thread, queue and failure mode — it shares nothing with the durable channel
# segment forward above. No new events and no new data: it subscribes to the channels
# daemon's batch fan-out (live from now, no replay) and forwards each batch's samples
# under their local column names.

_LIVE_CHANNELS_LINGER_SECONDS_ENV = "TESTERKIT_LIVE_CHANNELS_LINGER_SECONDS"
_LIVE_CHANNELS_MAX_IN_FLIGHT_ENV = "TESTERKIT_LIVE_CHANNELS_MAX_IN_FLIGHT"
_LIVE_CHANNELS_MAX_WRITES_ENV = "TESTERKIT_LIVE_CHANNELS_MAX_WRITES"
_LIVE_CHANNELS_CHUNK_MAX_BYTES_ENV = "TESTERKIT_LIVE_CHANNELS_CHUNK_MAX_BYTES"
_LIVE_CHANNELS_MAX_BUFFER_BYTES_ENV = "TESTERKIT_LIVE_CHANNELS_MAX_BUFFER_BYTES"
_LIVE_CHANNELS_DESCRIPTOR_REFRESH_SECONDS_ENV = "TESTERKIT_LIVE_CHANNELS_DESCRIPTOR_REFRESH_SECONDS"
_DEFAULT_LIVE_CHANNELS_LINGER_SECONDS = 1.0
_DEFAULT_LIVE_CHANNELS_MAX_IN_FLIGHT = 1
_DEFAULT_LIVE_CHANNELS_DESCRIPTOR_REFRESH_SECONDS = 1.0


class LiveChannelsSettings(BaseModel):
    """Tunable trade-offs of the live channels pusher (docs/48 D26: per store). Each has a
    default, a reason and a metric (the per-send DEBUG line and the summary at exit).

    - ``linger_seconds`` (1): wait this long after the first unsent sample before sending, to
      pack more per request. 0 sends as soon as produced. Trades latency for fewer
      requests and fuller documents; the server bills per document written.
    - ``max_in_flight`` (1): requests in flight at once. Requests go out in order, so only
      1 is supported; larger values are treated as 1 (a warning is logged).
    - ``chunk_max_bytes`` (512 KiB, also the ceiling): the largest encoded chunk; the
      server's per-document limit leaves no room above it. Smaller chunks mean more
      documents per sample.
    - ``max_writes_per_push`` (400, also the ceiling): documents per request (each
      descriptor and each chunk is one); a larger backlog goes out as sequential requests.
    - ``max_buffer_bytes`` (32 MiB): sample data held while sends fail or lag; past it new
      samples become gaps (the upload still carries them). Trades memory against live
      completeness; shows as ``overflowed`` in the metrics.
    - ``descriptor_refresh_seconds`` (1): the shortest wait between two reads of the
      service's channel registry while a (channel, session) has no descriptor yet; its
      samples are held until the registry knows it. Trades service load against the delay of
      a late-registering channel's first live samples.
    """

    linger_seconds: float = _DEFAULT_LIVE_CHANNELS_LINGER_SECONDS
    max_in_flight: int = _DEFAULT_LIVE_CHANNELS_MAX_IN_FLIGHT
    chunk_max_bytes: int = LIVE_CHANNELS_MAX_CHUNK_BYTES
    max_writes_per_push: int = LIVE_CHANNELS_MAX_DOCS
    max_buffer_bytes: int = LIVE_CHANNELS_DEFAULT_MAX_BUFFER_BYTES
    descriptor_refresh_seconds: float = _DEFAULT_LIVE_CHANNELS_DESCRIPTOR_REFRESH_SECONDS

    @classmethod
    def resolve(
        cls,
        *,
        linger_seconds: float | None = None,
        max_in_flight: int | None = None,
        chunk_max_bytes: int | None = None,
        max_writes: int | None = None,
        max_buffer_bytes: int | None = None,
        descriptor_refresh_seconds: float | None = None,
    ) -> LiveChannelsSettings:
        """Each knob: flag -> env -> default; non-positive or unparseable falls through.
        The two sizes are clamped to the server's caps."""
        return cls(
            linger_seconds=_resolve_non_negative(
                linger_seconds,
                _LIVE_CHANNELS_LINGER_SECONDS_ENV,
                _DEFAULT_LIVE_CHANNELS_LINGER_SECONDS,
            ),
            max_in_flight=int(
                _resolve_positive(
                    max_in_flight,
                    _LIVE_CHANNELS_MAX_IN_FLIGHT_ENV,
                    _DEFAULT_LIVE_CHANNELS_MAX_IN_FLIGHT,
                    cast=int,
                )
            ),
            chunk_max_bytes=min(
                int(
                    _resolve_positive(
                        chunk_max_bytes,
                        _LIVE_CHANNELS_CHUNK_MAX_BYTES_ENV,
                        LIVE_CHANNELS_MAX_CHUNK_BYTES,
                        cast=int,
                    )
                ),
                LIVE_CHANNELS_MAX_CHUNK_BYTES,
            ),
            max_writes_per_push=min(
                int(
                    _resolve_positive(
                        max_writes,
                        _LIVE_CHANNELS_MAX_WRITES_ENV,
                        LIVE_CHANNELS_MAX_DOCS,
                        cast=int,
                    )
                ),
                LIVE_CHANNELS_MAX_DOCS,
            ),
            max_buffer_bytes=int(
                _resolve_positive(
                    max_buffer_bytes,
                    _LIVE_CHANNELS_MAX_BUFFER_BYTES_ENV,
                    LIVE_CHANNELS_DEFAULT_MAX_BUFFER_BYTES,
                    cast=int,
                )
            ),
            descriptor_refresh_seconds=_resolve_positive(
                descriptor_refresh_seconds,
                _LIVE_CHANNELS_DESCRIPTOR_REFRESH_SECONDS_ENV,
                _DEFAULT_LIVE_CHANNELS_DESCRIPTOR_REFRESH_SECONDS,
            ),
        )


def _post_live_channels(
    url: str, token: str, push: LiveChannelsPush, *, timeout: float
) -> LiveChannelsResponse:
    """``POST /ingest/live/channels`` with the station token, like every other bench upload."""
    req = urllib.request.Request(
        url.rstrip("/") + LIVE_CHANNELS_PATH,
        data=push.body(),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — our own server URL
        return LiveChannelsResponse.model_validate_json(resp.read())


class ChannelsLiveStats(BaseModel):
    """Totals for the summary logged when the channels pusher stops."""

    pushes: int = 0
    failures: int = 0
    channels: int = 0
    chunks: int = 0
    gaps: int = 0
    rows: int = 0
    written: int = 0
    skipped: int = 0
    bytes: int = 0
    send_s: float = 0.0
    max_send_s: float = 0.0


class ChannelsLivePusher:
    """The live channels channel's bench side (docs/48 D24): forward each sample batch the
    channels service fans out, the moment the bench produces it.

    Intake (any thread): :meth:`on_batch`, the ``ChannelClient.on_channel_batch("*")``
    callback. The pusher thread folds arrivals into a :class:`ChannelsOutbox` and sends.

    * The service's fan-out is lossy (drop-oldest): a ``sample_offset`` jump inside a
      stream (channel, session, wiring) is sent as a gap. Live is from now; earlier samples
      arrive with the durable upload.
    * Each stream's descriptor comes from the service's channel registry
      (``ChannelClient.channel_registry()``) and its ``attributes`` from
      ``ChannelClient.channels()`` (one descriptor per stream, keyed by channel name and
      wiring tag); it is read when an unknown stream appears and never invented. Batches of a
      stream the registry does not know yet are held (bounded by ``max_buffer_bytes``) until it
      does. Two streams of one name (two wirings, two sites) are two descriptors, two
      attribute sets and two offset counters.
    * Rows with no ``session_id`` are logged and skipped, never sent as null.
    * Sends are sequential: while one is in flight new samples accumulate and go out
      together the moment it returns.
    * A failed send keeps everything and retries after a backoff; a 404 (the server has no
      live route) drops it all, since the durable upload delivers the samples regardless.

    ``clock`` / ``perf`` are injectable for tests; :meth:`tick` is one pass and returns
    the next deadline. ``registry`` (when given) replaces the service registry read: it
    returns ``(registry rows, attributes per (channel_id, wiring))``.
    """

    def __init__(
        self,
        post: Callable[[LiveChannelsPush], LiveChannelsResponse],
        channels_dir: Path,
        *,
        settings: LiveChannelsSettings | None = None,
        registry: Callable[[], tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, Any]]]]
        | None = None,
        clock: Callable[[], float] = time.monotonic,
        perf: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._post = post
        self._channels_dir = channels_dir
        self._settings = settings or LiveChannelsSettings()
        if self._settings.max_in_flight > 1:
            log.warning(
                "live channels: --live-channels-max-in-flight %d treated as 1 "
                "(requests go out in order)",
                self._settings.max_in_flight,
            )
        self.stats = ChannelsLiveStats()
        self._read_registry = registry or self._read_daemon_registry
        self._clock = clock
        self._perf = perf
        self._inbox: queue.SimpleQueue[pa.RecordBatch] = queue.SimpleQueue()
        self._outbox = ChannelsOutbox(
            chunk_max_bytes=self._settings.chunk_max_bytes,
            max_buffer_bytes=self._settings.max_buffer_bytes,
        )
        self._descriptors: dict[tuple[str, str, str], LiveChannelDescriptor] = {}
        self._held: list[pa.RecordBatch] = []  # batches waiting on a registry row, in order
        self._held_bytes = 0
        self._held_overflowed = 0
        self._registry_read_at: float | None = None
        self._overflow_logged = 0
        self._held_overflow_logged = 0
        self._no_session_logged = 0
        self._invalid_logged = 0
        self._pending_since: float | None = None
        self._retry_at = 0.0
        self._fail_streak = 0
        self._wire = _WireGate("channels", LIVE_CHANNELS_WIRE_VERSION)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._client: ChannelClient | None = None
        self._unsub: Callable[[], None] | None = None

    # -- intake (any thread; only enqueues) -----------------------------------

    def on_batch(self, batch: pa.RecordBatch) -> None:
        self._inbox.put(batch)
        self._wake.set()

    def attach(self) -> None:
        """Subscribe to the channels service's batches (every channel). Acquires the service
        (starting it if needed) and holds it for as long as the pusher runs, so producers
        publish to it; :meth:`stop` releases it."""
        location = flight_manager.acquire(self._channels_dir)
        try:
            client = ChannelClient(location)
            self._unsub = client.on_channel_batch("*", self.on_batch)
        except Exception:
            flight_manager.release(self._channels_dir)
            raise
        self._client = client

    def _read_daemon_registry(
        self,
    ) -> tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, Any]]]:
        if self._client is None:
            raise RuntimeError("not attached to the channels service")
        rows = self._client.channel_registry().to_pylist()
        attributes = {
            (d.channel_id, d.stream_key.tag): d.attributes for d in self._client.channels()
        }
        return rows, attributes

    # -- folding (pusher thread only) -----------------------------------------

    def _refresh_descriptors(self) -> None:
        """Re-read the registry, throttled to ``descriptor_refresh_seconds``."""
        now = self._clock()
        wait_seconds = self._settings.descriptor_refresh_seconds
        if self._registry_read_at is not None and now - self._registry_read_at < wait_seconds:
            return
        self._registry_read_at = now
        try:
            rows, attributes = self._read_registry()
        except Exception as exc:  # noqa: BLE001 — live is optional; try again later
            log.debug("live channels: registry unreadable: %s", exc)
            return
        for row in rows:
            if not row.get("session_id"):
                continue
            try:
                # The attributes are keyed by the stream's wiring tag, which the descriptor
                # computes from the row: build it once for the tag, then with its attributes.
                stream = descriptor_from_registry(row)
                desc = descriptor_from_registry(
                    row, attributes.get((stream.channel_id, stream.wiring))
                )
            except (ValueError, ValidationError) as exc:
                log.warning("live channels: registry row skipped: %s", exc)
                continue
            self._descriptors[desc.key] = desc

    def _place(self, batch: pa.RecordBatch) -> bool:
        """Fold one batch into the outbox; False when a (channel, session) of it has no
        descriptor yet (nothing was added)."""
        return not self._outbox.add_batch(batch, self._descriptors)

    def _hold(self, batch: pa.RecordBatch) -> None:
        if self._held_bytes + batch.nbytes > self._settings.max_buffer_bytes:
            self._held_overflowed += 1  # dropped: the next sample's offset reports the gap
            return
        self._held_bytes += batch.nbytes
        self._held.append(batch)

    def _release_held(self) -> None:
        """Offer held batches again (after a registry read); the ones still unknown stay."""
        held, self._held = self._held, []
        self._held_bytes = 0
        for batch in held:
            if not self._place(batch):
                self._hold(batch)

    def _drain(self) -> None:
        while True:
            try:
                batch = self._inbox.get_nowait()
            except queue.Empty:
                break
            try:
                if self._held:
                    self._hold(batch)  # keep order behind batches still waiting
                elif not self._place(batch):
                    self._refresh_descriptors()  # an unknown (channel, session) appeared
                    if not self._place(batch):
                        self._hold(batch)
            except Exception as exc:  # noqa: BLE001 — a bad batch must not kill the pusher
                log.debug("live channels: batch skipped: %s", exc)
        if self._held:
            self._refresh_descriptors()
            self._release_held()

    # -- one pass --------------------------------------------------------------

    def _log_counters(self) -> None:
        out = self._outbox
        if out.overflowed > self._overflow_logged:
            log.warning(
                "live channels: %d sample(s) turned into gaps (buffer over "
                "--live-channels-max-buffer-bytes); the upload still carries them",
                out.overflowed - self._overflow_logged,
            )
            self._overflow_logged = out.overflowed
        if self._held_overflowed > self._held_overflow_logged:
            log.warning(
                "live channels: %d batch(es) dropped while waiting for the channel registry "
                "(buffer over --live-channels-max-buffer-bytes); the upload still carries them",
                self._held_overflowed - self._held_overflow_logged,
            )
            self._held_overflow_logged = self._held_overflowed
        if out.no_session > self._no_session_logged:
            log.warning(
                "live channels: %d sample(s) skipped: no session_id",
                out.no_session - self._no_session_logged,
            )
            self._no_session_logged = out.no_session
        if out.invalid > self._invalid_logged:
            log.warning(
                "live channels: %d sample(s) skipped: no stamped sample_offset or value",
                out.invalid - self._invalid_logged,
            )
            self._invalid_logged = out.invalid

    def _send_deadline(self) -> float:
        linger_seconds = self._settings.linger_seconds
        return max(self._retry_at, (self._pending_since or 0.0) + linger_seconds)

    def _refresh_deadline(self) -> float | None:
        if not self._held or self._registry_read_at is None:
            return None
        return self._registry_read_at + self._settings.descriptor_refresh_seconds

    def tick(self) -> float | None:
        """Fold arrivals, send what is due, and return the absolute ``clock`` time of the
        next deadline (None when nothing waits on a clock)."""
        self._drain()
        self._log_counters()
        now = self._clock()
        if len(self._outbox) and self._pending_since is None:
            self._pending_since = now
        if len(self._outbox) and now >= self._send_deadline():
            self._send()
        deadlines = [d for d in (self._refresh_deadline(),) if d is not None]
        if len(self._outbox):
            deadlines.append(self._send_deadline())
        return min(deadlines) if deadlines else None

    def _send(self) -> None:
        for push, count in self._outbox.pushes(
            max_docs=self._settings.max_writes_per_push, max_body_bytes=LIVE_CHANNELS_MAX_BODY_BYTES
        ):
            body_bytes = len(push.body())
            started = self._perf()
            try:
                resp = self._post(push)
            except urllib.error.HTTPError as exc:
                if exc.code == 404:  # the live route is off server-side: nothing to tell
                    exc.close()
                    log.warning("live channels: server has no live route (404); updates dropped")
                    self._outbox.clear()
                    self._held = []
                    self._held_bytes = 0
                    self._pending_since = None
                    self.stats.failures += 1
                    return
                self._fail(exc)
                return
            except Exception as exc:  # noqa: BLE001 — live is optional; never fail forward
                self._fail(exc)
                return
            self._wire.accepted()
            send_s = self._perf() - started
            log.debug(
                "live channels push channels=%d chunks=%d gaps=%d rows=%d bytes=%d "
                "send_ms=%.1f written=%d chunks_stored=%d skipped=%d",
                len(push.channels),
                len(push.chunks),
                len(push.gaps),
                push.rows,
                body_bytes,
                send_s * 1000,
                resp.written,
                resp.chunks,
                resp.skipped,
            )
            stats = self.stats
            stats.pushes += 1
            stats.channels += len(push.channels)
            stats.chunks += len(push.chunks)
            stats.gaps += len(push.gaps)
            stats.rows += push.rows
            stats.written += resp.written
            stats.skipped += resp.skipped
            stats.bytes += body_bytes
            stats.send_s += send_s
            stats.max_send_s = max(stats.max_send_s, send_s)
            self._outbox.consume(count)
        self._fail_streak = 0
        self._pending_since = None

    def _fail(self, exc: Exception) -> None:
        self.stats.failures += 1
        if self._wire.refused(exc):
            self._retry_at = self._clock() + _LIVE_WIRE_RETRY_S
            return
        log.debug("live channels: push deferred: %s", exc)
        self._fail_streak += 1
        self._retry_at = self._clock() + min(
            _LIVE_RETRY_S * 2 ** (self._fail_streak - 1), _LIVE_RETRY_MAX_S
        )

    def _loop(self, attach: bool) -> None:
        while attach and not self._stop.is_set():
            try:
                self.attach()
                break
            except Exception as exc:  # noqa: BLE001 — live is optional; retry, never fail forward
                log.warning("live channels: cannot attach (will retry): %s", exc)
                self._stop.wait(_LIVE_ATTACH_RETRY_S)
        while not self._stop.is_set():
            self._wake.clear()  # before the pass: an arrival mid-pass re-wakes us
            deadline = None
            try:
                deadline = self.tick()
            except Exception as exc:  # noqa: BLE001
                log.warning("live channels: pass failed: %s", exc)
            # Sleep until a new arrival or the next deadline (linger / retry / registry
            # read); with nothing pending this blocks with no timeout — nothing runs on a
            # clock.
            self._wake.wait(None if deadline is None else max(0.0, deadline - self._clock()))

    def start(self, *, attach: bool = True) -> None:
        """Run on a daemon thread; it attaches to the channels service first (``attach=False``
        to feed :meth:`on_batch` directly)."""
        self._thread = threading.Thread(
            target=self._loop, args=(attach,), name="testerkit-live-channels", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        st = self.stats
        log.info(
            "live channels summary: pushes=%d failures=%d channels=%d chunks=%d gaps=%d rows=%d "
            "overflowed=%d no_session=%d written=%d skipped=%d bytes=%d "
            "send_ms_total=%.0f send_ms_max=%.0f",
            st.pushes,
            st.failures,
            st.channels,
            st.chunks,
            st.gaps,
            st.rows,
            self._outbox.overflowed,
            self._outbox.no_session,
            st.written,
            st.skipped,
            st.bytes,
            st.send_s * 1000,
            st.max_send_s * 1000,
        )
        if self._unsub is not None:
            self._unsub()
        if self._client is not None:
            self._client.close()
            flight_manager.release(self._channels_dir)
        if self._thread is not None:
            self._thread.join(timeout=2.0)


def _renamed_durations(command):
    """The old options of ``forward``, each refused with its new name."""
    for old, new in FORWARD_OPTIONS.items():
        command = _renamed(old, new, forward_note(old))(command)
    return command


def _refuse_old_variables() -> None:
    """Refuse an old variable that is set: ignored without a message, the setting would have
    no effect, and its number in milliseconds must not be read as seconds. An empty variable
    is not set.
    """
    for old, new in FORWARD_VARIABLES.items():
        if os.environ.get(old, "").strip():
            raise click.UsageError(f"{old} is now {new}{forward_note(old)}")


@main.command()
@click.option(
    "--url",
    default=None,
    help=f"Server ingest base URL (or ${_URL_ENV}, testerkit.yaml `server.url`, "
    "or a prior `testerkit connect`)",
)
@click.option(
    "--token",
    default=None,
    help=f"Machine auth token (or ${_TOKEN_ENV}, or a prior `testerkit connect`)",
)
@click.option(
    "--data-dir",
    default=None,
    type=click.Path(),
    help="Data dir to forward (default: resolved project data dir)",
)
@click.option("--interval-seconds", default=5.0, help="Seconds between polls")
@click.option("--timeout-seconds", default=30.0, help="Per-request HTTP timeout (seconds)")
@_renamed_durations
@click.option("--once", is_flag=True, help="Forward what's available, then exit")
@click.option(
    "--channels/--no-channels",
    default=True,
    help="Forward closed channel segments (ON by default; --no-channels to skip).",
)
@click.option(
    "--files/--no-files",
    default=True,
    help="Forward new file blobs + sidecars (ON by default; --no-files to skip).",
)
@click.option(
    "--runs/--no-runs",
    default=True,
    help="Forward finished run Parquet + per-run events artifacts (ON by default; "
    "--no-runs to skip).",
)
@click.option(
    "--no-cursor",
    is_flag=True,
    default=False,
    help="Stateless catch-up/re-seed: read every enabled store's FULL set and never "
    "read or write any _forward_cursor.json (correctness rests on server-side dedup). "
    "Use to re-forward everything to a fresh/alternate server the local per-data-dir "
    "cursor would otherwise skip.",
)
@click.option(
    "--full-check",
    is_flag=True,
    default=False,
    help="Look through every date folder once, and send what is not on the lists of what "
    "was sent. For data that was missed, such as files saved on a share that was mounted late.",
)
@click.option(
    "--max-bytes",
    default=None,
    type=int,
    help=f"Max bytes per events request (default {_DEFAULT_MAX_BYTES}, or "
    f"${_MAX_BYTES_ENV}); a large backlog is split into ascending chunks under this "
    "cap so a single POST can't exceed the server's request limit.",
)
@click.option(
    "--channel-flush-bytes",
    default=None,
    type=int,
    help=f"Send a channel stream's pending segments once they total this many bytes "
    f"(default {_DEFAULT_CHANNEL_FLUSH_BYTES}, or ${_CHANNEL_FLUSH_BYTES_ENV}).",
)
@click.option(
    "--channel-flush-age-seconds",
    default=None,
    type=float,
    help=f"Send a channel stream's pending segments once the oldest is this many seconds "
    f"old (default {_DEFAULT_CHANNEL_FLUSH_AGE_SECONDS:g}, or ${_CHANNEL_FLUSH_AGE_SECONDS_ENV}).",
)
@click.option(
    "--event-flush-bytes",
    default=None,
    type=int,
    help=f"Send an event writer's pending rows once they reach this many bytes "
    f"(default {_DEFAULT_EVENT_FLUSH_BYTES}, or ${_EVENT_FLUSH_BYTES_ENV}).",
)
@click.option(
    "--event-flush-age-seconds",
    default=None,
    type=float,
    help=f"Send an event writer's pending rows once the oldest is this many seconds old "
    f"(default {_DEFAULT_EVENT_FLUSH_AGE_SECONDS:g}, or ${_EVENT_FLUSH_AGE_SECONDS_ENV}). "
    "--once always flushes everything.",
)
@click.option(
    "--live/--no-live",
    default=True,
    help="Push executing runs' folded rows to the server's live view, best-effort on "
    "its own thread (ON by default; --no-live to skip; not used with --once). A failed "
    "push is dropped, never retried, and never blocks the durable forward. With --files, "
    "files, events and channel samples are pushed live too, each on its own thread (see "
    "--live-files-*, --live-events-*, --live-channels-*).",
)
@click.option(
    "--live-linger-seconds",
    type=float,
    default=None,
    help=f"Wait up to this many seconds after a run first changes before pushing it, to pack more "
    f"changes per push (default {_DEFAULT_LIVE_LINGER_SECONDS:g} = send as soon as produced, "
    f"or ${_LIVE_LINGER_SECONDS_ENV}).",
)
@click.option(
    "--live-cpu-share",
    type=float,
    default=None,
    help=f"Share of the time between pushes the runs pusher may spend projecting a run "
    f"(default {_DEFAULT_LIVE_CPU_SHARE:g}, between 0 and 1, or ${_LIVE_CPU_SHARE_ENV}). The "
    f"wait after a push is the last projection's wall time divided by this, capped by "
    f"--live-max-gate-seconds.",
)
@click.option(
    "--live-max-gate-seconds",
    type=float,
    default=None,
    help=f"Longest wait the CPU share may impose between two pushes of a run (default "
    f"{_DEFAULT_LIVE_MAX_GATE_SECONDS:g} seconds, or ${_LIVE_MAX_GATE_SECONDS_ENV}). "
    f"Above a projection "
    f"of cap x share the cap wins and the pusher's share rises.",
)
@click.option(
    "--live-min-interval-seconds",
    type=float,
    default=None,
    help=f"Shortest wait between two pushes of a run (default "
    f"{_DEFAULT_LIVE_MIN_INTERVAL_SECONDS:g} seconds; 0 turns the floor off; or "
    f"${_LIVE_MIN_INTERVAL_SECONDS_ENV}). Bounds the push rate per run; a lone change after a "
    f"quiet period still goes out at once.",
)
@click.option(
    "--live-max-in-flight",
    type=int,
    default=None,
    help=f"Live pushes per run in flight at once (default {_DEFAULT_LIVE_MAX_IN_FLIGHT}; "
    f"only 1 is supported, larger is treated as 1; or ${_LIVE_MAX_IN_FLIGHT_ENV}).",
)
@click.option(
    "--live-keepalive-after-seconds",
    type=float,
    default=None,
    help=f"Seconds with nothing acknowledged before a run sends a header-only keep-alive "
    f"(default {_DEFAULT_LIVE_KEEPALIVE_AFTER_SECONDS:g}; keep it below the server's lease "
    f"TK_LIVE_LEASE_S, default 90; or ${_LIVE_KEEPALIVE_AFTER_SECONDS_ENV}).",
)
@click.option(
    "--live-chunk-max-bytes",
    type=int,
    default=None,
    help=f"Largest body of one live push; bigger change sets go out as sequential parts "
    f"(default {_DEFAULT_LIVE_CHUNK_MAX_BYTES}, or ${_LIVE_CHUNK_MAX_BYTES_ENV}).",
)
@click.option(
    "--live-max-writes",
    type=int,
    default=None,
    help=f"Most documents in one live push (default and server cap "
    f"{_DEFAULT_LIVE_MAX_WRITES}, or ${_LIVE_MAX_WRITES_ENV}).",
)
@click.option(
    "--live-vector-bucket-width",
    type=int,
    default=None,
    help=f"Sweep points per live chunk document (default {_DEFAULT_LIVE_VECTOR_BUCKET_WIDTH}, "
    f"or ${_LIVE_VECTOR_BUCKET_WIDTH_ENV}). Wider means fewer documents written (the server "
    f"bills per document) but each change rewrites a larger one; narrower is the reverse. "
    f"The per-push log of document and byte counts shows the effect. Set before a run starts.",
)
@click.option(
    "--live-files-linger-seconds",
    type=float,
    default=None,
    help=f"Wait up to this many seconds after the first unsent live file update before sending, "
    f"to pack more per request (default {_DEFAULT_LIVE_FILES_LINGER_SECONDS:g} = send as soon as "
    f"produced, or ${_LIVE_FILES_LINGER_SECONDS_ENV}). Trades latency for fewer requests; the "
    f"server bills per document written.",
)
@click.option(
    "--live-files-max-in-flight",
    type=int,
    default=None,
    help=f"Live file requests in flight at once (default {_DEFAULT_LIVE_FILES_MAX_IN_FLIGHT}; "
    f"only 1 is supported, larger is treated as 1, because a file's chunks must arrive in "
    f"order; or ${_LIVE_FILES_MAX_IN_FLIGHT_ENV}).",
)
@click.option(
    "--live-files-chunk-max-bytes",
    type=int,
    default=None,
    help=f"Largest decoded data of one streamed-file chunk (default and ceiling "
    f"{MAX_CHUNK_BYTES}, the server's per-document limit; or ${_LIVE_FILES_CHUNK_MAX_BYTES_ENV}). "
    f"Smaller chunks mean more documents per byte.",
)
@click.option(
    "--live-files-max-writes",
    type=int,
    default=None,
    help=f"Most documents (file entries and chunks) in one live files request (default and "
    f"server cap {MAX_DOCS_PER_PUSH}, or ${_LIVE_FILES_MAX_WRITES_ENV}); a larger backlog goes "
    f"out as sequential requests.",
)
@click.option(
    "--live-files-ended-grace-seconds",
    type=float,
    default=None,
    help=f"How long a finished streamed file waits for frames still in flight (they travel "
    f"on a separate stream from the events) before the missing bytes are sent as a gap "
    f"(default {_DEFAULT_LIVE_FILES_ENDED_GRACE_SECONDS:g}, "
    f"or ${_LIVE_FILES_ENDED_GRACE_SECONDS_ENV}). "
    f"Longer means fewer spurious gaps but a later 'ended'; shown as gaps in the summary.",
)
@click.option(
    "--live-files-max-buffer-bytes",
    type=int,
    default=None,
    help=f"Most chunk data held while live sends fail or lag; past it new chunks become "
    f"gaps and a count is logged (default {_DEFAULT_LIVE_FILES_MAX_BUFFER_BYTES}, or "
    f"${_LIVE_FILES_MAX_BUFFER_BYTES_ENV}). Trades memory against live completeness; the "
    f"durable upload still carries the file.",
)
@click.option(
    "--live-events-linger-seconds",
    type=float,
    default=None,
    help=f"Wait up to this many seconds after the first unsent live event before sending, to pack "
    f"more per request (default {_DEFAULT_LIVE_EVENTS_LINGER_SECONDS:g} "
    f"= send as soon as produced, "
    f"or ${_LIVE_EVENTS_LINGER_SECONDS_ENV}). Trades latency for fewer requests; the server bills "
    f"per document written.",
)
@click.option(
    "--live-events-max-in-flight",
    type=int,
    default=None,
    help=f"Live event requests in flight at once (default "
    f"{_DEFAULT_LIVE_EVENTS_MAX_IN_FLIGHT}; only 1 is supported, larger is treated as 1, "
    f"because requests go out in order; or ${_LIVE_EVENTS_MAX_IN_FLIGHT_ENV}).",
)
@click.option(
    "--live-events-max-writes",
    type=int,
    default=None,
    help=f"Most events in one live events request (default and server cap "
    f"{LIVE_EVENTS_MAX_PER_PUSH}, or ${_LIVE_EVENTS_MAX_WRITES_ENV}); a larger backlog goes "
    f"out as sequential requests.",
)
@click.option(
    "--live-events-max-body-bytes",
    type=int,
    default=None,
    help=f"Largest body of one live events request (default and server cap "
    f"{LIVE_EVENTS_MAX_BODY_BYTES}, or ${_LIVE_EVENTS_MAX_BODY_BYTES_ENV}).",
)
@click.option(
    "--live-events-max-buffer",
    type=int,
    default=None,
    help=f"Most pending live events held while sends fail or lag; past it the oldest are "
    f"dropped and a count is logged (default {DEFAULT_MAX_BUFFER}, about 3 MB of envelopes "
    f"and many minutes of a busy bench, or ${_LIVE_EVENTS_MAX_BUFFER_ENV}). The durable "
    f"upload still carries every dropped event.",
)
@click.option(
    "--live-channels-linger-seconds",
    type=float,
    default=None,
    help=f"Wait up to this many seconds after the first unsent live channel sample before sending, "
    f"to pack more per request (default {_DEFAULT_LIVE_CHANNELS_LINGER_SECONDS:g}; "
    f"0 = send as soon as "
    f"produced; or ${_LIVE_CHANNELS_LINGER_SECONDS_ENV}). Trades latency for fewer requests and "
    f"fuller documents; the server bills per document written.",
)
@click.option(
    "--live-channels-max-in-flight",
    type=int,
    default=None,
    help=f"Live channel requests in flight at once (default "
    f"{_DEFAULT_LIVE_CHANNELS_MAX_IN_FLIGHT}; only 1 is supported, larger is treated as 1, "
    f"because requests go out in order; or ${_LIVE_CHANNELS_MAX_IN_FLIGHT_ENV}).",
)
@click.option(
    "--live-channels-max-writes",
    type=int,
    default=None,
    help=f"Most documents (channel descriptors and chunks) in one live channels request "
    f"(default and server cap {LIVE_CHANNELS_MAX_DOCS}, or ${_LIVE_CHANNELS_MAX_WRITES_ENV}); "
    f"a larger backlog goes out as sequential requests.",
)
@click.option(
    "--live-channels-chunk-max-bytes",
    type=int,
    default=None,
    help=f"Largest encoded size of one live channel chunk (default and ceiling "
    f"{LIVE_CHANNELS_MAX_CHUNK_BYTES}, the server's per-document limit; or "
    f"${_LIVE_CHANNELS_CHUNK_MAX_BYTES_ENV}). Smaller chunks mean more documents per sample.",
)
@click.option(
    "--live-channels-max-buffer-bytes",
    type=int,
    default=None,
    help=f"Most live channel sample data held while sends fail or lag; past it new samples "
    f"become gaps and a count is logged (default {LIVE_CHANNELS_DEFAULT_MAX_BUFFER_BYTES}, or "
    f"${_LIVE_CHANNELS_MAX_BUFFER_BYTES_ENV}). Trades memory against live completeness; the "
    f"durable upload still carries the samples.",
)
@click.option(
    "--live-channels-descriptor-refresh-seconds",
    type=float,
    default=None,
    help=f"Shortest wait between two reads of the channels service's registry while a channel "
    f"has no descriptor yet; its samples are held until it does (default "
    f"{_DEFAULT_LIVE_CHANNELS_DESCRIPTOR_REFRESH_SECONDS:g}, or "
    f"${_LIVE_CHANNELS_DESCRIPTOR_REFRESH_SECONDS_ENV}). Trades service load against the delay "
    f"of a late-registering channel's first live samples.",
)
def forward(  # noqa: PLR0913
    url: str | None,
    token: str | None,
    data_dir: str | None,
    interval_seconds: float,
    timeout_seconds: float,
    once: bool,
    channels: bool,
    files: bool,
    runs: bool,
    no_cursor: bool,
    full_check: bool,
    max_bytes: int | None,
    channel_flush_bytes: int | None,
    channel_flush_age_seconds: float | None,
    event_flush_bytes: int | None,
    event_flush_age_seconds: float | None,
    live: bool,
    live_linger_seconds: float | None,
    live_cpu_share: float | None,
    live_max_gate_seconds: float | None,
    live_min_interval_seconds: float | None,
    live_max_in_flight: int | None,
    live_keepalive_after_seconds: float | None,
    live_chunk_max_bytes: int | None,
    live_max_writes: int | None,
    live_vector_bucket_width: int | None,
    live_files_linger_seconds: float | None,
    live_files_max_in_flight: int | None,
    live_files_chunk_max_bytes: int | None,
    live_files_max_writes: int | None,
    live_files_ended_grace_seconds: float | None,
    live_files_max_buffer_bytes: int | None,
    live_events_linger_seconds: float | None,
    live_events_max_in_flight: int | None,
    live_events_max_writes: int | None,
    live_events_max_body_bytes: int | None,
    live_events_max_buffer: int | None,
    live_channels_linger_seconds: float | None,
    live_channels_max_in_flight: int | None,
    live_channels_max_writes: int | None,
    live_channels_chunk_max_bytes: int | None,
    live_channels_max_buffer_bytes: int | None,
    live_channels_descriptor_refresh_seconds: float | None,
):
    """Forward this bench's data artifacts to a central server (store-and-forward).

    Channels and events are batched: a channel stream or event writer sends once its
    pending data reaches the byte threshold or its oldest data reaches the age threshold
    (the ``--channel-flush-*`` / ``--event-flush-*`` options); ``--once`` flushes everything.
    The cloud channels page and ``/events`` therefore lag the bench by up to about a
    minute; the live run view does not.

    Forwards EVERY available artifact by default — the event WAL, closed channel
    segments, new file blobs (docs/22 Part B), and finished run Parquet +
    compacted per-run events artifacts (docs/36 P2). Nobody adds a flag to get a
    full upload; the ``--no-channels`` / ``--no-files`` / ``--no-runs`` flags
    exist only to LIMIT a pass. A store with nothing new no-ops.

    URL/token resolution falls through ``--url``/``--token`` →
    ``$TESTERKIT_SERVER_URL``/``$TESTERKIT_TOKEN`` → the project ``server.url`` /
    the global credential store a prior ``testerkit connect`` wrote — so
    after ``testerkit connect``, a bare ``testerkit forward`` needs neither.
    """
    from testerkit.data.data_dir import resolve_data_dir, resolve_server_token, resolve_server_url

    _refuse_old_variables()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    resolved_max_bytes = _resolve_max_bytes(max_bytes)
    policy = ForwardBatchPolicy.resolve(
        channel_flush_bytes=channel_flush_bytes,
        channel_flush_age_seconds=channel_flush_age_seconds,
        event_flush_bytes=event_flush_bytes,
        event_flush_age_seconds=event_flush_age_seconds,
    )
    use_cursor = not no_cursor
    if full_check and no_cursor:
        raise click.UsageError("--full-check uses the lists that --no-cursor ignores.")
    server = resolve_server_url(url)
    token = resolve_server_token(token)
    if not server:
        raise click.ClickException(
            "not connected — run `testerkit connect --url <web-app-url>` to enroll this "
            f"machine (it stores the direct backend URL to forward to). Or pass "
            f"--url / ${_URL_ENV} / set testerkit.yaml `server.url`."
        )
    if not token:
        raise click.ClickException(
            f"a machine token is required (--token, ${_TOKEN_ENV}, or `testerkit connect`)"
        )

    resolved = resolve_data_dir(Path(data_dir) if data_dir else None)
    if full_check:
        request_full_forward_check(resolved)
    events_dir = events_folder(resolved)
    cursor_path = events_dir / "_forward_cursor.json"
    channels_dir = channels_folder(resolved)
    channels_cursor_path = channels_dir / "_forward_cursor.json"
    files_dir = files_folder(resolved)
    files_cursor_path = files_dir / "_forward_cursor.json"
    runs_dir = runs_folder(resolved)
    runs_cursor_path = runs_dir / "_forward_cursor.json"
    log.info("forwarding %s → %s", events_dir, server)
    if channels:
        log.info("forwarding channel segments: %s → %s", channels_dir, server)
    if files:
        log.info("forwarding file blobs: %s → %s", files_dir, server)
    if runs:
        log.info("forwarding run Parquet: %s → %s", runs_dir, server)
    if runs and use_cursor:
        marks = _load_json(events_dir / _WATERMARKS_FILE)
        if "runs" in marks and FORWARD_RUNS_MARK not in marks:
            log.info(
                "from this version, runs saved through TesterKitClient are uploaded too: "
                "this first pass reads every date folder and sends those never sent"
            )
    if not use_cursor:
        log.info("stateless mode (--no-cursor): full re-forward, cursor files untouched")
    live_pusher: LivePusher | None = None
    files_live_pusher: FilesLivePusher | None = None
    events_live_pusher: EventsLivePusher | None = None
    channels_live_pusher: ChannelsLivePusher | None = None
    if live and not once:
        # Own daemon thread, own EventStore subscription + pool (docs/41 §3.1); a
        # failure here never touches the durable passes below.
        log.info("live push: %s → %s", resolved, server)
        live_settings = LiveSettings.resolve(
            linger_seconds=live_linger_seconds,
            max_in_flight=live_max_in_flight,
            keepalive_after_seconds=live_keepalive_after_seconds,
            chunk_max_bytes=live_chunk_max_bytes,
            max_writes=live_max_writes,
            vector_bucket_width=live_vector_bucket_width,
            cpu_share=live_cpu_share,
            max_gate_seconds=live_max_gate_seconds,
            min_interval_seconds=live_min_interval_seconds,
        )
        live_pusher = LivePusher(
            lambda push: _post_live(server, token, push, timeout=timeout_seconds),
            settings=live_settings,
        )
        live_pusher.start(lambda: EventStore(_data_dir=resolved))
        log.info("live events: %s → %s", events_dir, server)
        events_live_pusher = EventsLivePusher(
            lambda push: _post_live_events(server, token, push, timeout=timeout_seconds),
            durable_cursor=lambda: _load_cursor(cursor_path) if use_cursor else {},
            settings=LiveEventsSettings.resolve(
                linger_seconds=live_events_linger_seconds,
                max_in_flight=live_events_max_in_flight,
                max_writes=live_events_max_writes,
                max_body_bytes=live_events_max_body_bytes,
                max_buffer=live_events_max_buffer,
            ),
        )
        events_live_pusher.start(lambda: EventStore(_data_dir=resolved))
        if files:
            log.info("live files: %s → %s", files_dir, server)
            files_live_pusher = FilesLivePusher(
                lambda push: _post_live_files(server, token, push, timeout=timeout_seconds),
                files_dir,
                durable_sent=lambda: (
                    _load_files_cursor(files_cursor_path) if use_cursor else set()
                ),
                settings=LiveFilesSettings.resolve(
                    linger_seconds=live_files_linger_seconds,
                    max_in_flight=live_files_max_in_flight,
                    chunk_max_bytes=live_files_chunk_max_bytes,
                    max_writes=live_files_max_writes,
                    ended_grace_seconds=live_files_ended_grace_seconds,
                    max_buffer_bytes=live_files_max_buffer_bytes,
                ),
            )
            files_live_pusher.start(lambda: EventStore(_data_dir=resolved))
        if channels:
            log.info("live channels: %s → %s", channels_dir, server)
            channels_live_pusher = ChannelsLivePusher(
                lambda push: _post_live_channels(server, token, push, timeout=timeout_seconds),
                channels_dir,
                settings=LiveChannelsSettings.resolve(
                    linger_seconds=live_channels_linger_seconds,
                    max_in_flight=live_channels_max_in_flight,
                    chunk_max_bytes=live_channels_chunk_max_bytes,
                    max_writes=live_channels_max_writes,
                    max_buffer_bytes=live_channels_max_buffer_bytes,
                    descriptor_refresh_seconds=live_channels_descriptor_refresh_seconds,
                ),
            )
            channels_live_pusher.start()

    wal_scanner = WalScanner()
    channel_scanner = ChannelScanner()
    try:
        backoff_seconds = interval_seconds
        while True:
            try:
                result = _forward_all_once(
                    events_dir,
                    cursor_path,
                    channels_dir,
                    channels_cursor_path,
                    files_dir,
                    files_cursor_path,
                    runs_dir,
                    runs_cursor_path,
                    server,
                    token,
                    timeout=timeout_seconds,
                    channels=channels,
                    files=files,
                    runs=runs,
                    max_bytes=resolved_max_bytes,
                    use_cursor=use_cursor,
                    policy=policy,
                    flush_all=once,
                    wal_scanner=wal_scanner,
                    channel_scanner=channel_scanner,
                )
                backoff_seconds = interval_seconds  # reset after a clean pass
                disp = result.get("events")
                if disp is not None:
                    log.info(
                        "forwarded: inserted=%s deduped=%s rejected=%s",
                        disp.get("inserted"),
                        disp.get("deduped"),
                        len(disp.get("rejected_ids", [])),
                    )
                if "channels" in result:
                    log.info("forwarded channel segments: %s", result["channels"])
                if "files" in result:
                    log.info("forwarded file blobs: %s", result["files"])
                if "runs" in result:
                    log.info("forwarded run Parquet: %s", result["runs"])
            except (urllib.error.URLError, urllib.error.HTTPError, OSError, TimeoutError) as exc:
                # Transient — the cursor did NOT advance, so the batch re-sends next pass.
                log.warning("forward failed (will retry): %s", exc)
                if isinstance(exc, urllib.error.HTTPError):
                    exc.close()
                if once:
                    raise click.ClickException(f"forward failed: {exc}") from exc
                time.sleep(min(backoff_seconds, 60.0))
                backoff_seconds = min(backoff_seconds * 2, 60.0)
                continue
            if once:
                return
            time.sleep(interval_seconds)

    finally:
        if live_pusher is not None:
            live_pusher.stop()
        if files_live_pusher is not None:
            files_live_pusher.stop()
        if events_live_pusher is not None:
            events_live_pusher.stop()
        if channels_live_pusher is not None:
            channels_live_pusher.stop()
