"""The generated reference lists what the code has, without a change to the generator."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
from typing import Any

import click
import pytest
from pydantic import BaseModel, Field, create_model

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "generate_reference_docs.py"
_SPEC = importlib.util.spec_from_file_location("generate_reference_docs", _SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)

_SOURCE = """
import argparse

def pytest_addoption(group):
    group.addoption("--shown", default=None, help="A visible option")
    group.addoption("--hidden", default=None, help=argparse.SUPPRESS)
"""


def test_a_suppressed_option_is_not_listed() -> None:
    func = ast.parse(_SOURCE).body[1]
    assert isinstance(func, ast.FunctionDef)

    flags = [entry["flag"] for entry in _MODULE._extract_addoption_calls(func)]

    assert flags == ["--shown"]


def test_a_new_key_appears_on_its_file_page() -> None:
    from testerkit.models.station import StationDefinition

    grown = create_model(
        "StationDefinition",
        __base__=StationDefinition,
        rack=(str | None, Field(None, description="The rack it stands in. More text.")),
    )

    body = _MODULE._file_page_body("station-file", [grown], ["Station keys", "Instrument keys"])

    assert '<a id="rack"></a>`rack` | text |  |  | The rack it stands in. |' in body


def test_a_key_no_section_names_is_still_listed() -> None:
    from testerkit.models.project import ProjectConfig

    grown = create_model("ProjectConfig", __base__=ProjectConfig, rack=(str | None, None))

    body = _MODULE._file_page_body("project-file", [grown], [])

    assert "## Other keys" in body and "`rack`" in body


def test_a_model_with_no_concept_page_is_named() -> None:
    from testerkit.models.station import StationDefinition

    class Rack(BaseModel):
        slot: int = 0

    grown = create_model("StationDefinition", __base__=StationDefinition, rack=(Rack | None, None))

    with pytest.raises(SystemExit, match="model 'Rack' has no concept page"):
        _MODULE._file_page_body("station-file", [grown], [])


def test_a_new_subcommand_appears_and_a_new_group_needs_a_concept_page() -> None:
    main = click.Group("testerkit")
    runs = click.Group("runs")
    runs.add_command(click.Command("purge", help="Delete old runs. More text."))
    main.add_command(runs)

    assert "`testerkit runs purge`\n\nDelete old runs.\n" in _MODULE._cli_body(main)

    main.add_command(click.Group("rack"))
    with pytest.raises(SystemExit, match="rack"):
        _MODULE._cli_body(main)


def test_a_new_tool_appears() -> None:
    class Tool:
        description = "Read the rack."
        parameters: dict[str, Any] = {"properties": {"slot": {"type": "integer"}}}

    body = _MODULE._mcp_body({"testerkit_rack": Tool()}, {})

    assert "## Other tools" in body and "### `testerkit_rack`" in body
    assert "`slot` | integer |" in body


def test_a_new_route_appears() -> None:
    from fastapi import APIRouter

    router = APIRouter(prefix="/api")

    @router.get("/runs/rack")
    def rack(slot: int = 1) -> None:
        """List the rack's runs."""

    body = _MODULE._http_body(router)

    assert "### `GET /api/runs/rack`\n\nList the rack's runs.\n" in body
    assert "`slot` | query | integer | `1` |" in body
