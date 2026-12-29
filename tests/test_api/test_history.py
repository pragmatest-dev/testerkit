"""The failure history: the evidence table and its patterns, and the same object over MCP and HTTP.

The stored-run test uses the canonical runs daemon, isolated by a unique ``uut_part_number``.
"""

from __future__ import annotations

import asyncio
import csv
import io
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.analysis.history import (
    ConditionedReading,
    ReadingHistory,
    history_text,
    reading_history,
)
from testerkit.api.app import create_api_router
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.read_models import MeasurementRow
from testerkit.data.run_store import RunStore
from testerkit.mcp.server import create_mcp_server
from tests.test_read_models import _Meas, _synthetic_run

_START = datetime(2026, 9, 26, 10, 0, tzinfo=UTC)
_A, _B = "ldo_bench", "ldo_bench_2"


def _readings(
    *rows: tuple[str, str, float],
    high: float | None = 198.0,
    low: float | None = None,
    lots: dict[str, str] | None = None,
) -> list[ConditionedReading]:
    """One reading per ``(serial, bench, value)``, in time order."""
    out = []
    for minute, (serial, bench, value) in enumerate(rows):
        bad = (high is not None and value > high) or (low is not None and value < low)
        row = MeasurementRow(
            run_id=f"run-{minute}",
            run_started_at=_START + timedelta(minutes=minute),
            uut_serial_number=serial,
            uut_lot_number=(lots or {}).get(serial),
            station_definition=bench,
            measurement_name="dropout",
            measurement_value=value,
            measurement_unit="mV",
            measurement_outcome="failed" if bad else "passed",
            limit_low=low,
            limit_high=high,
        )
        out.append(ConditionedReading(input_set_code="c", conditions="", row=row))
    return out


def _history(readings: Sequence[ConditionedReading], index: int = -1) -> ReadingHistory:
    return reading_history(readings[index], readings)


def _recorded(
    readings: list[ConditionedReading], **columns: Sequence[str | float | None]
) -> list[ConditionedReading]:
    for name, column in columns.items():
        for reading, value in zip(readings, column, strict=True):
            if value is not None:
                reading.recorded[name] = value
    return readings


# Twelve units, a meter that moved to the other bench halfway: the readings follow the meter.
_BENCHES = [_A, _B] * 6
_METERS = ["M1", "M2"] * 3 + ["M2", "M1"] * 3
_MOVED = _recorded(
    _readings(
        *[
            (f"U{i}", bench, (190 if meter == "M1" else 180) + i % 3)
            for i, (bench, meter) in enumerate(zip(_BENCHES, _METERS, strict=True))
        ]
    ),
    meter=_METERS,
    psu=["P1" if b == _A else "P2" for b in _BENCHES],
    room=[21.5, None] * 6,
)


def test_the_table_holds_what_changed_and_the_rest_is_named_once() -> None:
    found = _history(_MOVED)
    rows = list(csv.DictReader(io.StringIO(found.table)))
    assert [r["meter"] for r in rows] == _METERS
    assert [r["value (mV)"] for r in rows[:2]] == ["190", "181"]
    # The supply never left its bench, so the data cannot tell the two apart.
    assert found.always_together == {"station_definition": ["psu"]}
    assert "psu" not in rows[0]
    assert found.never_changed["limit_high"] == 198.0
    # A value missing from some runs is shown with its blanks, not as never changing.
    assert [r["room"] for r in rows[:2]] == ["21.5", ""]
    assert "uut_lot_number" in found.never_recorded
    assert found.summary.startswith("11 other units measured at these conditions and read 180 to")


def test_a_pattern_says_how_often_chance_looks_as_strong() -> None:
    first, *rest = _history(_MOVED).patterns
    assert (first.variable, first.averages) == ("meter", "M1 191 mV (6), M2 181 mV (6)")
    assert first.chance < 0.05
    assert next(p for p in rest if p.variable == "station_definition").chance > 0.5
    # The same readings against labels that have nothing to do with them.
    scatter = [181, 184, 179, 183, 180, 182, 184, 179, 182, 181, 180, 183]
    noise = _readings(*[(f"U{i}", b, v) for i, (b, v) in enumerate(zip(_BENCHES, scatter))])
    assert min(p.chance for p in _history(noise).patterns) > 0.05


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_a_reading_that_is_no_number_does_not_make_noise_look_like_a_cause(bad: float) -> None:
    rows = [(f"U{i}", _BENCHES[i % 12], 180.0 + (i * 7) % 5) for i in range(24)]
    without = _history(_readings(*rows))
    found = _history(_readings(("U99", _A, bad), *rows))
    assert [(p.variable, p.chance) for p in found.patterns] == [
        (p.variable, p.chance) for p in without.patterns
    ]
    assert "read 180 to 184 mV" in found.summary


def test_a_recorded_value_does_not_replace_a_stored_field() -> None:
    readings = _recorded(
        _readings(("U1", _A, 180.0), ("U2", _B, 181.0)), station_definition=["left", "right"]
    )
    row = next(csv.DictReader(io.StringIO(_history(readings).table)))
    together = _history(readings).always_together
    assert row["station_definition"] == _A
    assert "station_definition (recorded)" in {
        *row,
        *(n for names in together.values() for n in names),
    }


def test_a_lot_comes_before_the_units_in_it() -> None:
    """Units measured twice agree with themselves; that must not hide what they share."""
    units = [("U1", 186.8), ("U1", 186.7), ("U2", 180.1), ("U3", 178.0), ("U3", 178.1)]
    units += [("U4", 195.0), ("U5", 197.9), ("U5", 197.8), ("U6", 193.1), ("U7", 200.2)]
    history = _readings(*[(serial, _A, value) for serial, value in units])
    for reading in history[5:]:
        reading.row.uut_lot_number = "bad"
    for reading in history[:5]:
        reading.row.uut_lot_number = "good"
    first = _history(history).patterns[0]
    assert first.variable == "uut_lot_number"
    assert first.averages.startswith("bad 196.8 mV (5), good 181.94 mV (5)")


def test_a_first_unit_has_no_pattern() -> None:
    found = _history(_readings(("SN", _A, 203.2)))
    assert found.patterns == []
    assert found.summary == "No other unit has been measured at these conditions."


def test_a_run_with_no_serial_is_a_unit_of_its_own() -> None:
    found = _history(_readings(("", _A, 180.0), ("", _A, 181.0), ("", _A, 182.0)))
    assert found.summary.startswith("2 other units measured at these conditions")
    assert "This unit has" not in found.summary


def test_a_long_history_keeps_the_readings_nearest_in_time() -> None:
    long = _readings(*[(f"U{i}", _A, 180 + i % 7) for i in range(200)])
    for index, first in ((0, "run-0"), (100, "run-25"), (199, "run-50")):
        found = _history(long, index)
        rows = list(csv.DictReader(io.StringIO(found.table)))
        assert (rows[0]["run"], len(rows), found.readings_left_out) == (first, 150, 50)


def test_the_text_sets_the_run_against_nominal() -> None:
    fail, light = _readings(("SN", _A, 203.2), ("SN", _A, 99.1))
    fail.row.limit_nominal, light.row.limit_nominal, light.row.run_id = 180, 98, fail.row.run_id
    light = light.model_copy(update={"input_set_code": "light", "conditions": "load=10"})
    text = history_text(reading_history(fail, [fail, light]), "SN")
    assert text.startswith("dropout: SN read 203.2 mV [failed], limit <= 198 mV")
    assert "- load=10: 99.1 mV, 1.1 mV above nominal 98 mV [passed]" in text
    assert "203.2 mV, 23.2 mV above nominal 180 mV [failed]" in text


_BENCH_A = [177.8, 180.2, 180.1, 182.9, 180.8, 182.6, 188.4, 191.9, 193.9]
_BENCH_B = [183.3, 177.7, 178.8, 182.0, 179.9, 178.9, 181.2]


@pytest.fixture(scope="module")
def dry_run() -> str:
    """The dry-run data as stored runs; the id of LP-030's failed run."""
    part = f"PN-DIAGNOSE-{uuid4().hex[:8]}"
    units = [(f"LP-{10 + 2 * i:03d}", _A, v) for i, v in enumerate(_BENCH_A)]
    units.append(("LP-030", _A, 203.2))
    units += [(f"LP-{11 + 2 * i:03d}", _B, v) for i, v in enumerate(_BENCH_B)]
    units.append(("LP-030", _B, 179.2))
    runs_dir = resolve_data_dir() / "runs" / "test-diagnosis"
    failed = ""
    notifier = RunStore()
    try:
        for minute, (serial, bench, value) in enumerate(units):
            dropout = _Meas(
                name="dropout_voltage",
                value=value,
                unit="mV",
                characteristic="dropout_voltage",
                high=198.0,
                comparator="LE",
                outcome="failed" if value > 198 else "passed",
                inputs={"load_current": 0.15},
                outputs={"vin_actual": 3.2 + minute / 1000},
                # The retest on the second bench is a one-off sweep under another step name.
                step_path="sweep/step" if serial == "LP-030" and bench == _B else "sum/step",
            )
            light = _Meas(
                name="dropout_voltage",
                value=60.0,
                unit="mV",
                characteristic="dropout_voltage",
                high=198.0,
                comparator="LE",
                inputs={"load_current": 0.05},
                vector_index=1,
                step_path=dropout.step_path,
            )
            path, table = _synthetic_run(
                Path("."),
                [dropout, light],
                part=part,
                bench=bench,
                serial=serial,
                started=_START + timedelta(minutes=minute),
                output_dir=runs_dir,
                observed={"room": 21.5 + minute, "reel": "R1"},
            )
            notifier.notify_new_run(path)
            if value > 198:
                failed = table.column("run_id")[0].as_py()
    finally:
        notifier.close()
    return failed


def test_stored_runs_give_the_same_object_over_mcp_and_http(dry_run: str) -> None:
    app = FastAPI()
    app.include_router(create_api_router())
    client = TestClient(app)
    calls = [
        {"run_id": dry_run},
        {"run_id": dry_run, "measurement_name": "dropout_voltage"},
        {"run_id": dry_run, "measurement_name": "nope"},
        {"run_id": "00000000-none"},
    ]

    async def over_mcp() -> list[tuple[bool, dict]]:
        async with Client(create_mcp_server()) as mcp:
            results = []
            for arguments in calls:
                result = await mcp.call_tool("testerkit_history", arguments, raise_on_error=False)
                results.append((result.is_error, result.structured_content or {}))
            return results

    failed, named, unnamed, unknown = asyncio.run(over_mcp())
    for arguments, (is_error, body) in zip(calls[:3], (failed, named, unnamed), strict=True):
        query = {k: v for k, v in arguments.items() if k != "run_id"}
        response = client.get(f"/api/runs/{arguments['run_id']}/history", params=query)
        assert not is_error
        assert response.json() == body

    (reading,) = failed[1]["readings"]
    assert reading["conditions"] == "load_current=0.15"
    rows = list(csv.DictReader(io.StringIO(reading["table"])))
    # A measurement is its step, name, characteristic and pin: the retest that another step
    # recorded is a different one, whatever its characteristic.
    assert len(rows) == 17
    assert "step_path" not in rows[0]  # it never changes, so it is not a column
    # Values observed with the reading, and the run's instruments, are variables too.
    assert rows[0]["vin_actual"] == "3.2"
    # Every check of every run of the part, each run once.
    overview = list(csv.DictReader(io.StringIO(failed[1]["overview"])))
    heavy, light = (f"dropout_voltage load_current={load} (mV)" for load in ("0.15", "0.05"))
    assert len(overview) == 18
    assert [(r[heavy], r[light]) for r in overview if r["uut_serial_number"] == "LP-030"] == [
        ("203.2 F", "60"),
        ("", ""),  # the retest under the other step holds neither of this run's checks
    ]
    assert failed[1]["overview_checks_left_out"] == 0
    # So is what the run recorded for itself; what never changed is said once, not per reading.
    assert (rows[0]["room"], rows[1]["room"]) == ("21.5", "22.5")
    assert failed[1]["never_changed"]["reel"] == "R1"
    assert "reel" not in reading["never_changed"]
    assert [(r["conditions"], r["measurement_value"]) for r in reading["same_run"]] == [
        ("load_current=0.05", 60.0)
    ]
    assert failed[1]["text"].startswith("dropout_voltage at load_current=0.15: LP-030 read")


def test_readings_and_limits_are_in_the_unit_of_the_reading_asked_about() -> None:
    """Readings in V and mV were once compared as one unit (#328)."""
    readings = _readings(
        ("S1", _A, 3.3), ("S2", _A, 3.31), ("S3", _A, 3310), ("S5", _A, 2.0), ("S4", _A, 3.6),
        low=3.2,
        high=3.4,
    )  # fmt: skip
    for reading, unit in zip(readings, ["V", "V", "mV", "A", "V"], strict=True):
        reading.row.measurement_unit = unit
    readings[2].row.limit_low, readings[2].row.limit_high = 3200, 3400
    readings[2].row.measurement_outcome = "passed"

    found = _history(readings)

    assert found.summary == (
        "3 other units measured at these conditions and read 3.3 to 3.31 V; 0 failed. "
        "Left out 1 reading in a unit that does not convert to V: S5 (2 A)."
    )
    assert "3310" not in found.table and "S5" not in found.table
    assert "limit_low" in found.never_changed and "limit_high" in found.never_changed
    assert [p.variable for p in found.patterns if p.variable.startswith("limit")] == []
