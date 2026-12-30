"""Query filters are the exact run column names; an unknown query parameter is a 400 (Y144)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.api.config_lists import list_profiles_response
from testerkit.cli import main
from testerkit.mcp import tools as mcp_tools
from testerkit.mcp.tools import metrics_tool
from tests.test_measurements_query.test_lot_filter import lot_part  # noqa: F401  (fixture)

_ROUTES = ["yield", "pareto", "ppk", "trend", "retest", "time-loss"]


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


@pytest.fixture
def profiles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "sequences").mkdir()
    for name in ("buck", "boost"):
        (tmp_path / "sequences" / f"{name}.yaml").write_text(
            "steps:\n  - name: s\n    test: tests/test_x.py::test_x\n"
        )
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "prod.yaml").write_text("test_phase: production\nsequence: buck\n")
    (tmp_path / "profiles" / "dev.yaml").write_text("test_phase: development\nsequence: boost\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("def test_x():\n    pass\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _ids(body: dict) -> list[str]:
    return sorted(p["id"] for p in body["profiles"])


def test_profile_list_filters_http_mcp_cli_agree(profiles: Path) -> None:
    app = FastAPI()
    app.include_router(create_api_router())
    client = TestClient(app)

    http = client.get("/api/profiles", params={"test_phase": "production"})
    assert http.status_code == 200
    assert _ids(http.json()) == ["prod"]
    assert _ids(client.get("/api/profiles", params={"sequence": "boost"}).json()) == ["dev"]
    assert _ids(client.get("/api/profiles").json()) == ["dev", "prod"]

    via_mcp = mcp_tools.testerkit_tool(
        action="list", type="profile", project=str(profiles), test_phase="production"
    )
    assert _ids(via_mcp) == ["prod"]

    cli = CliRunner().invoke(main, ["profile", "list", "--test-phase", "production", "--json"])
    assert cli.exit_code == 0, cli.output
    assert _ids(json.loads(cli.output)) == ["prod"]
    assert list_profiles_response(test_phase="production").profiles[0].id == "prod"


def test_filtered_profile_list_still_reports_files_that_did_not_load(profiles: Path) -> None:
    """Y144: `problems` is always present, `[]` only when clean — a filter does not hide it."""
    (profiles / "profiles" / "broken.yaml").write_text("test_phase: [not, a, phase\n")
    app = FastAPI()
    app.include_router(create_api_router())
    http = TestClient(app).get("/api/profiles", params={"test_phase": "production"}).json()
    via_mcp = mcp_tools.testerkit_tool(
        action="list", type="profile", project=str(profiles), test_phase="production"
    )
    for body in (http, via_mcp):
        assert _ids(body) == ["prod"]
        assert [p["id"] for p in body["problems"]] == ["broken"]


@pytest.mark.parametrize(
    "path",
    [
        "/api/runs",
        "/api/parts",
        "/api/stations",
        "/api/sequences",
        "/api/fixtures",
        "/api/instruments",
        "/api/assets",
        "/api/events",
        "/api/prompts",
    ],
)
def test_every_route_rejects_an_unknown_query_parameter(path: str, client: TestClient) -> None:
    """Y144: one convention for every resource and query — unknown query parameter = 400."""
    response = client.get(path, params={"no_such_filter": "x"})
    assert response.status_code == 400
    assert "no_such_filter" in response.json()["detail"]


def test_profile_list_unknown_query_parameter_is_400(profiles: Path) -> None:
    app = FastAPI()
    app.include_router(create_api_router())
    response = TestClient(app).get("/api/profiles", params={"phase": "production"})
    assert response.status_code == 400
    assert "phase" in response.json()["detail"]


@pytest.mark.parametrize("route", _ROUTES)
def test_http_metrics_filters_are_run_columns(
    route: str,
    client: TestClient,
    lot_part: str,  # noqa: F811
) -> None:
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
    phase = client.get(
        f"/api/metrics/{route}", params={"test_phase": "production", "uut_part_number": lot_part}
    )
    assert phase.status_code == 200


@pytest.mark.parametrize("old", ["part", "lot", "phase", "station"])
@pytest.mark.parametrize("route", _ROUTES)
def test_http_metrics_old_filter_names_are_400(route: str, old: str, client: TestClient) -> None:
    response = client.get(f"/api/metrics/{route}", params={old: "x"})
    assert response.status_code == 400
    assert old in response.json()["detail"]


@pytest.mark.parametrize("action", ["yield", "pareto", "ppk", "trend", "retest", "time_loss"])
def test_mcp_metrics_filters_are_run_columns(action: str, lot_part: str) -> None:  # noqa: F811
    hit = metrics_tool(action, uut_part_number=lot_part, uut_lot_number="LOT-A", min_samples=1)
    miss = metrics_tool(action, uut_part_number=lot_part, uut_lot_number="LOT-NONE", min_samples=1)
    assert hit["data"]
    assert miss["data"] == []


def test_cli_metrics_uses_run_column_names(lot_part: str) -> None:  # noqa: F811
    runner = CliRunner()
    ok = runner.invoke(
        main,
        ["metrics", "yield", "--uut-part-number", lot_part, "--test-phase", "all", "--json"],
    )
    assert ok.exit_code == 0, ok.output
    assert json.loads(ok.output)
    old = runner.invoke(main, ["metrics", "yield", "--phase", "production"])
    assert old.exit_code != 0
    assert "--test-phase" in old.output
    old_part = runner.invoke(main, ["metrics", "yield", "--part", "x"])
    assert old_part.exit_code != 0
    assert "--uut-part-number" in old_part.output
    old_station = runner.invoke(main, ["metrics", "yield", "--station", "x"])
    assert old_station.exit_code != 0
    assert "--station-hostname" in old_station.output
    old_lot = runner.invoke(main, ["metrics", "yield", "--lot", "x"])
    assert old_lot.exit_code != 0
    assert "--uut-lot-number" in old_lot.output


def test_http_the_old_metrics_address_gives_the_new_one(client: TestClient) -> None:
    for query in ("", "?since=2026-01-31"):
        response = client.get(f"/api/metrics/summary{query}")
        assert response.status_code == 404
        assert "/api/metrics/yield" in response.json()["detail"]
    assert "/api/metrics/summary" not in client.get("/api/openapi.json").json()["paths"]


def test_http_metrics_station_hostname_filters(client: TestClient) -> None:
    response = client.get("/api/metrics/yield", params={"station_hostname": "nowhere"})
    assert response.status_code == 200
    assert response.json()["data"] == []
