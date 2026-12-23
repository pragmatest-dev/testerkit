"""The failure history: when a cause is named likely, and the same object over MCP and HTTP.

The stored-run test uses the canonical runs daemon, isolated by a unique ``uut_part_number``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.analysis.diagnosis import (
    ConditionedReading,
    ReadingDiagnosis,
    diagnose_reading,
    diagnosis_text,
    t_two_sided,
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


def _diagnose(readings: Sequence[ConditionedReading], index: int = -1) -> ReadingDiagnosis:
    return diagnose_reading(readings[index], readings)


def _likely(diagnosis: ReadingDiagnosis) -> set[str]:
    return {c.cause for c in diagnosis.causes if c.status == "likely"}


# Units that read normally on the other bench, for the limits.
_NORMAL = [(f"N{i}", _B, v) for i, v in enumerate([180, 181, 179, 182, 178, 180, 181])]
# The latest other unit on the bench and a lot mate on each bench are all high.
_BENCH_AND_BATCH = _readings(
    *_NORMAL,
    ("L2", _B, 195),
    ("N8", _B, 180),
    ("L1", _A, 215),
    ("SN", _A, 215),
    lots={"L1": "7", "L2": "7", "SN": "7"},
)


# One bad unit, tried on both benches: the normal state of any lab's history.
_ONE_BAD = [("BAD", _A, 210), ("BAD", _B, 210)]
# Bench A creeps up; the unit just before SN is still inside, and SN is normal on bench B.
_CLIMB = _readings(
    *_NORMAL,
    *[(f"A{i}", _A, v) for i, v in enumerate([180, 182, 183, 184, 185])],
    ("SN", _B, 180),
    ("SN", _A, 201),
)


@pytest.mark.parametrize(
    ("readings", "likely"),
    [
        pytest.param(
            _readings(*_NORMAL, ("A1", _A, 200), ("SN", _B, 180), ("SN", _A, 201)),
            {"bench"},
            id="bench-even-when-the-two-benches-are-far-apart",
        ),
        pytest.param(
            _readings(*_NORMAL, ("A1", _A, 180), ("SN", _A, 180), ("SN", _A, 201)),
            {"contact"},
            id="contact",
        ),
        pytest.param(
            _readings(
                *_NORMAL,
                ("A1", _A, 180),
                ("SN", _B, 201),
                ("N8", _B, 180),
                ("SN", _A, 200),
                ("SN", _A, 201),
            ),
            {"unit"},
            id="unit",
        ),
        pytest.param(
            _readings(
                *_NORMAL,
                ("L1", _A, 195),
                ("L2", _B, 195),
                ("A1", _A, 180),
                ("SN", _A, 201),
                lots={"L1": "7", "L2": "7", "SN": "7"},
            ),
            {"batch"},
            id="batch",
        ),
        pytest.param(
            _readings(
                *[(f"N{i}", _B, v) for i, v in enumerate([199, 201, 197, 200, 196])],
                ("A1", _A, 200),
                ("SN", _A, 199.5),
            ),
            {"design", "limit_or_test"},
            id="design-or-limit",
        ),
        pytest.param(_BENCH_AND_BATCH, set(), id="bench-and-batch"),
        pytest.param(
            _readings(*_NORMAL, *_ONE_BAD, ("A1", _A, 200), ("SN", _B, 180), ("SN", _A, 201)),
            {"bench"},
            id="one-bad-unit-on-record-is-not-the-design",
        ),
        pytest.param(
            _readings(*_NORMAL, *_ONE_BAD, ("A1", _A, 180), ("SN", _A, 180), ("SN", _A, 201)),
            {"contact"},
            id="one-bad-unit-on-record-does-not-hide-a-contact",
        ),
        pytest.param(_CLIMB, {"bench"}, id="bench-climbs-though-the-unit-before-is-inside"),
        pytest.param(
            [
                r
                for r in _CLIMB
                if (r.row.uut_serial_number, r.row.station_definition) != ("SN", _B)
            ],
            set(),
            id="a-climb-without-the-unit-on-another-bench",
        ),
        pytest.param(
            _readings(*_NORMAL, ("L1", _A, 200), ("SN", _A, 201), lots={"L1": "7", "SN": "7"}),
            set(),
            id="a-lot-read-on-one-bench-only-is-not-the-bench",
        ),
        pytest.param(
            _readings(
                *_NORMAL,
                *[(f"L{i}", b, v) for i, (b, v) in enumerate([(_B, 210), (_A, 200)] * 3)],
                ("SN", _A, 201),
                lots={"SN": "7"} | {f"L{i}": "7" for i in range(6)},
            ),
            {"batch"},
            id="a-lot-that-fails-on-both-benches-is-not-the-design",
        ),
        pytest.param(_readings(("SN", _A, 201)), set(), id="first-unit"),
        pytest.param(
            _readings(("A1", _A, 180), ("A2", _A, 181), ("SN", _A, 201)), set(), id="one-bench"
        ),
        pytest.param(
            _readings(("N1", _B, 180), ("N2", _B, 182), ("N3", _B, 181), ("SN", _A, 190), high=185),
            set(),
            id="three-units-flag-nothing",
        ),
        pytest.param(
            _readings(("N1", _B, 180), ("N2", _B, 180), ("SN", _A, 201)), set(), id="identical"
        ),
    ],
)
def test_a_cause_is_likely_only_when_its_row_holds(
    readings: list[ConditionedReading], likely: set[str]
) -> None:
    diagnosis = _diagnose(readings)
    assert _likely(diagnosis) == likely, diagnosis.summary
    assert [c.cause for c in diagnosis.causes] == [
        "unit",
        "contact",
        "bench",
        "batch",
        "design",
        "limit_or_test",
    ]
    assert diagnosis.summary.startswith("Not enough data to know the cause yet.") != bool(likely)


def test_what_the_summary_and_the_checks_say_when_nothing_is_likely() -> None:
    first = _diagnose(_readings(("SN", _A, 201)))
    assert "This is the first unit, so there is nothing to compare it with." in first.summary
    assert first.control_limits is None
    assert [c.check.split()[0] for c in first.next_checks] == [
        "Confirm",
        "Reseat",
        "Retest",
        "Test",
    ]
    both = _diagnose(_BENCH_AND_BATCH)
    assert "more than one cause: bench and batch" in both.summary


@pytest.mark.parametrize(
    ("readings", "check"),
    [
        pytest.param(
            _readings(*_NORMAL, ("SN", _A, 215), ("SN", _A, 215), ("SN", _B, 180)),
            f"Test N6 on {_A}.",
            id="normal-elsewhere-so-try-a-good-unit-here",
        ),
        pytest.param(
            _readings(
                *_NORMAL,
                ("A1", _A, 180),
                ("SN", _A, 215),
                ("SN", _A, 215),
                ("SN", _B, 215),
                lots={"SN": "7"},
            ),
            f"Test another unit of lot 7 on {_A}.",
            id="one-unit-of-a-lot-so-try-another",
        ),
        pytest.param(
            _readings(("N0", _B, 180), ("SN", _A, 215), ("SN", _A, 215), ("SN", _B, 215)),
            f"Measure another unit on {_B} (1 unit so far).",
            id="too-few-units-for-a-normal-range",
        ),
    ],
)
def test_there_is_a_next_check_after_the_unit_was_tried_on_both_benches(
    readings: list[ConditionedReading], check: str
) -> None:
    first_failure = next(i for i, r in enumerate(readings) if r.row.measurement_value == 215)
    assert check in [c.check for c in _diagnose(readings, first_failure).next_checks]


def test_the_bench_is_compared_at_every_condition_and_a_good_unit_before_does_not_clear_it() -> (
    None
):
    light = [
        ConditionedReading(
            input_set_code="light",
            conditions="load=0.01",
            row=r.row.model_copy(update={"measurement_value": value}),
        )
        for r, value in zip(_CLIMB[-2:], (98.0, 99.6), strict=True)
    ]
    diagnosis = diagnose_reading(_CLIMB[-1], [*_CLIMB, *light])
    bench = next(c for c in diagnosis.causes if c.cause == "bench")
    assert bench.evidence_against == []
    assert any("+1.6 mV at load=0.01" in e and "+21 mV" in e for e in bench.evidence_for), bench
    alone = _diagnose(_readings(*_NORMAL, ("A1", _A, 180), ("SN", _A, 201)))
    assert next(c for c in alone.causes if c.cause == "bench").status == "possible"


def test_a_later_repair_does_not_change_what_an_old_failure_shows() -> None:
    old = [*_NORMAL, ("A1", _A, 200), ("SN", _B, 180), ("SN", _A, 201)]
    later = _readings(*old, ("A2", _A, 180), ("A3", _A, 181), ("SN", _A, 180))
    assert _likely(_diagnose(later, len(old) - 1)) == {"bench"}


def test_a_known_unit_at_a_new_condition_is_not_called_the_first_unit() -> None:
    earlier = _readings(*_NORMAL, ("SN", _A, 180))
    new = _readings(*_NORMAL, ("SN", _A, 180), ("SN", _A, 201))[-1]
    new = new.model_copy(update={"input_set_code": "new"})
    summary = diagnose_reading(new, [*earlier, new]).summary
    assert "first unit" not in summary
    assert "No other unit was measured at these conditions." in summary


def test_a_normal_reading_that_passed_has_no_cause_to_look_for() -> None:
    normal = _diagnose(_readings(*_NORMAL, ("SN", _A, 180)))
    assert normal.summary.startswith("This reading passed and is inside")
    assert (normal.causes, normal.next_checks) == ([], [])
    alone = _diagnose(_readings(("SN", _A, 180)))
    assert "no range from other benches" in alone.summary


def test_the_text_sets_the_run_against_nominal() -> None:
    fail, light = _readings(("SN", _A, 203.2), ("SN", _A, 99.1))
    fail.row.limit_nominal, light.row.limit_nominal, light.row.run_id = 180, 98, fail.row.run_id
    light = light.model_copy(update={"input_set_code": "light", "conditions": "load=10"})
    text = diagnosis_text(diagnose_reading(fail, [fail, light]))
    assert "This is the first unit" in text
    assert "- load=10: 99.1 mV, 1.1 mV above nominal 98 mV [passed]" in text
    assert "203.2 mV, 23.2 mV above nominal 180 mV [failed]" in text


def test_a_low_side_limit_and_a_reading_that_passed() -> None:
    low = _readings(*_NORMAL, ("A1", _A, 160), ("SN", _B, 180), ("SN", _A, 159), high=None, low=170)
    bench = _diagnose(low)
    assert _likely(bench) == {"bench"}
    assert bench.next_checks[0].check.startswith(f"Take {_A} out of use")
    # Passed, yet like the latest other unit on its bench it sits above the other bench.
    passed = _diagnose(_readings(*_NORMAL, ("A1", _A, 192), ("SN", _A, 193)))
    assert passed.reading.outcome == "passed"
    assert passed.reading.outside == "high"
    assert _likely(passed) == {"bench"}


def test_the_t_value_matches_the_tables() -> None:
    assert t_two_sided(1) == pytest.approx(235.8, abs=0.1)
    assert t_two_sided(6) == pytest.approx(4.904, abs=0.001)
    assert t_two_sided(1000) == pytest.approx(3.008, abs=0.002)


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
                result = await mcp.call_tool("testerkit_diagnose", arguments, raise_on_error=False)
                results.append((result.is_error, result.structured_content or {}))
            return results

    failed, named, unnamed, unknown = asyncio.run(over_mcp())
    for arguments, (is_error, body) in zip(calls[:3], (failed, named, unnamed), strict=True):
        query = {k: v for k, v in arguments.items() if k != "run_id"}
        response = client.get(f"/api/runs/{arguments['run_id']}/diagnosis", params=query)
        assert not is_error
        assert response.json() == body

    (reading,) = failed[1]["readings"]
    assert {c["cause"] for c in reading["causes"] if c["status"] == "likely"} == {"bench"}
    assert "LP-024 read 191.9 mV" in reading["summary"]
    assert "LP-026 read 193.9 mV" in reading["summary"]
    assert reading["conditions"] == "load_current=0.15"
    # Any step, as the measurement has a characteristic: the sweep's retest counts.
    assert [(r["bench"], r["value"]) for r in reading["unit_history"]] == [(_B, 179.2)]
    assert [(r["conditions"], r["value"]) for r in reading["same_run"]] == [
        ("load_current=0.05", 60.0)
    ]
    assert reading["population"] == {"units": 16, "failed": 0}
    assert failed[1]["text"].startswith("dropout_voltage at load_current=0.15: LP-030 read")

    assert [r["conditions"] for r in named[1]["readings"]] == [
        "load_current=0.15",
        "load_current=0.05",
    ]
    assert "It recorded: dropout_voltage." in unnamed[1]["message"]
    assert unknown[0] is True
    assert unknown[1]["status"] == 404
    assert client.get("/api/runs/00000000-none/diagnosis").status_code == 404
