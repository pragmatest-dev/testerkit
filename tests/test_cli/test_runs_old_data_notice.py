"""``testerkit runs`` prints the old-data notice when the index refused run files (Y157)."""

from __future__ import annotations

import pytest
from click.testing import CliRunner

from testerkit.analysis.runs_query import RefusedRunFiles, RunsQuery
from testerkit.cli import main


def _refused(monkeypatch: pytest.MonkeyPatch, refused: RefusedRunFiles) -> None:
    monkeypatch.setattr(RunsQuery, "refused_files", lambda self: refused)


def test_runs_prints_the_notice_when_files_were_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _refused(monkeypatch, RefusedRunFiles(older_format=3, older_versions=["0.1"]))

    result = CliRunner().invoke(main, ["runs"])

    assert result.exit_code == 0
    assert "3 runs in " in result.output
    assert (
        "were written by an older TesterKit (data format 0.1) and are not shown." in result.output
    )
    assert "See the upgrade notes." in result.output


def test_the_notice_names_a_relative_folder_never_an_absolute_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _refused(monkeypatch, RefusedRunFiles(older_format=1, older_versions=["0.1"]))

    result = CliRunner().invoke(main, ["runs"])

    line = next(ln for ln in result.output.splitlines() if "older TesterKit" in ln)
    assert "1 run in " in line
    assert " in /" not in line


def test_runs_prints_no_notice_when_nothing_was_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _refused(monkeypatch, RefusedRunFiles())

    result = CliRunner().invoke(main, ["runs"])

    assert "older TesterKit" not in result.output
    assert "could not be read" not in result.output


def test_json_output_stays_valid_json(monkeypatch: pytest.MonkeyPatch) -> None:
    _refused(monkeypatch, RefusedRunFiles(older_format=1, older_versions=["0.1"]))

    result = CliRunner().invoke(main, ["runs", "--json"])

    assert result.exit_code == 0
    assert result.stdout.lstrip().startswith(("[", "{"))
    assert "older TesterKit" not in result.stdout


def test_runs_waits_for_a_new_index_instead_of_listing_too_few(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answers = iter([False, False, True])
    listed: list[bool] = []
    monkeypatch.setattr(RunsQuery, "index_built", lambda self: next(answers))
    monkeypatch.setattr(RunsQuery, "list_recent", lambda self, **_kw: listed.append(True) or [])
    monkeypatch.setattr("testerkit.cli.runs.time.sleep", lambda _s: None)

    result = CliRunner().invoke(main, ["runs", "--json"])

    assert result.exit_code == 0
    assert "Reading the run files into a new index" in result.stderr
    assert result.stdout.strip() == "[]"
    assert listed == [True]  # listed once, after the index was built
