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

from testerkit.analysis.runs_query import RunsQuery
from testerkit.api.app import create_api_router
from testerkit.cli import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.mcp.tools import metrics_tool
from testerkit.ui.pages.metrics_page import _fetch_pareto_data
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


def test_every_metrics_surface_filters_by_profile(
    client: TestClient,
    lot_part: str,  # noqa: F811
) -> None:
    """The two LOT-A runs are the ones that used ``lot-a-profile``."""
    runner = CliRunner()
    for action in ("summary", "pareto", "ppk", "trend", "retest", "time-loss"):
        extra = {"min_samples": 1} if action == "ppk" else {}
        for profile, found in (("lot-a-profile", True), ("no-such-profile", False)):
            args = ["metrics", action, "--uut-part-number", lot_part, "--profile-id", profile]
            args += ["--min-samples", "1"] if action == "ppk" else []
            cli = runner.invoke(main, [*args, "--json"])
            assert cli.exit_code == 0, cli.output
            assert bool(json.loads(cli.output)) is found
            params = {"uut_part_number": lot_part, "profile_id": profile, **extra}
            assert bool(client.get(f"/api/metrics/{action}", params=params).json()["data"]) is found
            tool = metrics_tool(
                action.replace("-", "_"),
                uut_part_number=lot_part,
                profile_id=profile,
                min_samples=1,
            )
            assert bool(tool["data"]) is found
    for group_by in ("part", "step", "measurement"):
        rows, *_ = _fetch_pareto_data(
            str(resolve_data_dir()),
            group_by,
            None,
            [lot_part],
            None,
            None,
            None,
            None,
            ["lot-a-profile"],
        )
        assert sum(row["total"] for row in rows) == 2
    with RunsQuery() as q:
        assert "lot-a-profile" in q.distinct_filter_values()["profile_id"]
