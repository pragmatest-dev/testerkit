# ai-agents/mcp-server
Checked: 9ca1bf40
Code:
- src/testerkit/mcp/server.py
- src/testerkit/mcp/reads.py
- src/testerkit/mcp/tools.py
- src/testerkit/cli/mcp_cmd.py
- src/testerkit/cli/reads.py
- src/testerkit/api/app.py
Decisions: Y144, Y173, Y218 (24)
Claims:
- needs no testerkit serve: Y218 (24); src/testerkit/mcp/tools.py, run_tool
- definitions only from the start folder: src/testerkit/mcp/tools.py, match_report
- a stale or missing version writes nothing: _save_definition; a test file is replaced: _save_test
- no HTTP address for creating a project or saving a test: src/testerkit/api/app.py
- the approval mark: src/testerkit/mcp/server.py, run
- the tools that only read: src/testerkit/mcp/server.py, _READS; tests/test_api/test_runner_agent_launch.py
Runs:
- the list of tools from the running server
- testerkit_runs, testerkit_steps, testerkit_history against their HTTP addresses: equal; one run (get): different, as on the page
- a misspelled filter: 400 in both
- testerkit_match for a project in another folder: 0 of 3 covered; from its own folder: 3 of 3
- a save without version and with an old one: refused; the same test saved twice: the second replaced the first
- the measurement tools: src/testerkit/mcp/reads.py; testerkit history without --json prints a different layout of the same data
