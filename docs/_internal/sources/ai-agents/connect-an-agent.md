# ai-agents/connect-an-agent
Checked: f1fa48c8
Code:
- src/testerkit/cli/setup_cmd.py
Decisions: none recorded
Claims:
- the table: src/testerkit/cli/setup_cmd.py, one function for each assistant
- own text stays: _write_instructions; other servers stay: _write_mcp_config, setup_copilot
- skills are overwritten: _copy_skill_dirs
- Claude Code refuses a name it has: code.claude.com/docs/en/mcp, read 2026-12-25; the message: setup_claude_code
- --no-mcp leaves out .vscode/mcp.json: setup_copilot; the extension's own server steps aside where that file lists testerkit: editors/vscode/assistants.js copilotServers
Runs:
- setup claude-code --print-only: the output on the page
- setup claude-code with a stand-in for the claude command, twice, over a CLAUDE.md with own text: text kept, a changed skill overwritten, a skill of another name kept
- setup codex, cursor, copilot, cline in a scratch folder: the files in the table; cline printed its settings, because no VS Code folder was there
- setup claude-desktop, with and without --legacy: only --print-only
- the check with a real assistant, the .mcpb file and the Cline file were not tried
- Claude Desktop: neither the manifest nor the settings file names a folder: setup_claude_desktop; a server started in another folder, with project given: lists sequences and runs of the project
