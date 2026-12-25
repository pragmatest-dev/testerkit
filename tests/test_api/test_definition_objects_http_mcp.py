"""Every API object for a definition carries ``id``; MCP returns what HTTP returns (Y173)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.mcp import tools as mcp_tools

# MCP kind -> (folder, HTTP path, list key, file text, save content); all three names agree.
_KINDS = {
    "station": ("stations", "stations", "stations", "name: bench\n", {"name": "bench"}),
    "part": (
        "parts",
        "parts",
        "parts",
        "name: widget\ncharacteristics: {}\n",
        {"name": "widget", "characteristics": {}},
    ),
    "sequence": (
        "sequences",
        "sequences",
        "sequences",
        "steps:\n  - {name: a, test: t.py::t}\n",
        {"steps": [{"name": "a", "test": "t.py::t"}]},
    ),
    "fixture": ("fixtures", "fixtures", "fixtures", "name: jig\n", {"name": "jig"}),
    "instrument": (
        "instruments",
        "instruments",
        "instruments",
        "manufacturer: Acme\nmodel: M1\nname: d1\ntype: dmm\n",
        {"manufacturer": "Acme", "model": "M1", "name": "d1", "type": "dmm"},
    ),
    "asset": (
        "assets",
        "assets",
        "assets",
        "instrument: d1\nserial_number: S1\n",
        {"instrument": "d1", "serial_number": "S1"},
    ),
    "profile": (
        "profiles",
        "profiles",
        "profiles",
        "description: bring-up\n",
        {},
    ),
}


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for folder, _, _, text, _ in _KINDS.values():
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "d1.yaml").write_text(text)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def client(project: Path) -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def _json(value: object) -> object:
    return json.loads(json.dumps(value))


@pytest.mark.parametrize("kind", list(_KINDS))
def test_list_is_the_same_over_http_and_mcp_and_rows_carry_id(
    client: TestClient, project: Path, kind: str
) -> None:
    _, path, key, _, _ = _KINDS[kind]

    http = client.get(f"/api/{path}")
    mcp = mcp_tools.testerkit_tool(action="list", type=kind, project=str(project))

    assert http.status_code == 200
    assert _json(mcp) == http.json()
    assert set(http.json()) == {key, "problems"}
    assert [row["id"] for row in http.json()[key]].count("d1") == 1


@pytest.mark.parametrize("kind", [k for k in _KINDS if k != "profile"])
def test_get_is_the_http_body_with_no_wrapper_and_carries_id(
    client: TestClient, project: Path, kind: str
) -> None:
    _, path, _, _, _ = _KINDS[kind]

    http = client.get(f"/api/{path}/d1")
    mcp = mcp_tools.testerkit_tool(action="get", type=kind, id="d1", project=str(project))

    assert http.status_code == 200
    assert _json(mcp) == http.json()
    assert http.json()["id"] == "d1"
    assert "data" not in mcp


def test_profile_get_is_the_http_body_and_carries_id(client: TestClient, project: Path) -> None:
    http = client.get("/api/profiles/d1")
    mcp = mcp_tools.testerkit_tool(action="get", type="profile", id="d1", project=str(project))

    assert http.status_code == 200
    assert _json(mcp) == http.json()
    assert http.json()["id"] == "d1"
    assert http.json()["config"]["description"] == "bring-up"


@pytest.mark.parametrize("kind", ["station", "part", "profile"])
def test_get_of_a_broken_file_is_the_same_problem_over_http_and_mcp(
    client: TestClient, project: Path, kind: str
) -> None:
    folder, path, _, _, _ = _KINDS[kind]
    (project / folder / "bad.yaml").write_text("bogus_key: 1\n")

    http = client.get(f"/api/{path}/bad")
    mcp = mcp_tools.testerkit_tool(action="get", type=kind, id="bad", project=str(project))

    assert http.status_code == 422
    assert mcp == http.json()


@pytest.mark.parametrize("kind", [k for k in _KINDS if k != "profile"])
def test_save_result_carries_id_and_is_the_same_over_http_and_mcp(
    client: TestClient, project: Path, kind: str
) -> None:
    content = _KINDS[kind][4]
    if kind == "asset":
        # An asset with the same definition and serial as d1 is d1: the save updates it in place.
        content = content | {"serial_number": "S2"}

    mcp = mcp_tools.testerkit_tool(
        action="save", type=kind, id="saved", content=content, project=str(project)
    )
    Path(mcp["path"]).unlink()  # both surfaces create the same new file
    http = client.post(
        f"/api/save/{kind}/saved", json={"content": content, "project": str(project)}
    )

    assert http.status_code == 200
    assert mcp["success"] is True
    assert mcp["id"] == "saved"
    assert http.json() == mcp
