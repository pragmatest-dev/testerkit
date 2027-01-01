"""Listing refused runs and trying them again, on the CLI, HTTP and MCP (Y218 163, 164).

Storage: the canonical singleton runs daemon, isolated by a unique run id and serial per test;
every refused file is removed at the end, which clears its entry.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.cli import main
from testerkit.data._run_refusals import RefusalReason
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.refused_runs import (
    RefusedRunsReport,
    TryAddingAgainOutcome,
    TryAddingAgainResult,
    TryAddingAgainRun,
    refused_runs_report,
    try_adding_refused_runs_again,
)
from testerkit.data.run_store import RunStore
from tests.test_api.test_input_set_endpoints import _call_registered_tool
from tests.test_read_models import _Meas, _synthetic_run

# Trying again re-reads every refused run in the shared data dir, so another worker's test
# could add this file's run first: keep these tests on one worker.
pytestmark = pytest.mark.xdist_group("refused_runs")


@dataclass
class Damaged:
    path: Path
    serial: str
    run_id8: str


def _notify(path: Path, *, single_attempt: bool = False) -> None:
    store = RunStore()
    try:
        store.notify_new_run(path, single_attempt=single_attempt)
    finally:
        store.close()


@pytest.fixture
def damaged() -> Iterator[Damaged]:
    run_id8 = uuid4().hex[:8]
    serial = f"SN-REFUSED-{run_id8}"
    folder = resolve_data_dir() / "runs" / "test-refused-runs"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"20260531T120000Z_{run_id8}_{serial}.parquet"
    path.write_bytes(b"this is not a parquet file")
    _notify(path)
    yield Damaged(path, serial, run_id8)
    path.unlink(missing_ok=True)
    _notify(path)


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def _mine(report: RefusedRunsReport, d: Damaged) -> list:
    return [r for r in report.runs if r.uut_serial_number == d.serial]


def test_a_damaged_file_is_listed_with_who_it_is_and_why(damaged: Damaged) -> None:
    report = refused_runs_report()

    (run,) = _mine(report, damaged)
    assert run.reason.value == "damaged_file" and run.reason_label == "Damaged file"
    assert run.run_id == damaged.run_id8
    assert run.file == f"test-refused-runs/{damaged.path.name}"
    assert report.summary.damaged_file >= 1
    assert "file_path" not in run.model_dump(mode="json")


def test_trying_again_leaves_a_still_damaged_file_listed(damaged: Damaged) -> None:
    result = try_adding_refused_runs_again()

    mine = [r for r in result.runs if r.uut_serial_number == damaged.serial]
    assert [r.outcome for r in mine] == [TryAddingAgainOutcome.STILL_NOT_ADDED]
    assert mine[0].reason is not None and mine[0].reason.value == "damaged_file"
    assert damaged.path.exists()  # never deletes
    assert _mine(refused_runs_report(), damaged)


def test_a_file_that_was_fixed_is_added_on_trying_again(damaged: Damaged, tmp_path: Path) -> None:
    good, _ = _synthetic_run(tmp_path, [_Meas(name="vout", value=3.3)], serial=damaged.serial)
    shutil.copy(good, damaged.path)

    result = try_adding_refused_runs_again()

    mine = [r for r in result.runs if r.uut_serial_number == damaged.serial]
    assert [r.outcome for r in mine] == [TryAddingAgainOutcome.ADDED]
    assert result.added >= 1
    assert not _mine(refused_runs_report(), damaged)


def test_a_deleted_file_leaves_the_list_when_tried_again(damaged: Damaged) -> None:
    damaged.path.unlink()

    result = try_adding_refused_runs_again()

    mine = [r for r in result.runs if r.uut_serial_number == damaged.serial]
    # Tests running in parallel share this index; another one's try-again may have cleared
    # the entry first, in which case this call has nothing left to report for it.
    assert [r.outcome for r in mine] in ([], [TryAddingAgainOutcome.NO_LONGER_ON_DISK])
    assert not _mine(refused_runs_report(), damaged)


def test_http_lists_refused_runs_like_the_service(client: TestClient, damaged: Damaged) -> None:
    resp = client.get("/api/runs/refused")

    assert resp.status_code == 200
    body = RefusedRunsReport.model_validate(resp.json())
    assert len(_mine(body, damaged)) == 1
    assert "file_path" not in resp.text


def test_mcp_lists_refused_runs_exactly_as_http_does(client: TestClient, damaged: Damaged) -> None:
    http = client.get("/api/runs/refused").json()

    mcp = _call_registered_tool("testerkit_runs", {"action": "refused"})

    # Other tests share this data dir and may try runs again between the two calls, so
    # compare this test's own run, without the time it was last tried.
    def mine(report: dict) -> list[dict]:
        return [
            {k: v for k, v in r.items() if k != "last_attempted_at"}
            for r in report["runs"]
            if r["uut_serial_number"] == damaged.serial
        ]

    assert mine(mcp) == mine(http) and len(mine(http)) == 1


def test_http_try_adding_again(client: TestClient, damaged: Damaged) -> None:
    result = TryAddingAgainResult.model_validate(
        client.post("/api/runs/refused/try-adding-again").json()
    )

    mine = [r for r in result.runs if r.uut_serial_number == damaged.serial]
    assert [r.outcome for r in mine] == [TryAddingAgainOutcome.STILL_NOT_ADDED]
    assert damaged.path.exists()


def test_mcp_rejects_an_unknown_runs_action() -> None:
    from fastmcp.exceptions import ToolError

    with pytest.raises(ToolError, match="Unknown action"):
        _call_registered_tool("testerkit_runs", {"action": "nope"})


def test_runs_refused_lists_the_run_on_the_command_line(damaged: Damaged) -> None:
    result = CliRunner().invoke(main, ["runs", "--refused"])

    assert result.exit_code == 0, result.output
    line = next(ln for ln in result.output.splitlines() if damaged.serial in ln)
    assert "Damaged file" in line and damaged.run_id8 in line


def test_runs_refused_json_has_the_rows_and_no_paths(damaged: Damaged) -> None:
    import json

    result = CliRunner().invoke(main, ["runs", "--refused", "--json"])

    rows = json.loads(result.output)["runs"]
    mine = [r for r in rows if r["uut_serial_number"] == damaged.serial]
    assert len(mine) == 1 and mine[0]["reason"] == "damaged_file"
    assert "file_path" not in mine[0]


def test_runs_add_again_tries_again_and_says_what_happened(damaged: Damaged) -> None:
    result = CliRunner().invoke(main, ["runs", "add-again"])

    assert result.exit_code == 0, result.output
    line = next(ln for ln in result.output.splitlines() if damaged.serial in ln)
    assert "still not shown" in line
    assert "now listed" in result.output.splitlines()[-1]


def test_runs_add_again_names_the_cause_in_words_not_the_reason_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = TryAddingAgainResult(
        still_not_added=1,
        runs=[
            TryAddingAgainRun(
                uut_serial_number="SN-X",
                file="d/f.parquet",
                outcome=TryAddingAgainOutcome.STILL_NOT_ADDED,
                reason=RefusalReason.OTHER,
                error="in use by another program: locked",
            )
        ],
    )
    monkeypatch.setattr(
        "testerkit.data.refused_runs.try_adding_refused_runs_again", lambda **_kw: result
    )

    out = CliRunner().invoke(main, ["runs", "add-again"]).output

    line = next(ln for ln in out.splitlines() if "SN-X" in ln)
    assert line.endswith("still not shown: in use by another program: locked")
    assert "`" not in out


def test_runs_add_again_counts_a_run_missing_only_its_end_apart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = TryAddingAgainResult(
        end_not_saved=1,
        runs=[
            TryAddingAgainRun(
                uut_serial_number="SN-E",
                file="",
                outcome=TryAddingAgainOutcome.END_NOT_SAVED,
                error="Its real end could not be saved: the disk is full",
            )
        ],
    )
    monkeypatch.setattr(
        "testerkit.data.refused_runs.try_adding_refused_runs_again", lambda **_kw: result
    )

    out = CliRunner().invoke(main, ["runs", "add-again"]).output

    assert "SN-E: end not saved: Its real end" in out and "still not shown:" not in out
    assert out.splitlines()[-1] == (
        "0 now listed, 0 still not shown, 1 end not saved, 0 no longer on disk."
    )


@pytest.mark.parametrize("option", [["--limit", "5"], ["--since", "7d"], ["--until", "1d"]])
def test_runs_refused_rejects_the_options_it_does_not_honour(option: list[str]) -> None:
    result = CliRunner().invoke(main, ["runs", "--refused", *option])

    assert result.exit_code != 0
    assert f"{option[0]} does not apply" in result.output


def test_runs_add_again_uses_the_data_dir_given_to_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []

    def fake(*, data_dir: Path | str | None = None) -> TryAddingAgainResult:
        seen.append(str(data_dir))
        return TryAddingAgainResult()

    monkeypatch.setattr("testerkit.data.refused_runs.try_adding_refused_runs_again", fake)

    result = CliRunner().invoke(main, ["runs", "--data-dir", str(tmp_path), "add-again"])

    assert result.exit_code == 0, result.output
    assert seen == [str(tmp_path.resolve())] or seen == [str(tmp_path)]
