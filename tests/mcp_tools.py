"""Reading an MCP tool across the fastmcp versions TesterKit allows."""

from typing import Any


def input_schema(tool: Any) -> dict[str, Any]:
    """*tool*'s argument schema: ``input_schema`` (MCP SDK 2, fastmcp 4), else ``inputSchema``."""
    schema = getattr(tool, "input_schema", None)
    return tool.inputSchema if schema is None else schema
