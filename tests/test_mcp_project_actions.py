"""``testerkit_project`` actions ``new``, ``validate`` and ``read path="docs:<page>"`` (Y218 (153)),
and the ``datasheet-to-test`` prompt returning the skill's workflow file (Y218 (150))."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp.types import TextContent

from testerkit.api.app import create_api_router
from testerkit.mcp import tools as mcp_tools
from testerkit.mcp.server import WORKFLOW_FILE, create_mcp_server


@pytest.fixture
def project(tmp_path: Path) -> str:
    result = mcp_tools.testerkit_tool(action="init", path=str(tmp_path / "proj"))
    return result["project_root"]


def test_new_copies_the_template_flat(project: str) -> None:
    result = mcp_tools.testerkit_tool(
        action="new", type="instrument", id="bench_dmm", template="generic_dmm", project=project
    )

    assert result == {
        "success": True,
        "id": "bench_dmm",
        "path": "instruments/bench_dmm.yaml",
        "template": "generic_dmm",
    }
    assert (Path(project) / "instruments" / "bench_dmm.yaml").is_file()


def test_new_defaults_the_id_to_the_template(project: str) -> None:
    result = mcp_tools.testerkit_tool(
        action="new", type="instrument", template="generic_psu", project=project
    )

    assert result["path"] == "instruments/generic_psu.yaml"


def test_new_refuses_an_existing_file_and_an_unknown_template(project: str) -> None:
    def new(name: str, template: str) -> dict:
        return mcp_tools.testerkit_tool(
            action="new", type="instrument", id=name, template=template, project=project
        )

    new("d1", "generic_dmm")
    again = new("d1", "generic_dmm")
    unknown = new("d2", "generic_nope")

    assert again["status"] == 422
    assert "already exists" in again["problems"][0]["problem"]
    assert unknown["status"] == 422
    assert "no instrument template" in unknown["detail"]


def test_new_needs_a_type_and_a_template(project: str) -> None:
    no_type = mcp_tools.testerkit_tool(action="new", template="generic_dmm", project=project)
    no_template = mcp_tools.testerkit_tool(action="new", type="instrument", project=project)

    assert no_type["status"] == 400
    assert no_template["status"] == 400


def test_validate_returns_the_cli_json_report(project: str) -> None:
    mcp_tools.testerkit_tool(
        action="new", type="instrument", id="d1", template="generic_dmm", project=project
    )
    (Path(project) / "instruments" / "bad.yaml").write_text("manufacturer: Acme\nbogus_key: 1\n")

    ok = mcp_tools.testerkit_tool(action="validate", path="instruments/d1.yaml", project=project)
    bad = mcp_tools.testerkit_tool(action="validate", path="instruments/bad.yaml", project=project)
    folder = mcp_tools.testerkit_tool(action="validate", path="instruments", project=project)

    assert ok == {
        "files": [
            {
                "file": "instruments/d1.yaml",
                "status": "passed",
                "errors": [],
                "warnings": [],
                "notes": [],
            }
        ],
        "passed": 1,
        "failed": 0,
    }
    assert bad["failed"] == 1
    assert bad["files"][0]["status"] == "failed"
    assert any("model" in err for err in bad["files"][0]["errors"])
    assert (folder["passed"], folder["failed"]) == (1, 1)


def test_validate_stays_inside_the_project_and_restores_the_working_directory(
    project: str,
) -> None:
    before = Path.cwd()

    outside = mcp_tools.testerkit_tool(action="validate", path="../elsewhere.yaml", project=project)
    missing = mcp_tools.testerkit_tool(
        action="validate", path="instruments/x.yaml", project=project
    )
    whole = mcp_tools.testerkit_tool(action="validate", project=project)

    assert (outside["status"], missing["status"]) == (422, 404)
    assert whole["failed"] == 0 and whole["passed"] == 1
    assert Path.cwd() == before


def test_validate_without_a_path_checks_the_whole_project_like_the_cli(project: str) -> None:
    mcp_tools.testerkit_tool(
        action="new", type="instrument", id="d1", template="generic_dmm", project=project
    )
    (Path(project) / "instruments" / "bad.yaml").write_text("manufacturer: Acme\nbogus_key: 1\n")
    broken = Path(project) / ".venv" / "lib" / "pkg" / "broken.yaml"
    broken.parent.mkdir(parents=True)
    broken.write_text("key: [unclosed\n")

    report = mcp_tools.testerkit_tool(action="validate", project=project)
    same = mcp_tools.testerkit_tool(action="validate", path=".", project=project)

    assert report == same
    assert [(f["file"], f["status"]) for f in report["files"]] == [
        ("instruments/bad.yaml", "failed"),
        ("instruments/d1.yaml", "passed"),
        ("testerkit.yaml", "passed"),
    ]


def test_http_validate_without_a_path_checks_the_whole_project(
    project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(project)
    mcp_tools.testerkit_tool(
        action="new", type="instrument", id="d1", template="generic_dmm", project=project
    )
    broken = Path(project) / ".venv" / "lib" / "pkg" / "broken.yaml"
    broken.parent.mkdir(parents=True)
    broken.write_text("key: [unclosed\n")
    app = FastAPI()
    app.include_router(create_api_router())

    reply = TestClient(app).get("/api/validate", params={"project": project})

    assert reply.status_code == 200
    assert reply.json() == mcp_tools.testerkit_tool(action="validate", project=project)
    assert [f["file"] for f in reply.json()["files"]] == [
        "instruments/d1.yaml",
        "testerkit.yaml",
    ]


def test_read_docs_page_needs_no_project() -> None:
    result = mcp_tools.testerkit_tool(action="read", path="docs:sequences/write-a-sequence")

    assert result["type"] == "docs"
    assert result["path"] == "docs:sequences/write-a-sequence"
    assert result["content"].lstrip().startswith("#")


def test_read_unknown_or_escaping_docs_page_is_404() -> None:
    for page in ("docs:nope/missing", "docs:../../pyproject", "docs:_internal/x"):
        assert mcp_tools.testerkit_tool(action="read", path=page)["status"] == 404


def test_the_datasheet_prompt_returns_the_workflow_file() -> None:
    server = create_mcp_server()

    prompt = asyncio.run(server.get_prompt("datasheet-to-test"))
    rendered = asyncio.run(prompt.render())

    # FastMCP 3 wraps the messages in a result; FastMCP 2 returns the list.
    content = getattr(rendered, "messages", rendered)[0].content
    assert isinstance(content, TextContent)
    text = content.text
    assert text == WORKFLOW_FILE.read_text()
    assert WORKFLOW_FILE.parts[-3:] == (
        "testerkit-datasheets",
        "references",
        "test-pipeline.md",
    )


def test_the_workflow_uses_only_mcp_calls_and_flat_instruments() -> None:
    text = WORKFLOW_FILE.read_text()
    quick_entry = WORKFLOW_FILE.with_name("quick-entry.md").read_text()

    assert "testerkit instrument new" not in text
    assert "testerkit docs show" not in text
    assert "instruments/{manufacturer}/" not in quick_entry
    assert "instruments/{manufacturer}_{model}.yaml" in quick_entry


def test_end_to_end_on_a_scratch_project(project: str) -> None:
    """The workflow's calls, in order: template, save, validate, list, read."""
    mcp_tools.testerkit_tool(
        action="new", type="instrument", id="bench_psu", template="generic_psu", project=project
    )
    saved = mcp_tools.testerkit_tool(
        action="save",
        type="instrument",
        id="acme_x1",
        content={"manufacturer": "Acme", "model": "X1", "name": "Acme X1", "type": "dmm"},
        project=project,
    )
    report = mcp_tools.testerkit_tool(
        action="validate", path="instruments/acme_x1.yaml", project=project
    )
    listed = mcp_tools.testerkit_tool(action="list", type="instrument", project=project)

    assert Path(saved["path"]) == Path(project) / "instruments" / "acme_x1.yaml"
    assert report["failed"] == 0
    assert {"bench_psu", "acme_x1"} <= {i["id"] for i in listed["instruments"]}
    docs = mcp_tools.testerkit_tool(action="read", path="docs:reference/instrument-file")
    assert docs["type"] == "docs"


def test_the_http_read_route_serves_a_docs_page_too() -> None:
    app = FastAPI()
    app.include_router(create_api_router())
    reply = TestClient(app).get("/api/read", params={"path": "docs:sequences/write-a-sequence"})

    assert reply.status_code == 200
    assert reply.json() == mcp_tools.testerkit_tool(
        action="read", path="docs:sequences/write-a-sequence"
    )


def test_profile_saves_through_the_store_and_validates(project: str) -> None:
    saved = mcp_tools.testerkit_tool(
        action="save",
        type="profile",
        id="bench",
        content={"test_phase": "development"},
        project=project,
    )
    bad = mcp_tools.testerkit_tool(
        action="save", type="profile", id="oops", content={"id": "x"}, project=project
    )

    assert saved["success"] is True and saved["id"] == "bench"
    assert (Path(project) / "profiles" / "bench.yaml").is_file()
    assert bad["status"] == 422
    assert not (Path(project) / "profiles" / "oops.yaml").exists()
    report = mcp_tools.testerkit_tool(
        action="validate", path="profiles/bench.yaml", project=project
    )
    assert report["passed"] == 1


def test_validate_never_changes_the_working_directory(
    project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_path: object) -> None:
        raise AssertionError("validate changed the working directory")

    monkeypatch.setattr("os.chdir", refuse)
    mcp_tools.testerkit_tool(
        action="new", type="instrument", id="d1", template="generic_dmm", project=project
    )

    report = mcp_tools.testerkit_tool(
        action="validate", path="instruments/d1.yaml", project=project
    )

    assert report["passed"] == 1


def test_the_http_new_and_validate_routes_match_the_actions(
    project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(project)
    app = FastAPI()
    app.include_router(create_api_router())
    client = TestClient(app)

    made = client.post(
        "/api/new/instrument", json={"template": "generic_dmm", "id": "h1", "project": project}
    )
    checked = client.get(
        "/api/validate", params={"path": "instruments/h1.yaml", "project": project}
    )
    missing = client.get(
        "/api/validate", params={"path": "instruments/none.yaml", "project": project}
    )

    assert made.status_code == 200 and made.json()["path"] == "instruments/h1.yaml"
    assert checked.status_code == 200 and checked.json()["passed"] == 1
    assert missing.status_code == 404


def test_the_instructions_show_the_part_and_station_examples() -> None:
    from testerkit.mcp.server import _build_instructions

    instructions = _build_instructions()
    assert "part_number: DEMO-BUCK-3V3" in instructions
    assert "resource_name: TCPIP::192.168.1.101::INSTR" in instructions


def _write_a_file_that_warns(project: str) -> list[dict[str, str]]:
    (Path(project) / "instruments").mkdir(exist_ok=True)
    (Path(project) / "instruments" / "i.yaml").write_text(
        "manufacturer: A\nmodel: B\ntype: eload\ncapabilities: []\n"
    )
    return [
        {
            "file": "instruments/i.yaml",
            "field": "type",
            "problem": "instrument type 'eload' is a synonym; read as 'electronic_load'",
            "fix": "write `electronic_load`",
        }
    ]


def test_validate_returns_the_warnings_of_a_passed_file(project: str) -> None:
    warnings = _write_a_file_that_warns(project)

    report = mcp_tools.testerkit_tool(action="validate", path="instruments/i.yaml", project=project)

    assert report["files"][0]["status"] == "passed"
    assert report["files"][0]["warnings"] == warnings


def test_http_validate_returns_the_warnings(project: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(project)
    warnings = _write_a_file_that_warns(project)
    app = FastAPI()
    app.include_router(create_api_router())

    reply = TestClient(app).get(
        "/api/validate", params={"path": "instruments/i.yaml", "project": project}
    )

    assert reply.json()["files"][0]["warnings"] == warnings


def test_validate_over_mcp_and_http_lists_every_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {
        "testerkit.yaml": "name: d\n",
        # Two equal wrong values, and a role that the profile's station lacks.
        "stations/sa.yaml": "instruments:\n  dmm: {type: dmm, resource_name: X, "
        "driver: unittest.mock.MagicMock}\n",
        "stations/sb.yaml": "colour: 1\nshade: 2\ninstruments:\n  psu: {type: psu, "
        "resource_name: X, driver: unittest.mock.MagicMock}\n",
        "tests/test_x.py": "def test_a(dmm):\n    pass\n",
        "sequences/q.yaml": "steps:\n  - name: a\n    test: tests/test_x.py::test_a\n"
        "    roles: {dmm: dmm}\n",
        "profiles/p.yaml": "sequence: q\nstations: [sb]\non_fail: maybe\non_error: maybe\n",
    }
    # The server starts on a good project; the files are written under it.
    (tmp_path / "testerkit.yaml").write_text(files.pop("testerkit.yaml"))
    monkeypatch.chdir(tmp_path)
    app = FastAPI()
    app.include_router(create_api_router())
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)

    over_mcp = mcp_tools.testerkit_tool(action="validate", project=str(tmp_path))
    over_http = TestClient(app).get("/api/validate", params={"project": str(tmp_path)}).json()

    assert over_http == over_mcp
    said = "\n".join(line for f in over_mcp["files"] for line in f.get("errors", []))
    for expected in ("colour", "shade", "on_fail", "on_error"):
        assert expected in said, said


def test_validate_over_mcp_lists_every_problem_of_the_project_file(tmp_path: Path) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: d\ndimensions: [a]\nrunner: pytest\n")

    report = mcp_tools.testerkit_tool(action="validate", project=str(tmp_path))

    (only,) = report["files"]
    assert len(only["errors"]) == 2
    assert report["not_checked"] == "fix testerkit.yaml first; other files were not checked"


@pytest.mark.parametrize("name", ["test", "instrument", "instrument_yaml", "capabilities"])
def test_no_template_names_a_driver_base_class(name: str) -> None:
    """The driver base classes are internal (Y425)."""
    template = mcp_tools.read_template(f"template:{name}")
    assert template is not None
    assert "testerkit.instruments" not in template["content"]
    assert "VisaInstrument" not in template["content"]
    if name == "instrument":
        compile(template["content"].replace("{class_name}", "Driver"), name, "exec")
