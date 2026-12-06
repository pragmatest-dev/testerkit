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
marks:
  - timeout: 600
steps:
  - name: rail
    description: Rail voltage
    test: tests/test_rail.py::test_rail
  - name: other
    test: tests/test_rail.py::test_rail
    marks:
      - slow: null
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "buck.yaml").write_text(_SEQUENCE)
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "prod.yaml").write_text(
        "test_phase: production\nsequence: buck\nsteps:\n  rail:\n    limits:\n"
        "      v_rail: null\n    marks:\n      - timeout: 60\n"
    )
    (tmp_path / "profiles" / "ghost.yaml").write_text(
        "sequence: buck\nsteps:\n  ghost: {skip: true}\n"
    )
    (tmp_path / "profiles" / "lost.yaml").write_text("sequence: nope\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("def test_x():\n    pass\n")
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
    assert body["steps"][0]["limits"] == [
        {"name": "v_rail", "origin": "removed by profile", "value": None}
    ]
    assert {k["key"]: k["matched"] for k in body["keys"]} == {"rail": ["rail"]}


def test_each_step_carries_its_applied_description(client: TestClient, project: Path) -> None:
    (project / "profiles" / "desc.yaml").write_text(
        "sequence: buck\nsteps:\n  other:\n    description: Idle current (prod)\n"
    )

    steps = {s["path"]: s for s in client.get("/api/profiles/desc").json()["steps"]}

    assert steps["rail"]["description"] == "Rail voltage"
    assert steps["other"]["description"] == "Idle current (prod)"
    detail = profile_detail("desc")
    assert detail is not None
    by_path = {s.path: s for s in detail.steps}
    assert by_path["rail"].description == "Rail voltage"
    assert by_path["other"].description == "Idle current (prod)"


def test_a_sequence_skipped_step_shows_skipped_with_its_origin(project: Path) -> None:
    (project / "sequences" / "buck2.yaml").write_text(
        _SEQUENCE.replace("  - name: other\n", "  - name: other\n    skip: true\n")
    )
    (project / "profiles" / "p2.yaml").write_text("sequence: buck2\n")

    detail = profile_detail("p2")

    assert detail is not None
    steps = {s.path: s for s in detail.steps}
    assert steps["rail"].skipped is False
    assert steps["other"].skipped is True
    skip = [s.model_dump() for s in steps["other"].settings if s.name == "skip"]
    assert skip == [{"name": "skip", "value": "skipped by sequence buck2", "origin": "step"}]


def test_a_skipped_call_shows_its_steps_skipped_by_the_profile(project: Path) -> None:
    (project / "sequences" / "outer.yaml").write_text("steps:\n  - {name: down, sequence: buck}\n")
    (project / "profiles" / "p3.yaml").write_text(
        'sequence: outer\nsteps:\n  down: {skip: "bench has no load"}\n'
    )

    detail = profile_detail("p3")

    assert detail is not None
    steps = {s.path: s for s in detail.steps}
    assert steps["down/rail"].skipped is True
    skip = [s for s in steps["down/rail"].settings if s.name == "skip"]
    assert [(s.value, s.origin) for s in skip] == [
        ("skipped by profile p3: bench has no load", "profile")
    ]


def test_a_profile_skip_shows_the_steps_that_require_it_skipped_with_the_cause(
    project: Path,
) -> None:
    (project / "sequences" / "buck3.yaml").write_text(
        _SEQUENCE.replace("  - name: other\n", "  - name: other\n    requires: [rail]\n")
    )
    (project / "profiles" / "p4.yaml").write_text("sequence: buck3\nsteps:\n  rail: {skip: true}\n")

    detail = profile_detail("p4")

    assert detail is not None
    steps = {s.path: s for s in detail.steps}
    assert steps["other"].skipped is True
    skip = [s.model_dump() for s in steps["other"].settings if s.name == "skip"]
    assert skip == [
        {"name": "skip", "value": "requires 'rail', which was skipped", "origin": "step"}
    ]


def test_an_un_skip_inside_a_skipped_call_shows_why_it_does_not_run(project: Path) -> None:
    (project / "sequences" / "outer.yaml").write_text("steps:\n  - {name: down, sequence: buck}\n")
    (project / "profiles" / "p5.yaml").write_text(
        "sequence: outer\nsteps:\n  down: {skip: true}\n  down/rail: {skip: false}\n"
    )

    detail = profile_detail("p5")

    assert detail is not None
    steps = {s.path: s for s in detail.steps}
    assert steps["down/rail"].skipped is True
    assert "skip" in steps["down/rail"].overrides
    skip = [s.value for s in steps["down/rail"].settings if s.name == "skip"]
    assert skip == ["skipped by profile p5 (call down)"]


def test_marks_are_the_effective_marks_each_layer_replacing_whole(client: TestClient) -> None:
    steps = {s["path"]: s for s in client.get("/api/profiles/prod").json()["steps"]}
    # The profile's marks replace the sequence default; the step's own replace it too.
    assert steps["rail"]["marks"] == ["timeout: 60"]
    assert steps["other"]["marks"] == ["slow"]


def test_resolved_limit_values_carry_their_origin(client: TestClient, project: Path) -> None:
    (project / "profiles" / "tight.yaml").write_text(
        "sequence: buck\nsteps:\n  rail:\n    limits:\n"
        "      v_rail: {low: 3.25, high: 3.35, unit: V}\n"
    )
    steps = {s["path"]: s for s in client.get("/api/profiles/tight").json()["steps"]}
    assert steps["rail"]["limits"] == [
        {"name": "v_rail", "origin": "profile", "value": "3.25 to 3.35 V"}
    ]
    assert steps["other"]["limits"] == [
        {"name": "v_rail", "origin": "sequence default", "value": "3.2 to 3.4 V"}
    ]


def test_a_key_matching_no_step_is_an_error_like_the_run(client: TestClient) -> None:
    response = client.get("/api/profiles/ghost")
    assert response.status_code == 422
    assert "ghost" in response.text


def test_a_sequence_that_does_not_exist_is_an_error_not_no_sequence(client: TestClient) -> None:
    response = client.get("/api/profiles/lost")
    assert response.status_code == 422
    assert "nope" in response.text and "buck" in response.text


def test_sequence_less_profile_lists_keys_only(client: TestClient) -> None:
    body = client.get("/api/profiles/plain").json()
    assert body["steps"] == []
    assert body["keys"] == [{"key": "test_x", "matched": ["tests/test_x.py::test_x"]}]


def test_unknown_is_404(client: TestClient) -> None:
    assert client.get("/api/profiles/nope").status_code == 404
