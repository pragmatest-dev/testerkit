# ai-agents/agent-runs
Checked: f1fa48c8
Code:
- src/testerkit/mcp/server.py
- src/testerkit/mcp/tools.py
- src/testerkit/api/runner.py
- src/testerkit/execution/agent_launch.py
- src/testerkit/execution/lifeline.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/phase_check.py
Decisions: Y204, Y218 (83, 86, 200); the code no longer accepts an agent's own answer in development without mocks
Claims:
- no special default for mocks: Y204; src/testerkit/mcp/server.py, run
- the Python environment: src/testerkit/api/runner.py, sys.executable
- own answers: src/testerkit/pytest_plugin/hooks.py, _agent_answers_allowed
- the refusal: src/testerkit/execution/agent_launch.py; after the launch: src/testerkit/api/runner.py, _agent_refusal_in
- outside development no mocks and no automatic answers: src/testerkit/pytest_plugin/phase_check.py
- the closed assistant: src/testerkit/execution/lifeline.py
Runs:
- copy of examples/04-sequence with sequences/led.yaml, a client of testerkit mcp serve
- the launch, the question, the agent's answer: passed, event agent_answered
- a prompt-only sequence with mock_instruments=false: the agent's own answer left the question open; the operator's closed it, event answered
- auto_confirm with mock_instruments=false: the message on the page
- the server closed while a prompt waited: terminated, the message on the page
- after the reading review, a client of testerkit mcp serve and a supply stand-in that logs its calls: closing the server during a prompt, during a try/finally test, cancelling by testerkit_dialogs, kill of the pytest process: all terminated; the output went off with a cleanup step or a finally, and stayed on in the led sequence
- no stop tool: the list of tools from the running server
- test_phase=production with mock_instruments=true: ended, no outcome, "pytest exit 4 (usage error)"; the same with false: passed
- operator_id="agent": saved in operator_id of the run
- the IDs, testerkit run-status and the dialog on the page: one run of led
