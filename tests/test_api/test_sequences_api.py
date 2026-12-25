"""``GET /api/sequences`` and ``/api/sequences/{name}``; CLI, MCP and HTTP agree (Y136)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.cli import main
from testerkit.mcp import tools as mcp_tools
from testerkit.store import get_sequence

_BUCK = """\
params: {temp: 25, vin: 5.0}
steps:
  - name: rail
    description: Output rail at nominal input
    test: tests/test_rail.py::test_rail
    limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}
    sweeps:
      - vin: {linear: {start: 3.3, stop: 5.5, count: 3}}
  - name: idle
    test: tests/test_rail.py::test_idle
    params: {temp: {param: temp}}
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "buck.yaml").write_text(_BUCK)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def client(project: Path) -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def test_list_returns_sequences_and_problems(client: TestClient, project: Path) -> None:
    (project / "sequences" / "broken.yaml").write_text("steps: [unclosed\n")

    response = client.get("/api/sequences")

    assert response.status_code == 200
    body = response.json()
    assert all(row.pop("version") for row in body["sequences"])
    assert body["sequences"] == [
        {
            "id": "buck",
            "interface": "buck(temp=25, vin=5.0)",
            "description": None,
            "step_count": 2,
        }
    ]
    assert [p["id"] for p in body["problems"]] == ["broken"]


def test_sequence_list_carries_description_and_step_count(
    client: TestClient, project: Path
) -> None:
    (project / "sequences" / "buck.yaml").write_text(f"description: Buck rails\n{_BUCK}")

    row = client.get("/api/sequences").json()["sequences"][0]

    assert row["description"] == "Buck rails"
    assert row["step_count"] == 2
    mcp = mcp_tools.testerkit_tool(action="list", type="sequence", project=str(project))
    assert mcp["sequences"][0] == row


def test_get_returns_the_model(client: TestClient) -> None:
    response = client.get("/api/sequences/buck")

    assert response.status_code == 200
    body = response.json()
    assert [s["name"] for s in body["steps"]] == ["rail", "idle"]
    assert body["steps"][0]["description"] == "Output rail at nominal input"
    assert body["params"] == {"temp": 25, "vin": 5.0}


def test_get_returns_the_sequences_description_over_http_and_mcp(
    client: TestClient, project: Path
) -> None:
    (project / "sequences" / "described.yaml").write_text(
        "description: Buck converter bring-up\nsteps:\n  - {name: a, test: t.py::t}\n"
    )

    http = client.get("/api/sequences/described").json()
    mcp = mcp_tools._get_sequence("described", str(project))

    assert http["description"] == "Buck converter bring-up"
    assert mcp["description"] == "Buck converter bring-up"


def test_get_unknown_is_404(client: TestClient) -> None:
    assert client.get("/api/sequences/nope").status_code == 404


def test_get_a_file_that_does_not_load_is_422_problem_json(
    client: TestClient, project: Path
) -> None:
    (project / "sequences" / "bad.yaml").write_text("id: bad\nsteps: []\n")

    response = client.get("/api/sequences/bad")

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "no id key" in json.dumps(response.json())


def test_cli_mcp_and_http_agree_including_a_step_description(
    client: TestClient, project: Path
) -> None:
    cli_list = json.loads(CliRunner().invoke(main, ["sequence", "list", "--json"]).output)
    http_list = client.get("/api/sequences").json()
    mcp_list = mcp_tools.testerkit_tool(action="list", type="sequence", project=str(project))
    assert cli_list == http_list == mcp_list

    http_one = client.get("/api/sequences/buck").json()
    mcp_one = mcp_tools.testerkit_tool(
        action="get", type="sequence", id="buck", project=str(project)
    )
    assert mcp_one == http_one
    assert http_one["steps"][0]["description"] == "Output rail at nominal input"

    shown = CliRunner().invoke(main, ["sequence", "show", "buck"]).output
    assert "Output rail at nominal input" in shown


def test_mcp_get_unknown_and_broken(project: Path) -> None:
    unknown = mcp_tools.testerkit_tool(
        action="get", type="sequence", id="nope", project=str(project)
    )
    assert unknown == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "detail": "Sequence 'nope' not found",
    }

    (project / "sequences" / "bad.yaml").write_text("id: bad\nsteps: []\n")
    broken = mcp_tools.testerkit_tool(action="get", type="sequence", id="bad", project=str(project))
    assert "no id key" in json.dumps(broken)


def test_mcp_save_writes_a_sequence_that_loads_back(project: Path) -> None:
    content = {
        "params": {"vin": 5.0},
        "steps": [
            {
                "name": "rail",
                "test": "tests/test_rail.py::test_rail",
                "description": "Rail",
                "sweeps": [{"vin": {"param": "vin"}}],
            }
        ],
    }

    result = mcp_tools.testerkit_tool(
        action="save", type="sequence", id="new_seq", content=content, project=str(project)
    )

    assert result["success"] is True
    saved = get_sequence("new_seq", project_root=project)
    assert saved is not None
    assert saved.steps[0].description == "Rail"
    assert saved.model_dump(exclude_defaults=True) == {
        "params": {"vin": 5.0},
        "steps": [
            {
                "name": "rail",
                "test": "tests/test_rail.py::test_rail",
                "description": "Rail",
                "sweeps": [{"vin": {"param": "vin"}}],
            }
        ],
    }


def test_http_save_path_accepts_a_sequence(client: TestClient, project: Path) -> None:
    response = client.post(
        "/api/save/sequence/via_http",
        json={
            "content": {"steps": [{"name": "a", "test": "tests/test_a.py::test_a"}]},
            "project": str(project),
        },
    )

    assert response.status_code == 200
    assert (project / "sequences" / "via_http.yaml").is_file()
