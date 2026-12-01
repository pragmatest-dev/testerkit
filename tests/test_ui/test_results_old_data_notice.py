"""The results page shows the old-data notice as a banner or as the empty state (Y157)."""

from __future__ import annotations

from testerkit.analysis.runs_query import RefusedRunFiles
from testerkit.ui.pages.results.list import _empty_state_copy, _old_data_banner_lines

_OLD = RefusedRunFiles(older_format=1, older_versions=["0.1"])


def test_banner_lines_are_the_notice_when_files_were_refused() -> None:
    lines = _old_data_banner_lines(_OLD, "data")

    assert lines == _OLD.notice_lines("data")
    assert "were written by an older" in " ".join(lines) or "was written by an older" in lines[0]


def test_no_banner_when_nothing_was_refused() -> None:
    assert _old_data_banner_lines(RefusedRunFiles(), "data") == []


def test_empty_state_with_only_old_files_names_the_cause_and_the_next_step() -> None:
    title, reason = _empty_state_copy(_OLD.notice_lines("data"))

    assert title == "No runs in the current data format."
    assert "written by an older TesterKit (data format 0.1)" in reason
    assert "Launch a test" in reason


def test_empty_state_without_old_files_is_the_plain_one() -> None:
    title, reason = _empty_state_copy([])

    assert title == "No test results found."
    assert reason == "Launch a test to populate this list."
