"""Run files the index refused are counted by reason, and worded once (Y157)."""

from __future__ import annotations

from typing import Any

from testerkit.analysis.runs_query import RefusedRunFiles, RunsQuery

_OLD = "[runs] schema version '0.1': unsupported schema version (known: 0.2)"
_UNSTAMPED = "[runs] schema version None: unstamped artifact — unsupported by design; regenerate"


def _query_returning(rows: list[dict[str, Any]]) -> tuple[RunsQuery, list[str]]:
    sql_seen: list[str] = []
    query = RunsQuery.__new__(RunsQuery)

    def fake(sql: str) -> list[dict[str, Any]]:
        sql_seen.append(sql)
        return rows

    query._query_dicts = fake  # type: ignore[method-assign]
    return query, sql_seen


def test_refused_files_counts_old_format_and_unreadable_separately() -> None:
    query, sql = _query_returning(
        [{"error": _OLD}, {"error": _OLD}, {"error": _UNSTAMPED}, {"error": "bad footer"}]
    )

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
