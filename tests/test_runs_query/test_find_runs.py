"""Runs are found by the unit's serial number and by an instrument (Y424)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.analysis.runs_query import RunsQuery
from testerkit.api.app import create_api_router
from testerkit.cli import main
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import UUT, Outcome, TestRun, TestStep, TestVector
from testerkit.data.run_store import RunStore
from testerkit.mcp.tools import runs_tool

# Serial numbers of this module's runs start with it.
_ID = f"FR{uuid4().hex[:8]}"


def _save(
    notifier: RunStore, serial: str, instruments: dict[str, str], *, mocked: bool = False
) -> None:
    step = TestStep(name="test_a", vectors=[TestVector(index=0, outcome=Outcome.PASSED)])
    records = [
        {"role": role, "serial_number": number, "mocked": mocked, "connected": True}
        for role, number in instruments.items()
    ]
    run = TestRun(
        uut=UUT(uut_serial_number=serial),
        steps=[step],
        outcome=Outcome.PASSED,
        ended_at=datetime.now(UTC),
    )
    backend = ParquetBackend(data_dir=resolve_data_dir())
    notifier.notify_new_run(backend.save_test_run(run, instrument_records=records))


@pytest.fixture(scope="module", autouse=True)
def _runs() -> None:
    notifier = RunStore()
    try:
        _save(notifier, f"{_ID}-1", {"dmm": f"{_ID}-M1", "psu": f"{_ID}-P1"})
        _save(notifier, f"{_ID}-17", {"dmm": f"{_ID}-M2"})
        _save(notifier, f"{_ID}_1", {"scope": f"{_ID}-M1"})
        # A mock stands in for the meter and the load: this unit was measured by neither.
        _save(notifier, f"{_ID}-M", {"dmm": f"{_ID}-M1", "load": f"{_ID}-L1"}, mocked=True)
    finally:
        notifier.close()


def _units(**filters: str | list[str]) -> list[str]:
    with RunsQuery() as q:
        rows = q.list_recent(**filters)  # type: ignore[arg-type]
        assert q.count(**filters) == len(rows)  # type: ignore[arg-type]
    return sorted((r.uut_serial_number or "").removeprefix(_ID) for r in rows)


@pytest.mark.parametrize(
    ("asked", "found"),
    [
        ("-1", ["-1"]),
        ("-1*", ["-1", "-17"]),
        ("*17", ["-17"]),
        # `_` and `?` are themselves, not wildcards.
        ("_*", ["_1"]),
        ("?1", []),
    ],
)
def test_the_whole_serial_number_matches_and_a_star_stands_for_any(
    asked: str, found: list[str]
) -> None:
    assert _units(uut_serial_number=f"{_ID}{asked}") == found


def test_a_run_is_found_by_the_serial_number_of_an_instrument() -> None:
    assert _units(instrument_serial_number=f"{_ID}-M1") == ["-1", "_1"]
    assert _units(instrument_serial_number=f"{_ID}-M*") == ["-1", "-17", "_1"]


def test_role_and_serial_number_are_one_instrument() -> None:
    mine = f"{_ID}*"
    assert _units(uut_serial_number=mine, instrument_role="dmm") == ["-1", "-17"]
    assert _units(instrument_role="dmm", instrument_serial_number=f"{_ID}-M1") == ["-1"]
    # The psu is in the run with meter M1, but it isn't that meter.
    assert _units(instrument_role="psu", instrument_serial_number=f"{_ID}-M1") == []
    with RunsQuery() as q:
        assert {"dmm", "psu", "scope"} <= set(q.distinct_filter_values()["instrument_role"])


def test_mocks_are_left_out() -> None:
    assert _units(instrument_serial_number=f"{_ID}-L1") == []
    assert _units(instrument_role="load") == []
    with RunsQuery() as q:
        assert "load" not in q.distinct_filter_values()["instrument_role"]


def test_upper_and_lower_case_differ() -> None:
    assert _units(uut_serial_number=f"{_ID.lower()}-1") == []


def test_the_time_window_narrows_an_instruments_runs() -> None:
    asked = {"instrument_serial_number": f"{_ID}-M1"}
    assert _units(**asked, since="2000-01-01", until="2000-01-31") == []


def test_command_http_and_mcp_give_the_same_runs() -> None:
    asked = {"instrument_role": "dmm", "instrument_serial_number": f"{_ID}-*"}
    options = ["--instrument-role", "dmm", "--instrument-serial-number", f"{_ID}-*"]
    cli = CliRunner().invoke(main, ["runs", *options, "--json"])
    assert cli.exit_code == 0, cli.output
    app = FastAPI()
    app.include_router(create_api_router())
    http = TestClient(app).get("/api/runs", params=asked)
    mcp = runs_tool(**asked)  # type: ignore[arg-type]

    for answer in (json.loads(cli.output), http.json(), mcp):
        assert len(answer["runs"]) == 2


@pytest.mark.parametrize("option", ["--uut-serial-number", "--instrument-serial-number"])
def test_an_empty_answer_says_how_to_ask_for_a_part(option: str) -> None:
    number = f"{_ID}-"
    empty = CliRunner().invoke(main, ["runs", option, number])
    assert empty.output.strip() == (
        f"No runs for {number}. For numbers that start with it, type {number}*."
    )


@pytest.mark.parametrize(
    "options",
    [
        # Another filter may have emptied the list, not the number.
        ["--uut-serial-number", f"{_ID}-1", "--outcome", "failed"],
        ["--uut-serial-number", f"{_ID}-1", "--since", "2999-01-01"],
        ["--instrument-serial-number", f"{_ID}-M2", "--instrument-role", "psu"],
        ["--uut-serial-number", f"{_ID}-nothing*"],
        ["--uut-part-number", f"{_ID}-nothing"],
    ],
)
def test_an_empty_answer_of_several_filters_does_not_blame_the_number(options: list[str]) -> None:
    empty = CliRunner().invoke(main, ["runs", *options])
    assert empty.output.strip() == "No runs match these filters."
