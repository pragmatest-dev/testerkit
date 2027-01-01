"""Run files the index refused are counted by reason, and worded once (Y157)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import duckdb

from testerkit.analysis.runs_query import RefusedRun, RefusedRunFiles, RunsQuery
from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data._run_refusals import RefusalReason
from testerkit.data.schema_dispatch import SchemaStore, SchemaVersionRefused

_OLD = {"reason": "older_format", "refused_version": "0.1"}
_UNSTAMPED = {"reason": "older_format", "refused_version": None}
_BAD = {"reason": "damaged_file", "refused_version": None}


def _query_returning(rows: list[dict[str, Any]]) -> tuple[RunsQuery, list[str]]:
    sql_seen: list[str] = []
    query = RunsQuery.__new__(RunsQuery)

    def fake(sql: str) -> list[dict[str, Any]]:
        sql_seen.append(sql)
        return rows

    query._query_dicts = fake  # type: ignore[method-assign]
    return query, sql_seen


def test_refused_files_counts_old_format_and_unreadable_separately() -> None:
    query, sql = _query_returning([_OLD, _OLD, _UNSTAMPED, _BAD])

    refused = query.refused_files()

    assert refused.older_format == 3
    assert refused.damaged_file == 1
    assert refused.older_versions == ["0.1"]
    assert "quarantined" in sql[0]


def test_refused_files_is_empty_when_nothing_was_refused() -> None:
    query, _ = _query_returning([])

    assert query.refused_files() == RefusedRunFiles()
    assert RefusedRunFiles().notice_lines("data") == []


def test_old_format_notice_is_the_decision_sentence() -> None:
    refused = RefusedRunFiles(older_format=2, older_versions=["0.1"])

    assert refused.notice_lines("data") == [
        "2 runs in data were written by an older TesterKit (data format 0.1) and are not shown. "
        "They are still on disk. See the upgrade notes."
    ]


def test_one_old_run_reads_singular() -> None:
    refused = RefusedRunFiles(older_format=1, older_versions=["0.1"])

    assert refused.notice_lines("data")[0].startswith("1 run in data was written by")


def test_damaged_files_get_their_own_line_naming_the_list_command() -> None:
    refused = RefusedRunFiles(older_format=1, older_versions=["0.1"], damaged_file=2)

    lines = refused.notice_lines("data")

    assert len(lines) == 2
    assert lines[1] == (
        "2 run files in data are damaged and cannot be opened. They are still on disk. "
        "`testerkit runs --refused` lists them."
    )


def test_one_damaged_file_reads_singular() -> None:
    line = RefusedRunFiles(damaged_file=1).notice_lines("data")[0]

    assert line == (
        "1 run file in data is damaged and cannot be opened. It is still on disk. "
        "`testerkit runs --refused` lists it."
    )


def test_newer_format_notice_says_to_upgrade_this_computer() -> None:
    refused = RefusedRunFiles(newer_format=2, newer_versions=["0.3"])

    assert refused.notice_lines("data") == [
        "2 runs in data were written by a newer TesterKit (data format 0.3) and are not shown. "
        "They are still on disk. Upgrade TesterKit on this computer to see them."
    ]


def test_one_newer_run_reads_singular_and_omits_an_unknown_format() -> None:
    line = RefusedRunFiles(newer_format=1).notice_lines("data")[0]

    assert line == (
        "1 run in data was written by a newer TesterKit and is not shown. "
        "It is still on disk. Upgrade TesterKit on this computer to see it."
    )


def test_not_added_notice_names_the_list_and_the_try_again_commands() -> None:
    refused = RefusedRunFiles(other=3)

    assert refused.notice_lines("data") == [
        "3 runs in data could not be listed. They are still on disk. "
        "`testerkit runs --refused` shows why; `testerkit runs add-again` tries them again."
    ]


def test_every_reason_has_its_own_line_in_a_fixed_order() -> None:
    refused = RefusedRunFiles(
        older_format=1, newer_format=1, damaged_file=1, other=1, older_versions=["0.1"]
    )

    lines = refused.notice_lines("data")
    assert ["older TesterKit", "newer TesterKit", "damaged", "could not be listed"] == [
        next(
            m
            for m in ("older TesterKit", "newer TesterKit", "damaged", "could not be listed")
            if m in ln
        )
        for ln in lines
    ]
    assert refused.total == 4


def test_refused_files_counts_all_four_reasons_and_their_versions() -> None:
    rows = [
        {"reason": "older_format", "refused_version": "0.1"},
        {"reason": "newer_format", "refused_version": "0.3"},
        {"reason": "newer_format", "refused_version": "0.3"},
        {"reason": "damaged_file", "refused_version": None},
        {"reason": "other", "refused_version": None},
        {"reason": "something_new", "refused_version": None},
    ]
    query, _ = _query_returning(rows)

    refused = query.refused_files()

    assert (refused.older_format, refused.newer_format) == (1, 2)
    assert (refused.damaged_file, refused.other) == (2, 1)
    assert refused.older_versions == ["0.1"] and refused.newer_versions == ["0.3"]


def test_refused_runs_read_only_the_record_and_hide_the_data_directory() -> None:
    row = {
        "path": "/home/me/proj/data/runs/2026-12-01/20261201T101500Z_ab12cd34_SN-7.parquet",
        "reason": "other",
        "error": "permission denied: [Errno 13] Permission denied",
        "refused_version": None,
        "last_attempted_at": None,
        "run_id": "ab12cd34",
        "started_at": None,
        "uut_serial_number": "SN-7",
        "project_name": "demo",
        "station_name": "bench-1",
        "station_definition": "bench_1",
        "station_serial_number": "BENCH-1",
        "station_hostname": "bench-pc-1",
    }
    query, sql = _query_returning([row])

    (run,) = query.refused_runs()

    assert "_ingested" in sql[0] and "read_parquet" not in sql[0]
    assert run.file == "2026-12-01/20261201T101500Z_ab12cd34_SN-7.parquet"
    assert run.reason_label == "Not listed"
    assert run.uut_serial_number == "SN-7"
    assert (run.station_label, run.station_hostname) == ("bench-1 · BENCH-1", "bench-pc-1")
    dumped = run.model_dump(mode="json")
    assert "file_path" not in dumped and "/home/me" not in str(dumped)


def test_the_ledger_records_the_reason_as_data_not_as_wording(tmp_path: Path) -> None:
    """The count comes from the structured reason the daemon writes, so a change to the
    refusal's English cannot turn every old file into a "damaged file" one."""
    path = tmp_path / "run.parquet"
    path.write_bytes(b"x")
    stat = os.stat(path)
    refusal = SchemaVersionRefused(SchemaStore.RUNS, "0.1", "a new wording", deferrable=False)
    conn = duckdb.connect(":memory:")
    daemon._ensure_schema(conn)
    daemon._mark_ingested(conn, "old", stat, "quarantined", str(refusal), refusal=refusal)
    daemon._mark_ingested(conn, "bad", stat, "quarantined", "footer unreadable")
    daemon._mark_ingested(conn, "good", stat, "ok")

    rows = conn.execute(
        "SELECT path, reason, refused_version FROM _ingested ORDER BY path"
    ).fetchall()

    assert rows == [
        ("bad", "damaged_file", None),
        ("good", None, None),
        ("old", "older_format", "0.1"),
    ]


def test_a_run_missing_only_its_real_end_is_counted_apart() -> None:
    cause = "Its real end could not be saved: OSError: no room"
    query, _ = _query_returning(
        [
            {"reason": "not_saved", "error": cause, "refused_version": None},
            {"reason": "not_saved", "error": "OSError: no room", "refused_version": None},
        ]
    )

    refused = query.refused_files()

    assert (refused.not_saved, refused.end_not_saved, refused.total) == (1, 1, 1)
    assert refused.notice_lines("data")[-1] == (
        "1 run is listed as aborted because its real end could not be saved."
    )
    run = RefusedRun(reason=RefusalReason.NOT_SAVED, error=cause, file="")
    assert run.reason_label == "End not saved"
