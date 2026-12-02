"""Run files the index refused are counted by reason, and worded once (Y157)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import duckdb

from testerkit.analysis.runs_query import RefusedRunFiles, RunsQuery
from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data.schema_dispatch import SchemaStore, SchemaVersionRefused

_OLD = {"reason": "older_format", "refused_version": "0.1"}
_UNSTAMPED = {"reason": "older_format", "refused_version": None}
_BAD = {"reason": "unreadable", "refused_version": None}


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
    assert refused.unreadable == 1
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


def test_unreadable_files_get_their_own_line_with_the_cause() -> None:
    refused = RefusedRunFiles(older_format=1, older_versions=["0.1"], unreadable=2)

    lines = refused.notice_lines("data")

    assert len(lines) == 2
    assert (
        lines[1]
        == "2 run files in data could not be read and are not shown. They are still on disk."
    )


def test_the_ledger_records_the_reason_as_data_not_as_wording(tmp_path: Path) -> None:
    """The count comes from the structured reason the daemon writes, so a change to the
    refusal's English cannot turn every old file into an "unreadable" one."""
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
        ("bad", "unreadable", None),
        ("good", None, None),
        ("old", "older_format", "0.1"),
    ]
