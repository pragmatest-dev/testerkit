"""The table of ``testerkit runs``: the station and hostname of each run (Y359, Y408)."""

from __future__ import annotations

import pytest

from testerkit.analysis.runs_query import RunRow
from testerkit.cli.runs import _echo_runs_table


def test_two_benches_of_one_design_differ_and_the_columns_stay_aligned(
    capsys: pytest.CaptureFixture[str],
) -> None:
    runs = [
        RunRow(
            run_id="a" * 36,
            station_name="Power bench",
            station_serial_number="BENCH-1-SIM",
            station_hostname="pc-1",
        ),
        RunRow(run_id="b" * 36, station_name="Power bench", station_serial_number="BENCH-2-SIM"),
        RunRow(run_id="c" * 36, station_hostname="lab-pc"),
    ]

    _echo_runs_table(runs, utc_mode=True)

    header, _, *rows = capsys.readouterr().out.splitlines()
    start, end = header.index("Station"), header.index("Hostname")
    outcome = header.index("Outcome")
    assert [row[start:end].strip() for row in rows] == [
        "Power bench · BENCH-1-SIM",
        "Power bench · BENCH-2-SIM",
        "",
    ]
    assert [row[end:outcome].strip() for row in rows] == ["pc-1", "", "lab-pc"]
    assert {row.index("RUNNING") for row in rows} == {outcome}
