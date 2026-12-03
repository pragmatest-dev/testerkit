"""``GET /api/profiles/{id}``, the MCP ``profile`` kind, the CLI and one service agree."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.api.config_lists import profile_detail
from testerkit.cli import main
from testerkit.mcp import tools as mcp_tools

_SEQUENCE = """\
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "buck.yaml").write_text(_SEQUENCE)
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "prod.yaml").write_text(
        "test_phase: production\nsequence: buck\nsteps:\n  rail:\n    limits:\n"
        "      v_rail: null\n  ghost: {skip: true}\n"
    )
    (tmp_path / "profiles" / "plain.yaml").write_text("steps:\n  test_x: {skip: true}\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def client(project: Path) -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def test_http_mcp_cli_and_service_agree(client: TestClient, project: Path) -> None:
    http = client.get("/api/profiles/prod").json()
    mcp = mcp_tools.testerkit_tool(action="get", type="profile", id="prod", project=str(project))
    cli = json.loads(CliRunner().invoke(main, ["profile", "show", "prod", "--json"]).output)
    detail = profile_detail("prod")
    assert detail is not None
    service = detail.model_dump(mode="json")
    assert http == mcp == cli == service


def test_bound_profile_resolves_steps_and_unmatched_keys(client: TestClient) -> None:
    body = client.get("/api/profiles/prod").json()
    assert body["steps"][0]["limits"] == [{"name": "v_rail", "origin": "removed by profile"}]
    assert {k["key"]: k["matched"] for k in body["keys"]} == {"rail": ["rail"], "ghost": []}


def test_sequence_less_profile_lists_keys_only(client: TestClient) -> None:
    body = client.get("/api/profiles/plain").json()
    assert body["steps"] == []
    assert body["keys"] == [{"key": "test_x", "matched": None}]


def test_unknown_is_404(client: TestClient) -> None:
    assert client.get("/api/profiles/nope").status_code == 404
