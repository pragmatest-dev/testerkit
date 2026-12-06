"""The ``lot`` filter on the metrics CLI subcommands, HTTP routes and the MCP tool.

Each passes ``lot`` to the same query as ``part`` / ``station``. Data comes from
``test_lot_filter.py`` (LOT-A two production runs of the unique part).
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.cli import main
from testerkit.mcp.tools import metrics_tool
from tests.test_measurements_query.test_lot_filter import lot_part  # noqa: F401  (fixture)


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


@pytest.mark.parametrize("command", ["summary", "ppk", "trend", "retest", "time-loss"])
def test_cli_metrics_lot(command: str, lot_part: str) -> None:  # noqa: F811
    runner = CliRunner()
    args = ["metrics", command, "--uut-part-number", lot_part, "--json"]
    if command == "ppk":
        args += ["--min-samples", "1"]
    hit = runner.invoke(main, [*args, "--uut-lot-number", "LOT-A"])
    miss = runner.invoke(main, [*args, "--uut-lot-number", "LOT-NONE"])
    assert hit.exit_code == 0, hit.output
    assert json.loads(hit.output)
    assert miss.exit_code == 0, miss.output
    assert json.loads(miss.output) == []


@pytest.mark.parametrize("group_by", ["part", "step", "measurement"])
def test_cli_pareto_lot(group_by: str, lot_part: str) -> None:  # noqa: F811
    runner = CliRunner()
    args = ["metrics", "pareto", "--uut-part-number", lot_part, "--group-by", group_by, "--json"]
    hit = runner.invoke(main, [*args, "--uut-lot-number", "LOT-A"])
    miss = runner.invoke(main, [*args, "--uut-lot-number", "LOT-NONE"])
    assert hit.exit_code == 0, hit.output
    assert json.loads(hit.output)
    assert json.loads(miss.output) == []


@pytest.mark.parametrize("route", ["summary", "pareto", "ppk", "trend", "retest", "time-loss"])
def test_http_metrics_lot(route: str, client: TestClient, lot_part: str) -> None:  # noqa: F811
    extra = {"min_samples": 1} if route == "ppk" else {}
    hit = client.get(
        f"/api/metrics/{route}",
        params={"uut_part_number": lot_part, "uut_lot_number": "LOT-A", **extra},
    )
    miss = client.get(
        f"/api/metrics/{route}",
        params={"uut_part_number": lot_part, "uut_lot_number": "LOT-NONE", **extra},
    )
    assert hit.status_code == 200
    assert hit.json()["data"]
    assert miss.json()["data"] == []


@pytest.mark.parametrize("action", ["summary", "pareto", "ppk", "trend", "retest", "time_loss"])
def test_mcp_metrics_lot(action: str, lot_part: str) -> None:  # noqa: F811
    hit = metrics_tool(action, uut_part_number=lot_part, uut_lot_number="LOT-A", min_samples=1)
    miss = metrics_tool(action, uut_part_number=lot_part, uut_lot_number="LOT-NONE", min_samples=1)
    assert hit["data"]
    assert miss["data"] == []
