# runs/launch-requests
Checked: f58d46fe
Code:
- src/testerkit/api/models.py
- src/testerkit/api/runner.py
- src/testerkit/api/run_status.py
- src/testerkit/api/app.py
- src/testerkit/mcp/server.py
- src/testerkit/mcp/tools.py
- src/testerkit/ui/pages/launch.py
- src/testerkit/ui/pages/results/detail.py, src/testerkit/ui/pages/results/live_parts.py
- src/testerkit/execution/agent_launch.py
- src/testerkit/data/schemas.py
Decisions: Y204, Y216
Claims:
- the fields: src/testerkit/api/models.py, LaunchRequest; the option of each: src/testerkit/api/runner.py, _run_pytest
- the names of columns: src/testerkit/data/schemas.py, run row columns
- the MCP tool's fields: src/testerkit/mcp/server.py, run; always agent: src/testerkit/mcp/tools.py, run_tool
- the form's fields, always sends the mock box, "(none)": src/testerkit/ui/pages/launch.py, submit_launch; src/testerkit/execution/profiles.py, resolve_default_profile
- refused at once: src/testerkit/api/runner.py, start and its _check_ functions
- "its message gives only pytest's exit code": src/testerkit/api/runner.py, _launch_ended_message
- the reason on the run's page: src/testerkit/ui/pages/results/live_parts.py, render_launching; src/testerkit/api/runner.py, refusal
- several sites: src/testerkit/api/run_status.py, status_of_run
- an unchecked box sends --no-mock-instruments: src/testerkit/ui/pages/launch.py, submit_launch; src/testerkit/api/runner.py, _run_pytest
- rehearse and site: src/testerkit/pytest_plugin/hooks.py, --rehearse, --site
- a launch by an AI tool gives no output: src/testerkit/mcp/tools.py, run_status_tool; src/testerkit/ui/pages/results/live_parts.py, render_launching ("Its output is where it was started")
Runs (copy of examples/07-profiles, testerkit serve):
- the pytest and the curl command on the page: both passed; the status on the page, fields left out
- a misspelled field, an undeclared input, another computer's station, an agent with auto_confirm and real instruments: 422
- pytest with another computer's station: runs
- an unknown profile, production with mocks: ended, no outcome, pytest exit 4
- a phase that requires a serial number, none sent: the question is in /api/dialogs, the run went on after the answer
- examples/12-parallel-sites: "2 sites: 2 passed"
- testerkit_run's function with a serial number: passed
- the form was read in the code, not clicked
- testerkit_run's function with an unknown profile: ended, no outcome, only pytest exit 4; pytest prints the reason
