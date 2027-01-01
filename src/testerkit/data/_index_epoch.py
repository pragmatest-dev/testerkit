"""Store-agnostic derived-index epoch primitives (#53 P1/P4/P5, extracted #64).

Shared spine for every DuckDB-backed derived index (runs today; events/channels/
files adopt this later). See ``docs/_internal/explorations/derived-index-versioning.md``
§3 (content-addressed filenames — "the filename is the gate, the in-file
``_index_meta`` is provenance") and §6 (the ``_epochs.json`` last-access ledger).

Everything here is deliberately ignorant of any one store's projection shape:
it takes fingerprints, provenance strings, and schema-building callables as
plain arguments rather than computing them. A store's daemon module (e.g.
``_runs_duckdb_daemon.py``) owns the store-SPECIFIC half — its own projection
fingerprint, its own ``_ensure_schema`` DDL — and calls into these primitives
with that state injected.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from datetime import time as time_of_day
from pathlib import Path, PurePath, PureWindowsPath
from typing import Any, NamedTuple

import duckdb

from testerkit.data._daemon_lifecycle import daemon_duckdb_config

logger = logging.getLogger(__name__)


def index_file_name(fingerprint: str) -> str:
    """The content-addressed index filename for a full 64-char *fingerprint*.

    A 12-char hex prefix is used in the name (birthday-safe past ~77k files —
    8 would already do); the full digest lives inside the file as provenance
    (:func:`stamp_index_meta`).
    """
    return f"_index.{fingerprint[:12]}.duckdb"


def read_index_meta(conn: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """Read the stored provenance as a dict; ``{}`` when ``_index_meta`` is
    absent (a pre-epoch index, or a build that never reached this table)."""
    try:
        rows = conn.execute("SELECT key, value FROM _index_meta").fetchall()
    except duckdb.Error:
        return {}
    return {str(k): str(v) for k, v in rows}


def stamp_index_meta(
    conn: duckdb.DuckDBPyConnection,
    *,
    testerkit_version: str,
    schema_version: str,
    fingerprint: str,
    extra: dict[str, str] | None = None,
) -> None:
    """Write this build's provenance into ``_index_meta`` and mark it complete.

    Kept OUT of any store's schema-DDL function (it is versioning metadata,
    not projection shape, so it must not feed its own fingerprint). The
    build-complete marker (``built_at``) is written in a separate, LAST
    statement — DuckDB autocommits each ``execute()`` — so a crash between
    the provenance insert and this one leaves ``built_at`` absent, which
    :func:`open_index` reads as an incomplete build on the next open.
    Idempotent upsert — safe to call on every (re)build.

    Provenance is taken as explicit arguments (never computed here) so this
    stays store-agnostic — each store's daemon supplies its own
    ``(testerkit_version, schema_version, fingerprint)`` triple. *extra* holds
    any further provenance pairs a store records (the runs index's
    ``derivation_fingerprint``).
    """
    conn.execute("CREATE TABLE IF NOT EXISTS _index_meta (key VARCHAR PRIMARY KEY, value VARCHAR)")
    conn.execute(
        "INSERT INTO _index_meta (key, value) VALUES "
        "('testerkit_version', ?), ('schema_version', ?), ('projection_fingerprint', ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        [testerkit_version, schema_version, fingerprint],
    )
    for key, value in (extra or {}).items():
        conn.execute(
            "INSERT INTO _index_meta (key, value) VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            [key, value],
        )
    conn.execute(
        "INSERT INTO _index_meta (key, value) VALUES ('built_at', ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        [datetime.now(UTC).isoformat()],
    )


# The folder the index was built in. Its rows name files by their full path, so a copy, a
# move or a rename of the folder leaves them naming files elsewhere.
_FOLDER_KEY = "folder"


def _folder_key(folder: Path) -> str:
    return os.path.normcase(os.path.realpath(folder))


def _stamp_folder(conn: duckdb.DuckDBPyConnection, folder: Path) -> None:
    conn.execute(
        "INSERT INTO _index_meta (key, value) VALUES (?, ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        [_FOLDER_KEY, _folder_key(folder)],
    )


# ── Scan watermark ───────────────────────────────────────────────────
#
# Producers write into ``<store>/<YYYY-MM-DD>/`` folders and tell the index about
# each new file directly (the writer's notify). The watermark is the CATCH-UP
# path for a notify that was lost (the daemon was down): the newest date folder
# the index has reconciled, kept in ``_index_meta``. A startup or tick scan reads
# that folder, one day before it (runs that cross midnight land in the older
# folder) and everything newer — a cost that follows the downtime, never the
# history. A full folder reconcile happens only for an index with no watermark
# (a fresh or rebuilt epoch) or on the explicit rebuild command; a file dropped
# into an older folder is picked up only by that rebuild. The channels service also
# reads older folders that were written since, by their folder times: a session that
# goes on for days writes into the folder of its first day.

_WATERMARK_KEY = "scan_watermark"
# Present once an index has read every run file: readers wait for it rather than list too few.
SCAN_WATERMARK_KEY = _WATERMARK_KEY
_DATE_FOLDER = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def get_scan_watermark(conn: duckdb.DuckDBPyConnection) -> str | None:
    """The newest reconciled date folder name (``YYYY-MM-DD``), or ``None``."""
    return read_index_meta(conn).get(_WATERMARK_KEY)


def bump_scan_watermark(conn: duckdb.DuckDBPyConnection, folder: str) -> None:
    """Advance the watermark to ``folder`` (monotonic; non-date names ignored)."""
    if not _DATE_FOLDER.match(folder):
        return
    current = get_scan_watermark(conn)
    if current is not None and current >= folder:
        return
    conn.execute("CREATE TABLE IF NOT EXISTS _index_meta (key VARCHAR PRIMARY KEY, value VARCHAR)")
    conn.execute(
        "INSERT INTO _index_meta (key, value) VALUES (?, ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        [_WATERMARK_KEY, folder],
    )


def bump_after_scan(
    conn: duckdb.DuckDBPyConnection, folders: list[Path], *, today: date | None = None
) -> None:
    """Record a finished scan: the watermark moves to the newest scanned folder, never
    past today (a future-dated folder must not hide today's)."""
    bump_scan_watermark(conn, watermark_after(folders, today=today))


def watermark_after(folders: list[Path], *, today: date | None = None) -> str:
    """The watermark a finished scan of ``folders`` earns: the newest date folder,
    never past today (a future-dated folder must not hide today's)."""
    ceiling = (today or datetime.now(UTC).date()).isoformat()
    names = [p.name for p in folders if _DATE_FOLDER.match(p.name)]
    return min(max(names), ceiling) if names else ceiling


#: Errors of the index itself, such as a full disk at a commit. They say nothing about the file
#: that was being read.
INDEX_ERRORS = (
    duckdb.IOException,
    duckdb.TransactionException,
    duckdb.OutOfMemoryException,
    duckdb.FatalException,
)
#: A scan that meets one of these stops and is run again: leaving the file out would leave a
#: hole in an index that counts as built.
NOT_THE_FILE = (OSError, *INDEX_ERRORS)


# A catch-up reads files in groups, one row insert and one ledger write each. A group is all
# in memory, so it is cut before a file that would take it past a limit (a file over a limit
# by itself is a group of its own). Measured on small channel segments, each held file takes
# about 10 KB, and the time per file falls from 24 ms alone to 0.45 ms at 500, no further at
# 2,000.
GROUP_FILES = 500
# The events index's limit on the memory of a group of large files. The channels index limits
# bytes instead (channels/index.py): its rows differ too much in size.
GROUP_ROWS = 50_000


def folders_to_scan(
    store_dir: Path, watermark: str | None, *, today: date | None = None
) -> tuple[list[Path], bool]:
    """The date folders a catch-up scan must read, and whether it is a FULL scan.

    ``watermark`` ``None`` → every date folder (a fresh/rebuilt index reconciles
    everything once). Otherwise the folders named from one day before the
    watermark through tomorrow (UTC margin), looked up by name — no directory
    listing — so the cost is the downtime, not the history.
    """
    if watermark is None:
        return sorted(
            p for p in store_dir.iterdir() if p.is_dir() and _DATE_FOLDER.match(p.name)
        ), True
    names = recent_dates(watermark, today=today)
    return [store_dir / name for name in names if (store_dir / name).is_dir()], False


def recent_dates(watermark: str, *, today: date | None = None) -> list[str]:
    """The date folder names a catch-up scan looks for, present or not."""
    day = date.fromisoformat(watermark) - timedelta(days=1)
    end = (today or datetime.now(UTC).date()) + timedelta(days=1)
    names: list[str] = []
    while day <= end:
        names.append(day.isoformat())
        day += timedelta(days=1)
    return names


def is_date_folder(name: str) -> bool:
    return bool(_DATE_FOLDER.match(name))


def runs_scan_roots(runs_dir: Path) -> list[Path]:
    """The folders that hold run date folders: ``<runs_dir>``, where every new run goes,
    then the old folder."""
    # TesterKit 0.7 and earlier saved the runs of pytest in <runs_dir>/runs/<date>/. No file
    # is moved, so the folder is still read: those results stay visible, can be pruned and
    # promoted, and are uploaded. Nothing else knows about it.
    return [runs_dir, runs_dir / "runs"]


def runs_folders_to_scan(runs_dir: Path, watermark: str | None) -> tuple[list[Path], bool]:
    """``folders_to_scan`` over both run roots; the scan is full when the watermark is unset."""
    folders: list[Path] = []
    for root in runs_scan_roots(runs_dir):
        try:
            if root.is_dir():
                folders.extend(folders_to_scan(root, watermark)[0])
        except OSError as exc:
            _cannot_read(root, f"cannot be read ({exc.strerror})", strict=False)
    return folders, watermark is None


# The start of a run file's name. Earlier versions put the serial number into the name as it
# was, so one with a slash left the run file in a subfolder with such a name.
_RUN_FILE_START = re.compile(r"^\d{8}T\d{6}Z_")


class UnreadableRunFolder(PermissionError):
    """A folder or link that hides run files; ``reason`` names it and says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"Nothing was pruned: {reason}, so what the runs in it use is unknown.")
        self.reason = reason


def _cannot_read(path: Path, why: str, *, strict: bool) -> None:
    """A folder or link whose run files stay unknown: a scan that decides what may be deleted
    stops there, any other leaves it out and says so."""
    if strict:
        raise UnreadableRunFolder(f"{path} {why}")
    logger.warning("Runs under %s are left out: it %s", path, why)


class _Listing(NamedTuple):
    files: list[Path]  # the run files directly in the folder
    folders: list[str]
    linked_folders: list[str]


def _list_folder(folder: Path, *, strict: bool, seen: Callable[[], None] | None = None) -> _Listing:
    """What is directly in *folder*; nothing when there is no such folder."""
    found = _Listing([], [], [])
    nowhere: list[Path] = []  # reported below: the error would be caught as a folder's own
    empty = True
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if seen is not None:
                    seen()
                empty = False
                linked = entry.is_symlink()
                if linked and not os.path.exists(entry.path):
                    nowhere.append(Path(entry.path))
                elif entry.is_dir():
                    (found.linked_folders if linked else found.folders).append(entry.name)
                else:
                    name = os.path.normcase(entry.name)
                    if name.endswith(".parquet") and not name.endswith(".tmp.parquet"):
                        found.files.append(Path(entry.path))
    except (FileNotFoundError, NotADirectoryError):
        if folder.is_symlink():
            _cannot_read(folder, "is a link that leads nowhere", strict=strict)
    except OSError as exc:
        _cannot_read(folder, f"cannot be read ({exc.strerror})", strict=strict)
    else:
        # A disk that isn't connected leaves its mount point, an empty folder. Only the runs
        # folders and date folders count.
        holds_runs = folder.name == "runs" or _DATE_FOLDER.match(folder.name)
        if strict and empty and holds_runs and folder.is_symlink():
            why = (
                "is a link to an empty folder (connect its disk, or remove the link "
                "if nothing belongs there)"
            )
            _cannot_read(folder, why, strict=strict)
    for link in nowhere:
        _cannot_read(link, "is a link that leads nowhere", strict=strict)
    return found


# The data files in a run's ``_ref`` folder are named after the vector that saved them.
_REF_FILE = re.compile(r"^[0-9a-f]{8}_")


def _files_below(
    folder: Path, *, strict: bool, seen: Callable[[], None] | None = None
) -> list[Path]:
    """The run files in a subfolder an earlier version made, and below it. Links to folders
    are not followed here."""
    ref_folder = folder.name.endswith("_ref")
    # Beside its run file, a _ref folder holds that run's data.
    if ref_folder and folder.with_name(f"{folder.name[:-4]}.parquet").is_file():
        return []
    files, folders, linked = _list_folder(folder, strict=strict, seen=seen)
    if ref_folder:  # left behind when its run file was deleted, or a serial such as "q_ref/z"
        files = [f for f in files if not _REF_FILE.match(f.name)]
    for name in linked:
        _cannot_read(folder / name, "is a linked folder", strict=strict)
    for name in folders:
        files += _files_below(folder / name, strict=strict, seen=seen)
    return files


def run_files(
    date_folder: Path, *, strict: bool = False, seen: Callable[[], None] | None = None
) -> list[Path]:
    """The run files of one date folder, also those in a subfolder an earlier version made.

    The date folder may be a link. With ``strict``, anything that could hide a run file
    raises ``PermissionError`` instead of being left out.
    """
    files, folders, linked = _list_folder(date_folder, strict=strict, seen=seen)
    for name in linked:
        if _RUN_FILE_START.match(name):
            _cannot_read(date_folder / name, "is a linked folder", strict=strict)
    for name in folders:
        if _RUN_FILE_START.match(name):
            files += _files_below(date_folder / name, strict=strict, seen=seen)
    return files


def loose_run_files(root: Path, *, seen: Callable[[], None] | None = None) -> list[Path]:
    """The run files directly under a run root, outside every date folder."""
    return _list_folder(root, strict=False, seen=seen).files


def run_root_files(root: Path, *, strict: bool = False) -> list[Path]:
    """Every run file under one run root (see :func:`runs_scan_roots`)."""
    files, folders, linked = _list_folder(root, strict=strict)
    for name in folders + linked:
        files += run_files(root / name, strict=strict)
    return files


def all_run_files(runs_dir: Path, *, strict: bool = False) -> list[Path]:
    """Every run file under both run roots."""
    found: dict[Path, None] = {}
    for root in runs_scan_roots(runs_dir):
        found.update(dict.fromkeys(run_root_files(root, strict=strict)))
    return list(found)


def check_run_folders(runs_dir: Path, date_folders: list[Path] | None) -> None:
    """Raise :class:`UnreadableRunFolder` when run files may be hidden in a run folder or in
    one of ``date_folders`` (``None``: in any date folder)."""
    if date_folders is None:
        all_run_files(runs_dir, strict=True)
        return
    for root in runs_scan_roots(runs_dir):
        _list_folder(root, strict=True)
    for folder in date_folders:
        run_files(folder, strict=True)


def ledger_rows(
    conn: duckdb.DuckDBPyConnection,
    ledger_table: str,
    paths: list[str],
    columns: str,
    *,
    chunk: int = 200,
) -> dict[str, tuple[Any, ...]]:
    """``{path: (columns...)}`` for the ``paths`` present in ``ledger_table`` — a
    primary-key probe per path, so a scan compares a folder's files against the
    ledger without ever loading the ledger whole."""
    out: dict[str, tuple[Any, ...]] = {}
    for i in range(0, len(paths), chunk):
        part = paths[i : i + chunk]
        marks = ",".join("?" * len(part))
        for row in conn.execute(
            f"SELECT path, {columns} FROM {ledger_table} WHERE path IN ({marks})", part
        ).fetchall():
            out[str(row[0])] = tuple(row[1:])
    return out


def known_paths(
    conn: duckdb.DuckDBPyConnection, ledger_table: str, paths: list[str], *, chunk: int = 200
) -> set[str]:
    """The subset of ``paths`` already in ``ledger_table`` (a primary-key probe per
    path — the ledger is never loaded whole)."""
    found: set[str] = set()
    for i in range(0, len(paths), chunk):
        part = paths[i : i + chunk]
        marks = ",".join("?" * len(part))
        rows = conn.execute(
            f"SELECT path FROM {ledger_table} WHERE path IN ({marks})", part
        ).fetchall()
        found.update(str(r[0]) for r in rows)
    return found


def discard_index(index_path: Path) -> None:
    """Delete the derived index file and its WAL sidecar (rebuildable from parquet)."""
    index_path.unlink(missing_ok=True)
    Path(f"{index_path}.wal").unlink(missing_ok=True)


def index_file_is_the_cause(index_dir: Path) -> bool:
    """True when DuckDB can open a fresh database in ``index_dir``.

    Distinguishes a corrupt *index file* from an *environmental* fault
    (disk full, read-only mount, broken install): if a throwaway probe DB
    opens and writes fine in the same directory, DuckDB and the disk are
    healthy, so the failure is the index file itself — safe to discard and
    rebuild. If even the probe fails, the fault is environmental and we must
    NOT delete the derived index. Gates the self-heal per "only rebuild if
    the index is the problem."
    """
    probe = index_dir / f"._index_probe_{os.getpid()}.duckdb"
    try:
        c = duckdb.connect(str(probe))
        c.execute("CREATE TABLE _probe(x INTEGER)")
        c.close()
        return True
    except duckdb.Error:
        return False
    finally:
        probe.unlink(missing_ok=True)
        Path(f"{probe}.wal").unlink(missing_ok=True)


def reset_index(
    index_path: Path,
    *,
    ensure_schema: Callable[[duckdb.DuckDBPyConnection], None],
    extra_config: dict[str, Any] | None = None,
) -> duckdb.DuckDBPyConnection:
    """Discard the on-disk index and reopen it empty with the current schema.

    ``ensure_schema`` is the store's own idempotent DDL function — injected
    so this stays store-agnostic.
    """
    discard_index(index_path)
    conn = duckdb.connect(
        str(index_path), config={**daemon_duckdb_config(), **(extra_config or {})}
    )
    ensure_schema(conn)
    return conn


LOCK_RETRY_SECONDS = 30.0
LOCK_RETRY_STEP = 0.25


# What DuckDB says when another process holds the file: "Could not set lock on file ...:
# Conflicting lock is held in ..." (Linux, macOS), "... being used by another process" (Windows).
_LOCK_CONFLICT_PHRASES = (
    "could not set lock on file",
    "conflicting lock is held",
    "being used by another process",
)
_QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'")


def _is_lock_conflict(exc: duckdb.Error) -> bool:
    """True when DuckDB refused the open because another process holds the file.

    Matches the lock messages themselves, with any quoted path removed first: a folder named
    ``clock`` or ``unlocked`` must not make a damaged index look locked.
    """
    if not isinstance(exc, duckdb.IOException):
        return False
    message = _QUOTED.sub("", str(exc)).lower()
    return any(phrase in message for phrase in _LOCK_CONFLICT_PHRASES)


def folder_prefix(folder: PurePath) -> str:
    """*folder* as the start of the paths stored under it: the folder, then its separator
    (a backslash for a Windows path, a slash otherwise)."""
    sep = "\\" if isinstance(folder, PureWindowsPath) else "/"
    return str(folder).rstrip("/\\") + sep


def _connect_waiting_for_lock(
    index_path: Path, config: dict[str, Any]
) -> duckdb.DuckDBPyConnection:
    """Open the index, waiting (bounded) while another process holds its lock.

    A lock conflict says nothing about the file's health, so it is never a reason to discard
    the index: wait and retry, then raise the lock error itself.
    """
    deadline = time.monotonic() + LOCK_RETRY_SECONDS
    while True:
        try:
            return duckdb.connect(str(index_path), config=config)
        except duckdb.Error as exc:
            if not _is_lock_conflict(exc) or time.monotonic() >= deadline:
                raise
            time.sleep(LOCK_RETRY_STEP)


def open_index(
    index_path: Path,
    *,
    ensure_schema: Callable[[duckdb.DuckDBPyConnection], None],
    stamp_meta: Callable[[duckdb.DuckDBPyConnection], None],
    index_file_is_the_cause: Callable[[Path], bool],
    extra_config: dict[str, Any] | None = None,
    names_full_paths: bool = True,
) -> tuple[duckdb.DuckDBPyConnection, bool]:
    """Open the content-addressed derived index at *index_path* (named
    ``_index.<fp>.duckdb`` by the caller, see :func:`index_file_name`) and
    ensure its schema is current.

    ``is_fresh`` is ``True`` when the caller should treat the index as
    (re)built-from-scratch — either the file didn't exist, or it was discarded
    by one of the two self-heal paths below. The cold-start ingest sweep then
    repopulates it from parquet (its ``_ingested`` ledger is empty). The schema
    is idempotently aligned with the code via the injected ``ensure_schema``.

    Three self-heal paths, all funnelling into a discard + rebuild:

    1. **Unreadable file** (corrupt, #47): a ``kill -9`` mid-write, a bad disk
       block, a DuckDB storage-format bump on upgrade. Opening raises a DuckDB
       error; if a fresh probe confirms the fault is the *file* (not the
       environment — disk full / read-only, see the injected
       ``index_file_is_the_cause``) the index is discarded and reopened empty.
       An environmental fault re-raises — we never delete the derived index on
       a transient disk error.
    2. **Readable but BUILD-INCOMPLETE** (#53 P1): *this* path is named after
       this code's own fingerprint — the projection DDL, adapter registry,
       and schema whitelist that produced ``index_path``'s name are, by
       construction, exactly this code's — so there is no shape left to
       compare against a stored stamp. What CAN still be wrong is a crash
       mid-build: the file was created but the build-complete marker
       (``built_at`` in ``_index_meta``) was never written. A missing marker
       is treated as an interrupted build and the whole index is discarded
       and rebuilt from parquet.

    3. **Built in another folder**: the folder was copied, moved or renamed. The
       rows name files by their full path, so they are rebuilt from the files here.
       Not for a store whose rows name files relative to its folder (``names_full_paths``
       off), which holds wherever the folder is.

    Every (re)build re-stamps ``_index_meta`` via the injected ``stamp_meta``
    (provenance + build-complete marker); a complete pre-existing index opens
    normally with ``is_fresh=False``, rows intact.

    ``ensure_schema``, ``stamp_meta``, and ``index_file_is_the_cause`` are all
    injected callables — the store-specific state (schema DDL, provenance
    triple) is owned by the caller, keeping this function store-agnostic.
    """
    is_fresh = not index_path.exists()
    config = {**daemon_duckdb_config(), **(extra_config or {})}
    conn: duckdb.DuckDBPyConnection | None = None
    try:
        conn = _connect_waiting_for_lock(index_path, config)
        ensure_schema(conn)
    except duckdb.Error as exc:
        if _is_lock_conflict(exc):
            raise  # still locked after the wait: the file is fine, so it is never discarded
        # Path 1 — unreadable file. Self-heal only when BOTH conditions hold;
        # each other case re-raises for a distinct reason:
        if is_fresh:
            raise  # a brand-new file failing isn't corruption — an env/DuckDB fault
        if not index_file_is_the_cause(index_path.parent):
            raise  # a fresh probe also fails → environmental (disk full / read-only)
        logger.warning(
            "Derived index at %s is unreadable (%s: %s) — discarding the "
            "derived index and rebuilding from parquet.",
            index_path,
            type(exc).__name__,
            str(exc).splitlines()[0] if str(exc) else "",
        )
        if conn is not None:
            try:
                conn.close()
            except duckdb.Error:
                pass
        conn = reset_index(index_path, ensure_schema=ensure_schema, extra_config=extra_config)
        stamp_meta(conn)
        _stamp_folder(conn, index_path.parent)
        return conn, True

    # Paths 2 and 3 — readable, but of no use: interrupted mid-build, or built in another
    # folder. A fresh file always needs (and gets) its first stamp below.
    if not is_fresh:
        meta = read_index_meta(conn)
        if "built_at" not in meta:
            why = "has no build-complete marker (an interrupted build)"
        elif names_full_paths and meta.get(_FOLDER_KEY) != _folder_key(index_path.parent):
            why = "does not say it was built in this folder (copied, moved or renamed)"
        else:
            return conn, False  # normal open, keep the existing rows
        logger.warning("Derived index at %s %s — discarding and rebuilding it.", index_path, why)
        try:
            conn.close()
        except duckdb.Error:
            pass
        conn = reset_index(index_path, ensure_schema=ensure_schema, extra_config=extra_config)
    stamp_meta(conn)
    _stamp_folder(conn, index_path.parent)
    return conn, True


def stamp_epochs_ledger(store_dir: Path, fingerprint: str, testerkit_version: str) -> None:
    """Best-effort upsert of ``(fingerprint, seen_by, last_seen)`` into
    the shared ``_epochs.json`` ledger in *store_dir* on daemon open.

    This is the *write* half of the §6 GC signal (derived-index-versioning.md)
    — a passive last-access record so ``testerkit data index gc``/``list`` (P4/P5)
    can reap/report epochs without opening every index file. GC *policy* is
    out of scope here; this only stamps.

    ``seen_by`` accumulates every distinct ``testerkit_version`` that has ever
    opened this epoch file (sorted, deduplicated) — human identity for
    ``testerkit data index list`` (§7): a behaviorally-identical projection can
    be, and often is, opened by several package versions (the sharing
    collapse, §3). Tolerates a pre-P5 ledger entry shaped
    ``{testerkit_version, last_seen}`` (a single version, not yet a set) by
    folding it into ``seen_by`` before appending — this ledger is pre-release
    and best-effort, so no formal migration is needed, just no crash on read.

    Keyed by the same 12-char prefix used in the index filename (matching the
    file it describes 1:1) — collisions are astronomically unlikely at this
    length (see :func:`index_file_name`).

    Deliberately best-effort: a ledger write is bookkeeping, never load-bearing
    for correctness (the index itself is the source of truth), so any failure
    (disk full, permissions, concurrent-write race) is logged and swallowed —
    it must NEVER crash or fail the daemon.
    """
    ledger_path = store_dir / "_epochs.json"
    try:
        try:
            existing = json.loads(ledger_path.read_text())
            data: dict[str, Any] = existing if isinstance(existing, dict) else {}
        except (OSError, json.JSONDecodeError):
            data = {}
        key = fingerprint[:12]
        prior = data.get(key)
        seen_by: list[str] = []
        if isinstance(prior, dict):
            prior_seen_by = prior.get("seen_by")
            if isinstance(prior_seen_by, list):
                seen_by = [str(v) for v in prior_seen_by if v]
            else:
                legacy_version = prior.get("testerkit_version")
                if legacy_version:
                    seen_by = [str(legacy_version)]
        seen_by = sorted({*seen_by, testerkit_version})
        data[key] = {
            "seen_by": seen_by,
            "last_seen": datetime.now(UTC).isoformat(),
        }
        tmp_path = ledger_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(data, indent=2, sort_keys=True))
        tmp_path.replace(ledger_path)  # atomic rename — no torn/partial ledger
    except OSError as exc:
        logger.warning("Could not update epochs ledger at %s: %s", ledger_path, exc)


def read_epochs_ledger(store_dir: Path) -> dict[str, dict[str, Any]]:
    """Best-effort read of the shared ``_epochs.json`` ledger, normalized.

    Used by ``testerkit data index list``/``gc`` (§7) to source SEEN BY / LAST
    SEEN without opening every epoch file. Tolerates the pre-P5 ledger shape
    (``{fp12: {testerkit_version, last_seen}}``) by folding a legacy
    ``testerkit_version`` into a single-element ``seen_by`` — mirrors the
    tolerance :func:`stamp_epochs_ledger` applies on write. Never raises;
    an unreadable/corrupt/missing ledger yields ``{}`` (the CLI degrades to
    showing "unknown" rather than crashing on best-effort bookkeeping).
    """
    ledger_path = store_dir / "_epochs.json"
    try:
        raw = json.loads(ledger_path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    normalized: dict[str, dict[str, Any]] = {}
    for fp12, entry in raw.items():
        if not isinstance(entry, dict):
            continue
        seen_by = entry.get("seen_by")
        if not isinstance(seen_by, list):
            legacy_version = entry.get("testerkit_version")
            seen_by = [legacy_version] if legacy_version else []
        normalized[fp12] = {
            "seen_by": sorted({str(v) for v in seen_by if v}),
            "last_seen": entry.get("last_seen"),
        }
    return normalized


def remove_epochs_ledger_entries(store_dir: Path, fp12s: set[str]) -> None:
    """Best-effort removal of the given fp12 keys from ``_epochs.json``.

    Used by ``testerkit data index rm``/``gc`` (§7) after unlinking an epoch
    file, so the ledger doesn't keep a stale entry for a file that's gone.
    Mirrors :func:`stamp_epochs_ledger`'s atomic tmp-rename write and
    best-effort ``OSError`` swallow — a ledger cleanup failure must never
    crash the CLI command that triggered it.
    """
    ledger_path = store_dir / "_epochs.json"
    if not ledger_path.exists():
        return
    try:
        try:
            existing = json.loads(ledger_path.read_text())
            data: dict[str, Any] = existing if isinstance(existing, dict) else {}
        except (OSError, json.JSONDecodeError):
            return
        if not any(fp12 in data for fp12 in fp12s):
            return
        for fp12 in fp12s:
            data.pop(fp12, None)
        tmp_path = ledger_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(data, indent=2, sort_keys=True))
        tmp_path.replace(ledger_path)
    except OSError as exc:
        logger.warning("Could not update epochs ledger at %s: %s", ledger_path, exc)


def written_run_folders(runs_dir: Path, mark: str) -> list[Path]:
    """The run date folders that got a file since the day before *mark*, however old their
    name: a run file goes under the day its run started, and a run can last for days."""
    return written_date_folders(runs_scan_roots(runs_dir), mark)


def written_date_folders(roots: list[Path], mark: str) -> list[Path]:
    """The date folders under *roots* that got a file since the day before *mark*, however old
    their name."""
    since = datetime.combine(
        date.fromisoformat(mark) - timedelta(days=1), time_of_day(), tzinfo=UTC
    )
    written: list[Path] = []
    for root in roots:
        try:
            folders = list(root.iterdir())
        except OSError:
            continue  # reported by check_run_folders
        for folder in folders:
            try:
                changed = folder.stat().st_mtime
            except OSError:
                continue
            if is_date_folder(folder.name) and changed >= since.timestamp():
                written.append(folder)
    return written
