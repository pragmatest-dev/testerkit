"""What the panels of the bundled Grafana dashboards count, and how their lists filter."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.events import InstrumentConnected, InstrumentDisconnected
from testerkit.data.models import UUT, Outcome, TestRun, TestStep, TestVector
from testerkit.data.run_store import RunStore
from testerkit.grafana import cli
from testerkit.grafana.server import DaemonQueries

_DASHBOARDS = Path(__file__).parent.parent / "src" / "testerkit" / "grafana" / "dashboards"
_ID = f"GF{uuid4().hex[:8]}"
_START = datetime(2026, 5, 4, 10, 0, tzinfo=UTC)

# One unit fails and passes at the second try, one passes, one errors, and one is aborted before
# it passes: first-pass 2 of 4, pass rate 3 of the 5 runs with a verdict.
_RUNS = [
    ("A", Outcome.FAILED, "production"),
    ("A", Outcome.PASSED, "production"),
    ("B", Outcome.PASSED, "production"),
    ("C", Outcome.ERRORED, "production"),
    ("D", Outcome.ABORTED, "production"),
    ("D", Outcome.PASSED, "characterization"),
]


@pytest.fixture(scope="module", autouse=True)
def _runs() -> None:
    store = RunStore()
    try:
        for minute, (serial, outcome, phase) in enumerate(_RUNS):
            started = _START + timedelta(minutes=minute)
            run = TestRun(
                uut=UUT(uut_serial_number=f"{_ID}-{serial}", uut_part_number=_ID),
                station_definition=_ID,
                part_definition=_ID,
                test_phase=phase,
                outcome=outcome,
                started_at=started,
                ended_at=started + timedelta(seconds=10),
                steps=[TestStep(name="s", vectors=[TestVector(index=0, outcome=outcome)])],
            )
            backend = ParquetBackend(data_dir=resolve_data_dir())
            store.notify_new_run(backend.save_test_run(run))
    finally:
        store.close()


def _panel(dashboard: str, title: str, chosen: dict[str, list[str]]) -> list[dict[str, Any]]:
    """The rows of a panel, its variables filled in as Grafana fills them: a variable left on
    All is its ``allValue`` as written, ``:sqlstring`` quotes each chosen value."""
    content = json.loads((_DASHBOARDS / f"{dashboard}.json").read_text())
    (panel,) = [p for p in content["panels"] if p["title"] == title]
    sql = panel["targets"][0]["rawSql"]
    for variable in content["templating"]["list"]:
        name = variable["name"]
        values = chosen.get(name)
        filled = ",".join(f"'{v}'" for v in values) if values else variable.get("allValue", "")
        sql = sql.replace(f"${{{name}:sqlstring}}", filled)
    sql = sql.replace("${__from:date}", "2026-05-01").replace("${__to:date}", "2026-05-09")
    assert not re.search(r"\$\{", sql), sql
    table = DaemonQueries(resolve_data_dir()).query(sql)
    assert table is not None
    return table.to_pylist()


_MINE = {"station": [_ID]}


def test_first_pass_yield_is_the_one_of_the_metrics() -> None:
    (row,) = _panel("yield_overview", "First-Pass Yield Over Time", _MINE)
    with MeasurementsQuery() as q:
        metrics = q.yield_overall(station_definition=_ID, test_phase="all")

    assert metrics is not None
    assert (metrics.first_pass_passed, metrics.first_pass_total) == (2, 4)
    assert float(row["fpy"]) == 50.0


def test_pass_rate_counts_the_runs_with_a_verdict() -> None:
    (row,) = _panel("yield_overview", "Pass Rate", _MINE)
    assert float(row["pass_rate_pct"]) == 60.0


@pytest.mark.parametrize(
    ("chosen", "total"),
    [
        ({}, 6),
        ({"phase": ["characterization"]}, 1),
        ({"phase": ["production", "characterization"]}, 6),
        ({"part": [_ID], "phase": ["production"]}, 5),
        ({"part": ["no-such", "nor-this"]}, 0),
    ],
)
def test_one_and_two_chosen_values_filter(chosen: dict[str, list[str]], total: int) -> None:
    (row,) = _panel("yield_overview", "Total Runs", {**_MINE, **chosen})
    assert row["total"] == total


def test_the_recent_runs_follow_the_lists() -> None:
    chosen = {**_MINE, "phase": ["characterization"], "part": [_ID]}
    (row,) = _panel("yield_overview", "Recent Runs", chosen)
    assert row["uut_serial_number"] == f"{_ID}-D"
    assert _panel("yield_overview", "Recent Runs", {**_MINE, "part": ["no-such"]}) == []


def test_the_station_list_says_what_it_holds() -> None:
    content = json.loads((_DASHBOARDS / "yield_overview.json").read_text())
    (station,) = [v for v in content["templating"]["list"] if v["name"] == "station"]
    assert station["label"] == "Station definition"


def test_no_list_value_is_quoted_by_the_query_itself() -> None:
    """Grafana quotes the values of a list that takes several; quotes in the query would
    double them and empty the panel."""
    for path in _DASHBOARDS.glob("*.json"):
        content = json.loads(path.read_text())
        several = [
            v["name"]
            for v in content.get("templating", {}).get("list", [])
            if v.get("multi") or v.get("includeAll")
        ]
        for panel in content["panels"]:
            for target in panel.get("targets", []):
                for name in several:
                    assert f"'${{{name}}}'" not in target.get("rawSql", ""), path.name


def test_every_pie_has_a_slice_for_each_row() -> None:
    pies = [
        panel
        for path in _DASHBOARDS.glob("*.json")
        for panel in json.loads(path.read_text())["panels"]
        if panel["type"] == "piechart"
    ]
    assert pies and all(p["options"]["reduceOptions"]["values"] for p in pies)


@pytest.mark.parametrize(
    ("existing", "written", "said"),
    [
        ("127.0.0.1:5433", None, "Found existing datasource: u1"),
        ("127.0.0.1:5000", "PUT", "address 127.0.0.1:5000 is now 127.0.0.1:5433"),
    ],
)
def test_setup_gives_an_existing_datasource_the_new_address(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    existing: str,
    written: str | None,
    said: str,
) -> None:
    asked: list[tuple[str, str, dict | None]] = []

    def request(
        url: str, path: str, method: str = "GET", body: dict | None = None, **_: Any
    ) -> Any:
        asked.append((method, path, body))
        return [{"name": "TesterKit", "uid": "u1", "url": existing}] if method == "GET" else {}

    monkeypatch.setattr(cli, "_grafana_request", request)
    assert cli._create_or_find_datasource("http://g", "127.0.0.1", 5433, {}) == "u1"

    assert said in capsys.readouterr().out
    changes = [(m, p, b["url"]) for m, p, b in asked if m != "GET" and b]
    assert changes == ([(written, "/api/datasources/uid/u1", "127.0.0.1:5433")] if written else [])


def test_the_instrument_panels_name_the_instrument() -> None:
    session_id, role = uuid4(), f"dmm_{_ID}"
    store = EventStore()
    try:
        for event in (
            InstrumentConnected(
                session_id=session_id, instrument_role=role, resource_name="R1", occurred_at=_START
            ),
            InstrumentDisconnected(session_id=session_id, instrument_role=role, occurred_at=_START),
        ):
            store.emit(event)
        assert len(store.events(session_id=session_id)) == 2
    finally:
        store.close()

    def panel(title: str) -> list[dict[str, Any]]:
        return _panel("asset_utilization", title, {"instrument": [role]})

    assert {(r["instrument"], r["action"], r["cnt"]) for r in panel("Activity by Instrument")} == {
        (role, "connected", 1),
        (role, "disconnected", 1),
    }
    assert panel("Sessions per Instrument") == [{"instrument": role, "sessions": 1}]
    (hour,) = panel("Instrument Activity Over Time")
    assert (hour["instrument"], hour["operations"]) == (role, 2)
    recent = panel("Recent Instrument Operations")
    assert [r["instrument"] for r in recent] == [role, role]
    assert {r["resource_name"] for r in recent} == {"R1", None}
    assert "method" not in recent[0]
