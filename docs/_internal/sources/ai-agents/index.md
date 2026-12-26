# ai-agents/index
Checked: f1fa48c8
Code:
- src/testerkit/mcp/server.py
- src/testerkit/mcp/tools.py
- src/testerkit/execution/agent_launch.py
- src/testerkit/execution/lifeline.py
Decisions: Y144, Y218 (83, 86); CLAUDE.md, core philosophy 4 (the platform does not call LLMs)
Claims:
- "never calls an AI model itself": src/testerkit/mcp/server.py, module text; CLAUDE.md
- a misspelled setting is refused, nothing written: src/testerkit/mcp/tools.py, _save_definition
- limits on agents: src/testerkit/execution/agent_launch.py, agent_auto_confirm_refusal; src/testerkit/pytest_plugin/hooks.py, _agent_answers_allowed; src/testerkit/execution/lifeline.py, STOPPED_ASSISTANT_GONE
- FastMCP asks the package index: the installed fastmcp, utilities/version_check.py; the setting: fastmcp/settings.py, check_for_updates
Runs:
- the two calls of the example, by a client of the MCP server: the data on ask-about-results
- the server printed that a newer FastMCP exists; FASTMCP_CHECK_FOR_UPDATES=off is read as off
- no real assistant was used
