"""Metrics count by the hostname and the station definition, both (Y408)."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.analysis.measurement_facets import pareto_buckets
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.api.app import create_api_router
from testerkit.cli import main
from testerkit.data.models import TestRun
from testerkit.data.read_models import InputSetCellsRequest, InputSetValuesRequest
from testerkit.mcp.tools import metrics_tool

from .test_yield_rule import _ingest


@pytest.fixture(scope="module")
def two_stations_one_computer() -> str:
    """One computer: SN1 fails on sf_a and passes on sf_b, SN2 runs without a station. SN2's
    file holds "" for the definition, as a run saved before could."""
    part = f"PN-SF-{uuid4().hex[:8]}"
    host = "pc-sf"
    _ingest([("SN1", 0, "failed", None, "production")], station=host, part=part, bench="sf_a")
    _ingest([("SN1", 1, "passed", None, "production")], station=host, part=part, bench="sf_b")
    _ingest([("SN2", 0, "passed", None, "production")], station=host, part=part, bench="")
    return part


def test_each_definition_has_its_row_and_none_is_empty(two_stations_one_computer: str) -> None:
    part = two_stations_one_computer
    with MeasurementsQuery() as q:
        rows = q.yield_summary(uut_part_number=part, test_phase="all")
        overall = q.yield_overall(uut_part_number=part, test_phase="all")
        only = q.yield_summary(uut_part_number=part, test_phase="all", station_definition="sf_b")

    assert {r.station_hostname for r in rows} == {"pc-sf"}
    assert {r.station_definition for r in rows} == {"sf_a", "sf_b", None}
    assert sum(r.total_runs for r in rows) == 3
    assert overall is not None and overall.total_runs == 3
    assert [(r.station_definition, r.total_runs) for r in only] == [("sf_b", 1)]


def test_a_retest_on_another_definition_counts_in_the_first_ones_row(
    two_stations_one_computer: str,
) -> None:
    with MeasurementsQuery() as q:
        rows = q.retest(uut_part_number=two_stations_one_computer, test_phase="all")

    counted = {r.station_definition: (r.total_serials, r.retested_count) for r in rows}
    assert counted == {"sf_a": (1, 1), None: (1, 0)}


def test_pareto_labels_keep_two_definitions_apart() -> None:
    part = f"PN-SF-{uuid4().hex[:8]}"
    for bench in ("sf_a", "sf_b"):
        _ingest([("SN1", 0, "failed", None, "production")], station="pc-sf", part=part, bench=bench)
    with MeasurementsQuery() as q:
        labels = [
            b["bucket"] for b in pareto_buckets(q.pareto(uut_part_number=part, test_phase="all"))
        ]

    assert sorted(label.rpartition(" (")[2] for label in labels) == [
        "pc-sf · sf_a)",
        "pc-sf · sf_b)",
    ]


def test_pareto_counts_an_empty_and_a_missing_definition_together() -> None:
    part = f"PN-SF-{uuid4().hex[:8]}"
    for bench in ("", None):
        _ingest([("SN1", 0, "failed", None, "production")], station="pc-sf", part=part, bench=bench)
    with MeasurementsQuery() as q:
        rows = q.pareto(uut_part_number=part, test_phase="all")

    assert [(r.station_definition, r.fail_count) for r in rows] == [(None, 2)]


def test_every_surface_filters_by_station_definition(two_stations_one_computer: str) -> None:
    part = two_stations_one_computer
    app = FastAPI()
    app.include_router(create_api_router())
    client = TestClient(app)
    params = {"uut_part_number": part, "test_phase": "all", "station_definition": "sf_b"}

    cli = CliRunner().invoke(
        main,
        ["metrics", "yield", "--uut-part-number", part, "--test-phase", "all"]
        + ["--station-definition", "sf_b", "--json"],
    )
    assert cli.exit_code == 0, cli.output
    for rows in (
        json.loads(cli.output),
        client.get("/api/metrics/yield", params=params).json()["data"],
        metrics_tool("yield", uut_part_number=part, test_phase="all", station_definition="sf_b")[
            "data"
        ],
    ):
        assert [r["station_definition"] for r in rows] == ["sf_b"]
    with RunsQuery() as q:
        assert {"sf_a", "sf_b"} <= set(q.distinct_filter_values()["station_definition"])


def _cells(part: str, **filters: Any):
    request = InputSetCellsRequest.model_validate(
        {
            "step_path": "sum/step",
            "measurement_name": "v_out",
            "since": "2026-03-01",
            "uut_part_number": part,
            **filters,
        }
    )
    with MeasurementsQuery() as q:
        return q.input_set_cells(request)


@pytest.mark.parametrize(
    "rows_of",
    [
        lambda part, **f: MeasurementsQuery().ppk(uut_part_number=part, min_samples=1, **f),
        lambda part, **f: MeasurementsQuery().trend(uut_part_number=part, **f),
        lambda part, **f: MeasurementsQuery().retest(uut_part_number=part, **f),
        lambda part, **f: MeasurementsQuery().time_loss(uut_part_number=part, **f),
        lambda part, **f: MeasurementsQuery().pareto(uut_part_number=part, **f),
        lambda part, **f: StepsQuery().pareto(uut_part_number=part, **f),
        lambda part, **f: RunsQuery().pareto(uut_part_number=part, **f),
        _cells,
    ],
    ids=["ppk", "trend", "retest", "time-loss", "pareto", "steps", "runs", "cells"],
)
def test_the_definition_filter_narrows_every_metric(
    rows_of, two_stations_one_computer: str
) -> None:
    part = two_stations_one_computer
    hit = rows_of(
        part,
        test_phase="all" if rows_of is not _cells else ["production"],
        station_definition="sf_a",
    )
    miss = rows_of(
        part,
        test_phase="all" if rows_of is not _cells else ["production"],
        station_definition="sf_none",
    )

    assert hit and not miss
    assert {getattr(r, "station_definition", "sf_a") for r in hit} == {"sf_a"}


def test_a_cell_without_a_station_definition_is_chosen_again(
    two_stations_one_computer: str,
) -> None:
    cell = next(c for c in _cells(two_stations_one_computer) if c.station_definition is None)
    request = {
        "step_path": "sum/step",
        "measurement_name": "v_out",
        "since": "2026-03-01",
        "input_set_code": cell.input_set_code,
        "cell": cell.model_dump(mode="json"),
    }
    with MeasurementsQuery() as q:
        rows = q.input_set_values(InputSetValuesRequest.model_validate(request))

    assert [r.station_definition for r in rows] == [None]
    del request["cell"]["station_definition"]
    with pytest.raises(ValueError, match="choose the cell again"):
        InputSetValuesRequest.model_validate(request)


def test_an_empty_definition_is_saved_as_none() -> None:
    run = TestRun.model_validate(
        {
            "uut": {"uut_serial_number": "SN1"},
            "station_hostname": "pc-sf",
            "station_definition": "",
            "test_phase": "production",
        }
    )
    assert run.station_definition is None


def test_a_column_of_part_numbers_says_so(two_stations_one_computer: str) -> None:
    for command in (["yield"], ["pareto", "--group-by", "part"]):
        answer = CliRunner().invoke(
            main,
            ["metrics", *command, "--uut-part-number", two_stations_one_computer]
            + ["--test-phase", "all"],
        )
        assert answer.exit_code == 0, answer.output
        assert "Part number" in answer.output.splitlines()[0], answer.output
