"""The generated reference lists what the code has, without a change to the generator."""

from __future__ import annotations

import ast
import importlib.util
import re
from collections.abc import Iterator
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


def _settings_without_meaning(page: str) -> Iterator[str]:
    """Each setting of *page* whose cell for the description is empty, with its heading."""
    heading, header = "", None
    for line in page.splitlines():
        if line.startswith("#"):
            heading = line.lstrip("# ")
        if not line.startswith("|"):
            header = None
            continue
        cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", line)[1:-1]]
        if header is None:
            header = cells
        elif not set(line) <= set("|-: "):
            row = dict(zip(header, cells))
            meaning = row.get("Meaning", row.get("Description", "-"))
            if not meaning or meaning.startswith("*(default"):
                yield f"{heading}: {re.sub('<a[^>]*></a>', '', cells[0])}"


@pytest.fixture
def generated(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Every generated page by name, from the code as it is and not from ``docs/``."""
    pages: dict[str, str] = {}

    def keep(path: Path, new_content: str, *, check: bool) -> bool:
        pages[path.name] = new_content
        return True

    monkeypatch.setattr(_MODULE, "_write_or_check", keep)
    for generate in _MODULE.GENERATORS.values():
        generate(check=True)
    return pages


def test_every_setting_has_a_description(generated: dict[str, str]) -> None:
    """A key, option, parameter, field or value is described where it is defined: the
    ``description=`` of a field or parameter, the ``help=`` of an option or argument, the
    comment behind an enum's value."""
    missing = [
        f"{page}: {setting}"
        for page, content in sorted(generated.items())
        for setting in _settings_without_meaning(content)
    ]

    assert not missing, "no description in the code:\n" + "\n".join(missing)


def test_every_key_in_the_file_schemas_has_a_description() -> None:
    """An editor shows the schema's text beside a key, also for a key the pages leave out."""
    from testerkit.schema_export import SCHEMA_MAP

    missing = []
    for kind, model in SCHEMA_MAP.items():
        schema = model.model_json_schema()
        for name, entry in {kind: schema, **schema.get("$defs", {})}.items():
            for key, value in entry.get("properties", {}).items():
                if not value.get("description"):
                    missing.append(f"{kind}.yaml, {name}: {key}")

    assert not missing, "no description in the code:\n" + "\n".join(missing)


def test_a_setting_without_a_description_is_named() -> None:
    from testerkit.models.station import StationDefinition

    grown = create_model("StationDefinition", __base__=StationDefinition, rack=(str | None, None))

    body = _MODULE._file_page_body("station-file", [grown], ["Station keys", "Instrument keys"])

    assert "Station keys: `rack`" in _settings_without_meaning(body)
