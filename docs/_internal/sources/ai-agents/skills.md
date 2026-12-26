# ai-agents/skills
Checked: f1fa48c8
Code:
- src/testerkit/skills/README.md
- src/testerkit/skills/
- src/testerkit/cli/setup_cmd.py
- src/testerkit/mcp/server.py
Decisions: Y218 (145, 146, 150, 156)
Claims:
- the table: the description in each SKILL.md
- the prompt returns the skill's text: src/testerkit/mcp/server.py, _build_workflow_prompt
- point to the shipped docs: src/testerkit/skills/README.md
- the section in CLAUDE.md: src/testerkit/skills/templates/project-instructions.md
Runs:
- setup claude-code twice: see connect-an-agent
