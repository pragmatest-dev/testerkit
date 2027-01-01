"""Every field of a tool with a fixed set of values lists it, and it is what the code takes."""

import asyncio
from typing import Any, get_args

import pytest
from fastapi.openapi.utils import get_openapi
from fastmcp import Client

from testerkit.api import params
from testerkit.api.app import create_api_router
from testerkit.data.channels.models import ChannelKind, parse_channel_kind
from testerkit.data.events import ALL_EVENTS
from testerkit.data.models import Outcome
from testerkit.data.old_names import check_event_type
from testerkit.mcp import tools
from testerkit.mcp.server import create_mcp_server
from testerkit.models.enums import Comparator
from testerkit.schema_export import SCHEMA_MAP

EVENT_TYPES = sorted(cls.model_fields["event_type"].default for cls in ALL_EVENTS)

CHOICES: dict[tuple[str, str], list[str]] = {
    ("testerkit_project", "action"): list(params.PROJECT_ACTIONS),
    ("testerkit_project", "type"): [*params.ENTITY_TYPES, "test"],
    ("testerkit_metrics", "action"): list(get_args(params.MetricsAction)),
    ("testerkit_metrics", "period"): list(get_args(params.Period)),
    ("testerkit_metrics", "readings"): list(get_args(params.ReadingChoice)),
    ("testerkit_runs", "action"): list(get_args(params.RunsAction)),
    ("testerkit_runs", "outcome"): [o.value for o in Outcome],
    ("testerkit_steps", "action"): list(get_args(params.StepsAction)),
    ("testerkit_open", "type"): list(params.OPEN_PAGES),
    ("testerkit_channels", "kind"): [k.value for k in ChannelKind],
    ("testerkit_events", "event_type"): EVENT_TYPES,
    ("testerkit_schema", "yaml_type"): list(SCHEMA_MAP),
    ("testerkit_input_set_values", "measurement_outcome"): [o.value for o in Outcome],
    ("testerkit_input_set_values", "limit_comparator"): [c.value for c in Comparator],
    ("testerkit_prompts", "action"): ["list", "get", "answer"],
    ("testerkit_prompts", "answered_by"): ["agent", "agent_relayed"],
}


def _values(schema: dict[str, Any], defs: dict[str, Any]) -> list[str] | None:
    for part in [schema, *schema.get("anyOf", [])]:
        if "$ref" in part:
            part = defs[part["$ref"].rsplit("/", 1)[-1]]
        if "enum" in part:
            return part["enum"]
    return None


def _call(tool: str, arguments: dict[str, Any]) -> Any:
    async def call() -> Any:
        async with Client(create_mcp_server()) as client:
            return await client.call_tool_mcp(tool, arguments)

    return asyncio.run(call())


def test_tool_schemas_list_the_fixed_values() -> None:
    async def listed() -> Any:
        async with Client(create_mcp_server()) as client:
            return await client.list_tools()

    found = {}
    for tool in asyncio.run(listed()):
        schema = tool.inputSchema
        for name, field in schema.get("properties", {}).items():
            values = _values(field, schema.get("$defs", {}))
            if values is not None:
                found[tool.name, name] = values
    assert found == CHOICES


def test_listed_values_are_the_ones_the_code_takes() -> None:
    for kind in CHOICES["testerkit_channels", "kind"]:
        parse_channel_kind(kind)
    for event_type in EVENT_TYPES:
        check_event_type(event_type)
    for yaml_type in CHOICES["testerkit_schema", "yaml_type"]:
        assert tools.schema_tool(yaml_type)["success"]
    for action in CHOICES["testerkit_project", "action"]:
        answer = tools.testerkit_tool(action)
        assert "Unknown action" not in str(answer)
    for kind in CHOICES["testerkit_open", "type"]:
        assert "Unknown type" not in str(tools.open_tool(kind, "no-such-thing"))


@pytest.mark.parametrize(
    ("tool", "arguments", "said"),
    [
        ("testerkit_metrics", {"action": "summary"}, "action 'summary' is now 'yield'"),
        ("testerkit_metrics", {"action": "Yield"}, "Unknown action 'Yield'. Valid: ['yield',"),
        ("testerkit_runs", {"action": "all"}, "Unknown action 'all'. Valid: ['list',"),
        (
            "testerkit_steps",
            {"run_id": "x", "action": "flat"},
            "Unknown action 'flat'. Valid: ['list', 'tree']",
        ),
        ("testerkit_project", {"action": "delete"}, "Unknown action 'delete'. Valid: ['init',"),
        ("testerkit_open", {"type": "parts", "id": "x"}, "Unknown type 'parts'. Valid: ['part',"),
    ],
)
def test_a_wrong_value_still_gets_the_tool_s_own_message(
    tool: str, arguments: dict[str, Any], said: str
) -> None:
    result = _call(tool, arguments)
    assert result.isError
    assert said in result.structuredContent["detail"]


def test_the_same_http_parameters_list_them() -> None:
    document = get_openapi(title="api", version="1", routes=create_api_router().routes)
    defs = document["components"]["schemas"]
    listed = {}
    for full, operations in document["paths"].items():
        path = full.removeprefix("/api")
        for operation in operations.values():
            for parameter in operation.get("parameters", []):
                listed[path, parameter["name"]] = _values(parameter["schema"], defs)
    assert listed["/open", "type"] == list(params.OPEN_PAGES)
    assert listed["/channels/{channel_id}", "kind"] == [k.value for k in ChannelKind]
    assert listed["/events", "event_type"] == EVENT_TYPES
    assert listed["/schema/{yaml_type}", "yaml_type"] == list(SCHEMA_MAP)
    assert listed["/save/{entity_type}/{entity_id}", "entity_type"] == params.SAVEABLE_TYPES
    body = defs["InputSetValuesRequest"]["properties"]
    assert _values(body["measurement_outcome"], defs) == [o.value for o in Outcome]
    assert _values(body["limit_comparator"], defs) == [c.value for c in Comparator]
