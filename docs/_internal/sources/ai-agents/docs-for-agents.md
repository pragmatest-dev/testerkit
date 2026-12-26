# ai-agents/docs-for-agents
Checked: f1fa48c8
Code:
- src/testerkit/cli/docs_cmd.py
- src/testerkit/docs_tree.py
- src/testerkit/mcp/tools.py
- src/testerkit/skills/README.md
Decisions: Y218 (150, 153)
Claims:
- topics: src/testerkit/docs_tree.py, doc_sections (this branch, not yet on main)
- the tool reads the same text: src/testerkit/mcp/tools.py, _read_docs_page
Runs:
- with the source of this branch: docs list, docs show and the read action, the outputs on the page
- on main f1fa48c8 the topic folders are not found yet
- the error message, with the source of this branch, shortened in the middle
