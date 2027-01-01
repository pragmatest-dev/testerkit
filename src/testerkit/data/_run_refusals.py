"""Why a run file is refused, and what to do about it (Y218 158-162).

The runs index refuses a run file for one of four reasons, or lists a run whose file could
not be written, each with one plain
sentence and one next step (the sentences live in
``testerkit.analysis.runs_query.RefusedRunFiles``):

* ``older_format`` / ``newer_format`` - the file's data-format stamp is not one this
  TesterKit reads.
* ``damaged_file`` ("damaged") - the file's *contents* are not a valid run file.
* ``other`` ("not listed") - TesterKit could not list the run: a fault while storing
  it, a file that stayed unavailable (in use, access denied, network, cloud sync), or a
  run id already stored from another file.
* ``not_saved`` ("not saved") - the run's file could not be written. There is no file; the
  run is rebuilt from its events. Its ledger path is ``unsaved:<run id>``.

This module is the pure policy: classifying a failure, the retry schedules, and reading a
refused run's identity. The daemon applies it; it does no index writes itself.
"""

from __future__ import annotations

import errno
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel

from testerkit.data.schema_dispatch import (
    SchemaVersionRefused,
    dispatch,
    stamp_from_arrow_metadata,
)
from testerkit.data.schema_versions import SchemaStore

# The command that tries refused runs again. One place, so its wording can be renamed
# (Y218 165).
TRY_AGAIN_COMMAND = "testerkit runs add-again"
LIST_REFUSED_COMMAND = "testerkit runs --refused"
# The ledger "path" of a run whose file could not be written: ``unsaved:<run id>``.
UNSAVED_PREFIX = "unsaved:"


class RefusalReason(StrEnum):
    """Why a run is not in the lists; stored in ``_ingested.reason``."""

    OLDER_FORMAT = "older_format"
    NEWER_FORMAT = "newer_format"
    DAMAGED_FILE = "damaged_file"
    OTHER = "other"
    NOT_SAVED = "not_saved"


# Why a command left a refused run where it is, as printed in brackets.
REASON_WORDS: dict[RefusalReason, str] = {
    RefusalReason.OLDER_FORMAT: "older format",
    RefusalReason.NEWER_FORMAT: "newer format",
    RefusalReason.DAMAGED_FILE: "damaged",
    RefusalReason.OTHER: "not listed",
}


def unreadable_run(path: str | Path) -> tuple[RefusalReason, str] | None:
    """``(reason, detail)`` when this version cannot read the run file, else ``None``.

    Older or newer format (by the file's schema stamp, the same whitelist check the runs
    daemon applies at ingest) or damaged (the footer fails to read).
    """
    try:
        metadata = pq.ParquetFile(path).schema_arrow.metadata
    except Exception as exc:  # noqa: BLE001 - any read failure means a damaged file
        return RefusalReason.DAMAGED_FILE, str(exc)
    try:
        dispatch(SchemaStore.RUNS, stamp_from_arrow_metadata(metadata))
    except SchemaVersionRefused as exc:
        reason = RefusalReason.NEWER_FORMAT if exc.deferrable else RefusalReason.OLDER_FORMAT
        return reason, str(exc)
    return None


class FailureKind(StrEnum):
    """What went wrong reading or storing one run file."""

    IN_USE = "in_use"
    ACCESS_DENIED = "access_denied"
    UNAVAILABLE = "unavailable"
    VANISHED = "vanished"
    BLOCKED = "blocked"
    UNKNOWN_OS = "unknown_os"
    DAMAGED = "damaged"
    STORE_FAULT = "store_fault"


class RunFileFailure(BaseModel):
    """A classified failure: the reason it is listed under, the plain text, and its retry fate."""

    kind: FailureKind
    reason: RefusalReason
    message: str
    # Retried in the moment (about a minute) before it is recorded.
    in_moment_retry: bool
    # Re-tried automatically when the runs data process starts, with a growing gap.
    auto_retry: bool


# Windows system error codes, read from ``OSError.winerror`` (CPython folds many of them
# into one ``PermissionError``, so the type alone cannot tell "in use" from "denied").
_WIN_IN_USE = {32, 33, 391}  # sharing / lock violation, cloud file in use
_WIN_ACCESS_DENIED = {5, 65}
_WIN_UNAVAILABLE = {53, 55, 59, 64, 67, 121, 1231, 362, 388, 389, 393, 398, 404, 426, 475}
_WIN_VANISHED = {2, 3}
_WIN_BLOCKED = {
    225: "removed by antivirus",
    226: "removed by antivirus",
    395: "cloud sync access denied",
    123: "invalid file name",
    206: "file name too long",
}

_ERRNO_IN_USE = {errno.EBUSY, errno.EAGAIN, errno.ETXTBSY}
_ERRNO_ACCESS_DENIED = {errno.EACCES, errno.EPERM, errno.EROFS}
_ERRNO_UNAVAILABLE = {
    errno.ETIMEDOUT,
    errno.EIO,
    errno.ENETDOWN,
    errno.ENETUNREACH,
    errno.ENETRESET,
    errno.ECONNRESET,
    errno.ECONNABORTED,
    errno.EHOSTDOWN,
    errno.EHOSTUNREACH,
    errno.ESTALE,
    errno.ENOTCONN,
}
_ERRNO_VANISHED = {errno.ENOENT, errno.ENOTDIR}
_ERRNO_BLOCKED = {errno.ENAMETOOLONG: "file name too long"}


DISK_IS_FULL = "the disk is full"
# How the cause starts for a run that is listed, as aborted, and whose real end is not.
REAL_END_NOT_SAVED = "Its real end could not be saved"

# Windows: ERROR_HANDLE_DISK_FULL, ERROR_DISK_FULL.
_WIN_DISK_FULL = {39, 112}


def only_its_end_is_missing(error: str | None) -> bool:
    """Whether the cause is that of a run that is listed, and only its real end is not."""
    return (error or "").startswith(REAL_END_NOT_SAVED)


def disk_is_full(exc: BaseException) -> bool:
    """Whether the operating system says there is no room left. DuckDB and pyarrow pass its
    words on without its code."""
    return (
        getattr(exc, "errno", None) == errno.ENOSPC
        or getattr(exc, "winerror", None) in _WIN_DISK_FULL
        or "No space left on device" in str(exc)
    )


_PERMISSION = re.compile(r"PermissionError|Errno 13\b|WinError 5\b|^permission denied")
# The Python class and the system's code in front of a message.
_PYTHON_FRONT = re.compile(r"\b\w+(?:Error|Exception|Invalid): |\[(?:Errno|WinError) -?\d+\] ")
# A full path, in quotes (it may hold spaces) or not.
_PATH = re.compile(
    r"""\s*:?\s*(?:(['"])(?:[A-Za-z]:[\\/]|\\\\|/)[^'"]*\1"""
    r"""|(?<![\w.])(?:[A-Za-z]:\\|\\\\|/)[^\s'",:;]+)"""
)


def plain_cause(cause: str, *, writing: bool) -> str:
    """A recorded cause in words for a page: no Python class names and no full path.
    ``writing`` says the run file was being written, not read."""
    if DISK_IS_FULL in cause:
        return DISK_IS_FULL
    if _PERMISSION.search(cause):
        if writing:
            return "no permission to write in the runs folder"
        return "no permission to read the file"
    return _PATH.sub("", _PYTHON_FRONT.sub("", cause)).strip(" :.")


def _failure(
    kind: FailureKind,
    text: str,
    exc: BaseException,
    *,
    reason: RefusalReason = RefusalReason.OTHER,
    in_moment: bool = False,
    auto: bool = False,
) -> RunFileFailure:
    detail = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
    if disk_is_full(exc):
        text = DISK_IS_FULL
    return RunFileFailure(
        kind=kind,
        reason=reason,
        message=f"{text}: {detail}",
        in_moment_retry=in_moment,
        auto_retry=auto,
    )


def classify_failure(exc: BaseException, path: str | Path | None = None) -> RunFileFailure:
    """Classify a failure reading or storing one run file.

    An OS error is classified on ``winerror`` (Windows) or ``errno`` (POSIX). A file whose
    contents are not a valid run file (``ArrowInvalid``, or an ``OSError`` with no code) is
    damaged. Anything else (a SQL error while storing) is a TesterKit fault and is never
    retried: running it again would repeat it.
    """
    if isinstance(exc, pa.ArrowInvalid):
        return _failure(FailureKind.DAMAGED, "damaged file", exc, reason=RefusalReason.DAMAGED_FILE)
    if isinstance(exc, duckdb.Error) and path is not None:
        return _classify_duckdb_error(exc, Path(path))
    if isinstance(exc, duckdb.IOException):
        return _failure(FailureKind.UNAVAILABLE, "file unavailable", exc, in_moment=True, auto=True)
    if isinstance(exc, OSError):
        return _classify_os_error(exc)
    return _failure(FailureKind.STORE_FAULT, f"{type(exc).__name__}", exc)


def _file_fault(path: Path) -> Exception | None:
    """What reading the whole run file with pyarrow raises, or ``None`` when it reads fine."""
    try:
        for _batch in pq.ParquetFile(str(path)).iter_batches():
            pass
    except Exception as exc:  # noqa: BLE001 - the caller classifies whatever it is
        return exc
    return None


def _classify_duckdb_error(exc: duckdb.Error, path: Path) -> RunFileFailure:
    """Classify a DuckDB error raised while reading ``path`` and storing its rows.

    DuckDB reads the file and writes the index in one statement, so its error does not say
    which side failed. The run file is read on its own: when that fails, the file is the
    cause (damaged row groups, a vanished or briefly unavailable file) and is classified
    on that error. When the file reads fine, the fault is the index's (disk full, a
    locked index): a store fault that blames no file, except an I/O error that names this
    file, which is a read DuckDB lost that pyarrow did not.
    """
    if not path.exists():
        return _failure(FailureKind.VANISHED, "file no longer on disk", exc)
    fault = _file_fault(path)
    if fault is not None:
        return classify_failure(fault, path)
    if isinstance(exc, duckdb.IOException) and path.name in str(exc):
        return _failure(FailureKind.UNAVAILABLE, "file unavailable", exc, in_moment=True, auto=True)
    if isinstance(exc, duckdb.IOException):
        return _failure(FailureKind.STORE_FAULT, "results index not written", exc)
    return _failure(FailureKind.STORE_FAULT, type(exc).__name__, exc)


def _classify_os_error(exc: OSError) -> RunFileFailure:
    winerror = getattr(exc, "winerror", None)
    if winerror is not None:
        if winerror in _WIN_IN_USE:
            return _failure(
                FailureKind.IN_USE, "in use by another program", exc, in_moment=True, auto=True
            )
        if winerror in _WIN_ACCESS_DENIED:
            return _failure(
                FailureKind.ACCESS_DENIED, "permission denied", exc, in_moment=True, auto=True
            )
        if winerror in _WIN_UNAVAILABLE:
            return _failure(
                FailureKind.UNAVAILABLE,
                "network share or cloud sync unavailable",
                exc,
                in_moment=True,
                auto=True,
            )
        if winerror in _WIN_VANISHED:
            return _failure(FailureKind.VANISHED, "file no longer on disk", exc)
        if winerror in _WIN_BLOCKED:
            return _failure(FailureKind.BLOCKED, _WIN_BLOCKED[winerror], exc)
        return _failure(FailureKind.UNKNOWN_OS, "could not be opened", exc, in_moment=True)
    code = exc.errno
    if code is None:
        return _failure(FailureKind.DAMAGED, "damaged file", exc, reason=RefusalReason.DAMAGED_FILE)
    if code in _ERRNO_IN_USE:
        return _failure(
            FailureKind.IN_USE, "in use by another program", exc, in_moment=True, auto=True
        )
    if code in _ERRNO_ACCESS_DENIED:
        return _failure(
            FailureKind.ACCESS_DENIED, "permission denied", exc, in_moment=True, auto=True
        )
    if code in _ERRNO_UNAVAILABLE:
        return _failure(
            FailureKind.UNAVAILABLE,
            "network share or cloud sync unavailable",
            exc,
            in_moment=True,
            auto=True,
        )
    if code in _ERRNO_VANISHED:
        return _failure(FailureKind.VANISHED, "file no longer on disk", exc)
    if code in _ERRNO_BLOCKED:
        return _failure(FailureKind.BLOCKED, _ERRNO_BLOCKED[code], exc)
    return _failure(FailureKind.UNKNOWN_OS, "could not be opened", exc, in_moment=True)


# ── In-the-moment retry (Y218 159) ──────────────────────────────────────────

# Gaps between the ten attempts, in seconds (about a minute in all).
IN_MOMENT_GAPS: tuple[float, ...] = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 15.0, 15.0, 15.0)


class RetryEntry(BaseModel):
    """One run file waiting for its next in-the-moment attempt."""

    path: str
    # Attempts made so far (the next one is ``attempt + 1``).
    attempt: int
    due: float
    # A vanished file is re-checked once; this marks that the re-check is the one queued.
    recheck: bool = False


class RetryQueue:
    """Run files waiting for another attempt, drained by a daemon thread.

    Files are re-queued with a due time instead of slept on, so other runs keep ingesting
    while one waits. Thread-safe.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: dict[str, RetryEntry] = {}

    def schedule(self, path: str, attempt: int, delay: float, *, recheck: bool = False) -> None:
        with self._lock:
            self._entries[path] = RetryEntry(
                path=path, attempt=attempt, due=self._clock() + delay, recheck=recheck
            )

    def pop_due(self) -> list[RetryEntry]:
        now = self._clock()
        with self._lock:
            due = [e for e in self._entries.values() if e.due <= now]
            for entry in due:
                del self._entries[entry.path]
        return due

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


# ── Start-time automatic retry (Y218 160) ───────────────────────────────────

AUTO_FIRST_GAP = timedelta(minutes=5)
AUTO_MAX_GAP = timedelta(days=1)
AUTO_STOP_AFTER = timedelta(days=7)

# FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS / RECALL_ON_OPEN: a cloud-only placeholder.
_CLOUD_PLACEHOLDER_ATTRIBUTES = 0x00400000 | 0x00040000


def auto_retry_gap(attempts: int) -> timedelta:
    """Gap before the next automatic try, after ``attempts`` automatic tries (0 = none yet).

    Starts at 5 minutes and doubles to a 1-day cap.
    """
    return min(AUTO_FIRST_GAP * (2**attempts), AUTO_MAX_GAP)


def _max_auto_attempts() -> int:
    total = timedelta()
    attempts = 0
    while total < AUTO_STOP_AFTER:
        total += auto_retry_gap(attempts)
        attempts += 1
    return attempts


# Automatic tries stop after a count of tries (15), the count at which the gaps taken add up to
# at least seven days; a bench that is often off takes longer than seven days to use them.
AUTO_MAX_ATTEMPTS = _max_auto_attempts()


def next_auto_retry(attempts: int, *, now: datetime | None = None) -> datetime | None:
    """When to try again after ``attempts`` automatic tries; ``None`` after 15 tries
    (the count at which the gaps add up to at least seven days; a bench that is often off takes
    longer)."""
    if attempts >= AUTO_MAX_ATTEMPTS:
        return None
    return (now or datetime.now(UTC)) + auto_retry_gap(attempts)


def is_cloud_placeholder(path: str | Path) -> bool:
    """True for a cloud-only placeholder file (opening it would download it)."""
    try:
        attributes = getattr(Path(path).stat(), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attributes & _CLOUD_PLACEHOLDER_ATTRIBUTES)


# ── Which run is it (Y218 162) ──────────────────────────────────────────────


class RunIdentity(BaseModel):
    """Who a refused run is: read from the file, or from its name when the file will not open."""

    run_id: str | None = None
    started_at: datetime | None = None
    uut_serial_number: str | None = None
    project_name: str | None = None
    station_name: str | None = None
    station_definition: str | None = None
    station_serial_number: str | None = None
    station_hostname: str | None = None


_NAME_PATTERN = re.compile(r"^(\d{8}T\d{6}Z)_([0-9a-fA-F]{8})(?:_(.+))?$")
_IDENTITY_COLUMNS = tuple(RunIdentity.model_fields)


def identity_from_file_name(path: str | Path) -> RunIdentity:
    """Start time, run-id prefix and serial from ``{timestamp}_{run_id8}[_{serial}].parquet``.

    The serial is as the file name has it: characters a file name cannot hold are replaced
    there, so it can differ from the serial inside the file.
    """
    match = _NAME_PATTERN.match(Path(path).stem)
    if match is None:
        return RunIdentity()
    stamp, run_id8, serial = match.groups()
    try:
        started = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    except ValueError:
        started = None
    return RunIdentity(run_id=run_id8, started_at=started, uut_serial_number=serial)


def read_file_identity(path: str | Path) -> RunIdentity | None:
    """The file's own run row (only the columns that exist); ``None`` when it cannot give one."""
    try:
        present = [
            c for c in _IDENTITY_COLUMNS if c in pq.ParquetFile(str(path)).schema_arrow.names
        ]
        table = pq.read_table(str(path), columns=present, filters=[("record_type", "=", "run")])
        if table.num_rows:
            row = table.slice(0, 1).to_pylist()[0]
            identity = RunIdentity(**row)
            if identity.run_id or identity.uut_serial_number or identity.started_at:
                return identity
    except Exception:  # noqa: BLE001 - a file that will not open gives no identity
        pass
    return None


def read_run_identity(path: str | Path) -> RunIdentity:
    """The file's own run row, else what the file name says."""
    return read_file_identity(path) or identity_from_file_name(path)
