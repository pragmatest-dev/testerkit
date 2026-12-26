# ai-agents/ask-about-results
Checked: f1fa48c8
Code:
- src/testerkit/mcp/server.py
- src/testerkit/mcp/reads.py
- src/testerkit/mcp/tools.py
- src/testerkit/analysis/history.py
Decisions: none of its own
Claims:
- newest first, 50: src/testerkit/mcp/server.py, query_runs
- development left out: src/testerkit/mcp/server.py, query_metrics
- names no cause: src/testerkit/analysis/history.py
Runs:
- seven runs of one step on simulated instruments, part PB-100, SN101 to SN106, SN105 twice at 3.45 V and 3.44 V
- every call on the page; testerkit_input_set_days without codes is refused
- after the reading review, the seven runs again, SN105 last: the IDs and outputs on the page
- testerkit history, measurement-identities, input-sets, input-set-days and metrics summary: the same data as the tools
- two production runs added: metrics without a phase then gave only production; with test_phase="development" 5 of 6 again
