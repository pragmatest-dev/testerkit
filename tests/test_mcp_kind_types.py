"""MCP tool kinds follow the folders (N-5): ``instrument`` and ``asset``."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.mcp import tools as mcp_tools


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.mark.parametrize(
    ("kind", "content", "bad_key"),
    [
        (
            "instrument",
            {"name": "d1", "manufacturer": "Acme", "model": "M1", "type": "dmm", "bogus_key": 1},
            "bogus_key",
        ),
        ("asset", {"instrument": "d1", "serial_number": "S1", "bogus_key": 1}, "bogus_key"),
    ],
)
def test_save_validates_against_the_kind_schema(tmp_path, kind, content, bad_key):
    result = mcp_tools.testerkit_tool(
        action="save", type=kind, id="x1", content=content, project=str(tmp_path)
    )

    assert result["type"] == "request-not-valid"
    assert result["status"] == 422
    assert result["detail"].startswith(f"Content does not match the {kind} schema: ")
    assert any(bad_key in err["pointer"] for err in result["errors"])
    assert all(err["pointer"].startswith("#/content") for err in result["errors"])
    assert not {"success", "message", "schema"} & result.keys()


def test_save_validation_takes_the_id_from_the_call():
    """Content carries no ``id:`` (N-2) — the save call's id satisfies the schema."""
    errors = mcp_tools._validate_against_schema(
        "station", "bench1", {"name": "Bench 1", "instruments": {}}
    )

    assert errors == []
    assert mcp_tools._validate_against_schema("station", "bench1", {"bogus_key": 1})


def test_list_and_get_use_the_kind_names(tmp_path, monkeypatch):
    _write(tmp_path, "instruments/d1.yaml", "manufacturer: Acme\nmodel: M1\nname: d1\ntype: dmm\n")
    _write(tmp_path, "assets/a1.yaml", "instrument: d1\nserial_number: S1\n")
    monkeypatch.chdir(tmp_path)

    instruments = mcp_tools.testerkit_tool(action="list", type="instrument", project=str(tmp_path))
    assets = mcp_tools.testerkit_tool(action="list", type="asset", project=str(tmp_path))
    got = mcp_tools.testerkit_tool(action="get", type="asset", id="a1", project=str(tmp_path))

    assert "d1" in [i["id"] for i in instruments["instruments"]]
    assert [a["id"] for a in assets["assets"]] == ["a1"]
    assert got["id"] == "a1"


@pytest.mark.parametrize("old", ["catalog", "instrument_asset"])
def test_old_kind_names_are_unknown(tmp_path, old):
    result = mcp_tools.testerkit_tool(action="list", type=old, project=str(tmp_path))

    assert result["status"] == 400
    assert "Unknown type" in result["detail"]


def test_a_test_save_without_code_is_request_not_valid(tmp_path):
    result = mcp_tools.testerkit_tool(
        action="save", type="test", id="t1", content={"note": "no code"}, project=str(tmp_path)
    )

    assert result["type"] == "request-not-valid"
    assert result["errors"] == [{"pointer": "#/content/code", "detail": "is required"}]
    assert "success" not in result


def test_an_asset_save_that_fails_a_cross_check_is_a_problem_object(tmp_path):
    result = mcp_tools.testerkit_tool(
        action="save",
        type="asset",
        id="a1",
        content={"instrument": "no_such_definition", "serial_number": "S1"},
        project=str(tmp_path),
    )

    assert result["status"] == 422
    assert result["type"] == "definition-not-loaded"
    assert "success" not in result


def test_a_test_save_outside_the_project_is_a_422_problem(tmp_path):
    result = mcp_tools.testerkit_tool(
        action="save",
        type="test",
        id="../../escape",
        content={"code": "def test_x(): pass\n"},
        project=str(tmp_path),
    )

    assert result["status"] == 422
    assert result["detail"] == "Path must be within the project directory"
