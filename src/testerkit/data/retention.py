"""Data retention utilities for date-partitioned result directories."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from filelock import FileLock
from pydantic import BaseModel

from testerkit.config_errors import warn
from testerkit.data._append_file import (
    append_file_may_be_written,
    append_finished,
    header_says_may_be_written,
    read_append,
    read_to_its_end,
)
from testerkit.data._catalog_keys import CONTENT_FOLDER, FILE_URI_SCHEME
from testerkit.data._events_prune import prune_events_index
from testerkit.data._index_epoch import all_run_files, run_files, runs_scan_roots
from testerkit.data._run_refusals import RefusalReason, unreadable_run
from testerkit.data._runs_prune import prune_runs_index
from testerkit.data.backends.parquet import RunFileUnreadable, extract_refs
from testerkit.data.channels.models import SEGMENT_STEM_RE, segment_stream_stem
from testerkit.data.data_dir import channels_folder, events_folder, files_folder, runs_folder
from testerkit.data.duckdb_manager import DuckDBDaemonManager
from testerkit.data.index_wait import PYTHON, current_policy, using
from testerkit.data.runs_duckdb_manager import RunsDuckDBManager

_DURATION_RE = re.compile(r"^(\d+)d$")

# The forwarder's durable cursor file (docs/36 P2, testerkit-server docs/06
# F10: "the forwarder must own a 'forwarded' ledger retention consults") —
# same path/shape `testerkit.cli.forward_cmd._load_cursor`/`_save_cursor`
# read/write (``{writer_key: last_forwarded_offset}``). Read directly here
# (not imported from `forward_cmd`, a CLI-layer module) to avoid a
# data-layer → cli-layer dependency; the coupling is the on-disk file
# format/path convention, the same loose coupling `read_segments` already
# has with the WAL files themselves.
_FORWARD_CURSOR_NAME = "_forward_cursor.json"

# In the events cursor, ``unread:<folder>/<file>`` names a WAL file the forwarder could not read
# to its end, with the offset under which the server has all of it (``0``: none known), and
# ``unread:<folder>/`` a folder it could not list. The entry goes once the file was read to its end
# and the server has all of it.
FORWARD_UNREAD_PREFIX = "unread:"

# The uploader's files, read the same way (the on-disk format is the coupling): the sent list
# lives beside the runs, the per-store watermarks beside the events, and the runs the server set
# aside in a log beside the sent list.
_FORWARD_WATERMARKS_NAME = "_forward_watermarks.json"
_FORWARD_CONFLICTS_NAME = "_forward_conflicts.jsonl"
# Beside the channels list: the numbers below a stream's sent number that did not arrive, files
# that could not be read when their turn came (``skipped``) and files the server did not take
# when they were sent later (``dropped``). A file of its own, because an earlier version
# rewrites the list with its own fields only.
FORWARD_PASSED_OVER_NAME = "_forward_passed_over.json"

# The watermarks file also holds a change token: a pass reads it when it takes its windows and
# advances a mark only if it is unchanged, so a full check requested meanwhile is not undone.
FORWARD_WATERMARKS_NAME = _FORWARD_WATERMARKS_NAME
FORWARD_TOKEN_KEY = "check_token"
# The watermark of the runs pass covers every run folder. TesterKit 0.7 kept one under "runs"
# for the old folder alone, so a pass without this one reads every date folder once.
FORWARD_RUNS_MARK = "run_files"
# TesterKit 0.7 searched only the local folder for files and recorded that under "files", so a
# configured files backend is searched in full once under a name of its own.
FORWARD_FILES_MARK = "stored_files"
# Earlier versions dropped channel streams from the sent list and recorded the watermark under
# "channels", so one pass reads every date folder once and completes the list.
FORWARD_CHANNELS_MARK = "listed_channels"
FORWARD_STORES = (
    "events",
    "channels",
    "files",
    "runs",
    FORWARD_RUNS_MARK,
    FORWARD_FILES_MARK,
    FORWARD_CHANNELS_MARK,
)
# The watermarks a pass over a store writes, under any version.
FORWARD_STORE_MARKS = {
    "channels": ("channels", FORWARD_CHANNELS_MARK),
    "files": ("files", FORWARD_FILES_MARK),
}
# In the watermarks file, what the uploader's passes said about a store: ``{store: false}`` once
# a pass included it, ``{store: true}`` while every pass has left it out (``--no-files``,
# ``--no-channels``). A store it does not name has no record.
FORWARD_LEFT_OUT_KEY = "left_out"
FORWARD_LOCK_SUFFIX = ".lock"
FORWARD_TEMP_PREFIX = "._fwd-"
# Every file the uploader keeps inside a data folder, by name; a copy of a data folder leaves
# these behind (they describe one bench's uploads) along with the lock and temp files.
FORWARD_RECORD_NAMES = frozenset(
    {
        _FORWARD_CURSOR_NAME,
        _FORWARD_WATERMARKS_NAME,
        _FORWARD_WATERMARKS_NAME + FORWARD_LOCK_SUFFIX,
        _FORWARD_CONFLICTS_NAME,
        FORWARD_PASSED_OVER_NAME,
    }
)


def is_forward_record(path: Path) -> bool:
    """Whether *path* is a file the uploader keeps in a data folder (records, lock, temp)."""
    return path.name in FORWARD_RECORD_NAMES or path.name.startswith(FORWARD_TEMP_PREFIX)


def request_full_forward_check(data_dir: Path) -> None:
    """Make the next forward pass of *data_dir* scan every date folder of all four stores.

    Clears each store's watermark to ``null`` (the key stays, so a bench that had watermarks
    still counts as uploading) and sets a new change token, under the file lock; a pass already
    running sees the token changed and does not write its watermarks back. A bench with no
    watermarks gets only the token, which does not make it an uploading bench. The sent lists
    are untouched, so the check sends only what is not listed.
    """
    marks_path = events_folder(data_dir) / _FORWARD_WATERMARKS_NAME
    marks_path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(marks_path) + FORWARD_LOCK_SUFFIX):
        marks = _read_json(marks_path)
        for store in FORWARD_STORES:
            if store in marks:
                marks[store] = None
        marks[FORWARD_TOKEN_KEY] = uuid.uuid4().hex
        fd, tmp = tempfile.mkstemp(
            dir=marks_path.parent, prefix=FORWARD_TEMP_PREFIX, suffix=".json"
        )
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(marks, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, marks_path)


# Why `data prune` keeps a run older than the cutoff.
KEPT_WAITING = "not on the upload list"
KEPT_SET_ASIDE = "set aside by the server"
KEPT_DAMAGED = "damaged, cannot be read"

# Why `data prune` keeps an event date folder older than the cutoff.
KEPT_EVENTS_UNREADABLE = "they hold a file that cannot be read to its end; waiting does not help"
KEPT_EVENTS_TOO_OLD = (
    "they hold a file written by a TesterKit too old to upload; waiting does not help"
)
KEPT_EVENTS_REJECTED = "they hold events the server rejected; waiting does not help"
KEPT_EVENTS_UNCONFIRMED = (
    "they had a file `testerkit forward` could not read, and the server has not confirmed "
    "it stored all of its events; if `testerkit forward` has run twice since, waiting does not help"
)
KEPT_EVENTS_BEING_WRITTEN = "they hold a file that is still being written"
KEPT_EVENTS_WAITING = "they hold events that `testerkit forward` has not sent"

# Why `data prune` keeps a file or a channel file older than the cutoff, where uploading is set up.
KEPT_NOT_SENT = "`testerkit forward` has not sent them"
KEPT_HALF_WRITTEN = "they cannot be read to their end (still being written, or damaged)"
# For event folders, files and channel files alike.
KEPT_RUN_NOT_SAVED = "they are from a run that has no saved run file"
KEPT_NOT_KNOWN = (
    "the events service could not say whether they are from a run that is not saved; "
    "try again later"
)
KEPT_UNFINISHED = "the recording was not finished"
KEPT_NOTES_UNREADABLE = "the notes on what did not arrive can't be read"
KEPT_NOT_TAKEN = "the server did not take them; `testerkit forward --full-check` tries again"


def parse_duration(s: str) -> timedelta:
    """Parse a duration string like '30d' into a timedelta.

    Only day-based durations are supported.

    Raises:
        ValueError: If the string doesn't match the expected format.
    """
    m = _DURATION_RE.match(s.strip())
    if not m:
        msg = f"Invalid duration '{s}'. Expected format: '<number>d' (e.g. '30d', '90d')"
        raise ValueError(msg)
    return timedelta(days=int(m.group(1)))


def _is_project_owned(path: Path) -> bool:
    """Return True if *path* is owned by the current project.

    A directory is project-owned if:
    1. It was explicitly set via ``data_dir`` in ``testerkit.yaml``, OR
    2. It is located under the project repo folder (CWD ancestors)

    Anything else (global default, arbitrary paths) is not owned.
    """
    resolved = path.resolve()

    from testerkit.connect import _find_project_config

    found = _find_project_config()
    if found:
        root, project = found
        if project.data_dir:
            explicit = (root / project.data_dir).resolve()
            try:
                resolved.relative_to(explicit)
                return True
            except ValueError:
                pass
        # Check if under the project repo folder
        try:
            resolved.relative_to(root.resolve())
            return True
        except ValueError:
            pass

    return False


def _load_forward_cursor(events_dir: Path) -> dict[str, int]:
    """The forwarder's ``{writer_key: last_forwarded_offset}`` cursor for
    ``events_dir``, or ``{}`` when missing/unreadable — which, combined with
    :func:`_why_events_kept`'s conservative default, means "nothing
    forwarded yet" (never a false "safe to prune"). Mirrors
    ``forward_cmd._load_cursor``'s tolerant parsing (a malformed file is
    treated as empty, not raised) without importing that CLI-layer module."""
    path = events_dir / _FORWARD_CURSOR_NAME
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    try:
        return {str(k): int(v) for k, v in raw.items()}
    except (TypeError, ValueError, AttributeError):
        return {}


def _why_events_kept(
    date_dir: Path,
    cursor: dict[str, int],
    rejected: set[str],
    runs_in: dict[Path, set[str]] | None = None,
) -> tuple[str, Path] | None:
    """Why the events date folder *date_dir* must be kept, with the file that says so (the
    folder when no file can be named), or ``None`` when every event in it is known to have
    reached the server.

    A file that cannot be read to its end holds events nobody can show were sent. An event
    the server rejected is not on it, although the cursor moves past it once a later event of
    the same writer is accepted. An event past the cursor was not sent. A folder with no rows
    has nothing to lose.

    ``runs_in``, when given, is filled with the run ids each file holds events of.
    """
    from testerkit.data.event_log import event_file_may_be_written, read_event_file

    found: dict[str, Path] = {}  # the first file for each reason
    try:
        # Listing raises on a folder that cannot be read; a glob would call it empty.
        for seg in sorted(p for p in date_dir.iterdir() if p.suffix == ".arrow"):
            table, complete = read_event_file(seg)
            if not complete:
                being_written = event_file_may_be_written(seg)
                found.setdefault(
                    KEPT_EVENTS_BEING_WRITTEN if being_written else KEPT_EVENTS_UNREADABLE, seg
                )
            if table is None or table.num_rows == 0:
                continue
            if runs_in is not None and "run_id" in table.column_names:
                if ids := {str(r) for r in table.column("run_id").unique().to_pylist() if r}:
                    runs_in[seg] = ids
            if "event_offset" not in table.column_names:
                found.setdefault(KEPT_EVENTS_TOO_OLD, seg)
                continue
            ids = table.column("id").to_pylist() if rejected else [None] * table.num_rows
            for writer_key, offset, event_id in zip(
                table.column("writer_key").to_pylist(),
                table.column("event_offset").to_pylist(),
                ids,
                strict=True,
            ):
                if str(event_id) in rejected:
                    found.setdefault(KEPT_EVENTS_REJECTED, seg)
                if offset is not None and offset > cursor.get(str(writer_key), -1):
                    found.setdefault(KEPT_EVENTS_WAITING, seg)
    except (OSError, ValueError, KeyError):
        return KEPT_EVENTS_UNREADABLE, date_dir
    unread = f"{FORWARD_UNREAD_PREFIX}{date_dir.name}/"
    for key in sorted(k for k in cursor if k.startswith(unread)):
        found.setdefault(KEPT_EVENTS_UNCONFIRMED, date_dir / key.removeprefix(unread))
    # What no wait or later run changes is said first.
    for reason in (
        KEPT_EVENTS_UNREADABLE,
        KEPT_EVENTS_TOO_OLD,
        KEPT_EVENTS_REJECTED,
        KEPT_EVENTS_UNCONFIRMED,
        KEPT_EVENTS_BEING_WRITTEN,
        KEPT_EVENTS_WAITING,
    ):
        if reason in found:
            return reason, found[reason]
    return None


# How long prune waits for an events service that just started to read its event files.
_EVENTS_WAIT_SECONDS = 20.0


@dataclass(frozen=True)
class _Unsaved:
    """What belongs to the runs that started and have no saved run file."""

    runs: set[str]
    sessions: set[str]
    files: set[str]  # the keys of the files their events link to
    # Sessions with an event file the service could not read: what they hold is not known.
    unread: set[str]


def _files_before(events_dir: Path, day: date) -> list[Path]:
    """The event files in the date folders older than *day*."""
    files: list[Path] = []
    for child in events_dir.iterdir():
        try:
            if child.is_dir() and date.fromisoformat(child.name) < day:
                files.extend(child.glob("*.arrow"))
        except ValueError:
            continue
    return sorted(files)


# An event file's name starts with its session id.
_SESSION_ID_LENGTH = len(str(uuid.UUID(int=0)))


class _UnsavedRuns:
    """The runs with no saved run file, as the events service knows them: asked once per
    prune, on first use, before any run file is read. A run saved meanwhile then counts as
    unsaved, and what is its stays.

    The service first reads what it has not read of the event files in date folders before
    *events_before*: a send may have failed, and then only the file has the event."""

    def __init__(self, data_dir: Path, events_before: date) -> None:
        self._data_dir = data_dir
        self._events_before = events_before
        self._asked = False
        self._answer: _Unsaved | None = None

    def get(self) -> _Unsaved | None:
        """``None`` when the service can't say, so that whatever may be theirs is kept."""
        if not self._asked:
            self._asked = True
            self._answer = self._ask()
        return self._answer

    def _ask(self) -> _Unsaved | None:
        events_dir = events_folder(self._data_dir)
        if not any(events_dir.glob("*/*.arrow")):  # no events, so no run that waits
            return _Unsaved(set(), set(), set(), set())
        # Lazy: the event store imports the data package.
        from testerkit.data.event_store import EventStore

        policy = current_policy() if current_policy().waits else PYTHON
        try:
            with using(policy):
                store = EventStore(_data_dir=self._data_dir)
                try:
                    old = _files_before(store.events_dir, self._events_before)
                    unread = store.files_not_taken(old) if old else []
                    # The query waits for the index; new files are read after it is built.
                    store.events_for_unmaterialized_runs(until_event_number=0)
                    deadline = time.monotonic() + _EVENTS_WAIT_SECONDS
                    while not store.caught_up():
                        if time.monotonic() >= deadline:
                            return None
                        time.sleep(0.1)
                    rows = store._unsaved_runs()
                finally:
                    store.close()
        except Exception as exc:  # noqa: BLE001 - not known is answered by keeping
            warn(f"The events service did not answer ({exc}): what may be of a run is kept.")
            return None
        return _Unsaved(
            runs={str(row["run_id"]) for row in rows},
            sessions={str(row["session_id"]) for row in rows},
            files={uri.removeprefix(FILE_URI_SCHEME) for row in rows for uri in row["files"] or []},
            unread={path.name[:_SESSION_ID_LENGTH] for path in unread},
        )


def _why_of_an_unsaved_run(
    unsaved: _Unsaved | None, session: str, *, linked: bool = False
) -> str | None:
    """Why what *session* holds is kept for a run with no saved run file, or ``None``.

    *session* is a session id, or the start of one. *linked* says such a run links to it.
    """
    if unsaved is None:
        return KEPT_NOT_KNOWN
    if linked or any(s.startswith(session) for s in unsaved.sessions):
        return KEPT_RUN_NOT_SAVED
    if any(s.startswith(session) for s in unsaved.unread):
        return KEPT_NOT_KNOWN
    return None


def prune_date_dirs(
    base_dir: Path,
    cutoff: date,
    *,
    dry_run: bool = False,
    skip_unforwarded: bool = False,
    removed_files: list[Path] | None = None,
    kept: dict[str, list[Path]] | None = None,
    unsaved: _UnsavedRuns | None = None,
) -> list[Path]:
    """Delete date-named subdirectories older than *cutoff*.

    Only directories whose name is a valid ISO date (YYYY-MM-DD) and
    predates *cutoff* are removed. Non-date directories are left untouched.

    ``skip_unforwarded`` (docs/36 P2; testerkit-server docs/06 F10 —
    "retention prunes whole date dirs; a pruned, not-yet-forwarded segment is
    silent loss"): when True, *base_dir* is treated as an events dir and a
    date dir that :func:`_why_events_kept` cannot show reached the server is
    PINNED, left in place even though it predates *cutoff*. A bench that has never run ``testerkit
    forward`` (no cursor file at all) pins every date dir, the safe default
    (nothing is ever known-forwarded, so nothing is ever silently lost) —
    retention then does nothing until forwarding starts, exactly like the
    channels/files reference-aware pruning already pins unreferenced-but-
    unproven data rather than guessing.

    It also keeps the files of a run that has no saved run file, sent or not, and deletes the
    other files of their folder.

    ``removed_files``, when given, is filled with the ``*.arrow`` files inside the
    directories that were (or would be) deleted, so the caller can tidy what indexes them.
    ``kept``, when given, is filled by reason with one entry for each pinned directory older than
    *cutoff*: the file that keeps it, or the directory when no file can be named.

    Raises:
        PermissionError: If *base_dir* is not owned by the current project.

    Returns:
        List of directories that were (or would be) deleted, and of the files deleted from
        a directory that is kept for another file.
    """
    if not _is_project_owned(base_dir):
        raise PermissionError(
            f"Refusing to prune: {base_dir}\n"
            "Only project-owned directories can be pruned (data_dir in testerkit.yaml "
            "or under the project repo folder)."
        )
    removed: list[Path] = []
    if not base_dir.is_dir():
        return removed
    cursor: dict[str, int] = {}
    rejected: set[str] = set()
    if skip_unforwarded:
        cursor = _load_forward_cursor(base_dir)
        # The uploader's set-aside log lives beside the runs, for runs and events alike.
        rejected = set_aside_ids(runs_folder(base_dir.parent) / _FORWARD_CONFLICTS_NAME, "event_id")
    old: list[Path] = []
    runs_in: dict[Path, set[str]] = {}
    for child in sorted(base_dir.iterdir()):
        if not child.is_dir():
            continue
        try:
            dir_date = date.fromisoformat(child.name)
        except ValueError:
            continue
        if dir_date >= cutoff:
            continue
        named: dict[Path, set[str]] = {}
        why = _why_events_kept(child, cursor, rejected, named) if skip_unforwarded else None
        if why is not None:
            if kept is not None:
                kept.setdefault(why[0], []).append(why[1])
            continue  # pinned — not known to be on the server, F10's guard
        old.append(child)
        runs_in.update(named)
    # The files that hold events of a run with no saved run file: its only record.
    held_back: set[Path] = set()
    reason = KEPT_RUN_NOT_SAVED
    if runs_in:
        answer = (unsaved or _UnsavedRuns(base_dir.parent, cutoff)).get()
        if answer is None:
            held_back, reason = set(runs_in), KEPT_NOT_KNOWN
        else:
            held_back = {seg for seg, ids in runs_in.items() if ids & answer.runs}
    for child in old:
        files = sorted(child.glob("*.arrow"))
        if held := [f for f in files if f in held_back]:
            if kept is not None:
                kept.setdefault(reason, []).append(held[0])
            gone = [f for f in files if f not in held_back]
            removed.extend(gone)
        else:
            gone = files
            removed.append(child)
        if removed_files is not None:
            removed_files.extend(gone)
        if not dry_run:
            if held:
                for f in gone:
                    f.unlink(missing_ok=True)
            else:
                shutil.rmtree(child)
    return removed


_SIDECAR_SUFFIX = ".meta.json"  # matches FileStore's per-blob sidecar


@dataclass
class PruneNotes:
    """What ``prune_all`` reports besides the files it removed."""

    # Runs older than the cutoff that were kept, by reason.
    kept_runs: dict[str, list[Path]] = field(default_factory=dict)
    # Runs older than the cutoff that were kept because this version can't show them.
    refused_runs: dict[RefusalReason, list[Path]] = field(default_factory=dict)
    # Run files that cannot be read. While any exist, files and channels pruning delete nothing.
    unreadable_runs: list[Path] = field(default_factory=list)
    # Event date folders older than the cutoff that were kept, by reason: one path for each, the
    # file that keeps it or the folder itself.
    kept_event_folders: dict[str, list[Path]] = field(default_factory=dict)
    # Files and channel files older than the cutoff that were kept, by reason.
    kept_files: dict[str, list[Path]] = field(default_factory=dict)
    kept_channels: dict[str, list[Path]] = field(default_factory=dict)


@dataclass
class _RunRefs:
    """What the run files reference, read once per prune from both run roots.

    Channel links are ``(channel name, 8-character session)`` pairs, the unquoted name a
    segment file carries. A run file that cannot be read references unknown data; it is listed
    in ``unreadable``, never counted as referencing nothing.
    """

    channels: set[tuple[str, str]]
    files: set[str]
    unreadable: list[Path]
    runs: set[str] = field(default_factory=set)  # the ids of the runs that have a file


class _RunRefsScan:
    """Reads the run files at most once, on first use, and shares the result."""

    def __init__(self, data_dir: Path, unsaved: _UnsavedRuns) -> None:
        self._data_dir = data_dir
        self._refs: _RunRefs | None = None
        self.unsaved = unsaved

    def get(self) -> _RunRefs:
        if self._refs is None:
            self._refs = _scan_run_refs(self._data_dir)
        return self._refs


def _scan_run_refs(data_dir: Path) -> _RunRefs:
    """Read every run file under both run roots (not the runs index, which is empty while it
    builds and has no row for a run it refused). It is a periodic maintenance op, off the hot
    path, so the O(runs) parquet scan is fine."""
    refs = _RunRefs(set(), set(), [])
    for pq_file in sorted(all_run_files(runs_folder(data_dir), strict=True)):
        try:
            channels, files = extract_refs(pq_file)
        except RunFileUnreadable:
            refs.unreadable.append(pq_file)
            continue
        refs.channels |= {(name, session[:8]) for name, session in channels}
        refs.files |= files
        refs.runs.add(_run_id_in(pq_file) or "")
    return refs


def _blocked_by_unreadable_runs(refs: _RunRefs, notes: PruneNotes | None) -> bool:
    """Whether an unreadable run file stops channels and files pruning (names the files in
    *notes*). The one place that decides what an unreadable run means for them: for now,
    nothing is deleted."""
    if not refs.unreadable:
        return False
    if notes is not None:
        for path in refs.unreadable:
            if path not in notes.unreadable_runs:
                notes.unreadable_runs.append(path)
    return True


class ChannelsPassedOver(BaseModel):
    """``FORWARD_PASSED_OVER_NAME``, beside the channels cursor: per stream, the numbers that
    did not arrive. ``skipped``: files that could not be read when their turn came, tried
    again by each pass. ``dropped``: files the server did not take when they were sent later,
    tried again by a full check."""

    skipped: dict[str, list[int]]
    dropped: dict[str, list[int]]


def read_passed_over(data_dir: Path) -> ChannelsPassedOver | None:
    """The uploader's notes on what did not arrive; ``None`` when they can't be read. No file
    means nothing was noted, unless a pass of this version has finished: it writes the file."""
    path = channels_folder(data_dir) / FORWARD_PASSED_OVER_NAME
    try:
        return ChannelsPassedOver.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        marks = _read_json(events_folder(data_dir) / _FORWARD_WATERMARKS_NAME)
        if FORWARD_CHANNELS_MARK in marks:
            return None
        return ChannelsPassedOver(skipped={}, dropped={})
    except (OSError, ValueError):
        return None


class _SentChannels:
    """The channel files on the uploader's sent list. Nothing else counts as sent.

    The list holds, for each stream, the number up to which it was sent; the numbers below it
    that did not arrive are in ``FORWARD_PASSED_OVER_NAME``.
    """

    def __init__(self, data_dir: Path) -> None:
        folder = channels_folder(data_dir)
        cursor = _read_json(folder / _FORWARD_CURSOR_NAME)
        self._streams: dict = cursor.get("streams") or {}
        self._positions: dict = cursor.get("positions") or {}
        self._paths = set(cursor.get("sent") or [])  # the list in its older form
        passed = read_passed_over(data_dir)
        self._notes_unreadable = passed is None
        self._skipped, self._dropped = (
            {(stream, seq) for stream, seqs in noted.items() for seq in seqs}
            for noted in ((passed.skipped, passed.dropped) if passed else ({}, {}))
        )

    def why_kept(self, segment: Path) -> str | None:
        """Why *segment* does not count as sent, or ``None`` when it does."""
        if self._notes_unreadable:
            return KEPT_NOTES_UNREADABLE  # any of them may be one that did not arrive
        day = segment.parent.name
        m = SEGMENT_STEM_RE.match(segment.stem)
        if m is None:
            return KEPT_NOT_SENT
        stream, seq = f"{day}/{segment_stream_stem(m)}", int(m["seq"] or 0)
        if (stream, seq) in self._dropped:
            return KEPT_NOT_TAKEN
        listed = seq <= self._streams.get(stream, -1) and (stream, seq) not in self._skipped
        # The uploader stays at the end of a file its writer left without ending it.
        listed = listed or (
            seq == self._streams.get(stream, -1) + 1
            and (stream, seq) not in self._skipped
            and self._positions.get(stream, 0) >= segment.stat().st_size
        )
        return None if listed or f"{day}/{segment.name}" in self._paths else KEPT_NOT_SENT


def _read_to_its_end(segment: Path) -> bool:
    """Whether the channel file is finished and all of it reads."""
    try:
        over = header_says_may_be_written(segment) is False  # before the read
        found = read_append(segment)
        if found is None:
            return False
        if found.closed:
            return True
        return append_finished(segment, found, over) and read_to_its_end(segment, found)
    except OSError:
        return False


def _prune_channels_ref_aware(
    data_dir: Path,
    cutoff: date,
    *,
    dry_run: bool,
    scan: _RunRefsScan | None = None,
    notes: PruneNotes | None = None,
) -> list[Path]:
    """Prune *unreferenced* channel segments older than *cutoff*; pin referenced ones.

    A file its writer may still add to is kept; one whose writer ended without ending it is
    finished, and ages out like any other.

    Reference-aware retention (the lakehouse VACUUM model): a channel slice a run
    references is evidence and is kept — its ``channel://`` ref stays valid, no
    copy. Unreferenced slices age out. Replaces the old copy-on-prune
    (``materialize_channel_refs``), which duplicated referenced data into FileStore.
    Returns the segment files removed (a now-empty date dir is removed too).

    Where channels go to a server (:func:`_goes_to_server`), a segment is also kept unless it can be
    read to its end and the uploader has sent it; ``notes`` lists those by reason.

    The links are read from the run files in both run folders. A run file that cannot be
    read makes what it references unknown, so nothing is deleted: the files are listed in
    ``notes`` and the result is empty.
    """
    channels_dir = channels_folder(data_dir)
    if not _is_project_owned(channels_dir):
        raise PermissionError(
            f"Refusing to prune: {channels_dir}\n"
            "Only project-owned directories can be pruned (data_dir in testerkit.yaml "
            "or under the project repo folder)."
        )
    removed: list[Path] = []
    if not channels_dir.is_dir():
        return removed

    # Candidate segments in old date dirs, parsed to (channel_id, session_short).
    old: dict[Path, list[tuple[Path, str, str]]] = {}
    for child in sorted(channels_dir.iterdir()):
        if not child.is_dir():
            continue
        try:
            if date.fromisoformat(child.name) >= cutoff:
                continue
        except ValueError:
            continue
        segs: list[tuple[Path, str, str]] = []
        for seg in sorted(child.glob("*.arrow")):
            m = SEGMENT_STEM_RE.match(seg.stem)
            if m:
                segs.append((seg, m["name"], m["session"]))
        old[child] = segs

    if not old:
        return removed

    scan = scan or _RunRefsScan(data_dir, _UnsavedRuns(data_dir, cutoff))
    unsaved = scan.unsaved.get()  # before the run files are read
    refs = scan.get()
    if _blocked_by_unreadable_runs(refs, notes):
        return removed
    referenced = refs.channels
    sent = _SentChannels(data_dir) if _goes_to_server(data_dir, "channels") else None

    for date_dir, segs in old.items():
        for seg, cid, sess in segs:
            if (cid, sess) in referenced:
                continue  # pinned — a run references this slice (evidence)
            if why := _why_of_an_unsaved_run(unsaved, sess):
                if notes is not None:
                    notes.kept_channels.setdefault(why, []).append(seg)
                continue
            if append_file_may_be_written(seg):  # its writer may go on into it
                if notes is not None:
                    notes.kept_channels.setdefault(KEPT_HALF_WRITTEN, []).append(seg)
                continue
            if sent is not None:
                reason = sent.why_kept(seg) if _read_to_its_end(seg) else KEPT_HALF_WRITTEN
                if reason is not None:
                    if notes is not None:
                        notes.kept_channels.setdefault(reason, []).append(seg)
                    continue
            removed.append(seg)
            if not dry_run:
                seg.unlink(missing_ok=True)
        # Drop the date dir only if every segment was unreferenced + pruned.
        if not dry_run and date_dir.is_dir() and not any(date_dir.iterdir()):
            date_dir.rmdir()
    return removed


def _prune_inline_leftovers(files_dir: Path, cutoff: date, *, dry_run: bool) -> list[Path]:
    """Prune launch-carried sequence/profile files older than *cutoff*.

    The launcher deletes them when the run ends; one that stopped mid-run left them behind.
    """
    removed: list[Path] = []
    for folder in sorted((files_dir / "_inline").glob("*")):
        if datetime.fromtimestamp(folder.stat().st_mtime, UTC).date() >= cutoff:
            continue
        removed += sorted(p for p in folder.rglob("*") if p.is_file())
        if not dry_run:
            shutil.rmtree(folder, ignore_errors=True)
    return removed


# What a save into the content folder that was killed leaves beside its destination
# (``BlobBackend.stage_path``).
_PART_FILE = re.compile(r"\.part-[0-9a-f]{8}(\.[^.]+)?$")


def _prune_part_files(files_dir: Path, *, dry_run: bool) -> list[Path]:
    """Remove the part files of the content folder's saves that stopped: those not written
    to for a day. A save there takes seconds. A part file in a date folder can be a recording
    that is still going on, and ages out with its folder like any other file."""
    old = (datetime.now(UTC) - timedelta(days=1)).timestamp()
    removed: list[Path] = []
    for part in sorted((files_dir / CONTENT_FOLDER).glob("*.part-*")):
        # A file with a sidecar is a saved file that only looks like one.
        if not _PART_FILE.search(part.name) or part.with_name(part.name + _SIDECAR_SUFFIX).exists():
            continue
        try:
            if not part.is_file() or part.stat().st_mtime >= old:
                continue
            if not dry_run:
                part.unlink()
        except OSError:
            continue  # gone meanwhile, or a process still has it open
        removed.append(part)
    return removed


def _is_package_list_of(blob: Path, runs: set[str]) -> bool:
    """Whether *blob* is the package list of one of *runs*. No run links to its list: the
    file's own record names the run."""
    # Lazy: the execution package imports the data package.
    from testerkit.execution.run_config import PACKAGES_NAME

    meta = _read_json(blob.with_name(blob.name + _SIDECAR_SUFFIX))
    return (meta.get("attributes") or {}).get("kind") == PACKAGES_NAME and meta.get(
        "run_id"
    ) in runs


def _prune_files_ref_aware(
    data_dir: Path,
    cutoff: date,
    *,
    dry_run: bool,
    exts: frozenset[str] | None = None,
    notes: PruneNotes | None = None,
    scan: _RunRefsScan | None = None,
) -> list[Path]:
    """Prune *unreferenced* files older than *cutoff*; pin referenced ones.

    Reference-aware retention for the files store (mirrors channels): a file a run
    references is evidence and is kept (its ``file://`` ref stays valid — no copy);
    unreferenced files (orphan streams, runless sessions) age out. The ``.meta.json``
    sidecar is removed with its blob. ``exts`` (lowercase, no dot) restricts pruning to
    those file types — tiered retention (e.g. age out ``tdms`` raw, keep ``png`` evidence).
    Returns the files removed.

    Where files go to a server (:func:`_goes_to_server`), a file that is not on the uploader's
    sent list is also kept, and listed in ``notes``.

    A run file that cannot be read makes what it references unknown, so nothing is deleted:
    the unreadable files are listed in ``notes`` and the result is empty.
    """
    files_dir = files_folder(data_dir)
    if not _is_project_owned(files_dir):
        raise PermissionError(
            f"Refusing to prune: {files_dir}\n"
            "Only project-owned directories can be pruned (data_dir in testerkit.yaml "
            "or under the project repo folder)."
        )
    removed: list[Path] = []
    if not files_dir.is_dir():
        return removed
    scan = scan or _RunRefsScan(data_dir, _UnsavedRuns(data_dir, cutoff))
    unsaved = scan.unsaved.get()  # before the run files are read
    refs = scan.get()
    if _blocked_by_unreadable_runs(refs, notes):
        return removed
    if exts is None:
        removed += _prune_inline_leftovers(files_dir, cutoff, dry_run=dry_run)
        removed += _prune_part_files(files_dir, dry_run=dry_run)
    referenced = refs.files
    sent: set[str] | None = None
    if _goes_to_server(data_dir, "files"):
        sent = set(_read_json(files_dir / _FORWARD_CURSOR_NAME).get("sent_uris", []))

    for date_dir in sorted(files_dir.iterdir()):
        if not date_dir.is_dir():
            continue
        try:
            if date.fromisoformat(date_dir.name) >= cutoff:
                continue
        except ValueError:
            continue
        for blob in sorted(date_dir.rglob("*")):
            if not blob.is_file() or blob.name.endswith(_SIDECAR_SUFFIX):
                continue
            if exts is not None and blob.suffix.lstrip(".").lower() not in exts:
                continue  # type filter — keep other file types (tiered retention)
            key = blob.relative_to(files_dir).as_posix()
            if key in referenced:
                continue  # pinned — a run references this file (evidence)
            if _is_package_list_of(blob, refs.runs):
                continue
            # ``{date}/{session}/...``: no run file yet links to what an unsaved run holds.
            session = blob.relative_to(files_dir).parts[1]
            linked = unsaved is not None and key in unsaved.files
            if why := _why_of_an_unsaved_run(unsaved, session, linked=linked):
                if notes is not None:
                    notes.kept_files.setdefault(why, []).append(blob)
                continue
            if sent is not None and FILE_URI_SCHEME + key not in sent:
                if notes is not None:
                    finished = blob.with_name(blob.name + _SIDECAR_SUFFIX).exists()
                    reason = KEPT_NOT_SENT if finished else KEPT_UNFINISHED
                    notes.kept_files.setdefault(reason, []).append(blob)
                continue
            removed.append(blob)
            if not dry_run:
                blob.unlink(missing_ok=True)
                blob.with_name(blob.name + _SIDECAR_SUFFIX).unlink(missing_ok=True)
        if not dry_run:  # clean up now-empty session + date dirs
            for sub in sorted(date_dir.glob("*"), reverse=True):
                if sub.is_dir() and not any(sub.iterdir()):
                    sub.rmdir()
            if date_dir.is_dir() and not any(date_dir.iterdir()):
                date_dir.rmdir()
    return removed


def _read_json(path: Path) -> dict:
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def set_aside_ids(conflicts_path: Path, key: str) -> set[str]:
    """What the server set aside, from the uploader's ``_forward_conflicts.jsonl``: the run
    ids (``key="run_id"``) or the rejected events' ids (``"event_id"``). One JSON record per
    line; a torn last line is skipped."""
    ids: set[str] = set()
    try:
        lines = conflicts_path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return ids
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and record.get(key):
            ids.add(str(record[key]))
    return ids


@dataclass
class _UploadState:
    """What the uploader has recorded about the runs it handled."""

    sent: set[tuple[str, str]]  # (run_id, content hash) pairs the server has
    set_aside: set[str]  # run ids the server set aside


def _upload_state(data_dir: Path) -> _UploadState | None:
    """The uploader's records, or ``None`` when uploading was never set up here (none of its
    records exists: the four stores' cursors, the set-aside log, watermarks for any store, and
    the record of the stores a pass included or left out, which is there also when no upload
    got through; a watermarks file holding only a change token does not count).

    A run is known to have reached the server only when its ``(run_id, hash)`` is in the sent
    list; no date folder is assumed finished.
    """
    cursor_path = runs_folder(data_dir) / _FORWARD_CURSOR_NAME
    marks_path = events_folder(data_dir) / _FORWARD_WATERMARKS_NAME
    conflicts_path = runs_folder(data_dir) / _FORWARD_CONFLICTS_NAME
    uploader_files = [
        *(
            folder(data_dir) / _FORWARD_CURSOR_NAME
            for folder in (runs_folder, events_folder, channels_folder, files_folder)
        ),
        conflicts_path,
    ]
    marks = _read_json(marks_path)
    has_marks = any(key in marks for key in (*FORWARD_STORES, FORWARD_LEFT_OUT_KEY))
    if not has_marks and not any(f.exists() for f in uploader_files):
        return None
    sent = {(str(r), str(h)) for r, h in _read_json(cursor_path).get("sent_runs", [])}
    return _UploadState(sent, set_aside_ids(conflicts_path, "run_id"))


def _goes_to_server(data_dir: Path, store: str) -> bool:
    """Whether prune must keep what of *store* was not sent: uploading is set up, and the
    store is not one every upload pass was told to leave out. A sent list or a watermark of
    the store shows that some pass did send it, whatever the record says."""
    if _upload_state(data_dir) is None:
        return False
    marks = _read_json(events_folder(data_dir) / _FORWARD_WATERMARKS_NAME)
    if (marks.get(FORWARD_LEFT_OUT_KEY) or {}).get(store) is not True:
        return True
    folder = {"channels": channels_folder, "files": files_folder}[store](data_dir)
    return (folder / _FORWARD_CURSOR_NAME).exists() or any(
        key in marks for key in FORWARD_STORE_MARKS[store]
    )


def _why_kept(run_file: Path, *, state: _UploadState) -> str | None:
    """Why an uploading bench must keep *run_file*, or ``None`` when it is safe to delete."""
    try:
        data = run_file.read_bytes()
        run_ids = pq.read_table(io.BytesIO(data), columns=["run_id"]).column("run_id").to_pylist()
    except (OSError, pa.ArrowException):
        return KEPT_DAMAGED
    run_id = next((str(v) for v in run_ids if v), None)
    if run_id is None:
        return KEPT_DAMAGED
    if run_id in state.set_aside:
        return KEPT_SET_ASIDE  # the sent list also records these, so check this first
    if (run_id, hashlib.sha256(data).hexdigest()) in state.sent:
        return None
    return KEPT_WAITING


def _refused_in_index(data_dir: Path) -> dict[Path, RefusalReason]:
    """The run files the runs index refused, once it has read every run file. Only the index
    knows a run it could not add."""
    # Lazy: the query layer imports the data package.
    from testerkit.analysis.runs_query import RunsQuery

    # A half-read index would miss refused runs, so a screen waits here too.
    policy = current_policy() if current_policy().waits else PYTHON
    with using(policy), RunsQuery(_data_dir=data_dir) as q:
        return {
            Path(run.file_path).resolve(): run.reason
            for run in q.refused_runs()
            if run.reason is not RefusalReason.NOT_SAVED  # there is no file to prune
        }


def _run_id_in(run_file: Path) -> str | None:
    try:
        ids = pq.read_table(run_file, columns=["run_id"]).column("run_id").to_pylist()
    except (OSError, pa.ArrowException):
        return None
    return next((str(v) for v in ids if v), None)


def _remove_run_file(run_file: Path, date_folder: Path, *, dry_run: bool) -> None:
    if not dry_run:
        run_file.unlink(missing_ok=True)
        _remove_empty_subfolders(run_file, date_folder)


def _remove_empty_date_folder(folder: Path, *, dry_run: bool) -> None:
    if not dry_run and folder.is_dir() and not any(folder.iterdir()):
        if folder.is_symlink():
            folder.unlink()  # left, the emptied link would stop the next prune
        else:
            folder.rmdir()


def _remove_empty_subfolders(removed: Path, date_folder: Path) -> None:
    """Remove the folders between a removed run file and its date folder that are now empty."""
    for folder in removed.parents:
        if folder == date_folder or any(folder.iterdir()):
            return
        folder.rmdir()


def _prune_runs(
    data_dir: Path,
    cutoff: date,
    *,
    dry_run: bool,
    notes: PruneNotes | None = None,
    refused: bool = False,
) -> list[Path]:
    """Prune run files in date folders older than *cutoff*, from every run folder
    (:func:`runs_scan_roots`).

    A run this version can't show is kept and listed in ``notes``; with ``refused``, only
    those runs are deleted. A bench that never uploads prunes by age. A bench that uploads
    keeps a run unless it is known to have reached the server (see :func:`_upload_state`);
    what it keeps is listed by reason in ``notes``. Removed runs also leave the runs index.
    Returns the run files removed.
    """
    runs_dir = runs_folder(data_dir)
    if not _is_project_owned(runs_dir):
        raise PermissionError(
            f"Refusing to prune: {runs_dir}\n"
            "Only project-owned directories can be pruned (data_dir in testerkit.yaml "
            "or under the project repo folder)."
        )
    state = _upload_state(data_dir)
    in_index: dict[Path, RefusalReason] | None = None  # read once, before anything goes
    removed: list[Path] = []
    # Files refused as "not added": one may be a second copy of a run that is removed here.
    not_added: list[tuple[Path, Path]] = []
    removed_runs: set[str] = set()
    failed = False
    try:
        for root in runs_scan_roots(runs_dir):
            if not root.is_dir():
                continue
            for folder in sorted(root.iterdir()):
                if not folder.is_dir():
                    continue
                try:
                    if date.fromisoformat(folder.name) >= cutoff:
                        continue
                except ValueError:
                    continue  # not a date folder
                for run_file in sorted(run_files(folder, strict=True)):
                    if in_index is None:
                        in_index = _refused_in_index(data_dir)
                    refusal = in_index.get(run_file.resolve())
                    if refusal is None and (unreadable := unreadable_run(run_file)):
                        refusal = unreadable[0]
                    if refused and run_file.resolve() not in in_index:
                        # Not in the list of refused runs: it may only be unreadable right now.
                        continue
                    if refusal is RefusalReason.OTHER and not refused:
                        not_added.append((run_file, folder))
                        continue
                    if refusal is not None and not refused:
                        if notes is not None:
                            notes.refused_runs.setdefault(refusal, []).append(run_file)
                        continue
                    reason = None if state is None else _why_kept(run_file, state=state)
                    if reason is not None:
                        if notes is not None:
                            notes.kept_runs.setdefault(reason, []).append(run_file)
                        continue
                    if RefusalReason.OTHER in in_index.values():
                        removed_runs.add(_run_id_in(run_file) or "")
                    _remove_run_file(run_file, folder, dry_run=dry_run)
                    removed.append(run_file)
                _remove_empty_date_folder(folder, dry_run=dry_run)
        # The second copy of a removed run goes with it, by the same upload rule.
        for run_file, folder in not_added:
            run_id = _run_id_in(run_file)
            if run_id is None or run_id not in removed_runs:
                if notes is not None:
                    notes.refused_runs.setdefault(RefusalReason.OTHER, []).append(run_file)
                continue
            reason = None if state is None else _why_kept(run_file, state=state)
            if reason is not None:
                if notes is not None:
                    notes.kept_runs.setdefault(reason, []).append(run_file)
                continue
            _remove_run_file(run_file, folder, dry_run=dry_run)
            removed.append(run_file)
            _remove_empty_date_folder(folder, dry_run=dry_run)
    except BaseException:
        failed = True
        raise
    finally:
        # Tell the index about what was removed even when a later deletion failed.
        if not dry_run:
            try:
                prune_runs_index(runs_dir, removed)
            except Exception as exc:
                if not failed:
                    raise
                warn(f"Runs index not updated after the failed prune: {exc}", stacklevel=2)
    return removed


def prune_all(
    data_dir: Path,
    older_than: str,
    *,
    data_types: tuple[str, ...] = ("channels", "files", "events"),
    dry_run: bool = False,
    exts: frozenset[str] | None = None,
    notes: PruneNotes | None = None,
    refused: bool = False,
) -> dict[str, list[Path]]:
    """Prune date-partitioned data under *data_dir*, reference-aware for channels + files.

    Channels and files use reference-aware retention: a slice/file a run references
    is pinned (kept; its ``channel://``/``file://`` ref stays valid — no copy),
    unreferenced data ages out. Where uploading is set up, a slice or file that was not
    uploaded is kept too. Events prune whole date dirs older than the cutoff,
    EXCEPT a date dir holding any WAL segment the forwarder hasn't sent yet
    (``skip_unforwarded`` — docs/36 P2, testerkit-server docs/06 F10) — pinned
    until forwarded, never silently lost. Runs, when named, are pruned last: a run
    still on disk keeps the channel slices and files it references. A bench that never
    uploads prunes runs by age; one that uploads keeps every run it cannot show reached
    the server (see ``_prune_runs``), and ``notes`` lists them by reason. A run this version
    can't show is kept unless ``refused``, which deletes those runs and no other.

    Args:
        data_dir: Root results directory.
        older_than: Duration string (e.g. '30d').
        data_types: Which subdirectories to prune.
        dry_run: If True, report but don't delete.
        exts: Limit file pruning to these extensions.
        notes: Filled with the runs kept and the unreadable run files that stopped file pruning.
        refused: Delete only the runs this version can't show; ``data_types`` is ``("runs",)``.

    Raises:
        ValueError: If ``refused`` is given with another store than runs.
        PermissionError: If *data_dir* is not project-owned, or a run folder cannot be
            read (nothing is deleted then).

    Returns:
        Dict mapping subdirectory name to the list of pruned paths (segment files
        for channels; date dirs for others).
    """
    if not _is_project_owned(data_dir):
        raise PermissionError(
            f"Refusing to prune: {data_dir}\n"
            "Only project-owned directories can be pruned (data_dir in testerkit.yaml "
            "or under the project repo folder)."
        )
    if refused and set(data_types) != {"runs"}:
        raise ValueError("refused applies to runs only")
    # Cutoff in UTC to match the UTC-partitioned date dirs the stores write.
    cutoff = datetime.now(UTC).date() - parse_duration(older_than)
    if {"channels", "files", "runs"} & set(data_types):
        # Before anything is deleted: every run folder can be read.
        all_run_files(runs_folder(data_dir), strict=True)
    if not dry_run:  # an older program deletes nothing that a newer service lists
        if "events" in data_types:
            DuckDBDaemonManager(events_folder(data_dir)).refuse_newer_running()
        if "runs" in data_types:
            RunsDuckDBManager(runs_folder(data_dir)).refuse_newer_running()
    result: dict[str, list[Path]] = {}
    # One answer on unsaved runs for every store, and one read of the run files.
    unsaved = _UnsavedRuns(data_dir, cutoff)
    scan = _RunRefsScan(data_dir, unsaved)
    for subdir in sorted(data_types, key=lambda name: name == "runs"):
        if subdir == "channels":
            result["channels"] = _prune_channels_ref_aware(
                data_dir, cutoff, dry_run=dry_run, scan=scan, notes=notes
            )
        elif subdir == "files":
            result["files"] = _prune_files_ref_aware(
                data_dir, cutoff, dry_run=dry_run, exts=exts, notes=notes, scan=scan
            )
        elif subdir == "runs":
            result["runs"] = _prune_runs(
                data_dir, cutoff, dry_run=dry_run, notes=notes, refused=refused
            )
        elif subdir == "events":
            event_files: list[Path] = []
            failed = False
            try:
                result["events"] = prune_date_dirs(
                    events_folder(data_dir),
                    cutoff,
                    dry_run=dry_run,
                    skip_unforwarded=True,
                    removed_files=event_files,
                    kept=None if notes is None else notes.kept_event_folders,
                    unsaved=unsaved,
                )
            except BaseException:
                failed = True
                raise
            finally:
                # Tell the index even when a later deletion failed; sessions with a file
                # left at rest keep their rows.
                if not dry_run:
                    try:
                        prune_events_index(events_folder(data_dir), event_files)
                    except Exception as exc:
                        if not failed:
                            raise
                        warn(
                            f"Events index not updated after the failed prune: {exc}",
                            stacklevel=2,
                        )
        else:
            result[subdir] = prune_date_dirs(data_dir / subdir, cutoff, dry_run=dry_run)
    return result
