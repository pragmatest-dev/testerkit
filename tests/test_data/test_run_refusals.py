"""Refused run files: failure classification, retry schedules, and refused-run identity (Y218)."""

from __future__ import annotations

import errno
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from testerkit.data._run_refusals import (
    AUTO_MAX_ATTEMPTS,
    IN_MOMENT_GAPS,
    FailureKind,
    RefusalReason,
    RetryQueue,
    auto_retry_gap,
    classify_failure,
    identity_from_file_name,
    next_auto_retry,
    read_run_identity,
)


def _win_error(code: int) -> OSError:
    exc = OSError(errno.EACCES, "windows says no")
    exc.winerror = code  # type: ignore[attr-defined]
    return exc


def test_truncated_file_is_damaged() -> None:
    failure = classify_failure(pa.ArrowInvalid("Parquet magic bytes not found in footer"))

    assert failure.kind is FailureKind.DAMAGED
    assert failure.reason is RefusalReason.DAMAGED_FILE
    assert not failure.in_moment_retry and not failure.auto_retry


def test_os_error_with_no_code_is_damaged() -> None:
    assert classify_failure(OSError("Couldn't deserialize thrift")).kind is FailureKind.DAMAGED


def test_permission_error_is_access_denied_and_retried() -> None:
    failure = classify_failure(PermissionError(errno.EACCES, "Permission denied"))

    assert failure.kind is FailureKind.ACCESS_DENIED
    assert failure.reason is RefusalReason.OTHER
    assert failure.in_moment_retry and failure.auto_retry
    assert "permission denied" in failure.message and "Permission denied" in failure.message


def test_windows_codes_tell_in_use_from_denied_though_python_folds_both_into_permission_error() -> (
    None
):
    assert classify_failure(_win_error(32)).kind is FailureKind.IN_USE
    assert classify_failure(_win_error(33)).kind is FailureKind.IN_USE
    assert classify_failure(_win_error(5)).kind is FailureKind.ACCESS_DENIED
    assert classify_failure(_win_error(53)).kind is FailureKind.UNAVAILABLE
    assert classify_failure(_win_error(362)).kind is FailureKind.UNAVAILABLE


def test_antivirus_and_invalid_names_are_never_retried() -> None:
    for code in (225, 226, 123, 206, 395):
        failure = classify_failure(_win_error(code))

        assert failure.kind is FailureKind.BLOCKED
        assert failure.reason is RefusalReason.OTHER
        assert not failure.in_moment_retry and not failure.auto_retry


def test_missing_file_is_vanished_not_recorded() -> None:
    assert classify_failure(FileNotFoundError(errno.ENOENT, "gone")).kind is FailureKind.VANISHED
    assert classify_failure(_win_error(2)).kind is FailureKind.VANISHED


def _good_parquet(tmp_path: Path, name: str = "good.parquet") -> Path:
    path = tmp_path / name
    pq.write_table(pa.table({"a": list(range(1000))}), path)
    return path


def _damaged_row_groups(tmp_path: Path) -> Path:
    """A file whose footer opens but whose row-group bytes are garbage."""
    src = tmp_path / "src.parquet"
    pq.write_table(pa.table({"b": [str(i) * 5 for i in range(50000)]}), src, row_group_size=10000)
    raw = bytearray(src.read_bytes())
    for i in range(1000, 1400):
        raw[i] = 0xFF
    path = tmp_path / "damaged.parquet"
    path.write_bytes(bytes(raw))
    return path


def test_duckdb_io_error_for_a_missing_file_is_vanished(tmp_path: Path) -> None:
    exc = duckdb.IOException("could not read")

    assert classify_failure(exc, tmp_path / "gone.parquet").kind is FailureKind.VANISHED


def test_duckdb_io_error_naming_a_readable_file_is_unavailable_and_retried(tmp_path: Path) -> None:
    here = _good_parquet(tmp_path)
    exc = duckdb.IOException(f'IO Error: Could not read from file "{here}"')

    failure = classify_failure(exc, here)

    assert failure.kind is FailureKind.UNAVAILABLE
    assert failure.in_moment_retry and failure.auto_retry


def test_a_file_with_damaged_row_groups_is_damaged_whichever_duckdb_error_names_it(
    tmp_path: Path,
) -> None:
    path = _damaged_row_groups(tmp_path)

    for exc in (
        duckdb.IOException(f'IO Error: Could not read from file "{path}"'),
        duckdb.InvalidInputException(f'Failed to read file "{path}": Snappy decompression failure'),
    ):
        failure = classify_failure(exc, path)

        assert failure.kind is FailureKind.DAMAGED
        assert failure.reason is RefusalReason.DAMAGED_FILE
        assert not failure.in_moment_retry and not failure.auto_retry


def test_a_failure_writing_the_index_is_not_filed_as_the_files_fault(tmp_path: Path) -> None:
    here = _good_parquet(tmp_path)
    exc = duckdb.IOException(
        'IO Error: Could not write file "/data/runs/_index.abc.duckdb.wal": No space left on device'
    )

    failure = classify_failure(exc, here)

    assert failure.kind is FailureKind.STORE_FAULT
    assert failure.reason is RefusalReason.OTHER
    assert "file unavailable" not in failure.message and "damaged" not in failure.message
    assert not failure.in_moment_retry and not failure.auto_retry


def test_a_store_fault_is_recorded_once_and_never_retried() -> None:
    failure = classify_failure(duckdb.BinderException("Binder Error: no such column"))

    assert failure.kind is FailureKind.STORE_FAULT
    assert failure.reason is RefusalReason.OTHER
    assert not failure.in_moment_retry and not failure.auto_retry
    assert failure.message.startswith("BinderException: ")


def test_in_the_moment_schedule_is_ten_attempts_over_about_a_minute() -> None:
    assert IN_MOMENT_GAPS == (0.25, 0.5, 1, 2, 4, 8, 15, 15, 15)
    assert len(IN_MOMENT_GAPS) + 1 == 10
    assert 60 <= sum(IN_MOMENT_GAPS) <= 62


def test_retry_queue_hands_back_only_what_is_due() -> None:
    now = [100.0]
    queue = RetryQueue(clock=lambda: now[0])
    queue.schedule("a", 1, 0.25)
    queue.schedule("b", 2, 4.0)

    assert queue.pop_due() == []
    now[0] = 100.5
    assert [e.path for e in queue.pop_due()] == ["a"]
    assert len(queue) == 1
    now[0] = 105.0
    assert [(e.path, e.attempt) for e in queue.pop_due()] == [("b", 2)]
    assert len(queue) == 0


def test_automatic_gap_starts_at_five_minutes_and_doubles_to_a_day() -> None:
    gaps = [auto_retry_gap(n) for n in range(12)]

    assert gaps[0] == timedelta(minutes=5)
    assert gaps[1] == timedelta(minutes=10)
    assert gaps[2] == timedelta(minutes=20)
    assert max(gaps) == timedelta(days=1)
    assert gaps[-1] == timedelta(days=1)


def test_automatic_tries_stop_after_seven_days_of_gaps() -> None:
    now = datetime(2026, 12, 13, tzinfo=UTC)
    total = sum((auto_retry_gap(n) for n in range(AUTO_MAX_ATTEMPTS)), timedelta())

    assert total >= timedelta(days=7)
    assert total - auto_retry_gap(AUTO_MAX_ATTEMPTS - 1) < timedelta(days=7)
    assert next_auto_retry(0, now=now) == now + timedelta(minutes=5)
    assert next_auto_retry(AUTO_MAX_ATTEMPTS - 1, now=now) is not None
    assert next_auto_retry(AUTO_MAX_ATTEMPTS, now=now) is None


def test_identity_comes_from_the_file_name_when_the_file_will_not_open(tmp_path: Path) -> None:
    path = tmp_path / "20260531T120000Z_081a168b_SN-E2E-001.parquet"
    path.write_bytes(b"not parquet")

    identity = read_run_identity(path)

    assert identity.run_id == "081a168b"
    assert identity.uut_serial_number == "SN-E2E-001"
    assert identity.started_at == datetime(2026, 5, 31, 12, 0, tzinfo=UTC)
    assert identity.project_name is None


def test_identity_without_a_serial_in_the_name() -> None:
    identity = identity_from_file_name("2026-05-31/20260531T120000Z_081a168b.parquet")

    assert identity.run_id == "081a168b"
    assert identity.uut_serial_number is None


def test_identity_of_an_unrecognised_name_is_empty() -> None:
    assert identity_from_file_name("whatever.parquet").run_id is None


def test_identity_is_read_from_the_runs_own_row(tmp_path: Path) -> None:
    started = datetime(2026, 5, 31, 12, 0, tzinfo=UTC)
    table = pa.table(
        {
            "record_type": ["run", "step"],
            "run_id": ["full-run-id", "full-run-id"],
            "started_at": [started, started],
            "uut_serial_number": ["SN-9", "SN-9"],
            "project_name": ["demo", "demo"],
            "station_name": ["bench-1", "bench-1"],
        }
    )
    path = tmp_path / "20260531T120000Z_fullrun0_SN-9.parquet"
    pq.write_table(table, path)

    identity = read_run_identity(path)

    assert identity.run_id == "full-run-id"
    assert identity.project_name == "demo"
    assert identity.station_name == "bench-1"
    assert identity.started_at == started


@pytest.mark.parametrize(
    "exc",
    [
        OSError(errno.ENOSPC, "No space left on device"),
        duckdb.IOException("Could not write file: No space left on device"),
    ],
)
def test_a_full_disk_is_named_in_plain_words(exc: Exception) -> None:
    assert classify_failure(exc).message.startswith("the disk is full: ")
